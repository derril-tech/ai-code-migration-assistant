import asyncio
import os
import tempfile
import shutil
import logging
from pathlib import Path
from typing import Dict, Any
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import git
from git import Repo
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

class CloneRequest(BaseModel):
    project_id: str
    repo_url: str
    default_branch: str = "main"
    commit_sha: str = None
    include_submodules: bool = True
    include_lfs: bool = True

class CloneWorker:
    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.temp_dir = Path("/tmp/clone-worker")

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

        logger.info("CloneWorker initialized")

    async def clone_repository(self, request: CloneRequest) -> Dict[str, Any]:
        """Clone a repository and create a snapshot"""
        project_id = request.project_id
        repo_url = request.repo_url

        logger.info("Starting repository clone", project_id=project_id, repo_url=repo_url)

        # Create temporary directory for clone
        with tempfile.TemporaryDirectory(dir=self.temp_dir) as temp_path:
            temp_path = Path(temp_path)

            try:
                # Clone the repository
                clone_options = {
                    'depth': 1,  # Shallow clone for performance
                    'single-branch': True,
                    'branch': request.default_branch
                }

                if request.commit_sha:
                    # If specific commit requested, clone full repo
                    clone_options = {}

                repo = Repo.clone_from(
                    repo_url,
                    temp_path,
                    **clone_options
                )

                # Checkout specific commit if requested
                if request.commit_sha:
                    repo.git.checkout(request.commit_sha)

                # Initialize and update submodules if requested
                if request.include_submodules:
                    try:
                        repo.submodule_update(initialize=True, recursive=True)
                    except Exception as e:
                        logger.warning("Failed to update submodules", error=str(e))

                # Handle LFS if requested
                if request.include_lfs:
                    try:
                        repo.git.lfs('pull')
                    except Exception as e:
                        logger.warning("Failed to pull LFS objects", error=str(e))

                # Get repository info
                commit_sha = repo.head.commit.hexsha
                branch = repo.active_branch.name

                # Create archive
                archive_path = temp_path / f"{project_id}-{commit_sha}.tar.gz"
                shutil.make_archive(
                    str(archive_path.with_suffix('')),
                    'gztar',
                    temp_path
                )

                # Upload to S3
                s3_key = f"snapshots/{project_id}/{commit_sha}.tar.gz"
                await self.upload_to_s3(archive_path, s3_key)

                # Publish success event
                await self.publish_event("repo.clone.completed", {
                    "project_id": project_id,
                    "commit_sha": commit_sha,
                    "branch": branch,
                    "s3_key": s3_key,
                    "repo_url": repo_url
                })

                logger.info("Repository cloned successfully",
                          project_id=project_id,
                          commit_sha=commit_sha,
                          s3_key=s3_key)

                return {
                    "status": "success",
                    "project_id": project_id,
                    "commit_sha": commit_sha,
                    "branch": branch,
                    "s3_key": s3_key
                }

            except Exception as e:
                error_msg = f"Failed to clone repository: {str(e)}"
                logger.error("Repository clone failed",
                           project_id=project_id,
                           error=error_msg)

                # Publish failure event
                await self.publish_event("repo.clone.failed", {
                    "project_id": project_id,
                    "error": error_msg,
                    "repo_url": repo_url
                })

                raise HTTPException(status_code=500, detail=error_msg)

    async def upload_to_s3(self, file_path: Path, s3_key: str):
        """Upload file to S3"""
        bucket_name = os.getenv("S3_BUCKET", "migration-assistant-snapshots")

        try:
            self.s3_client.upload_file(
                str(file_path),
                bucket_name,
                s3_key
            )
            logger.info("File uploaded to S3", s3_key=s3_key)
        except ClientError as e:
            logger.error("Failed to upload to S3", error=str(e))
            raise

    async def publish_event(self, subject: str, data: Dict[str, Any]):
        """Publish event to NATS"""
        try:
            await self.nats_client.publish(subject, data)
            logger.info("Event published", subject=subject, data=data)
        except Exception as e:
            logger.error("Failed to publish event", subject=subject, error=str(e))

    async def handle_clone_request(self, msg):
        """Handle incoming clone requests from NATS"""
        try:
            data = msg.data.decode()
            request = CloneRequest.parse_raw(data)

            logger.info("Processing clone request", project_id=request.project_id)

            result = await self.clone_repository(request)

            # Acknowledge message
            await msg.ack()

            logger.info("Clone request processed successfully", result=result)

        except Exception as e:
            logger.error("Failed to process clone request", error=str(e))
            # Negative acknowledge for retry
            await msg.nak()

# Global worker instance
worker = CloneWorker()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await worker.initialize()

    # Subscribe to clone requests
    await worker.js.subscribe(
        "repo.clone",
        "clone-worker",
        cb=worker.handle_clone_request
    )

    logger.info("Clone worker started and listening for requests")

    yield

    # Shutdown
    if worker.nats_client:
        await worker.nats_client.close()
    if worker.redis_client:
        await worker.redis_client.close()

# Create FastAPI app
app = FastAPI(
    title="Clone Worker",
    description="Repository cloning service for AI Code Migration Assistant",
    version="1.0.0",
    lifespan=lifespan
)

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "clone-worker"}

@app.post("/clone")
async def manual_clone(request: CloneRequest):
    """Manual clone endpoint for testing"""
    return await worker.clone_repository(request)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
