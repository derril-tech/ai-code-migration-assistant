AI Code Migration Assistant — RAG + refactoring agent that converts old codebases (Python2→3, JS→TS) 

 

1) Product Description & Presentation 

One-liner 

“Point at a legacy repo and get a safe, explainable path to modern code—RAG-backed guidance plus automated refactors and typed conversions.” 

What it produces 

Migration plan: language/framework targets, codemod inventory, dependency map, risk & effort estimate. 

Automated refactors: Python 2→3, JS→TS, CommonJS→ESM, callbacks→async/await, legacy APIs→modern equivalents. 

Type-augmented diffs (TS type inference, stubs for pyright/mypy). 

Buildable branches & PRs/MRs with passing tests (or fixup suggestions) and rollout checklist. 

Exports: PR bundle (patches, notes), PDF migration report, JSON bundle (graphs, rules, findings). 

Scope/Safety 

Assistant to engineers, not a blind converter—human review mandatory before merge. 

Deterministic codemods first, LLM edits last with guardrails & test gates. 

Only operates within repo clones / ephemeral sandboxes; no production write without explicit PR. 

 

2) Target User 

Platform/infra teams modernizing monoliths. 

Product squads incrementally adding types/async. 

Consultancies/SIs running multi-repo upgrades. 

CTOs/EMs needing predictable effort & progress tracking. 

 

3) Features & Functionalities (Extensive) 

Ingestion & Discovery 

Connectors: GitHub/GitLab/Bitbucket, Azure Repos, local zip. 

Parse repo graph (submodules, workspaces), build files, Dockerfiles, CI config. 

Language detectors (polyglot), framework probes (Flask/Django, Node/React/Vue). 

RAG on docs: ingest README/Wikis/ADR/JIRA to inform decisions; cite sources in plan. 

Static Analysis & Mapping 

AST build (libcst/Bowler for Py, ts-morph/jscodeshift for JS/TS). 

Symbol graph, call graph, import graph, dead-code candidates. 

Dependency audit: versions, EOL flags, vulnerable packages (advisories import). 

Chokepoint detection (global singletons, monkey patches, metaprogramming). 

Codemods Library (Deterministic) 

Python: lib2to3+custom fixes, futurize-style unicode/bytes, print→func, iteritems/itervalues, urllib2→requests, asyncio adoption, f-strings, pathlib. 

JS→TS: file rename, JSDoc→TS annotations, CommonJS→ESM, any minimization via inference, React class→FC + hooks, Promise/callback→async/await. 

CSS/Build: Less→Sass optional; Webpack→Vite config generator. 

Infra: CI matrix updates, coverage thresholds, type-check gates. 

AI Refactoring Agent (Guardrailed) 

LangGraph pipeline: (1) Plan → (2) Search (RAG) → (3) Patch Draft → (4) Self-Review → (5) Test Fixes. 

Edits constrained by AST & schema; rejects unsafe diffs; explains each change with links to docs. 

Types & Tests 

Type stub generation (pyright/mypy, .pyi), TS types from usage sites. 

Snapshot of type coverage over time; failing inferences surfaced as tasks. 

Test generator: golden-path unit tests for changed modules; fixture migration (pytest). 

Flaky test detector & quarantiner. 

Build, Run, Verify 

Ephemeral sandbox (container) per branch; compile, type-check, lint, unit/integration run. 

Fix-it recipes for common build errors, suggested code patches with diffs & rationale. 

App smoke test via Playwright (web) or CLI probes (services). 

Planning & Reporting 

Effort estimate (LoC, fan-in/fan-out, risky APIs). 

Progress dashboards: type coverage, test pass %, codemod completion, error burndown. 

Risk flags: dynamic import, metaclass magic, reflective eval. 

Rollout strategy: big-bang vs module-by-module; trunk-based guards. 

Collaboration & Governance 

Multi-repo projects; roles (Owner/Admin/Maintainer/Reviewer). 

PR authoring + review checks; commit signing; CHANGELOG generator. 

Audit trail of every codemod & AI edit with revert patch. 

 

4) Backend Architecture (Extremely Detailed & Deployment-Ready) 

4.1 Topology 

Frontend/BFF: Next.js 14 (Vercel). Server Actions for signed clone tokens, export builds; SSR for dashboards. 

API Gateway: NestJS (Node 20) — REST /v1, OpenAPI 3.1, Zod, Problem+JSON, RBAC (Casbin), RLS, Idempotency-Key, Request-ID (ULID). 

Workers (Python 3.11 + FastAPI control) 

clone-worker (git clone, sparse checkout, LFS). 

scan-worker (lang detect, build map, dep audit). 

graph-worker (AST/symbol/import/call graphs). 

codemod-worker (Bowler/libcst, jscodeshift/ts-morph). 

agent-worker (LangGraph plan→patch→self-review). 

build-worker (type-check, lint, test in containers). 

report-worker (metrics, PDF/JSON). 

pr-worker (branch/PR, commit split, sign). 

Execution: containerized sandboxes (Docker-in-Docker or Firecracker), cached toolchains (pyenv/nvm/pnpm/pip). 

Event bus/queues: NATS (repo.clone, repo.scan, graph.make, codemod.apply, agent.patch, build.run, pr.open, report.make) + Redis Streams. 

Datastores: 

Postgres 16 + pgvector (findings, embeddings from docs, code-search chunks). 

S3/R2 (repo snapshots, patch bundles, reports). 

Redis (job state, cache). 

Optional: OpenSearch for full-text code search. 

Observability: OpenTelemetry, Prometheus/Grafana, Sentry; per-run trace IDs. 

Secrets: Cloud KMS; VCS tokens; per-project encryption envelope. 

4.2 Data Model (Postgres + pgvector) 

-- Tenancy 
CREATE TABLE orgs (id UUID PRIMARY KEY, name TEXT, plan TEXT DEFAULT 'pro', created_at TIMESTAMPTZ DEFAULT now()); 
CREATE TABLE users (id UUID PRIMARY KEY, org_id UUID, email CITEXT UNIQUE, role TEXT DEFAULT 'maintainer', created_at TIMESTAMPTZ DEFAULT now()); 
CREATE TABLE projects (id UUID PRIMARY KEY, org_id UUID, name TEXT, repo_url TEXT, default_branch TEXT, created_by UUID, created_at TIMESTAMPTZ DEFAULT now()); 
 
-- Documents for RAG 
CREATE TABLE docs (id UUID PRIMARY KEY, project_id UUID, title TEXT, source TEXT, s3_key TEXT, meta JSONB); 
CREATE TABLE doc_chunks (id UUID PRIMARY KEY, doc_id UUID, text TEXT, embedding VECTOR(1536), meta JSONB); 
CREATE INDEX ON doc_chunks USING hnsw (embedding vector_cosine_ops); 
 
-- Repo snapshots & graphs 
CREATE TABLE snapshots (id UUID PRIMARY KEY, project_id UUID, commit_sha TEXT, branch TEXT, s3_tar TEXT, created_at TIMESTAMPTZ DEFAULT now()); 
CREATE TABLE modules (id UUID PRIMARY KEY, snapshot_id UUID, path TEXT, lang TEXT, framework TEXT, lines INT, meta JSONB); 
CREATE TABLE dep_edges (id UUID PRIMARY KEY, snapshot_id UUID, src TEXT, dst TEXT, kind TEXT, weight NUMERIC, meta JSONB); 
CREATE TABLE risk_flags (id UUID PRIMARY KEY, snapshot_id UUID, file TEXT, kind TEXT, detail TEXT, severity TEXT, meta JSONB); 
 
-- Plans, codemods, and patches 
CREATE TABLE plans (id UUID PRIMARY KEY, project_id UUID, target_stack JSONB, estimate JSONB, rationale TEXT, created_at TIMESTAMPTZ DEFAULT now()); 
CREATE TABLE codemods (id UUID PRIMARY KEY, project_id UUID, name TEXT, lang TEXT, rule JSONB, deterministic BOOLEAN, meta JSONB); 
CREATE TABLE patches (id UUID PRIMARY KEY, snapshot_id UUID, codemod_id UUID, file TEXT, diff TEXT, status TEXT, explanation TEXT, created_at TIMESTAMPTZ DEFAULT now()); 
 
-- Builds & tests 
CREATE TABLE builds (id UUID PRIMARY KEY, project_id UUID, snapshot_id UUID, image TEXT, status TEXT, logs_s3 TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, meta JSONB); 
CREATE TABLE metrics (id UUID PRIMARY KEY, build_id UUID, name TEXT, value NUMERIC, unit TEXT, meta JSONB); 
 
-- PRs & exports 
CREATE TABLE pull_requests (id UUID PRIMARY KEY, project_id UUID, branch TEXT, pr_url TEXT, status TEXT, meta JSONB, created_at TIMESTAMPTZ DEFAULT now()); 
CREATE TABLE exports (id UUID PRIMARY KEY, project_id UUID, kind TEXT, s3_key TEXT, meta JSONB, created_at TIMESTAMPTZ DEFAULT now()); 
 
-- Audit 
CREATE TABLE audit_log (id BIGSERIAL PRIMARY KEY, org_id UUID, user_id UUID, action TEXT, target TEXT, meta JSONB, created_at TIMESTAMPTZ DEFAULT now()); 
  

Invariants 

RLS by project_id. 

Deterministic codemods must pass AST roundtrip & formatter (black/prettier). 

Agent patches require green type-check/tests or are quarantined. 

4.3 API Surface (REST /v1) 

Projects/Repo 

POST /projects {name, repo_url, default_branch} 

POST /projects/:id/clone 

GET /projects/:id/graph (deps, risks) 

Plan & RAG 

POST /plans {project_id, target_stack} 

GET /search?project_id=...&q=unicode+py2+pitfalls (docs w/ citations) 

Codemods & Runs 

GET /codemods?lang=python 

POST /codemods/apply {project_id, codemod_id, scope:["src/**/*.py"]} 

POST /agent/patch {project_id, goal:"convert callbacks to async/await in auth/"} 

Build & PR 

POST /builds {project_id, snapshot_id} 

POST /pull_requests {project_id, branch, title} 

Reports/Exports 

POST /exports/report {project_id, format:"pdf|json"} 

Conventions: Idempotency-Key; cursor pagination; SSE progress for long jobs. 

4.4 Pipelines 

Clone → sparse checkout + index. 

Scan → detect languages/frameworks/deps, collect docs for RAG. 

Graph → AST/import/call graphs; risk flags. 

Plan → target stack + codemod queue; estimates. 

Codemods → deterministic passes, then AI agent for gaps. 

Build/Test → type-check, lint, unit/integration; auto-fixes suggested. 

PR → split by topic (e.g., “Py2 print”, “requests migration”, “async IO”). 

Report → PDF & JSON with diffs, metrics, risk burndown. 

4.5 Security & Compliance 

SSO (SAML/OIDC), per-project token vault; read-only Git scopes unless PR step. 

Sandboxes isolated; egress-locked except for allowed registries. 

Immutable audit; SBOM option for new deps. 

 

5) Frontend Architecture (React 18 + Next.js 14 — Looks Matter) 

5.1 Design Language 

shadcn/ui + Tailwind; glassmorphism cards, neon accents, soft shadows. 

Framer Motion: progress micro-animations, diff reveal, celebratory merge confetti. 

Monospace-first surfaces; crisp code contrast; color-blind safe diffs. 

5.2 App Structure 

/app 
  /(marketing)/page.tsx 
  /(auth)/sign-in/page.tsx 
  /(app)/projects/page.tsx 
  /(app)/projects/[id]/overview/page.tsx 
  /(app)/analysis/page.tsx 
  /(app)/codemods/page.tsx 
  /(app)/agent/page.tsx 
  /(app)/builds/page.tsx 
  /(app)/prs/page.tsx 
  /(app)/reports/page.tsx 
/components 
  RepoConnect/* 
  RiskRadar/*            // spiky radar of risk flags 
  DepMap/*               // import graph (Cytoscape) 
  CodemodPlanner/*       // queue with dependency ordering 
  DiffViewer/*           // split/inline, heatmap, TS types overlay 
  TypeCoverageMeter/*    // donut w/ trend sparkline 
  TestPanel/*            // live logs, flaky detector 
  BuildTimeline/*        // stages with tool badges 
  PRComposer/*           // batch PRs, commit chunks 
/store 
  useProjectStore.ts 
  usePlanStore.ts 
  useCodemodStore.ts 
  useBuildStore.ts 
  usePRStore.ts 
/lib 
  api-client.ts 
  sse-client.ts 
  zod-schemas.ts 
  rbac.ts 
  

5.3 Key Pages & UX Flows 

Overview: repo health (risk radar, dep age), type/test coverage, suggested plan CTA. 

Analysis: import/call graph; click node → source preview & RAG citations. 

Codemods: drag codemods to pipeline; preflight impact; run with live counters. 

Agent: goal canvas (“JS→TS in ui/”); shows patch explanations with cited docs. 

Diff Viewer: split view with type overlays (before/after types), quick-fix suggestions. 

Builds: logs with badges (mypy/pyright/tsc/test/coverage); rerun in one click. 

PRs: compose topic branches, auto-descriptions, risk labels; send for review. 

Reports: glossy PDF builder (progress, risk burndown, type trend). 

5.4 Validation & Error Handling 

Zod schemas; inline Problem+JSON banners; guided fix buttons (e.g., “pin urllib3<2 or refactor calls”). 

Guardrails: agent disabled until deterministic codemods pass; PR blocked if tests red. 

5.5 A11y & i18n 

Keyboard diffs navigation (A/Z prev/next hunk), screen-reader summaries of changes, localized dates. 

 

6) SDKs & Integration Contracts 

Create project & clone 

POST /v1/projects { "name":"legacy-app", "repo_url":"git@github.com:org/legacy.git", "default_branch":"main" } 
POST /v1/projects/{id}/clone 
  

Generate plan & list codemods 

POST /v1/plans { "project_id":"UUID", "target_stack":{"python":"3.12","node":"20","ts":true} } 
GET  /v1/codemods?lang=python 
  

Apply codemod & run build 

POST /v1/codemods/apply { "project_id":"UUID","codemod_id":"UUID","scope":["srv/**/*.py"] } 
POST /v1/builds { "project_id":"UUID","snapshot_id":"UUID" } 
  

Open PR 

POST /v1/pull_requests { "project_id":"UUID","branch":"migration/py3-prints","title":"Python 3 print & f-strings" } 
  

Search docs (RAG) 

GET /v1/search?q="asyncio gather vs wait"&project_id=UUID&k=10 
  

JSON bundle keys: snapshots[], modules[], dep_edges[], risk_flags[], plans[], codemods[], patches[], builds[], metrics[], pull_requests[]. 

 

7) DevOps & Deployment 

FE: Vercel (Next.js). 

APIs/Workers: Render/Fly/GKE; autoscale by queue depth; GPU not required. 

DB: Managed Postgres + pgvector; PITR; read replicas. 

Cache/Bus: Redis + NATS; DLQ with backoff/jitter. 

Storage/CDN: S3/R2 for snapshots & reports. 

CI/CD: GitHub Actions (lint/test/build image/scan/sign/deploy), blue/green, migrations gated. 

SLOs 

Clone + scan medium repo (150k LoC) < 6 min p95 

Deterministic codemods (5k files) < 12 min p95 (parallel) 

Build & tests (container) < 8 min p95 

PR open latency < 30 s p95 

 

8) Testing 

Unit: codemod rule correctness; AST roundtrip; formatter enforcement. 

Integration: clone → scan → plan → codemod → build → PR. 

Golden repo suites: known Py2→3, JS→TS fixtures; assert identical outputs. 

Mutation tests: ensure refactors don’t change semantics (property-based checks). 

Type/Test gates: min coverage, min type coverage; fail on regressions. 

Load/Chaos: repo >1M LoC, submodule outages, rate limits; retry/backoff. 

Security: token scope tests; sandbox isolation; audit integrity. 

 

9) Success Criteria 

Product KPIs 

Engineering hours saved vs manual migration ≥ 50%. 

Type coverage +30 pp within 2 weeks on JS→TS paths. 

Green PR rate (tests pass first run) ≥ 70%. 

Risk burndown: high-severity flags reduced ≥ 80% by week 3. 

Engineering SLOs 

Pipeline success ≥ 99% excl. broken repos. 

Deterministic codemod accuracy ≥ 98% (golden tests). 

Agent patch acceptance (post-review) ≥ 85%. 

 

10) Visual/Logical Flows 

A) Connect & Scan 

 Add repo → clone in sandbox → detect languages/deps → build symbol/import graphs → risk radar. 

B) Plan 

 RAG cites migration guides → propose target stack → codemod queue + estimates → approve. 

C) Codemods (Deterministic) 

 Run queued rules → live diff counters → formatter → snapshot. 

D) AI Agent Refinement 

 Constrained patches for leftover patterns → explanations with citations → quarantine unsafe diffs. 

E) Build & Verify 

 Type-check/lint/tests in container → fix-it recipes → rerun until green. 

F) PR & Rollout 

 Batch topic PRs with auto-descriptions → reviewers approve → merge strategy (module-by-module) → report export. 

 

 