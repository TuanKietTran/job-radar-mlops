CREATE TABLE IF NOT EXISTS credentials (
  id TEXT PRIMARY KEY, platform TEXT NOT NULL, kind TEXT NOT NULL, label TEXT, account_hint TEXT,
  secret_enc TEXT NOT NULL, fingerprint TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_used_at TEXT, last_verified_at TEXT,
  last_verify_status TEXT, last_verify_detail TEXT, expires_at TEXT);
CREATE INDEX IF NOT EXISTS idx_credentials_platform ON credentials(platform, enabled);
