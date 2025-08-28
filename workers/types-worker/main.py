"""
Types & Stubs Worker

Generates type stubs, tracks type coverage, and creates golden-path tests
for comprehensive type safety verification.
"""

import asyncio
import os
import json
import tempfile
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
import subprocess
import re

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import nats
from nats.js import JetStreamContext
import redis.asyncio as redis
import boto3
from botocore.exceptions import ClientError
import libcst as cst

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


class TypesRequest(BaseModel):
    """Request for type stubs generation and analysis"""
    project_id: str
    snapshot_id: str
    language: str = "python"
    generate_stubs: bool = True
    generate_tests: bool = True
    track_coverage: bool = True
    output_format: str = "pyi"  # pyi, dts, json
    include_dependencies: bool = True


class TypesResult(BaseModel):
    """Result of type stubs generation and analysis"""
    project_id: str
    snapshot_id: str

    # Stub generation
    stubs_generated: int
    stub_files: List[str]
    stub_generation_errors: List[str]

    # Type coverage
    type_coverage: Dict[str, Any]
    coverage_trend: List[Dict[str, Any]]
    untyped_functions: List[Dict[str, Any]]
    untyped_classes: List[Dict[str, Any]]

    # Test generation
    tests_generated: int
    test_files: List[str]
    test_coverage: Dict[str, Any]

    # Analysis results
    type_analysis: Dict[str, Any]
    recommendations: List[str]

    processing_time: float
    success: bool


@dataclass
class TypesWorker:
    """Type stubs and analysis service"""

    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.temp_dir = Path("/tmp/types-worker")

    async def initialize(self):
        """Initialize connections and services"""
        # Redis for caching
        self.redis_client = redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379")
        )

        # NATS for messaging
        self.nats_client = await nats.connect(
            os.getenv("NATS_SERVERS", "nats://localhost:4222")
        )
        self.js = self.nats_client.jetstream()

        # S3 for artifacts
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=os.getenv("AWS_REGION", "us-east-1")
        )

        # Create temp directory
        self.temp_dir.mkdir(exist_ok=True)

        logger.info("TypesWorker initialized")

    async def generate_types(self, request: TypesRequest) -> TypesResult:
        """Main entry point for type stubs generation and analysis"""
        logger.info("Starting type stubs generation",
                   project_id=request.project_id,
                   language=request.language)

        start_time = asyncio.get_event_loop().time()

        try:
            # Download snapshot
            repo_path = await self.download_snapshot(
                request.project_id, request.snapshot_id
            )

            # Initialize result
            result = TypesResult(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                stubs_generated=0,
                stub_files=[],
                stub_generation_errors=[],
                type_coverage={},
                coverage_trend=[],
                untyped_functions=[],
                untyped_classes=[],
                tests_generated=0,
                test_files=[],
                test_coverage={},
                type_analysis={},
                recommendations=[],
                processing_time=0.0,
                success=True
            )

            # Execute type generation pipeline
            result = await self.execute_types_pipeline(repo_path, request, result)

            # Calculate processing time
            end_time = asyncio.get_event_loop().time()
            result.processing_time = end_time - start_time

            # Generate recommendations
            result.recommendations = self.generate_recommendations(result)

            # Publish completion event
            await self.publish_event("types.generation.completed", result.dict())

            logger.info("Type stubs generation completed",
                       stubs=result.stubs_generated,
                       success=result.success)

            return result

        except Exception as e:
            error_msg = f"Failed to generate types: {str(e)}"
            logger.error("Type generation failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("types.generation.failed", {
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

    async def execute_types_pipeline(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Execute the complete types generation pipeline"""

        # 1. Generate type stubs
        if request.generate_stubs:
            result = await self.generate_type_stubs(repo_path, request, result)

        # 2. Analyze type coverage
        if request.track_coverage:
            result = await self.analyze_type_coverage(repo_path, request, result)

        # 3. Generate golden-path tests
        if request.generate_tests:
            result = await self.generate_golden_tests(repo_path, request, result)

        # 4. Perform comprehensive type analysis
        result = await self.perform_type_analysis(repo_path, request, result)

        return result

    async def generate_type_stubs(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Generate type stubs for the codebase"""
        logger.info("Generating type stubs")

        if request.language == "python":
            result = await self.generate_python_stubs(repo_path, request, result)
        elif request.language in ["javascript", "typescript"]:
            result = await self.generate_typescript_types(repo_path, request, result)

        return result

    async def generate_python_stubs(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Generate Python .pyi stub files"""
        logger.info("Generating Python stub files")

        try:
            # Find Python files
            python_files = list(repo_path.rglob("*.py"))

            for py_file in python_files:
                if self._is_ignored_file(py_file):
                    continue

                try:
                    # Generate stub using mypy stubgen
                    stub_content = await self.generate_python_stub_for_file(py_file)

                    if stub_content:
                        # Write .pyi file
                        pyi_file = py_file.with_suffix('.pyi')
                        pyi_file.write_text(stub_content, encoding='utf-8')

                        result.stubs_generated += 1
                        result.stub_files.append(str(pyi_file.relative_to(repo_path)))

                except Exception as e:
                    error_msg = f"Failed to generate stub for {py_file}: {str(e)}"
                    result.stub_generation_errors.append(error_msg)
                    logger.warning(error_msg)

        except Exception as e:
            logger.error(f"Python stub generation failed: {e}")
            result.success = False

        return result

    async def generate_python_stub_for_file(self, py_file: Path) -> Optional[str]:
        """Generate stub content for a single Python file"""
        try:
            # Use mypy stubgen
            cmd = [
                "stubgen",
                str(py_file),
                "--output",
                str(py_file.parent)
            ]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            # Read generated stub file
            pyi_file = py_file.with_suffix('.pyi')
            if pyi_file.exists():
                return pyi_file.read_text(encoding='utf-8')

            return None

        except Exception as e:
            logger.warning(f"Stub generation failed for {py_file}: {e}")
            return None

    async def generate_typescript_types(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Generate TypeScript .d.ts declaration files"""
        logger.info("Generating TypeScript declaration files")

        try:
            # Find JavaScript/TypeScript files
            js_files = []
            for pattern in ["*.js", "*.jsx", "*.ts", "*.tsx"]:
                js_files.extend(list(repo_path.rglob(pattern)))

            for js_file in js_files:
                if self._is_ignored_file(js_file):
                    continue

                try:
                    # Generate TypeScript declarations
                    dts_content = await self.generate_typescript_dts_for_file(js_file)

                    if dts_content:
                        # Write .d.ts file
                        dts_file = js_file.with_suffix('.d.ts')
                        dts_file.write_text(dts_content, encoding='utf-8')

                        result.stubs_generated += 1
                        result.stub_files.append(str(dts_file.relative_to(repo_path)))

                except Exception as e:
                    error_msg = f"Failed to generate .d.ts for {js_file}: {str(e)}"
                    result.stub_generation_errors.append(error_msg)
                    logger.warning(error_msg)

        except Exception as e:
            logger.error(f"TypeScript declaration generation failed: {e}")
            result.success = False

        return result

    async def generate_typescript_dts_for_file(self, js_file: Path) -> Optional[str]:
        """Generate TypeScript declarations for a JavaScript file"""
        try:
            # This is a simplified implementation
            # In production, you'd use tools like dts-gen or tsc --declaration

            content = js_file.read_text(encoding='utf-8')

            # Extract function signatures
            functions = self.extract_javascript_functions(content)

            if not functions:
                return None

            # Generate basic .d.ts content
            dts_lines = []

            for func in functions:
                params = ", ".join(f"{param}: any" for param in func['params'])
                dts_lines.append(f"export function {func['name']}({params}): any;")

            return "\n".join(dts_lines)

        except Exception as e:
            logger.warning(f"DTS generation failed for {js_file}: {e}")
            return None

    def extract_javascript_functions(self, content: str) -> List[Dict[str, Any]]:
        """Extract function signatures from JavaScript code"""
        functions = []

        # Match function declarations
        func_patterns = [
            r'function\s+(\w+)\s*\(([^)]*)\)',  # function foo(a, b)
            r'const\s+(\w+)\s*=\s*\(([^)]*)\)\s*=>',  # const foo = (a, b) =>
            r'const\s+(\w+)\s*=\s*function\s*\(([^)]*)\)',  # const foo = function(a, b)
        ]

        for pattern in func_patterns:
            for match in re.finditer(pattern, content):
                func_name = match.group(1)
                params_str = match.group(2)

                # Parse parameters
                params = []
                if params_str.strip():
                    for param in params_str.split(','):
                        param = param.strip()
                        if param:
                            params.append(param.split('=')[0].strip())  # Remove default values

                functions.append({
                    'name': func_name,
                    'params': params
                })

        return functions

    async def analyze_type_coverage(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Analyze type coverage across the codebase"""
        logger.info("Analyzing type coverage")

        try:
            if request.language == "python":
                result = await self.analyze_python_type_coverage(repo_path, result)
            elif request.language in ["javascript", "typescript"]:
                result = await self.analyze_typescript_type_coverage(repo_path, result)

            # Calculate coverage trend
            result.coverage_trend = await self.calculate_coverage_trend(
                request.project_id, result.type_coverage
            )

        except Exception as e:
            logger.error(f"Type coverage analysis failed: {e}")

        return result

    async def analyze_python_type_coverage(
        self,
        repo_path: Path,
        result: TypesResult
    ) -> TypesResult:
        """Analyze Python type coverage using mypy"""
        try:
            # Run mypy with coverage reporting
            cmd = ["mypy", "--no-error-summary", "--show-error-codes", "."]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            output = stdout.decode('utf-8', errors='replace')

            # Parse mypy output for coverage information
            coverage_info = self.parse_mypy_coverage(output)

            result.type_coverage = {
                'tool': 'mypy',
                'total_files': coverage_info['total_files'],
                'typed_files': coverage_info['typed_files'],
                'untyped_files': coverage_info['untyped_files'],
                'coverage_percentage': coverage_info['coverage_percentage'],
                'untyped_functions': coverage_info['untyped_functions'],
                'untyped_classes': coverage_info['untyped_classes']
            }

            result.untyped_functions = coverage_info['untyped_functions']
            result.untyped_classes = coverage_info['untyped_classes']

        except Exception as e:
            logger.error(f"Python type coverage analysis failed: {e}")

        return result

    def parse_mypy_coverage(self, output: str) -> Dict[str, Any]:
        """Parse mypy output to extract coverage information"""
        lines = output.split('\n')

        untyped_functions = []
        untyped_classes = []
        total_files = 0
        typed_files = 0

        for line in lines:
            if 'error: Function is missing a type annotation' in line:
                # Extract function name from error
                match = re.search(r'error: Function is missing a type annotation for "([^"]+)"', line)
                if match:
                    untyped_functions.append({
                        'name': match.group(1),
                        'line': 'unknown'
                    })

            elif 'error: Class is missing a type annotation' in line:
                # Extract class name from error
                match = re.search(r'error: Class is missing a type annotation for "([^"]+)"', line)
                if match:
                    untyped_classes.append({
                        'name': match.group(1),
                        'line': 'unknown'
                    })

        # Estimate coverage (simplified)
        total_untyped = len(untyped_functions) + len(untyped_classes)

        if total_files > 0:
            coverage_percentage = max(0, 100 - (total_untyped / total_files * 10))
        else:
            coverage_percentage = 0

        return {
            'total_files': total_files,
            'typed_files': typed_files,
            'untyped_files': total_files - typed_files,
            'coverage_percentage': coverage_percentage,
            'untyped_functions': untyped_functions,
            'untyped_classes': untyped_classes
        }

    async def analyze_typescript_type_coverage(
        self,
        repo_path: Path,
        result: TypesResult
    ) -> TypesResult:
        """Analyze TypeScript/JavaScript type coverage"""
        try:
            # Run TypeScript compiler with strict checks
            cmd = ["tsc", "--noEmit", "--strict", "--noUnusedLocals", "--noUnusedParameters"]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            output = stdout.decode('utf-8', errors='replace')
            error_output = stderr.decode('utf-8', errors='replace')

            # Parse TypeScript output
            coverage_info = self.parse_typescript_coverage(output + error_output)

            result.type_coverage = {
                'tool': 'tsc',
                'total_files': coverage_info['total_files'],
                'typed_files': coverage_info['typed_files'],
                'untyped_files': coverage_info['untyped_files'],
                'coverage_percentage': coverage_info['coverage_percentage'],
                'untyped_functions': coverage_info['untyped_functions'],
                'untyped_classes': coverage_info['untyped_classes']
            }

        except Exception as e:
            logger.error(f"TypeScript type coverage analysis failed: {e}")

        return result

    def parse_typescript_coverage(self, output: str) -> Dict[str, Any]:
        """Parse TypeScript compiler output for coverage information"""
        # Simplified parsing - in production, this would be more sophisticated
        lines = output.split('\n')

        untyped_functions = []
        untyped_classes = []

        for line in lines:
            if 'is not assignable' in line or 'does not exist' in line:
                # This indicates missing types
                untyped_functions.append({
                    'name': 'unknown',
                    'line': 'unknown'
                })

        return {
            'total_files': 0,  # Would need to count actual files
            'typed_files': 0,
            'untyped_files': 0,
            'coverage_percentage': 50.0,  # Placeholder
            'untyped_functions': untyped_functions,
            'untyped_classes': untyped_classes
        }

    async def generate_golden_tests(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Generate golden-path tests based on type information"""
        logger.info("Generating golden-path tests")

        try:
            if request.language == "python":
                result = await self.generate_python_golden_tests(repo_path, result)
            elif request.language in ["javascript", "typescript"]:
                result = await self.generate_javascript_golden_tests(repo_path, result)

        except Exception as e:
            logger.error(f"Golden test generation failed: {e}")

        return result

    async def generate_python_golden_tests(
        self,
        repo_path: Path,
        result: TypesResult
    ) -> TypesResult:
        """Generate golden-path tests for Python functions"""
        test_functions = []

        # Find functions that need testing
        for py_file in repo_path.rglob("*.py"):
            if self._is_ignored_file(py_file):
                continue

            try:
                content = py_file.read_text(encoding='utf-8')
                functions = self.extract_python_functions(content)

                for func in functions:
                    # Generate test for this function
                    test_code = self.generate_python_test_for_function(func)

                    if test_code:
                        test_functions.append({
                            'function': func['name'],
                            'file': str(py_file.relative_to(repo_path)),
                            'test_code': test_code
                        })

            except Exception as e:
                logger.warning(f"Failed to generate tests for {py_file}: {e}")

        # Write test files
        for test_func in test_functions:
            test_file_path = repo_path / f"test_{test_func['function']}.py"
            test_file_path.write_text(test_func['test_code'], encoding='utf-8')

            result.tests_generated += 1
            result.test_files.append(f"test_{test_func['function']}.py")

        return result

    def extract_python_functions(self, content: str) -> List[Dict[str, Any]]:
        """Extract Python function definitions"""
        functions = []

        # Match function definitions
        pattern = r'def\s+(\w+)\s*\(([^)]*)\)\s*:'
        for match in re.finditer(pattern, content):
            func_name = match.group(1)
            params_str = match.group(2)

            # Parse parameters
            params = []
            if params_str.strip():
                for param in params_str.split(','):
                    param = param.strip()
                    if param and param != 'self':
                        params.append(param.split(':')[0].strip())  # Remove type hints

            functions.append({
                'name': func_name,
                'params': params
            })

        return functions

    def generate_python_test_for_function(self, func: Dict[str, Any]) -> str:
        """Generate a basic test for a Python function"""
        func_name = func['name']
        params = func['params']

        # Generate test code
        test_code = f'''"""
Golden path test for {func_name}
"""

import pytest
from {func_name} import {func_name}


def test_{func_name}_golden_path():
    """Test the golden path for {func_name}"""
    # Arrange
'''

        # Add parameter setup
        for i, param in enumerate(params):
            test_code += f"    {param} = "  # Would need to determine appropriate test values

        test_code += '''
    # Act
    result = {func_name}({params})

    # Assert
    assert result is not None  # Basic assertion - would be enhanced based on return type
'''

        return test_code.format(
            func_name=func_name,
            params=', '.join(params)
        )

    async def generate_javascript_golden_tests(
        self,
        repo_path: Path,
        result: TypesResult
    ) -> TypesResult:
        """Generate golden-path tests for JavaScript functions"""
        # Similar implementation for JavaScript/TypeScript
        logger.info("JavaScript golden test generation not yet implemented")
        return result

    async def perform_type_analysis(
        self,
        repo_path: Path,
        request: TypesRequest,
        result: TypesResult
    ) -> TypesResult:
        """Perform comprehensive type analysis"""
        logger.info("Performing comprehensive type analysis")

        try:
            result.type_analysis = {
                'language': request.language,
                'total_files_analyzed': len(result.stub_files),
                'type_safety_score': self.calculate_type_safety_score(result),
                'migration_readiness': self.assess_migration_readiness(result),
                'recommendations': result.recommendations
            }

        except Exception as e:
            logger.error(f"Type analysis failed: {e}")

        return result

    def calculate_type_safety_score(self, result: TypesResult) -> float:
        """Calculate overall type safety score"""
        score = 100.0

        # Reduce score based on untyped elements
        untyped_penalty = len(result.untyped_functions) + len(result.untyped_classes)
        score -= min(untyped_penalty * 2, 50)  # Max 50 point reduction

        # Reduce score based on stub generation errors
        error_penalty = len(result.stub_generation_errors)
        score -= min(error_penalty * 5, 30)  # Max 30 point reduction

        return max(0.0, score)

    def assess_migration_readiness(self, result: TypesResult) -> str:
        """Assess readiness for type-safe migration"""
        coverage = result.type_coverage.get('coverage_percentage', 0)
        safety_score = self.calculate_type_safety_score(result)

        if safety_score >= 80 and coverage >= 70:
            return "high"
        elif safety_score >= 60 and coverage >= 50:
            return "medium"
        else:
            return "low"

    async def calculate_coverage_trend(
        self,
        project_id: str,
        current_coverage: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Calculate type coverage trend over time"""
        # In production, this would query historical data from database
        return [
            {
                'timestamp': '2024-01-01',
                'coverage_percentage': current_coverage.get('coverage_percentage', 0) - 10
            },
            {
                'timestamp': '2024-01-15',
                'coverage_percentage': current_coverage.get('coverage_percentage', 0) - 5
            },
            {
                'timestamp': '2024-01-30',
                'coverage_percentage': current_coverage.get('coverage_percentage', 0)
            }
        ]

    def generate_recommendations(self, result: TypesResult) -> List[str]:
        """Generate recommendations based on type analysis"""
        recommendations = []

        coverage = result.type_coverage.get('coverage_percentage', 0)

        if coverage < 50:
            recommendations.append("Add type annotations to improve type coverage above 50%")

        if len(result.untyped_functions) > 0:
            recommendations.append(f"Add type hints to {len(result.untyped_functions)} untyped functions")

        if len(result.stub_generation_errors) > 0:
            recommendations.append("Review stub generation errors for complex type annotations")

        if result.type_analysis.get('migration_readiness') == 'low':
            recommendations.append("Focus on improving type safety before major refactoring")

        return recommendations

    def _is_ignored_file(self, file_path: Path) -> bool:
        """Check if file should be ignored"""
        ignored_patterns = [
            '__pycache__', '.git', 'node_modules', 'build', 'dist',
            '*.pyc', '*.pyo', '.pytest_cache', '.coverage'
        ]

        return any(pattern in str(file_path) for pattern in ignored_patterns)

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
worker = TypesWorker()

# Create FastAPI app
app = FastAPI(
    title="Types & Stubs Worker",
    description="Type stubs generation, coverage analysis, and golden-path test creation",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_event():
    await worker.initialize()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "types-worker"}

@app.post("/generate")
async def generate_types(request: TypesRequest):
    """Generate type stubs and analyze coverage"""
    return await worker.generate_types(request)

@app.get("/coverage/{project_id}")
async def get_coverage_trend(project_id: str):
    """Get type coverage trend for a project"""
    # Simplified - would query database in production
    return {
        "project_id": project_id,
        "trend": [
            {"date": "2024-01-01", "coverage": 45.2},
            {"date": "2024-01-15", "coverage": 52.1},
            {"date": "2024-01-30", "coverage": 58.7}
        ]
    }

@app.get("/recommendations/{project_id}")
async def get_type_recommendations(project_id: str):
    """Get type safety recommendations for a project"""
    return {
        "project_id": project_id,
        "recommendations": [
            "Add type hints to improve coverage above 70%",
            "Generate stub files for external dependencies",
            "Use mypy for continuous type checking",
            "Consider gradual typing adoption"
        ]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8007)
