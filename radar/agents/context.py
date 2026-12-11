'''Per-task context handed to agent skills.

Wraps the store, audit and gateway calls a skill needs so skills stay
free of SQL and provider details. The runtime constructs one
TaskContext per claimed task.
'''
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from radar import audit
from radar.agents import store

if TYPE_CHECKING:
    from radar.gateway.base import Completion

DEFER_KEY = '__defer__'


class TaskPaused(RuntimeError):
    pass

__all__ = ['DEFER_KEY', 'is_defer', 'defer_ids', 'TaskContext']


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def is_defer(output: Any) -> bool:
    '''True when a skill result asks the runtime to wait on tasks.'''
    return isinstance(output, dict) and DEFER_KEY in output


def defer_ids(output: Any) -> list[str]:
    '''Task ids a defer result waits on, or an empty list.'''
    if not is_defer(output):
        return []
    return list(output[DEFER_KEY] or [])


class _BatchWrites:
    """Store adapter for writes committed by the outer delegation transaction."""

    def __init__(self, connection):
        self.execute = connection.execute

    def commit(self):
        pass


class _AgentGateway:
    '''Facade over the injected gateway for one task agent.

    Delegates every attribute to the wrapped gateway, except complete()
    and stream(), which enforce cancellation, inject the stored agent
    model (agent model, else route by the agent role), and fill
    conn/agent_id/task_id when the caller did not pass them. Explicit
    kwargs always win. No usage accounting here; ctx.llm owns that.
    '''

    def __init__(self, gateway, ctx):
        object.__setattr__(self, '_wrapped', gateway)
        object.__setattr__(self, '_ctx', ctx)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, '_wrapped'), name)

    def _prepare(self, kwargs):
        ctx = object.__getattribute__(self, '_ctx')
        wrapped = object.__getattribute__(self, '_wrapped')
        ctx.ensure_active()
        if not kwargs.get('model'):
            model = None
            agent = getattr(ctx, 'agent', None)
            if isinstance(agent, dict):
                candidate = agent.get('model')
                if isinstance(candidate, str) and candidate:
                    model = candidate
            if not model and 'role' not in kwargs:
                try:
                    from radar.gateway.base import route
                    role = agent.get('role') if isinstance(agent, dict) else 'default'
                    candidate = route(role or 'default', ctx.conn, getattr(wrapped, 'settings', None))
                    if isinstance(candidate, str) and candidate:
                        model = candidate
                except Exception:
                    model = None
            if model:
                kwargs['model'] = model
            else:
                kwargs.pop('model', None)
        if not kwargs.get('conn'):
            kwargs['conn'] = ctx.conn
        if not kwargs.get('agent_id') and ctx.agent_id is not None:
            kwargs['agent_id'] = ctx.agent_id
        if not kwargs.get('task_id') and ctx.task_id is not None:
            kwargs['task_id'] = ctx.task_id
        return kwargs

    def complete(self, messages, **kwargs):
        wrapped = object.__getattribute__(self, '_wrapped')
        return wrapped.complete(messages, **self._prepare(kwargs))

    def stream(self, messages, **kwargs):
        wrapped = object.__getattribute__(self, '_wrapped')
        return wrapped.stream(messages, **self._prepare(kwargs))


class TaskContext:
    '''State and helpers for one running task.'''

    def __init__(self, conn: sqlite3.Connection, task: dict, agent: dict | None, *, worker_id: str | None = None, gateway: Any = None) -> None:
        self.conn = conn
        self.task = task
        self.task_id = task.get('id')
        self.agent = agent
        self.agent_id = agent.get('id') if agent else None
        self.worker_id = worker_id
        self.input = task.get('input') or {}
        self.workflow_id = task.get('workflow_id')
        self._gateway = gateway
        self._gateway_facade = None
        self._started = time.monotonic()

    def ensure_active(self) -> None:
        """Cooperative cancellation/lease fencing at every model/tool boundary."""
        task = store.get_task(self.conn, self.task_id)
        if task is None or task.get('status') == 'cancelled':
            raise RuntimeError('task cancelled or removed')
        if self.worker_id and not store.owns_claim(self.conn, self.task_id, self.worker_id):
            raise RuntimeError('task claim lost')
        agent = store.get_agent(self.conn, self.agent_id) if self.agent_id else None
        if agent is not None:
            self.agent = agent
        if agent and agent.get('status') == 'cancelled':
            raise RuntimeError('agent cancelled')
        if task.get('status') == 'paused' or (agent and agent.get('status') == 'paused'):
            raise TaskPaused('agent or task paused')
        from radar.agents.execution_policy import ExecutionPolicy
        policy = ExecutionPolicy.from_env()
        row = self.conn.execute(
            'SELECT COALESCE(SUM(tokens_in+tokens_out),0), COALESCE(SUM(cost),0), '
            "COALESCE(SUM(CASE WHEN tool LIKE 'skill:%' THEN duration_ms ELSE 0 END),0) "
            'FROM agent_usage WHERE task_id=?', (self.task_id,)).fetchone()
        if policy.max_task_tokens is not None and row[0] >= policy.max_task_tokens:
            raise RuntimeError('RADAR_AGENT_MAX_TASK_TOKENS budget reached')
        if policy.max_task_cost is not None and row[1] >= policy.max_task_cost:
            raise RuntimeError('RADAR_AGENT_MAX_TASK_COST budget reached')
        if policy.max_task_seconds is not None and row[2] / 1000 + time.monotonic() - self._started >= policy.max_task_seconds:
            raise RuntimeError('RADAR_AGENT_MAX_TASK_SECONDS budget reached')

    @property
    def state(self) -> Any:
        return store.load_checkpoint(self.conn, self.task_id)

    def checkpoint(self, state: dict) -> None:
        self.ensure_active()
        store.save_checkpoint(self.conn, self.task_id, state)

    @property
    def gateway(self) -> Any:
        '''The injected gateway, wrapped so complete() uses this agent model.'''
        if self._gateway is None:
            from radar.gateway.base import get_gateway
            self._gateway = get_gateway()
        if self._gateway_facade is None:
            self._gateway_facade = _AgentGateway(self._gateway, self)
        return self._gateway_facade

    def llm(self, messages: list, **kwargs: Any) -> Completion:
        self.ensure_active()
        gateway = self.gateway
        model = kwargs.pop('model', None)
        if model is None and self.agent is not None:
            model = self.agent.get('model')
        if model is None:
            try:
                from radar.gateway.base import route
                role = self.agent.get('role') if self.agent else 'default'
                model = route(role, self.conn, getattr(gateway, 'settings', None))
            except Exception:
                model = None
        completion = gateway.complete(
            messages, model=model, conn=self.conn,
            agent_id=self.agent_id, task_id=self.task_id, **kwargs)
        usage = getattr(completion, 'usage', None) or {}
        store.record_usage(
            self.conn, self.agent_id or 'runtime', self.task_id,
            _as_int(usage.get('prompt_tokens')),
            _as_int(usage.get('completion_tokens')),
            cost=getattr(completion, 'cost', None) or 0.0,
            duration_ms=_as_int(getattr(completion, 'latency_ms', None)),
            tool='llm')
        return completion

    @contextmanager
    def delegation_batch(self):
        """Publish new specialists, tasks, and their recovery checkpoint together."""
        connection = self.conn
        with connection:
            connection.execute('BEGIN IMMEDIATE')
            self.ensure_active()
            self.conn = _BatchWrites(connection)
            try:
                yield
            finally:
                self.conn = connection

    def spawn(self, role: str, skills: list[str] | None = None, model: str | None = None, meta: dict | None = None) -> dict:
        self.ensure_active()
        from radar.agents.tools import capabilities
        inherited = dict((self.agent or {}).get('meta') or {})
        supplied = dict(meta or {})
        parent_grants = capabilities(self.agent)
        child_grants = capabilities({'meta': supplied}) if 'tool_capabilities' in supplied else parent_grants
        if not child_grants.issubset(parent_grants):
            raise PermissionError('a specialist cannot expand its parent tool capabilities')
        inherited.update(supplied)
        inherited['tool_capabilities'] = sorted(child_grants)
        agent = store.create_agent(
            self.conn, role, skills=skills, model=model,
            parent_id=self.agent_id, meta=inherited)
        audit.record(
            self.conn, actor=self.agent_id or 'runtime',
            action='agent.spawn', subject=agent['id'])
        return agent

    def delegate(self, title: str, skill: str, input: dict | None = None, *, agent_id: str | None = None, depends_on: Any = (), priority: int = 0) -> str:
        self.ensure_active()
        task = store.create_task(
            self.conn, title, skill=skill, input=input,
            parent_task_id=self.task_id, agent_id=agent_id,
            depends_on=depends_on, workflow_id=self.workflow_id,
            priority=priority)
        return task['id']

    def results(self, task_ids: list[str]) -> list:
        out: list = []
        for task_id in task_ids:
            task = store.get_task(self.conn, task_id)
            if task is None:
                out.append(None)
            elif task.get('status') == 'done':
                out.append(task.get('output'))
            elif task.get('status') in ('failed', 'cancelled'):
                out.append({'status': task.get('status'), 'error': task.get('error')})
            else:
                out.append(None)
        return out

    def defer(self, task_ids: list[str]) -> dict:
        return {DEFER_KEY: list(task_ids)}

    def send(self, to_agent: str, body: str) -> dict:
        self.ensure_active()
        return store.send_message(
            self.conn, self.agent_id or 'runtime', to_agent, body,
            task_id=self.task_id)

    def inbox(self) -> list[dict]:
        if self.agent_id is None:
            return []
        return store.inbox(self.conn, self.agent_id)

    def artifact(self, kind: str, content: Any, path: str | None = None) -> dict:
        self.ensure_active()
        return store.add_artifact(
            self.conn, self.task_id, self.agent_id, kind, content, path=path)

    def claim_path(self, path: str) -> bool:
        if self.agent_id is None:
            return False
        return store.claim_path(self.conn, path, self.agent_id)

    def release_path(self, path: str) -> bool:
        if self.agent_id is None:
            return False
        return store.release_path(self.conn, path, self.agent_id)

    def cancelled(self) -> bool:
        task = store.get_task(self.conn, self.task_id)
        return task is not None and task.get('status') == 'cancelled'
