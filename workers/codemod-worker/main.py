import asyncio
import os
import tempfile
import shutil
import logging
from pathlib import Path
from typing import Dict, Any, List
from concurrent.futures import ThreadPoolExecutor
import subprocess
from dataclasses import dataclass

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import nats
from nats.js import JetStreamContext
import redis.asyncio as redis
import boto3
from botocore.exceptions import ClientError
import libcst as cst
from libcst import codemod
import git
from git import Repo

# Import transformer classes
from transformers.print_statement import PrintStatementTransformer
from transformers.iteritems import IteritemsTransformer
from transformers.urllib2_requests import Urllib2Transformer
from transformers.f_strings import FStringTransformer
from transformers.commonjs_to_esm import CommonJSToESMTransformer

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

class CodemodRequest(BaseModel):
    project_id: str
    snapshot_id: str
    rules: List[str] = []
    scope: List[str] = ["**/*"]
    parallel: bool = True
    max_workers: int = 4
    create_branch: bool = True
    branch_name: str = ""

class CodemodResult(BaseModel):
    project_id: str
    snapshot_id: str
    files_processed: int
    files_changed: int
    errors: List[Dict[str, Any]]
    branch_name: str = ""
    s3_key: str = ""

@dataclass
class TransformationRule:
    name: str
    description: str
    language: str
    selector: str
    transformer: Any
    priority: int = 1

class CodemodWorker:
    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.temp_dir = Path("/tmp/codemod-worker")
        self.executor = ThreadPoolExecutor(max_workers=8)
        self.transformation_rules = self._load_transformation_rules()

    def _load_transformation_rules(self) -> Dict[str, TransformationRule]:
        """Load all available transformation rules"""
        rules = {}

        # Python 2→3 rules
        rules.update(self._load_python_rules())

        # JavaScript→TypeScript rules
        rules.update(self._load_javascript_rules())

        return rules

    def _load_python_rules(self) -> Dict[str, TransformationRule]:
        """Load Python transformation rules"""
        return {
            "print_statement": TransformationRule(
                name="print_statement",
                description="Convert print statements to print() function calls",
                language="python",
                selector="**/*.py",
                transformer=PrintStatementTransformer,
                priority=1
            ),
            "unicode_literals": TransformationRule(
                name="unicode_literals",
                description="Add unicode_literals import and handle unicode strings",
                language="python",
                selector="**/*.py",
                transformer=UnicodeLiteralsTransformer,
                priority=2
            ),
            "iteritems_to_items": TransformationRule(
                name="iteritems_to_items",
                description="Convert .iteritems() to .items()",
                language="python",
                selector="**/*.py",
                transformer=IteritemsTransformer,
                priority=1
            ),
            "urllib2_to_requests": TransformationRule(
                name="urllib2_to_requests",
                description="Convert urllib2 imports to requests",
                language="python",
                selector="**/*.py",
                transformer=Urllib2Transformer,
                priority=3
            ),
            "f_strings": TransformationRule(
                name="f_strings",
                description="Convert % formatting and .format() to f-strings",
                language="python",
                selector="**/*.py",
                transformer=FStringTransformer,
                priority=2
            ),
            "pathlib_conversion": TransformationRule(
                name="pathlib_conversion",
                description="Convert os.path operations to pathlib",
                language="python",
                selector="**/*.py",
                transformer=PathlibTransformer,
                priority=4
            )
        }

    def _load_javascript_rules(self) -> Dict[str, TransformationRule]:
        """Load JavaScript/TypeScript transformation rules"""
        return {
            "commonjs_to_esm": TransformationRule(
                name="commonjs_to_esm",
                description="Convert CommonJS require() to ES6 imports",
                language="javascript",
                selector="**/*.{js,jsx}",
                transformer=CommonJSToESMTransformer,
                priority=1
            ),
            "jsdoc_to_typescript": TransformationRule(
                name="jsdoc_to_typescript",
                description="Convert JSDoc annotations to TypeScript types",
                language="javascript",
                selector="**/*.{js,jsx}",
                transformer=JSDocToTypeScriptTransformer,
                priority=2
            ),
            "callback_to_async": TransformationRule(
                name="callback_to_async",
                description="Convert callback patterns to async/await",
                language="javascript",
                selector="**/*.{js,jsx}",
                transformer=CallbackToAsyncTransformer,
                priority=3
            ),
            "file_rename_ts": TransformationRule(
                name="file_rename_ts",
                description="Rename .js files to .ts",
                language="javascript",
                selector="**/*.{js,jsx}",
                transformer=FileRenameTransformer,
                priority=0
            )
        }

    async def initialize(self):
        """Initialize connections to external services"""
        # Redis for caching and state
        self.redis_client = redis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379")
        )

        # NATS for message passing
        self.nats_client = await nats.connect(
            os.getenv("NATS_SERVERS", "nats://localhost:4222")
        )
        self.js = self.nats_client.jetstream()

        # S3 for storing snapshots
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT"),
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=os.getenv("AWS_REGION", "us-east-1")
        )

        # Create temp directory
        self.temp_dir.mkdir(exist_ok=True)

        logger.info("CodemodWorker initialized")

    async def apply_codemods(self, request: CodemodRequest) -> CodemodResult:
        """Apply codemods to a repository snapshot"""
        logger.info("Starting codemod application",
                   project_id=request.project_id,
                   snapshot_id=request.snapshot_id,
                   rules=request.rules)

        # Download snapshot from S3
        snapshot_path = await self.download_snapshot(request.project_id, request.snapshot_id)

        try:
            # Create working branch if requested
            branch_name = request.branch_name or f"migration/{request.project_id}/codemods"
            if request.create_branch:
                await self.create_branch(snapshot_path, branch_name)

            # Apply transformations
            result = await self._apply_transformations(
                snapshot_path,
                request.rules,
                request.scope,
                request.parallel,
                request.max_workers
            )

            # Format code
            await self.format_code(snapshot_path)

            # Validate transformations
            await self.validate_transformations(snapshot_path, result)

            # Create new snapshot
            s3_key = await self.create_snapshot(
                snapshot_path,
                request.project_id,
                request.snapshot_id,
                branch_name
            )

            final_result = CodemodResult(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                files_processed=result["files_processed"],
                files_changed=result["files_changed"],
                errors=result["errors"],
                branch_name=branch_name,
                s3_key=s3_key
            )

            # Publish completion event
            await self.publish_event("codemod.completed", final_result.dict())

            logger.info("Codemod application completed",
                       result=final_result.dict())

            return final_result

        except Exception as e:
            error_msg = f"Failed to apply codemods: {str(e)}"
            logger.error("Codemod application failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("codemod.failed", {
                "project_id": request.project_id,
                "snapshot_id": request.snapshot_id,
                "error": error_msg
            })

            raise HTTPException(status_code=500, detail=error_msg)
        finally:
            # Cleanup
            shutil.rmtree(snapshot_path, ignore_errors=True)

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

    async def create_branch(self, repo_path: Path, branch_name: str):
        """Create a new branch in the repository"""
        try:
            repo = Repo(repo_path)
            current_branch = repo.active_branch.name

            # Create and checkout new branch
            new_branch = repo.create_head(branch_name)
            new_branch.checkout()

            logger.info("Created new branch",
                       branch_name=branch_name,
                       from_branch=current_branch)

        except Exception as e:
            logger.warning("Failed to create branch, continuing on current branch",
                          error=str(e))

    async def _apply_transformations(
        self,
        repo_path: Path,
        rules: List[str],
        scope: List[str],
        parallel: bool,
        max_workers: int
    ) -> Dict[str, Any]:
        """Apply transformation rules to files"""
        files_processed = 0
        files_changed = 0
        errors = []

        # Collect files to process
        files_to_process = []
        for pattern in scope:
            if "**/*" in pattern:
                # Glob pattern
                import glob
                files_to_process.extend(glob.glob(str(repo_path / pattern), recursive=True))
            else:
                # Direct path
                file_path = repo_path / pattern
                if file_path.exists():
                    files_to_process.append(str(file_path))

        # Filter to actual files
        files_to_process = [f for f in files_to_process if Path(f).is_file()]

        logger.info("Found files to process", count=len(files_to_process))

        if parallel and len(files_to_process) > 1:
            # Parallel processing
            results = await self._process_files_parallel(
                files_to_process, rules, max_workers
            )
        else:
            # Sequential processing
            results = []
            for file_path in files_to_process:
                result = await self._process_file(file_path, rules)
                results.append(result)

        # Aggregate results
        for result in results:
            files_processed += 1
            if result["changed"]:
                files_changed += 1
            if result["error"]:
                errors.append(result)

        return {
            "files_processed": files_processed,
            "files_changed": files_changed,
            "errors": errors
        }

    async def _process_files_parallel(
        self,
        files: List[str],
        rules: List[str],
        max_workers: int
    ) -> List[Dict[str, Any]]:
        """Process files in parallel"""
        loop = asyncio.get_event_loop()

        # Group files by applicable rules
        rule_groups = {}
        for rule_name in rules:
            if rule_name in self.transformation_rules:
                rule = self.transformation_rules[rule_name]
                if rule.language not in rule_groups:
                    rule_groups[rule.language] = []
                rule_groups[rule.language].append(rule)

        # Process each language group
        all_results = []
        for language, language_rules in rule_groups.items():
            language_files = [f for f in files if self._file_matches_language(f, language)]

            if language_files:
                results = await loop.run_in_executor(
                    self.executor,
                    self._process_files_sequential,
                    language_files,
                    language_rules
                )
                all_results.extend(results)

        return all_results

    def _process_files_sequential(
        self,
        files: List[str],
        rules: List[TransformationRule]
    ) -> List[Dict[str, Any]]:
        """Process files sequentially (for parallel execution)"""
        results = []
        for file_path in files:
            result = self._process_file_sync(file_path, rules)
            results.append(result)
        return results

    async def _process_file(self, file_path: str, rules: List[str]) -> Dict[str, Any]:
        """Process a single file"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            self.executor,
            self._process_file_sync,
            file_path,
            [self.transformation_rules[rule] for rule in rules if rule in self.transformation_rules]
        )

    def _process_file_sync(
        self,
        file_path: str,
        rules: List[TransformationRule]
    ) -> Dict[str, Any]:
        """Process a single file synchronously"""
        try:
            path = Path(file_path)
            original_content = path.read_text(encoding='utf-8')
            content = original_content

            changed = False

            for rule in rules:
                if self._file_matches_rule(path, rule):
                    transformer_class = rule.transformer

                    # Handle libcst-based transformers
                    if hasattr(transformer_class, 'transform_module'):
                        # This is a libcst transformer
                        try:
                            tree = cst.parse_module(content)
                            transformer = transformer_class()
                            new_tree = transformer.transform_module(tree)
                            content = new_tree.code
                        except Exception as e:
                            logger.warning(f"libcst transformation failed for {rule.name}: {e}")
                            continue
                    else:
                        # This is a string-based transformer
                        transformer = transformer_class()
                        content = transformer.transform(content, file_path)

                    if content != original_content:
                        changed = True
                        original_content = content  # Update for next iteration

            if changed:
                # Write back the transformed content
                path.write_text(content, encoding='utf-8')

            return {
                "file": file_path,
                "changed": changed,
                "error": None
            }

        except Exception as e:
            logger.error("Failed to process file",
                        file=file_path,
                        error=str(e))
            return {
                "file": file_path,
                "changed": False,
                "error": str(e)
            }

    def _file_matches_language(self, file_path: str, language: str) -> bool:
        """Check if file matches language"""
        path = Path(file_path)
        if language == "python":
            return path.suffix == ".py"
        elif language == "javascript":
            return path.suffix in [".js", ".jsx", ".ts", ".tsx"]
        return False

    def _file_matches_rule(self, file_path: Path, rule: TransformationRule) -> bool:
        """Check if file matches transformation rule"""
        import fnmatch
        return fnmatch.fnmatch(str(file_path), rule.selector)

    async def format_code(self, repo_path: Path):
        """Format code using black/prettier"""
        try:
            # Format Python files with black
            python_files = list(repo_path.rglob("*.py"))
            if python_files:
                cmd = ["black"] + [str(f) for f in python_files]
                result = await asyncio.create_subprocess_exec(
                    *cmd, cwd=repo_path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                await result.communicate()

            # Format JS/TS files with prettier
            js_files = []
            for ext in ["*.js", "*.jsx", "*.ts", "*.tsx"]:
                js_files.extend(list(repo_path.rglob(ext)))

            if js_files:
                cmd = ["prettier", "--write"] + [str(f) for f in js_files]
                result = await asyncio.create_subprocess_exec(
                    *cmd, cwd=repo_path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                await result.communicate()

            logger.info("Code formatting completed")

        except Exception as e:
            logger.warning("Code formatting failed", error=str(e))

    async def validate_transformations(self, repo_path: Path, result: Dict[str, Any]):
        """Validate transformations with AST roundtrip"""
        try:
            # Validate Python files
            python_files = list(repo_path.rglob("*.py"))
            for file_path in python_files:
                await self._validate_python_file(file_path)

            # Validate JS/TS files
            js_files = []
            for ext in ["*.js", "*.jsx", "*.ts", "*.tsx"]:
                js_files.extend(list(repo_path.rglob(ext)))

            for file_path in js_files:
                await self._validate_js_file(file_path)

            logger.info("Transformation validation completed")

        except Exception as e:
            logger.warning("Transformation validation failed", error=str(e))

    async def _validate_python_file(self, file_path: Path):
        """Validate Python file with AST roundtrip"""
        try:
            content = file_path.read_text(encoding='utf-8')

            # Parse with libcst
            tree = cst.parse_module(content)

            # Convert back to string
            reconstructed = tree.code

            # Check if they're equivalent (basic check)
            if len(reconstructed.strip()) == 0 and len(content.strip()) > 0:
                logger.warning("AST roundtrip failed for Python file", file=str(file_path))

        except Exception as e:
            logger.warning("Python AST validation failed",
                          file=str(file_path),
                          error=str(e))

    async def _validate_js_file(self, file_path: Path):
        """Validate JavaScript/TypeScript file"""
        # Basic syntax check - could be enhanced with more sophisticated validation
        try:
            content = file_path.read_text(encoding='utf-8')

            # For now, just check that it's valid UTF-8 and has reasonable structure
            if not content.strip():
                logger.warning("Empty JavaScript file after transformation", file=str(file_path))

        except Exception as e:
            logger.warning("JavaScript validation failed",
                          file=str(file_path),
                          error=str(e))

    async def create_snapshot(
        self,
        repo_path: Path,
        project_id: str,
        original_snapshot_id: str,
        branch_name: str
    ) -> str:
        """Create a new snapshot of the transformed code"""
        # Create archive
        archive_name = f"{project_id}_transformed_{original_snapshot_id}"
        archive_path = self.temp_dir / f"{archive_name}.tar.gz"

        import tarfile
        with tarfile.open(archive_path, "w:gz") as tar:
            for file_path in repo_path.rglob("*"):
                if file_path.is_file():
                    tar.add(file_path, arcname=file_path.relative_to(repo_path))

        # Upload to S3
        bucket_name = os.getenv("S3_BUCKET", "migration-assistant-snapshots")
        s3_key = f"snapshots/{project_id}/{archive_name}.tar.gz"

        try:
            self.s3_client.upload_file(
                str(archive_path),
                bucket_name,
                s3_key
            )

            # Get commit SHA
            repo = Repo(repo_path)
            commit_sha = repo.head.commit.hexsha

            # Update snapshot record in database
            await self._update_snapshot_record(
                project_id, original_snapshot_id, commit_sha, branch_name, s3_key
            )

            return s3_key

        except ClientError as e:
            logger.error("Failed to upload transformed snapshot to S3", error=str(e))
            raise

    async def _update_snapshot_record(
        self,
        project_id: str,
        original_snapshot_id: str,
        commit_sha: str,
        branch_name: str,
        s3_key: str
    ):
        """Update snapshot record in database"""
        # This would typically be done via API call to the main service
        # For now, we'll just log the information
        logger.info("Snapshot record updated",
                   project_id=project_id,
                   snapshot_id=original_snapshot_id,
                   commit_sha=commit_sha,
                   branch_name=branch_name,
                   s3_key=s3_key)

    async def publish_event(self, subject: str, data: Dict[str, Any]):
        """Publish event to NATS"""
        try:
            await self.nats_client.publish(subject, str(data).encode())
            logger.info("Event published", subject=subject)
        except Exception as e:
            logger.error("Failed to publish event", subject=subject, error=str(e))

    async def handle_codemod_request(self, msg):
        """Handle incoming codemod requests from NATS"""
        try:
            data = msg.data.decode()
            request = CodemodRequest.parse_raw(data)

            logger.info("Processing codemod request", project_id=request.project_id)

            result = await self.apply_codemods(request)

            # Acknowledge message
            await msg.ack()

            logger.info("Codemod request processed successfully", result=result.dict())

        except Exception as e:
            logger.error("Failed to process codemod request", error=str(e))
            # Negative acknowledge for retry
            await msg.nak()

# Placeholder transformer classes (to be implemented)

# Global worker instance
worker = CodemodWorker()
class UnicodeLiteralsTransformer:
    def transform(self, content: str, file_path: str) -> str:
        return content

class PathlibTransformer:
    def transform(self, content: str, file_path: str) -> str:
        return content

class JSDocToTypeScriptTransformer:
    def transform(self, content: str, file_path: str) -> str:
        return content

class CallbackToAsyncTransformer:
    def transform(self, content: str, file_path: str) -> str:
        return content

class FileRenameTransformer:
    def transform(self, content: str, file_path: str) -> str:
        return content

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await worker.initialize()

    # Subscribe to codemod requests
    await worker.js.subscribe(
        "codemod.apply",
        "codemod-worker",
        cb=worker.handle_codemod_request
    )

    logger.info("Codemod worker started and listening for requests")

    yield

    # Shutdown
    if worker.nats_client:
        await worker.nats_client.close()
    if worker.redis_client:
        await worker.redis_client.close()

# Create FastAPI app
app = FastAPI(
    title="Codemod Worker",
    description="Deterministic code transformation service for AI Code Migration Assistant",
    version="1.0.0",
    lifespan=lifespan
)

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "codemod-worker"}

@app.post("/apply-codemods")
async def manual_codemods(request: CodemodRequest):
    """Manual codemod endpoint for testing"""
    return await worker.apply_codemods(request)

@app.get("/rules")
async def list_rules():
    """List available transformation rules"""
    return {
        "python_rules": [rule.name for rule in worker.transformation_rules.values() if rule.language == "python"],
        "javascript_rules": [rule.name for rule in worker.transformation_rules.values() if rule.language == "javascript"]
    }

@app.post("/test-transformation")
async def test_transformation(request: dict):
    """Test a transformation rule on sample code"""
    rule_name = request.get("rule")
    code = request.get("code", "")
    language = request.get("language", "python")

    if rule_name not in worker.transformation_rules:
        return {"error": f"Rule '{rule_name}' not found"}

    rule = worker.transformation_rules[rule_name]

    try:
        if hasattr(rule.transformer, 'transform_module'):
            # libcst transformer
            tree = cst.parse_module(code)
            transformer = rule.transformer()
            result_tree = transformer.transform_module(tree)
            result = result_tree.code
        else:
            # String-based transformer
            transformer = rule.transformer()
            result = transformer.transform(code, "test.py")

        return {
            "original": code,
            "transformed": result,
            "success": True
        }
    except Exception as e:
        return {
            "original": code,
            "transformed": "",
            "success": False,
            "error": str(e)
        }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
