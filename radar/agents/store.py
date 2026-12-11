'''Persistent agent/task/DAG store.

Implements the radar/agents contract in COMMON.md. No caps on the
number of agents, tasks, or delegation depth. Times are ISO-8601 UTC
strings from radar.db.now(), IDs from radar.db.new_id().
'''
from __future__ import annotations
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from radar.db import dumps, loads, new_id, now, row_to_dict
TASK_STATUSES = {'pending', 'running', 'blocked', 'waiting_human', 'paused', 'done', 'failed', 'cancelled'}
AGENT_STATUSES = {'idle', 'running', 'paused', 'cancelled', 'done', 'failed'}
TERMINAL_TASK = {'done', 'failed', 'cancelled'}
_UNSET = object()
__all__ = ['create_agent', 'get_agent', 'list_agents', 'set_agent_status', 'create_task', 'get_task', 'list_tasks', 'add_dependency', 'ready_tasks', 'claim_task', 'complete_task', 'fail_task', 'block_task', 'unblock_ready', 'set_task_status', 'cancel_task', 'requeue_expired', 'save_checkpoint', 'load_checkpoint', 'send_message', 'inbox', 'add_artifact', 'list_artifacts', 'claim_path', 'release_path', 'record_usage', 'usage_summary', 'tree']
def _agent_row(row: sqlite3.Row) -> dict[str, Any]:
    d = row_to_dict(row, json_fields=('skills', 'meta'))
    if d.get('skills') is None:
        d['skills'] = []
    return d
def _task_row(row: sqlite3.Row) -> dict[str, Any]:
    d = row_to_dict(row, json_fields=('input', 'output'))
    if d.get('input') is None:
        d['input'] = {}
    return d
def _lease_until(lease_seconds: int) -> str:
    dt = datetime.now(timezone.utc) + timedelta(seconds=int(lease_seconds))
    return dt.isoformat().replace('+00:00', 'Z')
def create_agent(conn: sqlite3.Connection, role: str, skills: list[str] | None = None, model: str | None = None, parent_id: str | None = None, meta: dict | None = None) -> dict[str, Any]:
    aid = new_id('agent')
    ts = now()
    conn.execute('INSERT INTO agents (id, role, skills, model, parent_id, status, meta, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', (aid, role, dumps(list(skills or [])), model, parent_id, 'idle', dumps(meta) if meta is not None else None, ts, ts))
    conn.commit()
    return get_agent(conn, aid)  # type: ignore[return-value]
def get_agent(conn: sqlite3.Connection, agent_id: str) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM agents WHERE id = ?', (agent_id,)).fetchone()
    return None if row is None else _agent_row(row)
def list_agents(conn: sqlite3.Connection, status: str | None = None, parent_id: Any = _UNSET) -> list[dict[str, Any]]:
    sql = 'SELECT * FROM agents'
    args: list[Any] = []
    conds: list[str] = []
    if status is not None:
        conds.append('status = ?')
        args.append(status)
    if parent_id is not _UNSET:
        if parent_id is None:
            conds.append('parent_id IS NULL')
        else:
            conds.append('parent_id = ?')
            args.append(parent_id)
    if conds:
        sql += ' WHERE ' + ' AND '.join(conds)
    sql += ' ORDER BY created_at ASC'
    return [_agent_row(r) for r in conn.execute(sql, args).fetchall()]
def set_agent_status(conn: sqlite3.Connection, agent_id: str, status: str) -> dict[str, Any] | None:
    if status not in AGENT_STATUSES:
        raise ValueError('unknown agent status: ' + str(status))
    if status == 'cancelled':
        for task in list_tasks(conn, agent_id=agent_id):
            cancel_task(conn, task['id'])
    elif status == 'idle':
        conn.execute("UPDATE tasks SET status='pending',worker_id=NULL,lease_until=NULL WHERE agent_id=? AND status='paused'", (agent_id,))
    conn.execute('UPDATE agents SET status = ?, updated_at = ? WHERE id = ?', (status, now(), agent_id))
    conn.commit()
    return get_agent(conn, agent_id)
def create_task(conn: sqlite3.Connection, title: str, skill: str | None = None, input: dict | None = None, parent_task_id: str | None = None, agent_id: str | None = None, depends_on: Any = (), workflow_id: str | None = None, priority: int = 0) -> dict[str, Any]:
    tid = new_id('task')
    ts = now()
    deps = list(depends_on or ())
    for dep in deps:
        if get_task(conn, dep) is None:
            raise ValueError(f'unknown dependency {dep}')
    status = 'blocked' if deps else 'pending'
    conn.execute('INSERT INTO tasks (id, title, skill, input, output, error, status, priority, parent_task_id, agent_id, workflow_id, worker_id, lease_until, attempts, created_at, started_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (tid, title, skill, dumps(input or {}), None, None, status, int(priority), parent_task_id, agent_id, workflow_id, None, None, 0, ts, None, None))
    for dep in deps:
        conn.execute('INSERT OR IGNORE INTO task_deps (task_id, depends_on) VALUES (?, ?)', (tid, dep))
    conn.commit()
    return get_task(conn, tid)  # type: ignore[return-value]
def get_task(conn: sqlite3.Connection, task_id: str) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM tasks WHERE id = ?', (task_id,)).fetchone()
    return None if row is None else _task_row(row)
def list_tasks(conn: sqlite3.Connection, status: str | None = None, parent_task_id: Any = _UNSET, agent_id: str | None = None, workflow_id: str | None = None) -> list[dict[str, Any]]:
    sql = 'SELECT * FROM tasks'
    args: list[Any] = []
    conds: list[str] = []
    if status is not None:
        conds.append('status = ?')
        args.append(status)
    if parent_task_id is not _UNSET:
        if parent_task_id is None:
            conds.append('parent_task_id IS NULL')
        else:
            conds.append('parent_task_id = ?')
            args.append(parent_task_id)
    if agent_id is not None:
        conds.append('agent_id = ?')
        args.append(agent_id)
    if workflow_id is not None:
        conds.append('workflow_id = ?')
        args.append(workflow_id)
    if conds:
        sql += ' WHERE ' + ' AND '.join(conds)
    sql += ' ORDER BY priority DESC, created_at ASC'
    return [_task_row(r) for r in conn.execute(sql, args).fetchall()]
def _insert_edge(conn, task_id, dep_id):
    if get_task(conn, dep_id) is None:
        raise ValueError(f'unknown dependency {dep_id}')
    cycle = conn.execute(
        """WITH RECURSIVE reachable(id) AS (
               SELECT ? UNION SELECT d.depends_on FROM task_deps d JOIN reachable r ON d.task_id = r.id
           ) SELECT 1 FROM reachable WHERE id = ?""", (dep_id, task_id),
    ).fetchone()
    if cycle:
        raise ValueError('dependency cycle')
    conn.execute('INSERT OR IGNORE INTO task_deps (task_id, depends_on) VALUES (?, ?)', (task_id, dep_id))


def add_dependency(conn: sqlite3.Connection, task_id: str, depends_on_id: str) -> None:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        task = get_task(conn, task_id)
        if task is None or task['status'] not in ('pending', 'blocked'):
            raise ValueError('dependencies can only be added to queued tasks')
        _insert_edge(conn, task_id, depends_on_id)
        conn.execute("UPDATE tasks SET status='blocked' WHERE id=?", (task_id,))


def ready_tasks(conn: sqlite3.Connection, limit: int | None = None) -> list[dict[str, Any]]:
    sql = 'SELECT * FROM tasks t WHERE t.status = ? AND NOT EXISTS (SELECT 1 FROM task_deps d JOIN tasks dep ON dep.id = d.depends_on WHERE d.task_id = t.id AND dep.status != ?) ORDER BY t.priority DESC, t.created_at ASC'
    args: list[Any] = ['pending', 'done']
    if limit is not None:
        sql += ' LIMIT ?'
        args.append(int(limit))
    return [_task_row(r) for r in conn.execute(sql, args).fetchall()]
def claim_task(conn: sqlite3.Connection, task_id: str, worker_id: str, lease_seconds: int = 300) -> bool:
    with conn:
        cur = conn.execute(
            """UPDATE tasks SET status = 'running', worker_id = ?, lease_until = ?,
                   started_at = ?, attempts = attempts + 1
               WHERE id = ? AND status = 'pending'
                 AND NOT EXISTS (SELECT 1 FROM agents WHERE id = tasks.agent_id
                                 AND status IN ('paused', 'cancelled', 'done'))
                 AND NOT EXISTS (
                       SELECT 1 FROM task_deps d LEFT JOIN tasks dep ON dep.id = d.depends_on
                       WHERE d.task_id = tasks.id AND (dep.id IS NULL OR
                           (dep.status != 'done' AND
                            (tasks.attempts = 0 OR dep.status NOT IN ('cancelled', 'failed')))))""",
            (worker_id, _lease_until(lease_seconds), now(), task_id),
        )
    return cur.rowcount == 1


def renew_claim(conn, task_id, worker_id, lease_seconds):
    with conn:
        cur = conn.execute(
            "UPDATE tasks SET lease_until = ? WHERE id = ? AND status = 'running' AND worker_id = ?",
            (_lease_until(lease_seconds), task_id, worker_id),
        )
    return bool(cur.rowcount)


def owns_claim(conn, task_id, worker_id):
    return conn.execute(
        "SELECT 1 FROM tasks WHERE id = ? AND status = 'running' AND worker_id = ?",
        (task_id, worker_id),
    ).fetchone() is not None


def finish_claim(conn, task_id, worker_id, status, output=None, error=None, dependencies=()):
    """Publish an outcome and all deferred dependencies under the same claim."""
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        if not owns_claim(conn, task_id, worker_id):
            return False
        for dep in dependencies:
            _insert_edge(conn, task_id, dep)
        conn.execute(
            "UPDATE tasks SET status=?, output=?, error=?, lease_until=NULL, worker_id=NULL, "
            "finished_at=? WHERE id=?",
            (status, dumps(output), error, now() if status in TERMINAL_TASK else None, task_id),
        )
    unblock_ready(conn)
    return True


def complete_task(conn: sqlite3.Connection, task_id: str, output: Any) -> dict[str, Any] | None:
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    conn.execute('UPDATE tasks SET status = ?, output = ?, finished_at = ?, lease_until = NULL WHERE id = ? AND status != ?', ('done', dumps(output), now(), task_id, 'cancelled'))
    conn.commit()
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    unblock_ready(conn)
    return task
def fail_task(conn: sqlite3.Connection, task_id: str, error: Any) -> dict[str, Any] | None:
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    conn.execute('UPDATE tasks SET status = ?, error = ?, finished_at = ?, lease_until = NULL WHERE id = ? AND status != ?', ('failed', str(error), now(), task_id, 'cancelled'))
    conn.commit()
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    unblock_ready(conn)
    return task
def block_task(conn: sqlite3.Connection, task_id: str, waiting_on: list[str] | None = None) -> dict[str, Any] | None:
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    conn.execute('UPDATE tasks SET status = ? WHERE id = ? AND status != ?', ('blocked', task_id, 'cancelled'))
    conn.commit()
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    if waiting_on:
        save_checkpoint(conn, task_id, {'waiting_on': list(waiting_on)})
    return task
def unblock_ready(conn: sqlite3.Connection) -> int:
    cur = conn.execute("UPDATE tasks SET status = 'pending' WHERE status = 'blocked' AND NOT EXISTS (SELECT 1 FROM task_deps d JOIN tasks dep ON dep.id = d.depends_on WHERE d.task_id = tasks.id AND dep.status NOT IN ('done', 'failed', 'cancelled'))")
    conn.commit()
    return cur.rowcount
def set_task_status(conn: sqlite3.Connection, task_id: str, status: str) -> dict[str, Any] | None:
    if status not in TASK_STATUSES:
        raise ValueError('unknown task status: ' + str(status))
    task = get_task(conn, task_id)
    if task is not None and task['status'] == 'cancelled':
        return task
    if status in TERMINAL_TASK:
        conn.execute('UPDATE tasks SET status = ?, finished_at = ? WHERE id = ? AND status != ?', (status, now(), task_id, 'cancelled'))
    else:
        conn.execute('UPDATE tasks SET status = ? WHERE id = ? AND status != ?', (status, task_id, 'cancelled'))
    conn.commit()
    return get_task(conn, task_id)
def cancel_task(conn: sqlite3.Connection, task_id: str) -> int:
    count = 0
    seen: set[str] = set()
    queue: list[str] = [task_id]
    while queue:
        cur_id = queue.pop(0)
        if cur_id in seen:
            continue
        seen.add(cur_id)
        row = get_task(conn, cur_id)
        if row is None:
            continue
        children = [r['id'] for r in conn.execute('SELECT id FROM tasks WHERE parent_task_id = ?', (cur_id,)).fetchall()]
        queue.extend(children)
        if row['status'] not in TERMINAL_TASK:
            cur = conn.execute('UPDATE tasks SET status = ?, finished_at = ?, worker_id = NULL, lease_until = NULL WHERE id = ? AND status NOT IN (?, ?, ?)', ('cancelled', now(), cur_id, *sorted(TERMINAL_TASK)))
            count += cur.rowcount
    conn.commit()
    return count
def requeue_expired(conn: sqlite3.Connection) -> int:
    cur = conn.execute('UPDATE tasks SET status = ?, worker_id = NULL, lease_until = NULL WHERE status = ? AND lease_until IS NOT NULL AND lease_until < ?', ('pending', 'running', now()))
    conn.commit()
    return cur.rowcount
def save_checkpoint(conn: sqlite3.Connection, task_id: str, state: Any) -> None:
    conn.execute('INSERT OR REPLACE INTO checkpoints (task_id, state, updated_at) VALUES (?, ?, ?)', (task_id, dumps(state), now()))
    conn.commit()
def load_checkpoint(conn: sqlite3.Connection, task_id: str) -> Any:
    row = conn.execute('SELECT state FROM checkpoints WHERE task_id = ?', (task_id,)).fetchone()
    return None if row is None else loads(row['state'])
def send_message(conn: sqlite3.Connection, from_agent: str, to_agent: str, body: str, task_id: str | None = None) -> dict[str, Any]:
    mid = new_id('msg')
    ts = now()
    conn.execute('INSERT INTO agent_messages (id, from_agent, to_agent, task_id, body, created_at, read) VALUES (?, ?, ?, ?, ?, ?, ?)', (mid, from_agent, to_agent, task_id, body, ts, 0))
    conn.commit()
    return {'id': mid, 'from_agent': from_agent, 'to_agent': to_agent, 'task_id': task_id, 'body': body, 'created_at': ts, 'read': 0}
def inbox(conn: sqlite3.Connection, agent_id: str) -> list[dict[str, Any]]:
    rows = conn.execute('SELECT * FROM agent_messages WHERE to_agent = ? ORDER BY created_at ASC', (agent_id,)).fetchall()
    return [row_to_dict(r) for r in rows]
def add_artifact(conn: sqlite3.Connection, task_id: str, agent_id: str | None, kind: str, content: Any, path: str | None = None) -> dict[str, Any]:
    aid = new_id('artifact')
    ts = now()
    stored = content if isinstance(content, str) else dumps(content)
    conn.execute('INSERT INTO artifacts (id, task_id, agent_id, kind, path, content, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)', (aid, task_id, agent_id, kind, path, stored, ts))
    conn.commit()
    return {'id': aid, 'task_id': task_id, 'agent_id': agent_id, 'kind': kind, 'path': path, 'content': stored, 'created_at': ts}
def list_artifacts(conn: sqlite3.Connection, task_id: str | None = None) -> list[dict[str, Any]]:
    if task_id is None:
        rows = conn.execute('SELECT * FROM artifacts ORDER BY created_at ASC').fetchall()
    else:
        rows = conn.execute('SELECT * FROM artifacts WHERE task_id = ? ORDER BY created_at ASC', (task_id,)).fetchall()
    return [row_to_dict(r) for r in rows]
def claim_path(conn: sqlite3.Connection, path: str, agent_id: str) -> bool:
    # Canonical absolute paths are supplied by workspace tools. The store also
    # supports relative artifact paths for existing callers. Check ancestors as
    # well as exact matches, under the same write lock as claim insertion.
    from pathlib import PurePath
    target = PurePath(path)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        for row in conn.execute('SELECT path,agent_id FROM path_claims').fetchall():
            existing = PurePath(row['path'])
            if existing == target:
                return row['agent_id'] == agent_id
            if row['agent_id'] != agent_id and (target in existing.parents or existing in target.parents):
                return False
        conn.execute('INSERT INTO path_claims (path, agent_id, claimed_at) VALUES (?, ?, ?)', (path, agent_id, now()))
        return True
def release_path(conn: sqlite3.Connection, path: str, agent_id: str) -> bool:
    cur = conn.execute('DELETE FROM path_claims WHERE path = ? AND agent_id = ?', (path, agent_id))
    conn.commit()
    return cur.rowcount > 0
def record_usage(conn: sqlite3.Connection, agent_id: str, task_id: str | None, tokens_in: int, tokens_out: int, cost: float = 0.0, duration_ms: int = 0, tool: str | None = None) -> dict[str, Any]:
    uid = new_id('usage')
    ts = now()
    conn.execute('INSERT INTO agent_usage (id, agent_id, task_id, tokens_in, tokens_out, cost, duration_ms, tool, at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', (uid, agent_id, task_id, int(tokens_in), int(tokens_out), float(cost), int(duration_ms), tool, ts))
    conn.commit()
    return {'id': uid, 'agent_id': agent_id, 'task_id': task_id, 'tokens_in': int(tokens_in), 'tokens_out': int(tokens_out), 'cost': float(cost), 'duration_ms': int(duration_ms), 'tool': tool, 'at': ts}
def usage_summary(conn: sqlite3.Connection, agent_id: str | None = None) -> dict[str, Any]:
    if agent_id is None:
        row = conn.execute('SELECT COALESCE(SUM(tokens_in), 0) AS tokens_in, COALESCE(SUM(tokens_out), 0) AS tokens_out, COALESCE(SUM(cost), 0.0) AS cost, COALESCE(SUM(duration_ms), 0) AS duration_ms, COUNT(*) AS calls FROM agent_usage').fetchone()
    else:
        row = conn.execute('SELECT COALESCE(SUM(tokens_in), 0) AS tokens_in, COALESCE(SUM(tokens_out), 0) AS tokens_out, COALESCE(SUM(cost), 0.0) AS cost, COALESCE(SUM(duration_ms), 0) AS duration_ms, COUNT(*) AS calls FROM agent_usage WHERE agent_id = ?', (agent_id,)).fetchone()
    d = row_to_dict(row)
    d['agent_id'] = agent_id
    return d
def tree(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    agents = list_agents(conn)
    tasks = list_tasks(conn)
    by_agent: dict[str | None, list[dict[str, Any]]] = {}
    for t in tasks:
        by_agent.setdefault(t.get('agent_id'), []).append(t)
    nodes: dict[str, dict[str, Any]] = {}
    for a in agents:
        node = dict(a)
        node['children'] = []
        node['tasks'] = by_agent.get(a['id'], [])
        nodes[a['id']] = node
    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        parent = node.get('parent_id')
        if parent and parent in nodes:
            nodes[parent]['children'].append(node)
        else:
            roots.append(node)
    return roots
