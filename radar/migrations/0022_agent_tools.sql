CREATE TABLE IF NOT EXISTS agent_tool_calls (
  task_id TEXT NOT NULL,
  call_id TEXT NOT NULL,
  tool TEXT NOT NULL,
  arguments TEXT NOT NULL,
  status TEXT NOT NULL,
  result TEXT,
  error TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  PRIMARY KEY (task_id, call_id)
);
CREATE TABLE IF NOT EXISTS agent_memory (
  agent_id TEXT NOT NULL,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (agent_id, key)
);
CREATE INDEX IF NOT EXISTS idx_tool_calls_status ON agent_tool_calls(status);
