CREATE TABLE IF NOT EXISTS sources (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 kind TEXT NOT NULL,
 config TEXT NOT NULL DEFAULT '{}',
 enabled INTEGER NOT NULL DEFAULT 1,
 schedule_minutes INTEGER NOT NULL DEFAULT 60,
 last_run_at TEXT,
 last_status TEXT,
 last_error TEXT,
 items_seen INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sources_kind ON sources(kind);
CREATE INDEX IF NOT EXISTS idx_sources_enabled ON sources(enabled);
