-- Keep approvals bound to reviewed content and preserve ambiguous dispatches.
ALTER TABLE submissions ADD COLUMN review_snapshot TEXT;
ALTER TABLE submissions ADD COLUMN checkpoint TEXT;
ALTER TABLE submissions ADD COLUMN dispatch_token TEXT;
ALTER TABLE submissions ADD COLUMN requires_reconciliation INTEGER NOT NULL DEFAULT 0;
ALTER TABLE submissions ADD COLUMN completed_at TEXT;
ALTER TABLE submissions ADD COLUMN workflow_id TEXT;

-- Workflows, like tasks, may be driven by several workers without double runs.
ALTER TABLE workflows ADD COLUMN worker_id TEXT;
ALTER TABLE workflows ADD COLUMN lease_until TEXT;
