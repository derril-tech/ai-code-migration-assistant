"""
Repository Scan Worker

Analyzes repositories for language detection, framework detection,
dependency analysis, and security scanning.
"""

import asyncio
import os
import tempfile
import json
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
from guesslang import Guess
import chardet
import networkx as nx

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


class ScanRequest(BaseModel):
    """Request for repository scanning"""
    project_id: str
    repo_url: str
    commit_sha: Optional[str] = None
    scan_types: List[str] = ["language", "framework", "dependencies", "security"]
    include_docs: bool = True


class ScanResult(BaseModel):
    """Result of repository scan"""
    project_id: str
    languages: Dict[str, float]  # Language -> confidence score
    frameworks: List[Dict[str, Any]]
    dependencies: Dict[str, Any]
    security_issues: List[Dict[str, Any]]
    documentation_files: List[str]
    risk_flags: List[Dict[str, Any]]
    statistics: Dict[str, Any]
    processing_time: float


@dataclass
class ScanWorker:
    """Repository scanning service"""

    def __init__(self):
        self.redis_client = None
        self.nats_client = None
        self.s3_client = None
        self.guess = Guess()
        self.temp_dir = Path("/tmp/scan-worker")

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

        logger.info("ScanWorker initialized")

    async def scan_repository(self, request: ScanRequest) -> ScanResult:
        """Main entry point for repository scanning"""
        logger.info("Starting repository scan",
                   project_id=request.project_id,
                   repo_url=request.repo_url)

        start_time = asyncio.get_event_loop().time()

        try:
            # Clone repository
            repo_path = await self.clone_repository(
                request.repo_url, request.commit_sha
            )

            # Perform scans
            results = {}

            if "language" in request.scan_types:
                results["languages"] = await self.detect_languages(repo_path)

            if "framework" in request.scan_types:
                results["frameworks"] = await self.detect_frameworks(repo_path)

            if "dependencies" in request.scan_types:
                results["dependencies"] = await self.analyze_dependencies(repo_path)

            if "security" in request.scan_types:
                results["security_issues"] = await self.scan_security(repo_path)

            # Additional analysis
            documentation_files = await self.find_documentation_files(repo_path)
            risk_flags = await self.identify_risk_flags(repo_path)
            statistics = await self.generate_statistics(repo_path)

            # Calculate processing time
            end_time = asyncio.get_event_loop().time()
            processing_time = end_time - start_time

            # Create result
            result = ScanResult(
                project_id=request.project_id,
                languages=results.get("languages", {}),
                frameworks=results.get("frameworks", []),
                dependencies=results.get("dependencies", {}),
                security_issues=results.get("security_issues", []),
                documentation_files=documentation_files,
                risk_flags=risk_flags,
                statistics=statistics,
                processing_time=processing_time
            )

            # Publish completion event
            await self.publish_event("repo.scan.completed", result.dict())

            logger.info("Repository scan completed", result=result.dict())

            return result

        except Exception as e:
            error_msg = f"Failed to scan repository: {str(e)}"
            logger.error("Repository scan failed",
                        project_id=request.project_id,
                        error=error_msg)

            # Publish failure event
            await self.publish_event("repo.scan.failed", {
                "project_id": request.project_id,
                "error": error_msg
            })

            raise HTTPException(status_code=500, detail=error_msg)
        finally:
            # Cleanup
            if 'repo_path' in locals():
                import shutil
                shutil.rmtree(repo_path, ignore_errors=True)

    async def clone_repository(self, repo_url: str, commit_sha: Optional[str] = None) -> Path:
        """Clone repository to temporary directory"""
        import git

        repo_name = repo_url.split('/')[-1].replace('.git', '')
        repo_path = self.temp_dir / f"{repo_name}_{hash(repo_url)}"
        repo_path.mkdir(exist_ok=True)

        try:
            # Clone with depth 1 for performance
            clone_options = {'depth': 1}
            if commit_sha:
                clone_options = {}  # Need full history for specific commit

            repo = git.Repo.clone_from(repo_url, repo_path, **clone_options)

            # Checkout specific commit if provided
            if commit_sha:
                repo.git.checkout(commit_sha)

            return repo_path

        except Exception as e:
            logger.error("Failed to clone repository", url=repo_url, error=str(e))
            raise

    async def detect_languages(self, repo_path: Path) -> Dict[str, float]:
        """Detect programming languages used in the repository"""
        logger.info("Detecting programming languages")

        languages = {}
        file_count = 0

        # File extensions to language mapping
        extension_map = {
            '.py': 'Python',
            '.js': 'JavaScript',
            '.jsx': 'JavaScript',
            '.ts': 'TypeScript',
            '.tsx': 'TypeScript',
            '.java': 'Java',
            '.cpp': 'C++',
            '.c': 'C',
            '.cs': 'C#',
            '.php': 'PHP',
            '.rb': 'Ruby',
            '.go': 'Go',
            '.rs': 'Rust',
            '.swift': 'Swift',
            '.kt': 'Kotlin',
            '.scala': 'Scala',
            '.clj': 'Clojure',
            '.hs': 'Haskell',
            '.ml': 'OCaml',
            '.fs': 'F#',
            '.vb': 'Visual Basic',
            '.pl': 'Perl',
            '.sh': 'Shell',
            '.sql': 'SQL',
            '.html': 'HTML',
            '.css': 'CSS',
            '.scss': 'SCSS',
            '.less': 'Less',
            '.xml': 'XML',
            '.json': 'JSON',
            '.yaml': 'YAML',
            '.yml': 'YAML',
            '.toml': 'TOML',
            '.ini': 'INI',
            '.cfg': 'Config',
            '.md': 'Markdown',
            '.rst': 'reStructuredText',
            '.tex': 'LaTeX',
            '.r': 'R',
            '.m': 'MATLAB',
            '.jl': 'Julia'
        }

        # Walk through repository
        for file_path in repo_path.rglob('*'):
            if file_path.is_file() and not self._is_ignored_file(file_path):
                file_count += 1
                ext = file_path.suffix.lower()

                if ext in extension_map:
                    lang = extension_map[ext]
                    languages[lang] = languages.get(lang, 0) + 1

        # Convert counts to percentages
        if file_count > 0:
            languages = {lang: count / file_count for lang, count in languages.items()}

        logger.info("Language detection completed", languages=languages)
        return languages

    async def detect_frameworks(self, repo_path: Path) -> List[Dict[str, Any]]:
        """Detect frameworks and libraries used in the repository"""
        logger.info("Detecting frameworks and libraries")

        frameworks = []

        # Check for common framework indicators
        framework_indicators = {
            'Django': {
                'files': ['manage.py', 'settings.py', 'urls.py'],
                'directories': ['django_apps', 'templates'],
                'dependencies': ['django', 'djangorestframework'],
                'language': 'Python'
            },
            'Flask': {
                'files': ['app.py', 'application.py', 'run.py'],
                'directories': ['templates', 'static'],
                'dependencies': ['flask', 'flask-restful'],
                'language': 'Python'
            },
            'FastAPI': {
                'files': ['main.py', 'app.py'],
                'dependencies': ['fastapi', 'uvicorn'],
                'language': 'Python'
            },
            'React': {
                'files': ['package.json', 'src/App.js', 'src/index.js'],
                'directories': ['src', 'public'],
                'dependencies': ['react', 'react-dom'],
                'language': 'JavaScript'
            },
            'Vue.js': {
                'files': ['package.json', 'src/main.js', 'src/App.vue'],
                'directories': ['src', 'public'],
                'dependencies': ['vue', '@vue/cli'],
                'language': 'JavaScript'
            },
            'Angular': {
                'files': ['angular.json', 'src/main.ts', 'src/app/app.component.ts'],
                'directories': ['src', 'e2e'],
                'dependencies': ['@angular/core', '@angular/cli'],
                'language': 'TypeScript'
            },
            'Express.js': {
                'files': ['package.json', 'app.js', 'server.js'],
                'dependencies': ['express', 'express-generator'],
                'language': 'JavaScript'
            },
            'Spring Boot': {
                'files': ['pom.xml', 'build.gradle', 'src/main/java'],
                'directories': ['src/main/java', 'src/main/resources'],
                'dependencies': ['spring-boot-starter'],
                'language': 'Java'
            },
            'Rails': {
                'files': ['Gemfile', 'config/routes.rb', 'config/application.rb'],
                'directories': ['app', 'config', 'db'],
                'dependencies': ['rails', 'rack'],
                'language': 'Ruby'
            }
        }

        for framework_name, indicators in framework_indicators.items():
            confidence = 0.0
            matches = []

            # Check for files
            for file_pattern in indicators['files']:
                if list(repo_path.rglob(file_pattern)):
                    confidence += 0.3
                    matches.append(f"Found {file_pattern}")

            # Check for directories
            for dir_pattern in indicators.get('directories', []):
                if list(repo_path.rglob(dir_pattern)):
                    confidence += 0.2
                    matches.append(f"Found {dir_pattern} directory")

            # Check package files for dependencies
            for dep_file in ['requirements.txt', 'package.json', 'Gemfile', 'pom.xml', 'build.gradle']:
                dep_path = repo_path / dep_file
                if dep_path.exists():
                    try:
                        content = dep_path.read_text()
                        for dep in indicators.get('dependencies', []):
                            if dep in content:
                                confidence += 0.25
                                matches.append(f"Found dependency: {dep}")
                    except:
                        pass

            if confidence >= 0.5:  # Threshold for detection
                frameworks.append({
                    'name': framework_name,
                    'language': indicators['language'],
                    'confidence': min(confidence, 1.0),
                    'matches': matches,
                    'version': await self._detect_framework_version(repo_path, framework_name)
                })

        logger.info("Framework detection completed", frameworks=[f['name'] for f in frameworks])
        return frameworks

    async def analyze_dependencies(self, repo_path: Path) -> Dict[str, Any]:
        """Analyze project dependencies"""
        logger.info("Analyzing project dependencies")

        dependencies = {
            'python': {},
            'javascript': {},
            'java': {},
            'ruby': {},
            'php': {},
            'go': {},
            'rust': {}
        }

        # Python dependencies
        if (repo_path / 'requirements.txt').exists():
            try:
                content = (repo_path / 'requirements.txt').read_text()
                # Parse requirements.txt format
                for line in content.split('\n'):
                    line = line.strip()
                    if line and not line.startswith('#'):
                        # Extract package name (basic parsing)
                        package = line.split('==')[0].split('>=')[0].split('<')[0].strip()
                        if package:
                            dependencies['python'][package] = {
                                'version_spec': line,
                                'source': 'requirements.txt'
                            }
            except Exception as e:
                logger.warning(f"Failed to parse requirements.txt: {e}")

        # JavaScript/Node.js dependencies
        if (repo_path / 'package.json').exists():
            try:
                import json
                with open(repo_path / 'package.json') as f:
                    package_data = json.load(f)

                # Dependencies
                deps = package_data.get('dependencies', {})
                for name, version in deps.items():
                    dependencies['javascript'][name] = {
                        'version': version,
                        'type': 'runtime'
                    }

                # Dev dependencies
                dev_deps = package_data.get('devDependencies', {})
                for name, version in dev_deps.items():
                    dependencies['javascript'][name] = {
                        'version': version,
                        'type': 'development'
                    }

            except Exception as e:
                logger.warning(f"Failed to parse package.json: {e}")

        # Check for security vulnerabilities
        security_analysis = await self._analyze_dependency_security(dependencies)

        return {
            'dependencies': dependencies,
            'security_analysis': security_analysis,
            'total_packages': sum(len(lang_deps) for lang_deps in dependencies.values())
        }

    async def scan_security(self, repo_path: Path) -> List[Dict[str, Any]]:
        """Scan for security issues"""
        logger.info("Scanning for security issues")

        issues = []

        # Common security patterns to check
        security_patterns = {
            'hardcoded_secrets': {
                'patterns': [
                    r'password\s*=\s*[\'"][^\'"]*[\'"]',
                    r'secret\s*=\s*[\'"][^\'"]*[\'"]',
                    r'api_key\s*=\s*[\'"][^\'"]*[\'"]',
                    r'token\s*=\s*[\'"][^\'"]*[\'"]'
                ],
                'severity': 'high',
                'description': 'Potential hardcoded secrets or credentials'
            },
            'sql_injection': {
                'patterns': [
                    r'execute\s*\(\s*[\'"][^\'"]*\%[^\'"]*[\'"]',
                    r'cursor\.execute\s*\(\s*[\'"][^\'"]*\%[^\'"]*[\'"]'
                ],
                'severity': 'high',
                'description': 'Potential SQL injection vulnerability'
            },
            'eval_usage': {
                'patterns': [r'\beval\s*\('],
                'severity': 'medium',
                'description': 'Use of eval() function'
            },
            'exec_usage': {
                'patterns': [r'\bexec\s*\('],
                'severity': 'medium',
                'description': 'Use of exec() function'
            },
            'shell_injection': {
                'patterns': [
                    r'subprocess\.call\s*\(\s*[\'"][^\'"]*\$[^\'"]*[\'"]',
                    r'os\.system\s*\('
                ],
                'severity': 'high',
                'description': 'Potential shell injection vulnerability'
            }
        }

        # Scan Python files
        for py_file in repo_path.rglob('*.py'):
            try:
                content = py_file.read_text()

                for issue_type, config in security_patterns.items():
                    for pattern in config['patterns']:
                        matches = re.finditer(pattern, content, re.IGNORECASE)
                        for match in matches:
                            issues.append({
                                'type': issue_type,
                                'severity': config['severity'],
                                'description': config['description'],
                                'file': str(py_file.relative_to(repo_path)),
                                'line': content[:match.start()].count('\n') + 1,
                                'code_snippet': content[max(0, match.start()-50):match.end()+50].strip(),
                                'pattern': pattern
                            })

            except Exception as e:
                logger.warning(f"Failed to scan {py_file}: {e}")

        logger.info("Security scan completed", issues_found=len(issues))
        return issues

    async def find_documentation_files(self, repo_path: Path) -> List[str]:
        """Find documentation files in the repository"""
        doc_files = []
        doc_patterns = [
            'README.md', 'README.rst', 'README.txt',
            'CHANGELOG.md', 'CHANGELOG.rst',
            'CONTRIBUTING.md', 'CONTRIBUTING.rst',
            'docs/**/*',
            'wiki/**/*',
            '*.md', '*.rst', '*.txt'
        ]

        for pattern in doc_patterns:
            for file_path in repo_path.rglob(pattern):
                if file_path.is_file():
                    doc_files.append(str(file_path.relative_to(repo_path)))

        return doc_files

    async def identify_risk_flags(self, repo_path: Path) -> List[Dict[str, Any]]:
        """Identify potential risk flags in the codebase"""
        logger.info("Identifying risk flags")

        risk_flags = []

        # Check for large files
        large_files = []
        for file_path in repo_path.rglob('*'):
            if file_path.is_file() and file_path.stat().st_size > 10 * 1024 * 1024:  # 10MB
                large_files.append(str(file_path.relative_to(repo_path)))

        if large_files:
            risk_flags.append({
                'type': 'large_files',
                'severity': 'low',
                'description': f'Found {len(large_files)} files larger than 10MB',
                'files': large_files[:10]  # Limit to first 10
            })

        # Check for binary files in unexpected locations
        binary_extensions = ['.exe', '.dll', '.so', '.dylib', '.bin', '.dat']
        binary_files = []
        for file_path in repo_path.rglob('*'):
            if file_path.is_file() and file_path.suffix.lower() in binary_extensions:
                # Skip common binary locations
                if not any(skip in str(file_path) for skip in ['node_modules', '.git', 'build', 'dist']):
                    binary_files.append(str(file_path.relative_to(repo_path)))

        if binary_files:
            risk_flags.append({
                'type': 'binary_files',
                'severity': 'medium',
                'description': f'Found {len(binary_files)} binary files in source directories',
                'files': binary_files[:10]
            })

        # Check for dynamic imports/evals
        dynamic_patterns = [
            (r'__import__\s*\(', 'dynamic_import', 'medium'),
            (r'importlib\.import_module\s*\(', 'dynamic_import', 'medium'),
            (r'eval\s*\(', 'code_execution', 'high'),
            (r'exec\s*\(', 'code_execution', 'high')
        ]

        dynamic_issues = []
        for py_file in repo_path.rglob('*.py'):
            try:
                content = py_file.read_text()
                for pattern, issue_type, severity in dynamic_patterns:
                    if re.search(pattern, content):
                        dynamic_issues.append({
                            'file': str(py_file.relative_to(repo_path)),
                            'type': issue_type,
                            'pattern': pattern,
                            'severity': severity
                        })
            except:
                pass

        if dynamic_issues:
            risk_flags.append({
                'type': 'dynamic_code',
                'severity': 'high',
                'description': f'Found {len(dynamic_issues)} instances of dynamic code execution',
                'issues': dynamic_issues[:10]
            })

        logger.info("Risk flag identification completed", flags=len(risk_flags))
        return risk_flags

    async def generate_statistics(self, repo_path: Path) -> Dict[str, Any]:
        """Generate repository statistics"""
        stats = {
            'total_files': 0,
            'total_lines': 0,
            'file_types': {},
            'largest_files': [],
            'oldest_files': [],
            'newest_files': []
        }

        file_info = []

        for file_path in repo_path.rglob('*'):
            if file_path.is_file() and not self._is_ignored_file(file_path):
                stats['total_files'] += 1

                # File type statistics
                ext = file_path.suffix.lower()
                stats['file_types'][ext] = stats['file_types'].get(ext, 0) + 1

                try:
                    # Line count for text files
                    if self._is_text_file(file_path):
                        content = file_path.read_text()
                        lines = len(content.split('\n'))
                        stats['total_lines'] += lines

                        file_info.append({
                            'path': file_path,
                            'size': file_path.stat().st_size,
                            'lines': lines,
                            'mtime': file_path.stat().st_mtime
                        })

                except:
                    pass

        # Find largest, oldest, newest files
        if file_info:
            file_info.sort(key=lambda x: x['size'], reverse=True)
            stats['largest_files'] = [
                {'path': str(f['path'].relative_to(repo_path)), 'size': f['size']}
                for f in file_info[:5]
            ]

            file_info.sort(key=lambda x: x['mtime'])
            stats['oldest_files'] = [
                {'path': str(f['path'].relative_to(repo_path)), 'mtime': f['mtime']}
                for f in file_info[:5]
            ]

            stats['newest_files'] = [
                {'path': str(f['path'].relative_to(repo_path)), 'mtime': f['mtime']}
                for f in file_info[-5:]
            ]

        return stats

    def _is_ignored_file(self, file_path: Path) -> bool:
        """Check if file should be ignored during scanning"""
        ignored_patterns = [
            '.git', '__pycache__', 'node_modules', '.DS_Store',
            '*.pyc', '*.pyo', '*.pyd', '.pytest_cache',
            'build', 'dist', '*.egg-info', '.coverage',
            '.vscode', '.idea', '*.swp', '*.swo'
        ]

        file_str = str(file_path)
        return any(pattern in file_str for pattern in ignored_patterns)

    def _is_text_file(self, file_path: Path) -> bool:
        """Check if file is a text file"""
        try:
            # Read first 1024 bytes to detect encoding
            with open(file_path, 'rb') as f:
                raw = f.read(1024)

            detected = chardet.detect(raw)
            return detected['confidence'] > 0.7

        except:
            return False

    async def _detect_framework_version(self, repo_path: Path, framework: str) -> Optional[str]:
        """Detect framework version from configuration files"""
        try:
            if framework == 'Django':
                # Check for Django version in settings or requirements
                if (repo_path / 'requirements.txt').exists():
                    content = (repo_path / 'requirements.txt').read_text()
                    match = re.search(r'django[>=<==\s]+([\d.]+)', content, re.IGNORECASE)
                    if match:
                        return match.group(1)

            elif framework in ['React', 'Vue.js', 'Angular', 'Express.js']:
                # Check package.json
                if (repo_path / 'package.json').exists():
                    import json
                    with open(repo_path / 'package.json') as f:
                        data = json.load(f)

                    deps = {**data.get('dependencies', {}), **data.get('devDependencies', {})}

                    if framework == 'React' and 'react' in deps:
                        return deps['react']
                    elif framework == 'Vue.js' and 'vue' in deps:
                        return deps['vue']
                    elif framework == 'Express.js' and 'express' in deps:
                        return deps['express']

            return None

        except Exception as e:
            logger.warning(f"Failed to detect {framework} version: {e}")
            return None

    async def _analyze_dependency_security(self, dependencies: Dict) -> Dict[str, Any]:
        """Analyze dependencies for security vulnerabilities"""
        # This would integrate with security databases like Snyk, Safety, etc.
        # For now, return basic analysis

        analysis = {
            'total_packages': 0,
            'vulnerable_packages': [],
            'outdated_packages': [],
            'recommendations': []
        }

        for language, deps in dependencies.items():
            analysis['total_packages'] += len(deps)

            # Basic checks (in production, this would use actual vulnerability databases)
            if language == 'python':
                # Check for known problematic packages
                problematic = ['insecure-package', 'vulnerable-lib']
                for package in deps.keys():
                    if any(prob in package.lower() for prob in problematic):
                        analysis['vulnerable_packages'].append({
                            'package': package,
                            'severity': 'high',
                            'description': 'Known vulnerable package'
                        })

        return analysis

    async def publish_event(self, subject: str, data: Dict[str, Any]):
        """Publish event to NATS"""
        try:
            await self.nats_client.publish(subject, json.dumps(data).encode())
            logger.info("Event published", subject=subject)
        except Exception as e:
            logger.error("Failed to publish event", subject=subject, error=str(e))


# Global worker instance
worker = ScanWorker()

# Create FastAPI app
app = FastAPI(
    title="Scan Worker",
    description="Repository scanning service for language, framework, and security analysis",
    version="1.0.0"
)

@app.on_event("startup")
async def startup_event():
    await worker.initialize()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "scan-worker"}

@app.post("/scan")
async def scan_repository(request: ScanRequest):
    """Repository scanning endpoint"""
    return await worker.scan_repository(request)

@app.get("/languages")
async def get_supported_languages():
    """Get list of supported programming languages"""
    return {
        "languages": [
            "Python", "JavaScript", "TypeScript", "Java", "C++", "C#",
            "PHP", "Ruby", "Go", "Rust", "Swift", "Kotlin", "Scala"
        ]
    }

@app.get("/frameworks")
async def get_supported_frameworks():
    """Get list of detectable frameworks"""
    return {
        "frameworks": [
            "Django", "Flask", "FastAPI", "React", "Vue.js", "Angular",
            "Express.js", "Spring Boot", "Rails", "Laravel", "Symfony"
        ]
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8004)
