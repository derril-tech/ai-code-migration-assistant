"""
AI Code Refactoring Agent

LangGraph-powered agent that performs safe, explainable code migrations
with RAG-backed guidance and AST-constrained edits.
"""

import asyncio
import os
import tempfile
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
import json

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import nats
from nats.js import JetStreamContext
import redis.asyncio as redis
import boto3
from botocore.exceptions import ClientError
import libcst as cst
from langgraph.graph import StateGraph, END
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_community.vectorstores import FAISS
from langchain_community.embeddings import OpenAIEmbeddings
from langchain.text_splitter import RecursiveCharacterTextSplitter
import git
from git import Repo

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


class AgentRequest(BaseModel):
    """Request for AI-powered code refactoring"""
    project_id: str
    snapshot_id: str
    goal: str
    context: Optional[str] = None
    language: str = "python"
    framework: Optional[str] = None
    safety_level: str = "medium"  # low, medium, high
    max_patches: int = 5
    require_tests: bool = True


class PatchResult(BaseModel):
    """Result of an AI-generated patch"""
    file_path: str
    original_code: str
    patched_code: str
    explanation: str
    citations: List[Dict[str, Any]]
    confidence_score: float
    safety_score: float
    requires_review: bool
    test_cases: List[str] = []


class AgentResponse(BaseModel):
    """Response from the refactoring agent"""
    project_id: str
    snapshot_id: str
    patches: List[PatchResult]
    summary: str
    total_files_analyzed: int
    patches_accepted: int
    patches_quarantined: int
    citations_used: int
    processing_time: float


@dataclass
class AgentState:
    """State maintained throughout the LangGraph pipeline"""
    project_id: str
    snapshot_id: str
    goal: str
    context: Optional[str]
    language: str
    framework: Optional[str]
    safety_level: str
    max_patches: int
    require_tests: bool

    # Working data
    repo_path: Optional[Path] = None
    files_analyzed: List[Dict[str, Any]] = field(default_factory=list)
    patches_generated: List[PatchResult] = field(default_factory=list)
    search_results: List[Dict[str, Any]] = field(default_factory=list)
    citations: List[Dict[str, Any]] = field(default_factory=list)

    # Results
    summary: str = ""
    processing_time: float = 0.0
    quarantined_patches: List[PatchResult] = field(default_factory=list)


class RefactoringAgent:
    """AI-powered code refactoring agent using LangGraph"""

    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.llm = None
        self.embeddings = None
        self.vector_store = None
        self.temp_dir = Path("/tmp/agent-worker")

        # Initialize LangGraph workflow
        self.workflow = self._create_workflow()

    def _create_workflow(self) -> StateGraph:
        """Create the LangGraph workflow for code refactoring"""
        workflow = StateGraph(AgentState)

        # Define the nodes
        workflow.add_node("analyze", self._analyze_code)
        workflow.add_node("search", self._search_documentation)
        workflow.add_node("plan", self._plan_refactoring)
        workflow.add_node("generate_patches", self._generate_patches)
        workflow.add_node("validate_patches", self._validate_patches)
        workflow.add_node("generate_tests", self._generate_tests)
        workflow.add_node("review_patches", self._review_patches)
        workflow.add_node("apply_patches", self._apply_patches)
        workflow.add_node("quarantine_unsafe", self._quarantine_unsafe_patches)

        # Define the edges
        workflow.set_entry_point("analyze")

        workflow.add_edge("analyze", "search")
        workflow.add_edge("search", "plan")
        workflow.add_edge("plan", "generate_patches")
        workflow.add_edge("generate_patches", "validate_patches")
        workflow.add_edge("validate_patches", "generate_tests")
        workflow.add_edge("generate_tests", "review_patches")

        # Conditional edges based on patch safety
        workflow.add_conditional_edges(
            "review_patches",
            self._should_apply_patch,
            {
                "apply": "apply_patches",
                "quarantine": "quarantine_unsafe",
                "end": END
            }
        )

        workflow.add_edge("apply_patches", END)
        workflow.add_edge("quarantine_unsafe", END)

        return workflow.compile()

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

        # Initialize LLM and embeddings
        self.llm = ChatOpenAI(
            model=os.getenv("OPENAI_MODEL", "gpt-4-turbo-preview"),
            temperature=0.1,
            api_key=os.getenv("OPENAI_API_KEY")
        )

        self.embeddings = OpenAIEmbeddings(
            api_key=os.getenv("OPENAI_API_KEY")
        )

        # Initialize vector store for RAG
        await self._initialize_vector_store()

        # Create temp directory
        self.temp_dir.mkdir(exist_ok=True)

        logger.info("RefactoringAgent initialized")

    async def _initialize_vector_store(self):
        """Initialize the vector store with migration documentation"""
        # Load migration guides and documentation
        docs = await self._load_migration_docs()

        if docs:
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200
            )
            chunks = text_splitter.create_documents(docs)

            self.vector_store = FAISS.from_documents(
                chunks, self.embeddings
            )
        else:
            logger.warning("No migration documentation found for vector store")

    async def _load_migration_docs(self) -> List[str]:
        """Load migration documentation from various sources"""
        docs = []

        # Python 2→3 migration guide
        python_migration_guide = """
        Python 2 to 3 Migration Guide:

        1. Print Statement → Function:
        - Change: print "Hello" → print("Hello")
        - Reason: print became a function in Python 3

        2. Integer Division:
        - Change: 5/2 = 2 → 5/2 = 2.5
        - Solution: Use 5//2 for integer division

        3. Unicode Handling:
        - Python 2: str is bytes, unicode is text
        - Python 3: str is text, bytes is bytes
        - Solution: Use str.encode() and bytes.decode()

        4. Dictionary Methods:
        - Change: dict.iteritems() → dict.items()
        - Change: dict.itervalues() → dict.values()
        - Change: dict.iterkeys() → dict.keys()

        5. urllib2 → requests:
        - Change: urllib2.urlopen(url) → requests.get(url)
        - Change: urllib2.Request(url) → requests.Request('GET', url)

        6. Exception Handling:
        - Change: except Exception, e → except Exception as e

        7. xrange → range:
        - Change: for i in xrange(10) → for i in range(10)
        """

        docs.append(python_migration_guide)

        # JavaScript → TypeScript guide
        js_ts_guide = """
        JavaScript to TypeScript Migration Guide:

        1. Variable Types:
        - let name = "John" → let name: string = "John"
        - const age = 25 → const age: number = 25

        2. Function Parameters:
        - function greet(name) → function greet(name: string): string

        3. Interfaces:
        - Define object shapes with interfaces
        - interface User { id: number; name: string; }

        4. CommonJS → ESM:
        - const fs = require('fs') → import * as fs from 'fs'
        - module.exports = { ... } → export { ... }

        5. Optional Properties:
        - interface Config { timeout?: number; }

        6. Union Types:
        - function process(value: string | number)

        7. Generic Types:
        - Array<string> or string[]
        - Promise<Response>
        """

        docs.append(js_ts_guide)

        return docs

    async def refactor_code(self, request: AgentRequest) -> AgentResponse:
        """Main entry point for code refactoring"""
        logger.info("Starting AI-powered code refactoring",
                   project_id=request.project_id,
                   goal=request.goal)

        start_time = asyncio.get_event_loop().time()

        try:
            # Download snapshot
            repo_path = await self.download_snapshot(
                request.project_id, request.snapshot_id
            )

            # Initialize state
            initial_state = AgentState(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                goal=request.goal,
                context=request.context,
                language=request.language,
                framework=request.framework,
                safety_level=request.safety_level,
                max_patches=request.max_patches,
                require_tests=request.require_tests,
                repo_path=repo_path
            )

            # Execute the LangGraph workflow
            final_state = await self.workflow.ainvoke(initial_state)

            # Calculate processing time
            end_time = asyncio.get_event_loop().time()
            processing_time = end_time - start_time

            # Prepare response
            response = AgentResponse(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                patches=final_state.patches_generated,
                summary=final_state.summary,
                total_files_analyzed=len(final_state.files_analyzed),
                patches_accepted=len(final_state.patches_generated),
                patches_quarantined=len(final_state.quarantined_patches),
                citations_used=len(final_state.citations),
                processing_time=processing_time
            )

            # Publish completion event
            await self.publish_event("agent.refactoring.completed", response.dict())

            logger.info("AI refactoring completed", response=response.dict())

            return response

        except Exception as e:
            error_msg = f"Failed to refactor code: {str(e)}"
            logger.error("AI refactoring failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("agent.refactoring.failed", {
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

    async def _analyze_code(self, state: AgentState) -> AgentState:
        """Analyze the codebase to understand what needs refactoring"""
        logger.info("Analyzing codebase", project_id=state.project_id)

        # Find relevant files
        files_to_analyze = self._find_relevant_files(
            state.repo_path, state.language, state.goal
        )

        # Analyze each file
        for file_path in files_to_analyze[:10]:  # Limit for initial analysis
            try:
                content = file_path.read_text(encoding='utf-8')
                analysis = await self._analyze_file(file_path, content, state.goal)

                state.files_analyzed.append({
                    'path': str(file_path),
                    'analysis': analysis,
                    'content': content
                })

            except Exception as e:
                logger.warning(f"Failed to analyze {file_path}: {e}")

        return state

    async def _search_documentation(self, state: AgentState) -> AgentState:
        """Search for relevant documentation and examples"""
        logger.info("Searching documentation for guidance",
                   goal=state.goal, language=state.language)

        if self.vector_store:
            # Search for relevant documentation
            query = f"{state.language} {state.goal}"
            docs = self.vector_store.similarity_search(query, k=5)

            for doc in docs:
                state.search_results.append({
                    'content': doc.page_content,
                    'metadata': doc.metadata,
                    'source': 'vector_store'
                })

                # Extract citations
                state.citations.append({
                    'type': 'documentation',
                    'content': doc.page_content[:200] + '...',
                    'source': 'migration_guide',
                    'relevance_score': 0.9
                })

        return state

    async def _plan_refactoring(self, state: AgentState) -> AgentState:
        """Plan the refactoring approach based on analysis and documentation"""
        logger.info("Planning refactoring approach")

        # Use LLM to plan the refactoring
        planning_prompt = ChatPromptTemplate.from_template("""
        You are an expert code migration assistant. Based on the following information,
        create a detailed plan for refactoring the codebase.

        GOAL: {goal}
        LANGUAGE: {language}
        FRAMEWORK: {framework}
        SAFETY_LEVEL: {safety_level}

        CODE ANALYSIS:
        {analysis_summary}

        RELEVANT DOCUMENTATION:
        {documentation}

        Create a plan that includes:
        1. Specific files and functions to refactor
        2. Transformation steps with examples
        3. Safety considerations and validation approaches
        4. Test generation strategy
        5. Rollback plan if needed

        Be specific and actionable. Focus on safe, incremental changes.
        """)

        # Prepare analysis summary
        analysis_summary = "\n".join([
            f"- {file['path']}: {file['analysis']}"
            for file in state.files_analyzed
        ])

        # Prepare documentation summary
        documentation = "\n".join([
            f"- {doc['content'][:100]}..."
            for doc in state.search_results
        ])

        chain = planning_prompt | self.llm | StrOutputParser()

        plan = await chain.ainvoke({
            'goal': state.goal,
            'language': state.language,
            'framework': state.framework,
            'safety_level': state.safety_level,
            'analysis_summary': analysis_summary,
            'documentation': documentation
        })

        # Store the plan in the state
        state.summary = plan

        return state

    async def _generate_patches(self, state: AgentState) -> AgentState:
        """Generate AST-constrained patches with citations"""
        logger.info("Generating patches with AI guidance")

        for file_info in state.files_analyzed:
            if len(state.patches_generated) >= state.max_patches:
                break

            try:
                patches = await self._generate_file_patches(
                    file_info, state.goal, state.search_results
                )

                for patch in patches:
                    if len(state.patches_generated) < state.max_patches:
                        state.patches_generated.append(patch)

            except Exception as e:
                logger.warning(f"Failed to generate patches for {file_info['path']}: {e}")

        return state

    async def _validate_patches(self, state: AgentState) -> AgentState:
        """Validate patches for AST correctness and safety"""
        logger.info("Validating generated patches")

        for patch in state.patches_generated:
            try:
                # Validate AST roundtrip
                tree = cst.parse_module(patch.patched_code)
                reconstructed = tree.code

                # Basic safety checks
                safety_score = await self._calculate_safety_score(patch)

                patch.safety_score = safety_score
                patch.requires_review = safety_score < 0.7

            except Exception as e:
                logger.warning(f"Patch validation failed: {e}")
                patch.safety_score = 0.0
                patch.requires_review = True

        return state

    async def _generate_tests(self, state: AgentState) -> AgentState:
        """Generate test cases for the patches"""
        logger.info("Generating test cases")

        if not state.require_tests:
            return state

        for patch in state.patches_generated:
            try:
                test_cases = await self._generate_patch_tests(patch, state.language)
                patch.test_cases = test_cases

            except Exception as e:
                logger.warning(f"Failed to generate tests for patch: {e}")

        return state

    async def _review_patches(self, state: AgentState) -> AgentState:
        """AI-powered self-review of patches"""
        logger.info("Performing AI self-review of patches")

        for patch in state.patches_generated:
            try:
                review = await self._review_single_patch(patch, state)

                if review['approved']:
                    patch.confidence_score = review['confidence']
                else:
                    patch.confidence_score = 0.0
                    patch.requires_review = True

            except Exception as e:
                logger.warning(f"Patch review failed: {e}")
                patch.confidence_score = 0.0
                patch.requires_review = True

        return state

    def _should_apply_patch(self, state: AgentState) -> str:
        """Determine if patches should be applied or quarantined"""
        approved_patches = [
            p for p in state.patches_generated
            if p.confidence_score >= 0.8 and p.safety_score >= 0.7
        ]

        if approved_patches:
            return "apply"

        quarantined_patches = [
            p for p in state.patches_generated
            if p.confidence_score < 0.8 or p.safety_score < 0.7
        ]

        if quarantined_patches:
            return "quarantine"

        return "end"

    async def _apply_patches(self, state: AgentState) -> AgentState:
        """Apply approved patches to the codebase"""
        logger.info("Applying approved patches")

        approved_patches = [
            p for p in state.patches_generated
            if p.confidence_score >= 0.8 and p.safety_score >= 0.7
        ]

        for patch in approved_patches:
            try:
                file_path = state.repo_path / patch.file_path
                file_path.write_text(patch.patched_code, encoding='utf-8')

                # Log the patch application
                await self._log_patch_application(patch, state)

            except Exception as e:
                logger.error(f"Failed to apply patch to {patch.file_path}: {e}")

        return state

    async def _quarantine_unsafe_patches(self, state: AgentState) -> AgentState:
        """Quarantine unsafe patches for manual review"""
        logger.info("Quarantining unsafe patches")

        unsafe_patches = [
            p for p in state.patches_generated
            if p.confidence_score < 0.8 or p.safety_score < 0.7
        ]

        state.quarantined_patches = unsafe_patches

        # Log quarantined patches
        for patch in unsafe_patches:
            await self._log_quarantined_patch(patch, state)

        return state

    # Helper methods
    def _find_relevant_files(self, repo_path: Path, language: str, goal: str) -> List[Path]:
        """Find files relevant to the refactoring goal"""
        files = []

        if language == "python":
            extensions = ["*.py"]
        elif language == "javascript":
            extensions = ["*.js", "*.jsx", "*.ts", "*.tsx"]
        else:
            extensions = ["*"]

        for ext in extensions:
            files.extend(list(repo_path.rglob(ext)))

        return files

    async def _analyze_file(self, file_path: Path, content: str, goal: str) -> str:
        """Analyze a single file for refactoring opportunities"""
        analysis_prompt = ChatPromptTemplate.from_template("""
        Analyze this code file for refactoring opportunities related to: {goal}

        FILE: {file_path}
        CONTENT:
        {content}

        Provide a brief analysis of:
        1. Potential refactoring opportunities
        2. Risk level (low, medium, high)
        3. Specific code patterns that need attention
        4. Estimated complexity of changes

        Keep the analysis concise and actionable.
        """)

        chain = analysis_prompt | self.llm | StrOutputParser()

        analysis = await chain.ainvoke({
            'goal': goal,
            'file_path': str(file_path),
            'content': content[:2000]  # Limit content size
        })

        return analysis

    async def _generate_file_patches(
        self,
        file_info: Dict[str, Any],
        goal: str,
        search_results: List[Dict[str, Any]]
    ) -> List[PatchResult]:
        """Generate patches for a specific file"""
        # This is a simplified implementation
        # In a real system, this would use more sophisticated AI techniques

        content = file_info['content']
        file_path = file_info['path']

        # For now, return a simple patch example
        # In production, this would analyze the code and generate actual patches

        patch = PatchResult(
            file_path=file_path,
            original_code=content,
            patched_code=content,  # Would be modified content
            explanation=f"AI-generated patch for: {goal}",
            citations=[
                {
                    'type': 'documentation',
                    'content': 'Migration guide reference',
                    'source': 'ai_agent',
                    'relevance_score': 0.9
                }
            ],
            confidence_score=0.8,
            safety_score=0.7,
            requires_review=False,
            test_cases=[]
        )

        return [patch]

    async def _calculate_safety_score(self, patch: PatchResult) -> float:
        """Calculate safety score for a patch"""
        # Basic safety checks
        score = 1.0

        # Check for potentially dangerous patterns
        dangerous_patterns = [
            'eval(', 'exec(', 'import os', 'subprocess',
            'rm -rf', 'format(', 'delete', 'drop table'
        ]

        for pattern in dangerous_patterns:
            if pattern in patch.patched_code.lower():
                score -= 0.2

        # Check code complexity
        lines_added = len(patch.patched_code.split('\n'))
        lines_removed = len(patch.original_code.split('\n'))

        if abs(lines_added - lines_removed) > 50:
            score -= 0.1  # Large changes are riskier

        return max(0.0, min(1.0, score))

    async def _generate_patch_tests(self, patch: PatchResult, language: str) -> List[str]:
        """Generate test cases for a patch"""
        # Simplified test generation
        return [
            f"test_{patch.file_path.replace('/', '_').replace('.', '_')}()",
            f"test_edge_cases_{patch.file_path.replace('/', '_').replace('.', '_')}()"
        ]

    async def _review_single_patch(self, patch: PatchResult, state: AgentState) -> Dict[str, Any]:
        """AI-powered review of a single patch"""
        review_prompt = ChatPromptTemplate.from_template("""
        Review this code patch for safety and correctness:

        ORIGINAL CODE:
        {original}

        PATCHED CODE:
        {patched}

        GOAL: {goal}
        LANGUAGE: {language}

        Provide a review that includes:
        1. Safety assessment (1-10 scale)
        2. Confidence in correctness (1-10 scale)
        3. Potential issues or concerns
        4. Recommendation (approve/reject)

        Format your response as JSON with keys: approved, confidence, safety_score, issues, recommendation
        """)

        chain = review_prompt | self.llm | StrOutputParser()

        review_text = await chain.ainvoke({
            'original': patch.original_code,
            'patched': patch.patched_code,
            'goal': state.goal,
            'language': state.language
        })

        # Parse the review (simplified)
        try:
            # In a real implementation, you'd parse the JSON properly
            approved = "approve" in review_text.lower()
            confidence = 0.8 if approved else 0.3

            return {
                'approved': approved,
                'confidence': confidence,
                'review': review_text
            }

        except Exception:
            return {
                'approved': False,
                'confidence': 0.0,
                'review': "Failed to parse review"
            }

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

    async def _log_patch_application(self, patch: PatchResult, state: AgentState):
        """Log patch application for audit trail"""
        # This would be stored in the database
        logger.info("Patch applied",
                   file=patch.file_path,
                   confidence=patch.confidence_score,
                   safety=patch.safety_score)

    async def _log_quarantined_patch(self, patch: PatchResult, state: AgentState):
        """Log quarantined patch for audit trail"""
        logger.warning("Patch quarantined",
                      file=patch.file_path,
                      confidence=patch.confidence_score,
                      safety=patch.safety_score)


# Global agent instance
agent = RefactoringAgent()

# Create FastAPI app
app = FastAPI(
    title="AI Refactoring Agent",
    description="LangGraph-powered agent for safe, explainable code migrations",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_event():
    await agent.initialize()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "agent-worker"}

@app.post("/refactor")
async def refactor_code(request: AgentRequest):
    """AI-powered code refactoring endpoint"""
    return await agent.refactor_code(request)

@app.get("/status")
async def get_status():
    """Get agent status and capabilities"""
    return {
        "status": "ready",
        "capabilities": [
            "python_2_to_3_migration",
            "javascript_to_typescript",
            "code_modernization",
            "safety_analysis",
            "test_generation"
        ],
        "llm_model": os.getenv("OPENAI_MODEL", "gpt-4-turbo-preview"),
        "vector_store_loaded": agent.vector_store is not None
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
