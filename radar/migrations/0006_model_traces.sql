CREATE TABLE IF NOT EXISTS model_traces (
    id TEXT PRIMARY KEY,
    at TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt_id TEXT,
    prompt_version TEXT,
    agent_id TEXT,
    task_id TEXT,
    request TEXT,
    response TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost REAL NOT NULL DEFAULT 0.0,
    latency_ms INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    error TEXT
);

CREATE INDEX IF NOT EXISTS idx_model_traces_at ON model_traces(at);
CREATE INDEX IF NOT EXISTS idx_model_traces_provider ON model_traces(provider);
