-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "vector";

-- Tenancy
CREATE TABLE orgs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name TEXT NOT NULL,
    plan TEXT DEFAULT 'pro',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    org_id UUID REFERENCES orgs(id) ON DELETE CASCADE,
    email CITEXT UNIQUE NOT NULL,
    role TEXT DEFAULT 'maintainer',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    org_id UUID REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    repo_url TEXT NOT NULL,
    default_branch TEXT DEFAULT 'main',
    created_by UUID REFERENCES users(id),
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Documents for RAG
CREATE TABLE docs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    source TEXT,
    s3_key TEXT,
    meta JSONB DEFAULT '{}'
);

CREATE TABLE doc_chunks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    doc_id UUID REFERENCES docs(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    embedding VECTOR(1536),
    meta JSONB DEFAULT '{}'
);

CREATE INDEX ON doc_chunks USING hnsw (embedding vector_cosine_ops);

-- Repo snapshots & graphs
CREATE TABLE snapshots (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    commit_sha TEXT NOT NULL,
    branch TEXT NOT NULL,
    s3_tar TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE modules (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    snapshot_id UUID REFERENCES snapshots(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    lang TEXT NOT NULL,
    framework TEXT,
    lines INTEGER DEFAULT 0,
    meta JSONB DEFAULT '{}'
);

CREATE TABLE dep_edges (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    snapshot_id UUID REFERENCES snapshots(id) ON DELETE CASCADE,
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    kind TEXT NOT NULL,
    weight NUMERIC DEFAULT 1.0,
    meta JSONB DEFAULT '{}'
);

CREATE TABLE risk_flags (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    snapshot_id UUID REFERENCES snapshots(id) ON DELETE CASCADE,
    file TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    severity TEXT DEFAULT 'medium',
    meta JSONB DEFAULT '{}'
);

-- Plans, codemods, and patches
CREATE TABLE plans (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    target_stack JSONB DEFAULT '{}',
    estimate JSONB DEFAULT '{}',
    rationale TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE codemods (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    lang TEXT NOT NULL,
    rule JSONB DEFAULT '{}',
    deterministic BOOLEAN DEFAULT true,
    meta JSONB DEFAULT '{}'
);

CREATE TABLE patches (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    snapshot_id UUID REFERENCES snapshots(id) ON DELETE CASCADE,
    codemod_id UUID REFERENCES codemods(id) ON DELETE SET NULL,
    file TEXT NOT NULL,
    diff TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    explanation TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Builds & tests
CREATE TABLE builds (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    snapshot_id UUID REFERENCES snapshots(id) ON DELETE CASCADE,
    image TEXT,
    status TEXT DEFAULT 'pending',
    logs_s3 TEXT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    meta JSONB DEFAULT '{}'
);

CREATE TABLE metrics (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    build_id UUID REFERENCES builds(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value NUMERIC NOT NULL,
    unit TEXT,
    meta JSONB DEFAULT '{}'
);

-- PRs & exports
CREATE TABLE pull_requests (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    branch TEXT NOT NULL,
    pr_url TEXT,
    status TEXT DEFAULT 'draft',
    meta JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE exports (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    s3_key TEXT NOT NULL,
    meta JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Audit
CREATE TABLE audit_log (
    id BIGSERIAL PRIMARY KEY,
    org_id UUID REFERENCES orgs(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    meta JSONB DEFAULT '{}',
    created_at TIMESTAMPTZ DEFAULT now()
);

-- Indexes for performance
CREATE INDEX ON users(org_id);
CREATE INDEX ON projects(org_id);
CREATE INDEX ON projects(created_by);
CREATE INDEX ON docs(project_id);
CREATE INDEX ON doc_chunks(doc_id);
CREATE INDEX ON snapshots(project_id);
CREATE INDEX ON modules(snapshot_id);
CREATE INDEX ON dep_edges(snapshot_id);
CREATE INDEX ON risk_flags(snapshot_id);
CREATE INDEX ON plans(project_id);
CREATE INDEX ON codemods(project_id);
CREATE INDEX ON patches(snapshot_id);
CREATE INDEX ON patches(codemod_id);
CREATE INDEX ON builds(project_id);
CREATE INDEX ON builds(snapshot_id);
CREATE INDEX ON metrics(build_id);
CREATE INDEX ON pull_requests(project_id);
CREATE INDEX ON exports(project_id);
CREATE INDEX ON audit_log(org_id, created_at);
CREATE INDEX ON audit_log(user_id, created_at);

-- RLS Policies (Row Level Security)
ALTER TABLE orgs ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE docs ENABLE ROW LEVEL SECURITY;
ALTER TABLE doc_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE modules ENABLE ROW LEVEL SECURITY;
ALTER TABLE dep_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE risk_flags ENABLE ROW LEVEL SECURITY;
ALTER TABLE plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE codemods ENABLE ROW LEVEL SECURITY;
ALTER TABLE patches ENABLE ROW LEVEL SECURITY;
ALTER TABLE builds ENABLE ROW LEVEL SECURITY;
ALTER TABLE metrics ENABLE ROW LEVEL SECURITY;
ALTER TABLE pull_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
