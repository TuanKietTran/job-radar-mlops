CREATE TABLE IF NOT EXISTS matches (
  opportunity_id TEXT PRIMARY KEY,
  score REAL NOT NULL,
  result TEXT NOT NULL,
  scored_at TEXT NOT NULL
);
