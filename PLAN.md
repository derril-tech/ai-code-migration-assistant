# AI Code Migration Assistant — Product Plan

## Vision
Point the assistant at a legacy repository and produce a **safe, explainable, and incremental path** to a modern codebase. Combine **RAG-backed guidance** with **deterministic codemods** and a **guardrailed refactoring agent**, all gated by type-checks and tests.

## One‑liner
“Point at a legacy repo and get a safe, explainable path to modern code—RAG-backed guidance plus automated refactors and typed conversions.”

## Primary Outcomes
- **Migration plan** with targets (e.g., Python 3.12, Node 20, TS enabled), codemod inventory, dependency map, and risk/effort estimates.
- **Automated refactors** (Py2→3, JS→TS, CommonJS→ESM, callbacks→async/await, legacy API swaps).
- **Type-augmented diffs** (pyright/mypy stubs; TS inference overlays).
- **Buildable branches & PRs/MRs** with passing tests or fixup suggestions.
- **Exports**: PR bundle (patches, notes), PDF report, JSON graph of rules/findings.

## Non‑Goals
- Fully automatic merges into protected branches.
- Business logic rewrites or framework re‑platforming decisions without human approval.
- Runtime production changes outside of PR flows.

## Users
- Platform/infra teams modernizing monoliths.
- Product squads adding types/async incrementally.
- Consultants/SIs running multi‑repo upgrades.
- CTOs/EMs projecting effort and tracking progress.

## Key Product Capabilities
- **Connectors**: GitHub/GitLab/Bitbucket/Azure Repos/local zip.
- **Static analysis**: AST, symbol/import/call graphs, dead code candidates.
- **Codemod library** (deterministic first), **refactoring agent** last.
- **Types & tests**: stubs, inferred TS types, golden-path tests, flaky quarantiner.
- **Build/verify** in ephemeral containers.
- **Dashboard**: type coverage, test pass %, codemod completion, error burndown.
- **Governance**: roles, audit, commit signing, PR gating.

## KPIs (Product)
- Engineering hours saved vs manual migration **≥ 50%**.
- **+30pp** type coverage on JS→TS paths in two weeks.
- First‑run green PR rate **≥ 70%**.
- Risk burndown: high‑severity flags reduced **≥ 80%** by week 3.
- Founder/team satisfaction **≥ 4.4/5**.

## SLOs (Engineering)
- Clone + scan medium repo (150k LoC) **< 6 min p95**.
- Deterministic codemods (5k files) **< 12 min p95**.
- Build & tests in container **< 8 min p95**.
- PR open latency **< 30 s p95**.
- Pipeline success **≥ 99%** excl. broken repos.

## Milestones
1. **M1 – Scan & Plan**: connectors, graph build, dep audit, RAG search, plan generation.
2. **M2 – Deterministic Codemods**: Py2→3 essentials, JS CJS→ESM, JSDoc→TS, prints/bytes, urllib2→requests, hooks & async/await conversions where pattern‑safe.
3. **M3 – Guardrailed Agent**: LangGraph pipeline (plan→search→patch→self‑review→tests); AST‑constrained edits with explanations/citations.
4. **M4 – Types & Tests**: stub generation, TS inference overlays, golden‑path tests, flaky detector, coverage tracking.
5. **M5 – PRs & Reports**: topic branches, commit signing, PDF/JSON exports, dashboards.

## Risks & Mitigations
- **Semantic breakage from AI edits** → Require green type‑check/tests; quarantine unsafe diffs; AST constraints.
- **Inadequate test coverage** → Auto‑generate golden tests; smoke tests; highlight risk areas.
- **Framework edge cases** → Rule packs per framework; fallback to “manual review” checklists.
- **Repo size/perf** → Sparse checkout; parallel codemods; cache toolchains.
- **Security/Secrets** → Read‑only tokens; sandbox isolation; immutable audit logs; SBOM for new deps.

## Launch Checklist
- ✅ Connectors (GH/GL/BB/Azure/local).
- ✅ Scan & plan with citations (RAG).
- ✅ Core codemods validated on golden repos.
- ✅ Containers with cached toolchains; black/prettier/mypy/pyright/tsc wired.
- ✅ PR flow with commit signing; audit trail.
- ✅ Reports (PDF/JSON) with risk burndown and type trend.

## Pricing & Packaging (placeholder)
- Team (single repo), Pro (multi‑repo + SLA), Enterprise (SSO/SAML, on‑prem runners, custom rule packs).

## Compliance & Privacy
- Ephemeral sandboxes; artifact retention windows; per‑project encryption; no training on customer code.
