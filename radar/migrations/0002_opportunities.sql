CREATE TABLE IF NOT EXISTS opportunities (
  id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  external_id TEXT NOT NULL,
  canonical_url TEXT,
  title TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',
  organization TEXT NOT NULL DEFAULT '',
  budget_min REAL,
  budget_max REAL,
  currency TEXT,
  requirements TEXT NOT NULL DEFAULT '[]',
  deliverables TEXT NOT NULL DEFAULT '[]',
  skills TEXT NOT NULL DEFAULT '[]',
  deadline TEXT,
  eligibility TEXT,
  location TEXT,
  remote INTEGER NOT NULL DEFAULT 0,
  category TEXT,
  published_at TEXT,
  discovered_at TEXT NOT NULL,
  extraction_confidence REAL NOT NULL DEFAULT 0,
  raw_evidence TEXT NOT NULL DEFAULT '{}',
  fingerprint TEXT NOT NULL,
  duplicate_of TEXT,
  status TEXT NOT NULL DEFAULT 'new',
  updated_at TEXT NOT NULL,
  UNIQUE (source, external_id)
);

CREATE INDEX IF NOT EXISTS idx_opportunities_canonical_url ON opportunities (canonical_url);
CREATE INDEX IF NOT EXISTS idx_opportunities_fingerprint ON opportunities (fingerprint);
CREATE INDEX IF NOT EXISTS idx_opportunities_status ON opportunities (status);
CREATE INDEX IF NOT EXISTS idx_opportunities_duplicate_of ON opportunities (duplicate_of);
