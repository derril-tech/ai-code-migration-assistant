"""
Graph Analysis Worker

Builds AST/symbol/import/call graphs for code structure analysis
and dependency understanding.
"""

import asyncio
import os
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Set
from dataclasses import dataclass
import ast
import re

import structlog
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import nats
from nats.js import JetStreamContext
import redis.asyncio as redis
import boto3
from botocore.exceptions import ClientError
import networkx as nx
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


class GraphAnalysisRequest(BaseModel):
    """Request for graph analysis"""
    project_id: str
    snapshot_id: str
    analysis_types: List[str] = ["ast", "imports", "calls", "symbols"]
    include_dependencies: bool = True
    max_depth: int = 3


class GraphAnalysisResult(BaseModel):
    """Result of graph analysis"""
    project_id: str
    snapshot_id: str
    ast_graph: Dict[str, Any]
    import_graph: Dict[str, Any]
    call_graph: Dict[str, Any]
    symbol_graph: Dict[str, Any]
    dependency_edges: List[Dict[str, Any]]
    statistics: Dict[str, Any]
    processing_time: float


@dataclass
class GraphWorker:
    """Graph analysis service"""

    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.temp_dir = Path("/tmp/graph-worker")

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

        logger.info("GraphWorker initialized")

    async def analyze_graphs(self, request: GraphAnalysisRequest) -> GraphAnalysisResult:
        """Main entry point for graph analysis"""
        logger.info("Starting graph analysis",
                   project_id=request.project_id,
                   snapshot_id=request.snapshot_id)

        start_time = asyncio.get_event_loop().time()

        try:
            # Download snapshot
            repo_path = await self.download_snapshot(
                request.project_id, request.snapshot_id
            )

            # Perform analyses
            results = {}

            if "ast" in request.analysis_types:
                results["ast_graph"] = await self.build_ast_graph(repo_path)

            if "imports" in request.analysis_types:
                results["import_graph"] = await self.build_import_graph(repo_path)

            if "calls" in request.analysis_types:
                results["call_graph"] = await self.build_call_graph(repo_path)

            if "symbols" in request.analysis_types:
                results["symbol_graph"] = await self.build_symbol_graph(repo_path)

            # Build dependency edges
            dependency_edges = []
            if request.include_dependencies:
                dependency_edges = await self.analyze_dependencies(repo_path, results)

            # Generate statistics
            statistics = await self.generate_statistics(repo_path, results)

            # Calculate processing time
            end_time = asyncio.get_event_loop().time()
            processing_time = end_time - start_time

            # Create result
            result = GraphAnalysisResult(
                project_id=request.project_id,
                snapshot_id=request.snapshot_id,
                ast_graph=results.get("ast_graph", {}),
                import_graph=results.get("import_graph", {}),
                call_graph=results.get("call_graph", {}),
                symbol_graph=results.get("symbol_graph", {}),
                dependency_edges=dependency_edges,
                statistics=statistics,
                processing_time=processing_time
            )

            # Publish completion event
            await self.publish_event("graph.analysis.completed", result.dict())

            logger.info("Graph analysis completed", result=result.dict())

            return result

        except Exception as e:
            error_msg = f"Failed to analyze graphs: {str(e)}"
            logger.error("Graph analysis failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("graph.analysis.failed", {
                "project_id": request.project_id,
                "error": error_msg
            })

            raise HTTPException(status_code=500, detail=error_msg)
        finally:
            # Cleanup
            if 'repo_path' in locals():
                import shutil
                shutil.rmtree(repo_path, ignore_errors=True)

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

    async def build_ast_graph(self, repo_path: Path) -> Dict[str, Any]:
        """Build Abstract Syntax Tree graph"""
        logger.info("Building AST graph")

        ast_graph = {
            'nodes': [],
            'edges': [],
            'metadata': {
                'total_files': 0,
                'total_nodes': 0,
                'max_depth': 0
            }
        }

        # Analyze Python files
        for py_file in repo_path.rglob('*.py'):
            if self._is_ignored_file(py_file):
                continue

            try:
                content = py_file.read_text(encoding='utf-8')

                # Parse AST
                tree = ast.parse(content, filename=str(py_file))

                # Extract AST nodes and relationships
                file_nodes, file_edges = self._extract_ast_nodes(
                    tree, str(py_file.relative_to(repo_path))
                )

                ast_graph['nodes'].extend(file_nodes)
                ast_graph['edges'].extend(file_edges)
                ast_graph['metadata']['total_files'] += 1

            except Exception as e:
                logger.warning(f"Failed to parse AST for {py_file}: {e}")

        ast_graph['metadata']['total_nodes'] = len(ast_graph['nodes'])

        logger.info("AST graph built",
                   files=ast_graph['metadata']['total_files'],
                   nodes=ast_graph['metadata']['total_nodes'])

        return ast_graph

    def _extract_ast_nodes(self, tree: ast.AST, file_path: str) -> tuple:
        """Extract nodes and edges from AST"""
        nodes = []
        edges = []
        node_id = 0

        def add_node(node_type: str, **attrs):
            nonlocal node_id
            node = {
                'id': f"{file_path}:{node_id}",
                'type': node_type,
                'file': file_path,
                **attrs
            }
            nodes.append(node)
            node_id += 1
            return node['id']

        def visit_node(node, parent_id=None):
            if isinstance(node, ast.FunctionDef):
                node_id = add_node('function',
                                 name=node.name,
                                 args=len(node.args.args),
                                 line=node.lineno)
            elif isinstance(node, ast.ClassDef):
                node_id = add_node('class',
                                 name=node.name,
                                 bases=[ast.dump(base) for base in node.bases],
                                 line=node.lineno)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    import_id = add_node('import',
                                       name=alias.name,
                                       alias=alias.asname,
                                       line=node.lineno)
                    if parent_id:
                        edges.append({
                            'source': parent_id,
                            'target': import_id,
                            'type': 'imports'
                        })
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    import_id = add_node('import_from',
                                       module=node.module,
                                       name=alias.name,
                                       alias=alias.asname,
                                       line=node.lineno)
                    if parent_id:
                        edges.append({
                            'source': parent_id,
                            'target': import_id,
                            'type': 'imports_from'
                        })
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    call_id = add_node('call',
                                     function=node.func.id,
                                     line=getattr(node, 'lineno', 0))
                    if parent_id:
                        edges.append({
                            'source': parent_id,
                            'target': call_id,
                            'type': 'calls'
                        })

            # Visit child nodes
            for child in ast.iter_child_nodes(node):
                visit_node(child, node_id if 'node_id' in locals() else parent_id)

        visit_node(tree)
        return nodes, edges

    async def build_import_graph(self, repo_path: Path) -> Dict[str, Any]:
        """Build import dependency graph"""
        logger.info("Building import graph")

        import_graph = nx.DiGraph()

        # Analyze Python files
        for py_file in repo_path.rglob('*.py'):
            if self._is_ignored_file(py_file):
                continue

            try:
                content = py_file.read_text(encoding='utf-8')
                file_path = str(py_file.relative_to(repo_path))

                # Extract imports
                imports = self._extract_imports(content)

                for import_info in imports:
                    # Add file node
                    import_graph.add_node(file_path, type='file')

                    # Add import dependency
                    import_graph.add_edge(file_path, import_info['module'], **import_info)

            except Exception as e:
                logger.warning(f"Failed to extract imports from {py_file}: {e}")

        # Convert to serializable format
        return {
            'nodes': [
                {'id': node, 'type': data.get('type', 'module'), **data}
                for node, data in import_graph.nodes(data=True)
            ],
            'edges': [
                {'source': source, 'target': target, **data}
                for source, target, data in import_graph.edges(data=True)
            ],
            'metadata': {
                'total_files': len([n for n in import_graph.nodes() if import_graph.nodes[n].get('type') == 'file']),
                'total_modules': len([n for n in import_graph.nodes() if import_graph.nodes[n].get('type') == 'module']),
                'total_edges': len(import_graph.edges())
            }
        }

    def _extract_imports(self, content: str) -> List[Dict[str, Any]]:
        """Extract import statements from Python code"""
        imports = []

        # Regular import statements
        import_pattern = r'^import\s+([^\n]+)$'
        for match in re.finditer(import_pattern, content, re.MULTILINE):
            module_name = match.group(1).strip()
            # Handle multiple modules: import os, sys
            modules = [mod.strip() for mod in module_name.split(',')]
            for module in modules:
                imports.append({
                    'type': 'import',
                    'module': module,
                    'line': content[:match.start()].count('\n') + 1
                })

        # From import statements
        from_pattern = r'^from\s+([^\s]+)\s+import\s+([^\n]+)$'
        for match in re.finditer(from_pattern, content, re.MULTILINE):
            module = match.group(1).strip()
            imported_items = match.group(2).strip()
            imports.append({
                'type': 'from_import',
                'module': module,
                'imported': imported_items,
                'line': content[:match.start()].count('\n') + 1
            })

        return imports

    async def build_call_graph(self, repo_path: Path) -> Dict[str, Any]:
        """Build function call graph"""
        logger.info("Building call graph")

        call_graph = nx.DiGraph()

        # Analyze Python files
        for py_file in repo_path.rglob('*.py'):
            if self._is_ignored_file(py_file):
                continue

            try:
                content = py_file.read_text(encoding='utf-8')
                file_path = str(py_file.relative_to(repo_path))

                # Extract function definitions and calls
                functions, calls = self._extract_functions_and_calls(content)

                # Add nodes
                for func in functions:
                    call_graph.add_node(f"{file_path}:{func['name']}",
                                      type='function',
                                      file=file_path,
                                      **func)

                # Add edges for calls
                for call in calls:
                    caller = f"{file_path}:{call['caller']}" if call['caller'] else file_path
                    callee = call['callee']

                    # Try to resolve callee to a known function
                    if '.' not in callee:  # Local function call
                        possible_callees = [
                            node for node in call_graph.nodes()
                            if node.endswith(f":{callee}") and call_graph.nodes[node]['file'] == file_path
                        ]
                        if possible_callees:
                            callee = possible_callees[0]

                    call_graph.add_edge(caller, callee, **call)

            except Exception as e:
                logger.warning(f"Failed to extract calls from {py_file}: {e}")

        # Convert to serializable format
        return {
            'nodes': [
                {'id': node, **data}
                for node, data in call_graph.nodes(data=True)
            ],
            'edges': [
                {'source': source, 'target': target, **data}
                for source, target, data in call_graph.edges(data=True)
            ],
            'metadata': {
                'total_functions': len([n for n in call_graph.nodes() if call_graph.nodes[n].get('type') == 'function']),
                'total_calls': len(call_graph.edges())
            }
        }

    def _extract_functions_and_calls(self, content: str) -> tuple:
        """Extract function definitions and calls from Python code"""
        functions = []
        calls = []

        try:
            tree = ast.parse(content)

            class Analyzer(ast.NodeVisitor):
                def __init__(self):
                    self.functions = []
                    self.calls = []
                    self.current_function = None

                def visit_FunctionDef(self, node):
                    self.functions.append({
                        'name': node.name,
                        'line': node.lineno,
                        'args': len(node.args.args)
                    })
                    old_function = self.current_function
                    self.current_function = node.name
                    self.generic_visit(node)
                    self.current_function = old_function

                def visit_Call(self, node):
                    if isinstance(node.func, ast.Name):
                        self.calls.append({
                            'caller': self.current_function,
                            'callee': node.func.id,
                            'line': getattr(node, 'lineno', 0)
                        })

            analyzer = Analyzer()
            analyzer.visit(tree)

            functions = analyzer.functions
            calls = analyzer.calls

        except Exception as e:
            logger.warning(f"Failed to analyze code: {e}")

        return functions, calls

    async def build_symbol_graph(self, repo_path: Path) -> Dict[str, Any]:
        """Build symbol definition and usage graph"""
        logger.info("Building symbol graph")

        symbol_graph = nx.MultiDiGraph()

        # Analyze Python files
        for py_file in repo_path.rglob('*.py'):
            if self._is_ignored_file(py_file):
                continue

            try:
                content = py_file.read_text(encoding='utf-8')
                file_path = str(py_file.relative_to(repo_path))

                # Extract symbols
                symbols = self._extract_symbols(content)

                # Add symbol nodes and usage edges
                for symbol in symbols:
                    symbol_id = f"{file_path}:{symbol['name']}"

                    # Add symbol definition
                    symbol_graph.add_node(symbol_id,
                                        type='symbol',
                                        file=file_path,
                                        **symbol)

                    # Add usage relationships
                    for usage in symbol.get('usages', []):
                        usage_id = f"{file_path}:{usage['line']}"
                        symbol_graph.add_edge(
                            symbol_id,
                            usage_id,
                            type='usage',
                            **usage
                        )

            except Exception as e:
                logger.warning(f"Failed to extract symbols from {py_file}: {e}")

        # Convert to serializable format
        return {
            'nodes': [
                {'id': node, **data}
                for node, data in symbol_graph.nodes(data=True)
            ],
            'edges': [
                {'source': source, 'target': target, **data}
                for source, target, data in symbol_graph.edges(data=True)
            ],
            'metadata': {
                'total_symbols': len(symbol_graph.nodes()),
                'total_usages': len(symbol_graph.edges())
            }
        }

    def _extract_symbols(self, content: str) -> List[Dict[str, Any]]:
        """Extract symbol definitions and usages from Python code"""
        symbols = []

        try:
            tree = ast.parse(content)

            class SymbolExtractor(ast.NodeVisitor):
                def __init__(self):
                    self.symbols = {}

                def visit_FunctionDef(self, node):
                    name = node.name
                    if name not in self.symbols:
                        self.symbols[name] = {
                            'name': name,
                            'type': 'function',
                            'line': node.lineno,
                            'usages': []
                        }

                def visit_Name(self, node):
                    if isinstance(node.ctx, ast.Load):  # Usage
                        if node.id in self.symbols:
                            self.symbols[node.id]['usages'].append({
                                'line': node.lineno,
                                'context': 'usage'
                            })

            extractor = SymbolExtractor()
            extractor.visit(tree)

            symbols = list(extractor.symbols.values())

        except Exception as e:
            logger.warning(f"Failed to extract symbols: {e}")

        return symbols

    async def analyze_dependencies(self, repo_path: Path, analysis_results: Dict) -> List[Dict[str, Any]]:
        """Analyze dependencies between modules"""
        logger.info("Analyzing dependencies")

        dependencies = []

        # Extract dependency relationships from import graph
        import_graph = analysis_results.get('import_graph', {})
        for edge in import_graph.get('edges', []):
            dependencies.append({
                'source': edge['source'],
                'target': edge['target'],
                'type': 'import',
                'weight': 1,
                **edge
            })

        # Extract dependencies from call graph
        call_graph = analysis_results.get('call_graph', {})
        for edge in call_graph.get('edges', []):
            dependencies.append({
                'source': edge['source'],
                'target': edge['target'],
                'type': 'call',
                'weight': 2,
                **edge
            })

        logger.info("Dependency analysis completed", dependencies=len(dependencies))
        return dependencies

    async def generate_statistics(self, repo_path: Path, analysis_results: Dict) -> Dict[str, Any]:
        """Generate analysis statistics"""
        stats = {
            'total_files': 0,
            'total_functions': 0,
            'total_classes': 0,
            'total_imports': 0,
            'total_calls': 0,
            'complexity_metrics': {}
        }

        # Count files
        stats['total_files'] = len(list(repo_path.rglob('*.py')))

        # Aggregate statistics from analysis results
        for result_type, result in analysis_results.items():
            metadata = result.get('metadata', {})

            if result_type == 'ast_graph':
                stats['total_functions'] += metadata.get('function_count', 0)
                stats['total_classes'] += metadata.get('class_count', 0)
            elif result_type == 'import_graph':
                stats['total_imports'] += metadata.get('total_edges', 0)
            elif result_type == 'call_graph':
                stats['total_calls'] += metadata.get('total_calls', 0)

        # Calculate complexity metrics
        stats['complexity_metrics'] = {
            'avg_functions_per_file': stats['total_functions'] / max(stats['total_files'], 1),
            'avg_imports_per_file': stats['total_imports'] / max(stats['total_files'], 1),
            'call_to_function_ratio': stats['total_calls'] / max(stats['total_functions'], 1)
        }

        return stats

    def _is_ignored_file(self, file_path: Path) -> bool:
        """Check if file should be ignored"""
        ignored_patterns = [
            '__pycache__', '.git', 'node_modules', 'build', 'dist',
            '*.pyc', '*.pyo', '.pytest_cache', '.coverage'
        ]

        return any(pattern in str(file_path) for pattern in ignored_patterns)

    async def publish_event(self, subject: str, data: Dict[str, Any]):
        """Publish event to NATS"""
        try:
            await self.nats_client.publish(subject, json.dumps(data).encode())
            logger.info("Event published", subject=subject)
        except Exception as e:
            logger.error("Failed to publish event", subject=subject, error=str(e))


# Global worker instance
worker = GraphWorker()

# Create FastAPI app
app = FastAPI(
    title="Graph Analysis Worker",
    description="AST/symbol/import/call graph analysis service",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_event():
    await worker.initialize()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "graph-worker"}

@app.post("/analyze")
async def analyze_graphs(request: GraphAnalysisRequest):
    """Graph analysis endpoint"""
    return await worker.analyze_graphs(request)

@app.get("/graph-types")
async def get_supported_graph_types():
    """Get supported graph analysis types"""
    return {
        "graph_types": [
            "ast",
            "imports",
            "calls",
            "symbols",
            "dependencies"
        ]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8005)
