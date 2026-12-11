CREATE TABLE IF NOT EXISTS submissions (
  id TEXT PRIMARY KEY,
  opportunity_id TEXT NOT NULL,
  proposal_id TEXT,
  adapter TEXT NOT NULL DEFAULT 'mock',
  idempotency_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'awaiting_approval', 'approved', 'running', 'challenge', 'submitted', 'failed', 'cancelled')),
  attempts INTEGER NOT NULL DEFAULT 0,
  receipt TEXT,
  screenshot_path TEXT,
  outcome TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_submissions_opportunity ON submissions(opportunity_id);
CREATE INDEX IF NOT EXISTS idx_submissions_status ON submissions(status);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY,
  subject_type TEXT NOT NULL,
  subject_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
  reason TEXT,
  requested_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_approvals_subject ON approvals(subject_type, subject_id);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);
CREATE TABLE IF NOT EXISTS challenges (
  id TEXT PRIMARY KEY,
  submission_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
  checkpoint TEXT,
  created_at TEXT NOT NULL,
  resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_challenges_submission ON challenges(submission_id);
CREATE INDEX IF NOT EXISTS idx_challenges_status ON challenges(status);
