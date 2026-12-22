-- 0026_agent_sessions.sql
-- Long-lived radar-agent chat sessions (radar/gateway/agent_service.py).
CREATE TABLE IF NOT EXISTS agent_sessions (
    id TEXT PRIMARY KEY,
    title TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
-- agent_messages already exists (0005, inter-agent mail); session chat uses its own table.
CREATE TABLE IF NOT EXISTS agent_session_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES agent_sessions(id),
    role TEXT NOT NULL,
    content TEXT,
    tool_name TEXT,
    tool_calls TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_agent_session_messages_session
    ON agent_session_messages(session_id, created_at);
