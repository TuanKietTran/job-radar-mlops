'''HTTP API for agents and tasks.'''
from __future__ import annotations
import sqlite3
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from radar.agents import store
from radar.audit import record as record_audit
from radar.db import get_conn
router = APIRouter(prefix='/api/agents', tags=['agents'])
tasks_router = APIRouter(prefix='/api/tasks', tags=['tasks'])
class AgentCreate(BaseModel):
    role: str
    skills: list[str] = Field(default_factory=list)
    model: str | None = None
    parent_id: str | None = None
    meta: dict | None = None
class TaskCreate(BaseModel):
    title: str
    skill: str | None = None
    input: dict = Field(default_factory=dict)
    parent_task_id: str | None = None
    agent_id: str | None = None
    depends_on: list[str] = Field(default_factory=list)
    workflow_id: str | None = None
    priority: int = 0
class RuntimeTick(BaseModel):
    rounds: int = 1
class AgentSpawn(BaseModel):
    role: str
    skills: list[str] = Field(default_factory=list)
    model: str | None = None
    meta: dict | None = None
class TaskDelegate(BaseModel):
    title: str
    skill: str | None = None
    input: dict = Field(default_factory=dict)
    agent_id: str | None = None
    depends_on: list[str] = Field(default_factory=list)
class TaskRun(BaseModel):
    title: str
    skill: str | None = None
    input: dict = Field(default_factory=dict)
    role: str | None = None
    model: str | None = None
    priority: int = 0
    meta: dict | None = None
class AgentUpdate(BaseModel):
    skills: list[str] | None = None
    model: str | None = None
    meta: dict | None = None
class ToolReconcile(BaseModel):
    result: dict
    succeeded: bool = True
def _runtime(conn: sqlite3.Connection):
    try:
        from radar.agents.runtime import Runtime
    except ImportError as exc:
        raise HTTPException(status_code=503, detail='agent runtime unavailable: ' + str(exc)) from exc
    try:
        return Runtime(conn=conn)
    except (AttributeError, TypeError) as exc:
        raise HTTPException(status_code=503, detail='agent runtime unavailable: ' + str(exc)) from exc
@router.get('')
def list_agents(status: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    return store.list_agents(conn, status=status)
@router.post('', status_code=201)
def create_agent(body: AgentCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return store.create_agent(conn, body.role, skills=body.skills, model=body.model, parent_id=body.parent_id, meta=body.meta)
@router.get('/tree')
def agent_tree(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    return store.tree(conn)
@router.get('/usage')
def agent_usage(agent_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return store.usage_summary(conn, agent_id=agent_id)
@router.get('/runtime')
def runtime_status(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    rt = _runtime(conn)
    status = rt.status(conn)
    result = dict(status) if isinstance(status, dict) else {'status': status}
    from radar.agents.skills import list_skills
    result['skills'] = list_skills()
    return result
@router.get('/tools')
def tools(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    from radar.agents.tools import _TOOLS
    return [{'name': t.name, 'description': t.description, 'capability': t.capability,
             'parameters': t.parameters, 'replay_safe': t.replay_safe} for t in _TOOLS.values()]
@router.patch('/{agent_id}')
def update_agent(agent_id: str, body: AgentUpdate, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    agent = store.get_agent(conn, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail='agent not found')
    from radar.db import dumps, now
    updates = body.model_dump(exclude_unset=True)
    for key, value in updates.items():
        if key == 'meta':
            from radar.agents.tools import capabilities
            try:
                capabilities({'meta': value})
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        conn.execute('UPDATE agents SET ' + key + '=?,updated_at=? WHERE id=?',
                     (dumps(value) if key in ('skills', 'meta') else value, now(), agent_id))
    conn.commit()
    record_audit(conn, 'owner', 'agent.updated', agent_id, {'fields': list(updates)})
    return store.get_agent(conn, agent_id)
@router.post('/runtime/tick')
def runtime_tick(body: RuntimeTick, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    rt = _runtime(conn)
    executed = 0
    for _ in range(body.rounds if body.rounds > 0 else 0):
        executed += rt.run_once(conn)
    return {'executed': executed}
@router.get('/{agent_id}')
def get_agent(agent_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    agent = store.get_agent(conn, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail='agent not found')
    return agent
@router.post('/{agent_id}/pause')
def pause_agent(agent_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    agent = store.set_agent_status(conn, agent_id, 'paused')
    if agent is None:
        raise HTTPException(status_code=404, detail='agent not found')
    return agent
@router.post('/{agent_id}/resume')
def resume_agent(agent_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    agent = store.set_agent_status(conn, agent_id, 'idle')
    if agent is None:
        raise HTTPException(status_code=404, detail='agent not found')
    return agent
@router.post('/{agent_id}/cancel')
def cancel_agent(agent_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    agent = store.set_agent_status(conn, agent_id, 'cancelled')
    if agent is None:
        raise HTTPException(status_code=404, detail='agent not found')
    return agent
@router.post('/{agent_id}/spawn', status_code=201)
def spawn_agent(agent_id: str, body: AgentSpawn, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    if store.get_agent(conn, agent_id) is None:
        raise HTTPException(status_code=404, detail='agent not found')
    child = store.create_agent(conn, body.role, skills=body.skills, model=body.model, parent_id=agent_id, meta=body.meta)
    record_audit(conn, 'api', 'agent.spawn', child['id'], {'parent_id': agent_id, 'role': body.role})
    return child
@router.get('/{agent_id}/messages')
def agent_messages(agent_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    if store.get_agent(conn, agent_id) is None:
        raise HTTPException(status_code=404, detail='agent not found')
    return store.inbox(conn, agent_id)
@tasks_router.get('')
def list_tasks(status: str | None = None, workflow_id: str | None = None, agent_id: str | None = None, parent_task_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    kwargs: dict[str, Any] = {}
    if parent_task_id is not None:
        kwargs['parent_task_id'] = parent_task_id
    return store.list_tasks(conn, status=status, workflow_id=workflow_id, agent_id=agent_id, **kwargs)
@tasks_router.post('', status_code=201)
def create_task(body: TaskCreate, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return store.create_task(conn, body.title, skill=body.skill, input=body.input, parent_task_id=body.parent_task_id, agent_id=body.agent_id, depends_on=body.depends_on, workflow_id=body.workflow_id, priority=body.priority)
@tasks_router.get('/graph')
def task_graph(workflow_id: str | None = None, root: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    tasks = store.list_tasks(conn, workflow_id=workflow_id)
    by_id = {t['id']: t for t in tasks}
    ids = set(by_id)
    if root is not None:
        keep = set()
        stack = [root]
        while stack:
            current = stack.pop()
            if current in keep or current not in by_id:
                continue
            keep.add(current)
            for t in tasks:
                if t.get('parent_task_id') == current:
                    stack.append(t['id'])
        ids = keep
    nodes = [dict(by_id[tid]) for tid in by_id if tid in ids]
    edges: list[dict[str, Any]] = []
    for task in nodes:
        task_id = task['id']
        deps = [r['depends_on'] for r in conn.execute('SELECT depends_on FROM task_deps WHERE task_id = ?', (task_id,)).fetchall()]
        for dep in deps:
            if dep in ids:
                edges.append({'from': dep, 'to': task_id, 'kind': 'depends_on'})
        parent = task.get('parent_task_id')
        if parent is not None and parent in ids:
            edges.append({'from': parent, 'to': task_id, 'kind': 'parent'})
    return {'nodes': nodes, 'edges': edges}
@tasks_router.post('/run', status_code=201)
def run_task(body: TaskRun, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    rt = _runtime(conn)
    return rt.submit(conn, body.title, body.skill, input=body.input, role=body.role, model=body.model, priority=body.priority, meta=body.meta)
@tasks_router.get('/{task_id}')
def get_task(task_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    task = store.get_task(conn, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail='task not found')
    deps = [r['depends_on'] for r in conn.execute('SELECT depends_on FROM task_deps WHERE task_id = ?', (task_id,)).fetchall()]
    result = dict(task)
    result['depends_on'] = deps
    result['deps'] = deps
    result['children'] = [r['id'] for r in conn.execute('SELECT id FROM tasks WHERE parent_task_id = ?', (task_id,)).fetchall()]
    result['checkpoint'] = store.load_checkpoint(conn, task_id)
    result['artifacts'] = store.list_artifacts(conn, task_id=task_id)
    from radar.db import row_to_dict
    result['tool_calls'] = [row_to_dict(row, ('arguments', 'result')) for row in conn.execute(
        'SELECT * FROM agent_tool_calls WHERE task_id=? ORDER BY started_at', (task_id,)).fetchall()]
    return result
@tasks_router.post('/{task_id}/resume')
def resume_task(task_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    task = store.get_task(conn, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail='task not found')
    if task['status'] not in ('paused', 'waiting_human', 'failed'):
        raise HTTPException(status_code=409, detail='only paused, failed, or waiting tasks can resume')
    conn.execute("UPDATE tasks SET status='pending',worker_id=NULL,lease_until=NULL,error=NULL,finished_at=NULL WHERE id=?", (task_id,))
    conn.commit()
    record_audit(conn, 'owner', 'task.resumed', task_id)
    return store.get_task(conn, task_id)
@tasks_router.post('/{task_id}/tools/{call_id}/reconcile')
def reconcile_tool(task_id: str, call_id: str, body: ToolReconcile, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    task = store.get_task(conn, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail='task not found')
    if task['status'] not in ('failed', 'paused', 'waiting_human'):
        raise HTTPException(status_code=409, detail='stop the task before reconciling a command')
    from radar.db import dumps, now
    cursor = conn.execute("UPDATE agent_tool_calls SET status=?,result=?,finished_at=? WHERE task_id=? AND call_id=? AND status='running'",
                          ('done' if body.succeeded else 'failed', dumps(body.result), now(), task_id, call_id))
    conn.commit()
    if not cursor.rowcount:
        raise HTTPException(status_code=409, detail='no uncertain tool call to reconcile')
    record_audit(conn, 'owner', 'tool.reconciled', task_id, {'call_id': call_id, 'succeeded': body.succeeded})
    return {'task_id': task_id, 'call_id': call_id, 'status': 'done' if body.succeeded else 'failed'}
@tasks_router.post('/{task_id}/delegate', status_code=201)
def delegate_task(task_id: str, body: TaskDelegate, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    parent = store.get_task(conn, task_id)
    if parent is None:
        raise HTTPException(status_code=404, detail='task not found')
    return store.create_task(conn, body.title, skill=body.skill, input=body.input, parent_task_id=task_id, agent_id=body.agent_id, depends_on=body.depends_on, workflow_id=parent.get('workflow_id'))
@tasks_router.post('/{task_id}/cancel')
def cancel_task(task_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    if store.get_task(conn, task_id) is None:
        raise HTTPException(status_code=404, detail='task not found')
    count = store.cancel_task(conn, task_id)
    return {'id': task_id, 'cancelled': count}
