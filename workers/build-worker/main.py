"""
Build & Test Worker

Comprehensive build verification, type checking, testing, and coverage analysis
with flaky test detection and performance monitoring.
"""

import asyncio
import os
import json
import tempfile
import subprocess
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field
import statistics
import psutil
import coverage

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import nats
from nats.js import JetStreamContext
import redis.asyncio as redis
import boto3
from botocore.exceptions import ClientError

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()


class BuildRequest(BaseModel):
    """Request for build and test execution"""
    project_id: str
    snapshot_id: str
    build_commands: List[str] = []
    test_commands: List[str] = []
    type_check_commands: List[str] = []
    coverage_commands: List[str] = []
    smoke_test_commands: List[str] = []
    language: str = "python"
    framework: Optional[str] = None
    enable_flaky_detection: bool = True
    flaky_detection_runs: int = 3
    timeout_minutes: int = 15


class BuildResult(BaseModel):
    """Result of build and test execution"""
    project_id: str
    snapshot_id: str

    # Build status
    build_success: bool
    build_duration: float
    build_output: str
    build_errors: List[str]

    # Type checking
    type_check_success: bool
    type_check_duration: float
    type_check_output: str
    type_errors: List[Dict[str, Any]]

    # Testing
    test_success: bool
    test_duration: float
    test_output: str
    test_results: Dict[str, Any]
    coverage_report: Dict[str, Any]

    # Flaky test detection
    flaky_tests: List[Dict[str, Any]]
    flaky_detection_summary: Dict[str, Any]

    # Smoke tests
    smoke_test_success: bool
    smoke_test_duration: float
    smoke_test_output: str

    # Performance metrics
    performance_metrics: Dict[str, Any]
    resource_usage: Dict[str, Any]

    # Overall status
    overall_success: bool
    total_duration: float
    recommendations: List[str]


@dataclass
class BuildWorker:
    """Build and test verification service"""

    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.temp_dir = Path("/tmp/build-worker")

    async def initialize(self):
        """Initialize connections and services"""
        # Redis for caching and state
        self.redis_client = redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379")
        )

        # NATS for messaging
        self.nats_client = await nats.connect(
            os.getenv("NATS_SERVERS", "nats://localhost:4222")
        )
        self.js = self.nats_client.jetstream()

        # S3 for storing artifacts
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=os.getenv("AWS_REGION", "us-east-1")
        )

        # Create temp directory
        self.temp_dir.mkdir(exist_ok=True)

        logger.info("BuildWorker initialized")

    async def run_build_and_tests(self, request: BuildRequest) -> BuildResult:
        """Main entry point for build and test execution"""
        logger.info("Starting build and test execution",
                   project_id=request.project_id,
                   snapshot_id=request.snapshot_id)

        start_time = asyncio.get_event_loop().time()

        try:
            # Download snapshot
            repo_path = await self.download_snapshot(
                request.project_id, request.snapshot_id
            )

            # Initialize result tracking
            result = BuildResult(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                build_success=True,
                type_check_success=True,
                test_success=True,
                smoke_test_success=True,
                overall_success=True,
                build_output="",
                type_check_output="",
                test_output="",
                smoke_test_output="",
                build_errors=[],
                type_errors=[],
                test_results={},
                coverage_report={},
                flaky_tests=[],
                flaky_detection_summary={},
                performance_metrics={},
                resource_usage={},
                recommendations=[],
                build_duration=0.0,
                type_check_duration=0.0,
                test_duration=0.0,
                smoke_test_duration=0.0,
                total_duration=0.0
            )

            # Execute build pipeline
            result = await self.execute_build_pipeline(repo_path, request, result)

            # Calculate total duration
            end_time = asyncio.get_event_loop().time()
            result.total_duration = end_time - start_time

            # Generate recommendations
            result.recommendations = self.generate_recommendations(result)

            # Publish completion event
            await self.publish_event("build.completed", result.dict())

            # Log SLO compliance
            if result.total_duration > 480:  # 8 minutes
                logger.warning("SLO violation: Build exceeded 8 minutes",
                             duration=result.total_duration,
                             project_id=request.project_id)

            logger.info("Build and test execution completed",
                       duration=result.total_duration,
                       success=result.overall_success)

            return result

        except Exception as e:
            error_msg = f"Failed to execute build and tests: {str(e)}"
            logger.error("Build execution failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("build.failed", {
                "project_id": request.project_id,
                "snapshot_id": request.snapshot_id,
                "error": error_msg
            })

            raise HTTPException(status_code=500, detail=error_msg)
        finally:
            # Cleanup
            if 'repo_path' in locals():
                import shutil
                shutil.rmtree(repo_path, ignore_errors=True)

    async def execute_build_pipeline(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Execute the complete build and test pipeline"""

        # 1. Run build commands
        if request.build_commands:
            result = await self.run_build_commands(repo_path, request, result)

        # 2. Run type checking
        if request.type_check_commands:
            result = await self.run_type_checking(repo_path, request, result)

        # 3. Run tests with coverage
        if request.test_commands:
            result = await self.run_tests(repo_path, request, result)

            # 4. Run flaky test detection
            if request.enable_flaky_detection and result.test_success:
                result = await self.detect_flaky_tests(repo_path, request, result)

        # 5. Run smoke tests
        if request.smoke_test_commands:
            result = await self.run_smoke_tests(repo_path, request, result)

        # 6. Generate coverage report
        if request.coverage_commands and result.test_success:
            result = await self.generate_coverage_report(repo_path, request, result)

        # 7. Collect performance metrics
        result = await self.collect_performance_metrics(repo_path, request, result)

        # 8. Determine overall success
        result.overall_success = (
            result.build_success and
            result.type_check_success and
            result.test_success and
            result.smoke_test_success
        )

        return result

    async def run_build_commands(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Execute build commands"""
        logger.info("Running build commands")

        start_time = time.time()
        all_output = []
        all_errors = []

        for cmd in request.build_commands:
            try:
                logger.info(f"Executing build command: {cmd}")

                # Run command with timeout
                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ, **self.get_build_env(request)}
                )

                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=request.timeout_minutes * 60
                )

                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')

                all_output.append(f"$ {cmd}\n{output}")
                if error_output:
                    all_errors.append(f"Command '{cmd}': {error_output}")

                if process.returncode != 0:
                    result.build_success = False
                    all_errors.append(f"Command '{cmd}' failed with return code {process.returncode}")

            except asyncio.TimeoutError:
                result.build_success = False
                all_errors.append(f"Command '{cmd}' timed out after {request.timeout_minutes} minutes")
            except Exception as e:
                result.build_success = False
                all_errors.append(f"Command '{cmd}' failed: {str(e)}")

        result.build_duration = time.time() - start_time
        result.build_output = '\n'.join(all_output)
        result.build_errors = all_errors

        logger.info("Build commands completed",
                   success=result.build_success,
                   duration=result.build_duration)

        return result

    async def run_type_checking(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Run type checking commands"""
        logger.info("Running type checking")

        start_time = time.time()
        all_output = []
        type_errors = []

        for cmd in request.type_check_commands:
            try:
                logger.info(f"Executing type check command: {cmd}")

                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ, **self.get_build_env(request)}
                )

                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=request.timeout_minutes * 60
                )

                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')

                all_output.append(f"$ {cmd}\n{output}")

                # Parse type errors from output
                if error_output:
                    parsed_errors = self.parse_type_errors(error_output, cmd)
                    type_errors.extend(parsed_errors)

                if process.returncode != 0:
                    result.type_check_success = False

            except Exception as e:
                result.type_check_success = False
                type_errors.append({
                    'command': cmd,
                    'error': str(e),
                    'type': 'execution_error'
                })

        result.type_check_duration = time.time() - start_time
        result.type_check_output = '\n'.join(all_output)
        result.type_errors = type_errors

        logger.info("Type checking completed",
                   success=result.type_check_success,
                   errors=len(type_errors),
                   duration=result.type_check_duration)

        return result

    async def run_tests(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Run test commands with coverage"""
        logger.info("Running tests")

        start_time = time.time()
        all_output = []
        test_results = {}

        for cmd in request.test_commands:
            try:
                logger.info(f"Executing test command: {cmd}")

                # Enable coverage collection
                env = {**os.environ, **self.get_build_env(request)}
                if 'python' in cmd.lower():
                    env['COVERAGE_PROCESS_START'] = '1'

                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env
                )

                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=request.timeout_minutes * 60
                )

                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')

                all_output.append(f"$ {cmd}\n{output}")

                # Parse test results
                parsed_results = self.parse_test_output(output, error_output, cmd)
                test_results.update(parsed_results)

                if process.returncode != 0:
                    result.test_success = False

            except Exception as e:
                result.test_success = False
                test_results['error'] = str(e)

        result.test_duration = time.time() - start_time
        result.test_output = '\n'.join(all_output)
        result.test_results = test_results

        logger.info("Tests completed",
                   success=result.test_success,
                   duration=result.test_duration)

        return result

    async def detect_flaky_tests(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Detect flaky tests by running them multiple times"""
        logger.info("Detecting flaky tests",
                   runs=request.flaky_detection_runs)

        flaky_tests = []
        test_runs = []

        # Run tests multiple times
        for run_num in range(request.flaky_detection_runs):
            logger.info(f"Flaky test detection run {run_num + 1}/{request.flaky_detection_runs}")

            run_result = await self.run_single_test_run(repo_path, request)
            test_runs.append(run_result)

            # Compare results across runs
            if run_num > 0:
                flaky = self.compare_test_runs(test_runs[0], run_result)
                flaky_tests.extend(flaky)

        # Remove duplicates and summarize
        unique_flaky = self.deduplicate_flaky_tests(flaky_tests)

        result.flaky_tests = unique_flaky
        result.flaky_detection_summary = {
            'total_runs': request.flaky_detection_runs,
            'flaky_tests_found': len(unique_flaky),
            'test_run_consistency': self.calculate_test_consistency(test_runs)
        }

        logger.info("Flaky test detection completed",
                   flaky_tests=len(unique_flaky))

        return result

    async def run_smoke_tests(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Run smoke tests to verify basic functionality"""
        logger.info("Running smoke tests")

        start_time = time.time()
        all_output = []

        for cmd in request.smoke_test_commands:
            try:
                logger.info(f"Executing smoke test command: {cmd}")

                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ, **self.get_build_env(request)}
                )

                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=request.timeout_minutes * 60
                )

                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')

                all_output.append(f"$ {cmd}\n{output}")

                if process.returncode != 0:
                    result.smoke_test_success = False
                    if error_output:
                        all_output.append(f"STDERR: {error_output}")

            except Exception as e:
                result.smoke_test_success = False
                all_output.append(f"Error: {str(e)}")

        result.smoke_test_duration = time.time() - start_time
        result.smoke_test_output = '\n'.join(all_output)

        logger.info("Smoke tests completed",
                   success=result.smoke_test_success,
                   duration=result.smoke_test_duration)

        return result

    async def generate_coverage_report(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Generate coverage report"""
        logger.info("Generating coverage report")

        try:
            # Run coverage commands
            for cmd in request.coverage_commands:
                logger.info(f"Executing coverage command: {cmd}")

                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env={**os.environ, **self.get_build_env(request)}
                )

                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=120  # 2 minutes for coverage
                )

                output = stdout.decode('utf-8', errors='replace')
                error_output = stderr.decode('utf-8', errors='replace')

                # Parse coverage data
                coverage_data = self.parse_coverage_output(output, error_output, cmd)
                result.coverage_report.update(coverage_data)

        except Exception as e:
            logger.warning(f"Coverage report generation failed: {e}")
            result.coverage_report['error'] = str(e)

        return result

    async def collect_performance_metrics(
        self,
        repo_path: Path,
        request: BuildRequest,
        result: BuildResult
    ) -> BuildResult:
        """Collect performance metrics"""
        logger.info("Collecting performance metrics")

        try:
            # CPU and memory usage
            process = psutil.Process()
            result.resource_usage = {
                'cpu_percent': process.cpu_percent(),
                'memory_mb': process.memory_info().rss / 1024 / 1024,
                'memory_percent': process.memory_percent(),
                'num_threads': process.num_threads()
            }

            # Disk usage
            disk_usage = psutil.disk_usage(repo_path)
            result.resource_usage['disk_usage_mb'] = disk_usage.used / 1024 / 1024

            # Performance metrics
            result.performance_metrics = {
                'build_efficiency': result.build_duration / max(result.total_duration, 1),
                'test_efficiency': result.test_duration / max(result.total_duration, 1),
                'type_check_efficiency': result.type_check_duration / max(result.total_duration, 1),
                'slo_compliance': result.total_duration <= 480,  # 8 minutes
                'slo_margin_seconds': 480 - result.total_duration
            }

        except Exception as e:
            logger.warning(f"Performance metrics collection failed: {e}")

        return result

    # Helper methods
    def get_build_env(self, request: BuildRequest) -> Dict[str, str]:
        """Get environment variables for build commands"""
        env = {}

        # Set Python path
        if request.language == "python":
            env['PYTHONPATH'] = str(self.temp_dir)
            env['PYTHONUNBUFFERED'] = '1'

        # Set Node.js environment
        elif request.language in ["javascript", "typescript"]:
            env['NODE_ENV'] = 'test'
            env['CI'] = 'true'

        return env

    def parse_type_errors(self, output: str, command: str) -> List[Dict[str, Any]]:
        """Parse type checking errors from output"""
        errors = []

        # This is a simplified parser - in production, you'd have
        # specific parsers for mypy, pyright, tsc, etc.

        lines = output.split('\n')
        for line in lines:
            if any(keyword in line.lower() for keyword in ['error', 'warning', 'type']):
                errors.append({
                    'line': line.strip(),
                    'command': command,
                    'severity': 'error' if 'error' in line.lower() else 'warning'
                })

        return errors

    def parse_test_output(self, stdout: str, stderr: str, command: str) -> Dict[str, Any]:
        """Parse test output to extract results"""
        results = {
            'command': command,
            'stdout': stdout,
            'stderr': stderr,
            'tests_run': 0,
            'tests_passed': 0,
            'tests_failed': 0,
            'tests_skipped': 0
        }

        # Parse pytest output (simplified)
        if 'pytest' in command:
            for line in stdout.split('\n'):
                if 'passed' in line and 'failed' in line:
                    # Parse summary line like "3 passed, 1 failed"
                    import re
                    match = re.search(r'(\d+)\s+passed.*?(\d+)\s+failed', line)
                    if match:
                        results['tests_passed'] = int(match.group(1))
                        results['tests_failed'] = int(match.group(2))
                        results['tests_run'] = results['tests_passed'] + results['tests_failed']

        return results

    def parse_coverage_output(self, stdout: str, stderr: str, command: str) -> Dict[str, Any]:
        """Parse coverage output"""
        coverage_data = {
            'command': command,
            'total_coverage': 0.0,
            'files_covered': 0,
            'lines_covered': 0,
            'lines_total': 0
        }

        # Parse coverage.py output
        for line in stdout.split('\n'):
            if 'TOTAL' in line and '%' in line:
                # Parse line like "TOTAL                   85%   1234   2345"
                parts = line.split()
                if len(parts) >= 4:
                    try:
                        coverage_data['total_coverage'] = float(parts[3].rstrip('%'))
                        coverage_data['lines_covered'] = int(parts[1])
                        coverage_data['lines_total'] = int(parts[2])
                    except ValueError:
                        pass

        return coverage_data

    async def run_single_test_run(self, repo_path: Path, request: BuildRequest) -> Dict[str, Any]:
        """Run a single test execution for flaky detection"""
        # Simplified - in production, this would run a subset of tests
        result = {
            'tests_run': 0,
            'tests_passed': 0,
            'tests_failed': 0,
            'failed_tests': []
        }

        # Run first test command
        if request.test_commands:
            cmd = request.test_commands[0]

            try:
                process = await asyncio.create_subprocess_shell(
                    cmd,
                    cwd=repo_path,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE
                )

                stdout, stderr = await process.communicate()

                output = stdout.decode('utf-8', errors='replace')
                parsed = self.parse_test_output(output, "", cmd)

                result.update(parsed)

            except Exception as e:
                result['error'] = str(e)

        return result

    def compare_test_runs(self, baseline: Dict, current: Dict) -> List[Dict[str, Any]]:
        """Compare test runs to identify flaky tests"""
        flaky = []

        # Simple flaky detection based on inconsistent results
        if baseline.get('tests_failed', 0) != current.get('tests_failed', 0):
            flaky.append({
                'test_name': 'test_suite',
                'baseline_failed': baseline.get('tests_failed', 0),
                'current_failed': current.get('tests_failed', 0),
                'flakiness_score': abs(baseline.get('tests_failed', 0) - current.get('tests_failed', 0))
            })

        return flaky

    def deduplicate_flaky_tests(self, flaky_tests: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove duplicate flaky test entries"""
        seen = set()
        unique = []

        for test in flaky_tests:
            key = (test.get('test_name', ''), test.get('flakiness_score', 0))
            if key not in seen:
                seen.add(key)
                unique.append(test)

        return unique

    def calculate_test_consistency(self, test_runs: List[Dict]) -> float:
        """Calculate consistency score across test runs"""
        if len(test_runs) < 2:
            return 1.0

        # Simple consistency based on pass/fail consistency
        consistent_runs = 0
        total_runs = len(test_runs)

        baseline = test_runs[0]
        for run in test_runs[1:]:
            if (run.get('tests_failed', 0) == baseline.get('tests_failed', 0) and
                run.get('tests_passed', 0) == baseline.get('tests_passed', 0)):
                consistent_runs += 1

        return consistent_runs / total_runs

    def generate_recommendations(self, result: BuildResult) -> List[str]:
        """Generate recommendations based on build results"""
        recommendations = []

        # SLO compliance
        if result.total_duration > 480:
            recommendations.append(
                ".1f"
            )

        # Test coverage
        coverage = result.coverage_report.get('total_coverage', 0)
        if coverage < 80:
            recommendations.append(
                f"Improve test coverage (currently {coverage:.1f}%)"
            )

        # Type errors
        if result.type_errors:
            recommendations.append(
                f"Fix {len(result.type_errors)} type checking errors"
            )

        # Flaky tests
        if result.flaky_tests:
            recommendations.append(
                f"Investigate {len(result.flaky_tests)} potentially flaky tests"
            )

        # Build failures
        if not result.build_success:
            recommendations.append("Fix build errors before proceeding")

        # Test failures
        if not result.test_success:
            recommendations.append("Fix failing tests")

        return recommendations

    async def download_snapshot(self, project_id: str, snapshot_id: str) -> Path:
        """Download snapshot from S3"""
        bucket_name = os.getenv("S3_BUCKET", "migration-assistant-snapshots")
        s3_key = f"snapshots/{project_id}/{snapshot_id}.tar.gz"

        snapshot_path = self.temp_dir / f"{project_id}_{snapshot_id}"
        snapshot_path.mkdir(exist_ok=True)

        archive_path = snapshot_path / "snapshot.tar.gz"

        try:
            self.s3_client.download_file(bucket_name, s3_key, str(archive_path))

            # Extract archive
            import tarfile
            with tarfile.open(archive_path, "r:gz") as tar:
                tar.extractall(snapshot_path)

            return snapshot_path

        except ClientError as e:
            logger.error("Failed to download snapshot from S3", error=str(e))
            raise

    async def publish_event(self, subject: str, data: Dict[str, Any]):
        """Publish event to NATS"""
        try:
            await self.nats_client.publish(subject, json.dumps(data).encode())
            logger.info("Event published", subject=subject)
        except Exception as e:
            logger.error("Failed to publish event", subject=subject, error=str(e))


# Global worker instance
worker = BuildWorker()

# Create FastAPI app
app = FastAPI(
    title="Build & Test Worker",
    description="Comprehensive build verification, type checking, and test execution",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_event():
    await worker.initialize()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "build-worker"}

@app.post("/build")
async def run_build(request: BuildRequest):
    """Build and test execution endpoint"""
    return await worker.run_build_and_tests(request)

@app.get("/capabilities")
async def get_capabilities():
    """Get build and test capabilities"""
    return {
        "languages": ["python", "javascript", "typescript", "java"],
        "type_checkers": ["mypy", "pyright", "tsc", "eslint"],
        "test_frameworks": ["pytest", "jest", "junit", "mocha"],
        "coverage_tools": ["coverage.py", "nyc", "jacoco"],
        "smoke_test_tools": ["playwright", "selenium", "requests"],
        "performance_monitoring": True,
        "flaky_detection": True,
        "slo_target_minutes": 8
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)
