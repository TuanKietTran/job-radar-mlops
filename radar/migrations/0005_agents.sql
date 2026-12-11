CREATE TABLE IF NOT EXISTS agents (
  id TEXT PRIMARY KEY,
  role TEXT NOT NULL,
  skills TEXT,
  model TEXT,
  parent_id TEXT,
  status TEXT NOT NULL DEFAULT 'idle',
  meta TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  skill TEXT,
  input TEXT,
  output TEXT,
  error TEXT,
  status TEXT NOT NULL DEFAULT 'pending',
  priority INTEGER NOT NULL DEFAULT 0,
  parent_task_id TEXT,
  agent_id TEXT,
  workflow_id TEXT,
  worker_id TEXT,
  lease_until TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  created_at TEXT,
  started_at TEXT,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS task_deps (
  task_id TEXT NOT NULL,
  depends_on TEXT NOT NULL,
  PRIMARY KEY (task_id, depends_on)
);
CREATE TABLE IF NOT EXISTS checkpoints (
  task_id TEXT PRIMARY KEY,
  state TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_messages (
  id TEXT PRIMARY KEY,
  from_agent TEXT,
  to_agent TEXT,
  task_id TEXT,
  body TEXT,
  created_at TEXT,
  read INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS artifacts (
  id TEXT PRIMARY KEY,
  task_id TEXT,
  agent_id TEXT,
  kind TEXT,
  path TEXT,
  content TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS path_claims (
  path TEXT PRIMARY KEY,
  agent_id TEXT,
  claimed_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_usage (
  id TEXT PRIMARY KEY,
  agent_id TEXT,
  task_id TEXT,
  tokens_in INTEGER NOT NULL DEFAULT 0,
  tokens_out INTEGER NOT NULL DEFAULT 0,
  cost REAL NOT NULL DEFAULT 0.0,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  tool TEXT,
  at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_parent ON tasks(parent_task_id);
CREATE INDEX IF NOT EXISTS idx_tasks_agent ON tasks(agent_id);
CREATE INDEX IF NOT EXISTS idx_agents_parent ON agents(parent_id);
CREATE INDEX IF NOT EXISTS idx_messages_to ON agent_messages(to_agent);
