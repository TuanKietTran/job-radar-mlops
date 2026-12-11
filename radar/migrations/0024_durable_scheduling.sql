-- 0024_durable_scheduling.sql
-- Durable scheduling: persist due times, recover pending / expired-running after restart.
-- Scheduler queries (not this migration) must exclude paused and waiting_human,
-- exclude ambiguous real submissions, and honour the global pause before network actions.
-- Engine run owns leases; this migration only adds durable state, it changes no rows.

ALTER TABLE workflows ADD COLUMN due_at TEXT;

CREATE TABLE IF NOT EXISTS scheduler_recovery (
  workflow_id TEXT PRIMARY KEY REFERENCES workflows(id),
  recovered_at TEXT NOT NULL,
  from_status TEXT NOT NULL,
  reason TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workflows_due_at ON workflows(due_at);
CREATE INDEX IF NOT EXISTS idx_workflows_lease_until ON workflows(lease_until);
CREATE INDEX IF NOT EXISTS idx_workflows_status_due ON workflows(status, due_at);
