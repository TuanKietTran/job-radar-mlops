CREATE TABLE IF NOT EXISTS policy (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  mode TEXT NOT NULL DEFAULT 'DISCOVER_ONLY',
  config TEXT NOT NULL DEFAULT '{}',
  owner_confirmed INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pauses (
  scope TEXT PRIMARY KEY,
  paused_at TEXT NOT NULL,
  reason TEXT
);

INSERT OR IGNORE INTO policy (id, mode, config, owner_confirmed, updated_at)
VALUES (1, 'DISCOVER_ONLY', '{}', 0, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'));
