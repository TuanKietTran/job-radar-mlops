'''Dynamic multi-agent runtime for Project Radar.

Claims ready tasks from the store, runs each task's skill through a
TaskContext, and records the outcome: done, blocked (defer), or failed.
No caps on agent count, depth, roster or subtask count; concurrency
comes only from settings.workers.
'''
from __future__ import annotations

import logging
import os
import socket
import threading
import time
import uuid
from contextlib import contextmanager

from radar import audit
from radar.agents import store
from radar.agents.context import DEFER_KEY, TaskContext, TaskPaused, defer_ids, is_defer
from radar.agents.skills import get_skill, list_skills, skill
from radar.config import load_settings
from radar.db import connect, migrate
import radar.agents.engineering  # registers the owned model/tool execution skill
from radar.agents.tools import ToolUncertain

try:
    import radar.agents.domain_skills  # noqa: F401
except Exception:
    pass

try:
    import radar.workflows.skills  # noqa: F401
except Exception:
    pass

__all__ = ['Runtime', 'skill', 'get_skill', 'list_skills', 'DEFER_KEY']


class Runtime:
    '''Runs agent tasks from the store, on threads or one shot.'''

    def __init__(self, db_path=None, workers: int | None = None, *, lease_seconds: int = 300, poll_interval: float = 0.5, gateway=None, conn=None):
        settings = load_settings()
        self.db_path = db_path or settings.db_path
        self.workers = workers if workers is not None else settings.workers
        if self.workers <= 0:
            raise ValueError('workers must be positive')
        if lease_seconds <= 0:
            raise ValueError('lease_seconds must be positive')
        self.lease_seconds = lease_seconds
        self.poll_interval = poll_interval
        self.gateway = gateway
        self.conn = conn
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._running = False

    def _worker_id(self, index: int) -> str:
        return socket.gethostname() + '-' + str(os.getpid()) + '-w' + str(index)

    def _resolve(self, conn):
        '''Return (connection, owned); owned connections are opened here.'''
        if conn is not None:
            return conn, False
        if self.conn is not None:
            return self.conn, False
        owned = connect(self.db_path)
        migrate(owned)
        return owned, True

    @contextmanager
    def _keep_lease(self, conn, task_id, worker_id):
        # File-backed workers can keep their leases while waiting on a provider.
        path = conn.execute('PRAGMA database_list').fetchone()[2]
        stop = threading.Event()

        def renew():
            heartbeat = connect(path)
            try:
                while not stop.wait(self.lease_seconds / 3):
                    if not store.renew_claim(heartbeat, task_id, worker_id, self.lease_seconds):
                        return
            finally:
                heartbeat.close()

        thread = None
        if path:
            thread = threading.Thread(target=renew, name='radar-lease-heartbeat', daemon=True)
            thread.start()
        try:
            yield
        finally:
            stop.set()
            if thread:
                thread.join()

    def execute(self, conn, task: dict, worker_id: str) -> dict:
        """Execute a claim, publishing results only while it still belongs to us."""
        task_id = task['id']
        if not store.owns_claim(conn, task_id, worker_id):
            return store.get_task(conn, task_id) or task
        skill_name = task.get('skill')
        agent = store.get_agent(conn, task['agent_id']) if task.get('agent_id') else None
        if agent is None:
            agent = store.create_agent(conn, skill_name or 'generalist', skills=[skill_name] if skill_name else [])
            with conn:
                conn.execute('UPDATE tasks SET agent_id=? WHERE id=? AND worker_id=?',
                             (agent['id'], task_id, worker_id))
        agent_id = agent['id']
        with conn:
            conn.execute("UPDATE agents SET status='running' WHERE id=? AND status IN ('idle','failed')", (agent_id,))
        started = time.monotonic()
        with self._keep_lease(conn, task_id, worker_id):
            try:
                ctx = TaskContext(conn, task, agent, worker_id=worker_id, gateway=self.gateway)
                output = get_skill(skill_name)(ctx, task.get('input') or {})
                outcome = 'blocked' if is_defer(output) else 'done'
                saved = store.finish_claim(conn, task_id, worker_id, outcome,
                                           output=None if is_defer(output) else output,
                                           dependencies=defer_ids(output))
            except TaskPaused as exc:
                outcome = 'paused'
                saved = store.finish_claim(conn, task_id, worker_id, outcome, error=str(exc))
            except ToolUncertain as exc:
                outcome = 'waiting_human'
                saved = store.finish_claim(conn, task_id, worker_id, outcome, error=str(exc))
                if saved:
                    from radar.notify import notify
                    notify(conn, 'agent.reconciliation', 'Command outcome needs review', str(exc), '/tasks.html')
            except Exception as exc:
                conn.rollback()
                outcome = 'failed'
                saved = store.finish_claim(conn, task_id, worker_id, outcome, error=f'{type(exc).__name__}: {exc}')
        duration_ms = int((time.monotonic() - started) * 1000)
        store.record_usage(conn, agent_id, task_id, 0, 0, duration_ms=duration_ms, tool='skill:' + str(skill_name))
        with conn:
            conn.execute(
                "UPDATE agents SET status=? WHERE id=? AND status='running' AND NOT EXISTS "
                "(SELECT 1 FROM tasks WHERE agent_id=? AND status='running')",
                ('failed' if saved and outcome == 'failed' else 'idle', agent_id, agent_id),
            )
        if saved:
            audit.record(conn, 'runtime', 'task.' + outcome, task_id)
        return store.get_task(conn, task_id) or task

    def _fail_orphans(self, conn) -> int:
        '''Fail pending tasks whose dependency failed or was cancelled.'''
        total = 0
        while True:
            rows = conn.execute(
                'SELECT t.id, d.depends_on, dep.status FROM tasks t '
                'JOIN task_deps d ON d.task_id = t.id '
                'JOIN tasks dep ON dep.id = d.depends_on '
                'WHERE t.status = ? AND t.attempts = 0 AND dep.status IN (?, ?)',
                ('pending', 'failed', 'cancelled'),
            ).fetchall()
            orphans = {}
            for row in rows:
                orphans.setdefault(row[0], (row[1], row[2]))
            if not orphans:
                return total
            for task_id, (dep_id, dep_status) in orphans.items():
                store.fail_task(conn, task_id, 'dependency ' + dep_id + ' ' + dep_status)
                total += 1

    def _ready_tasks(self, conn) -> list[dict]:
        '''Pending tasks ready to run: fresh tasks need all deps done; deferred tasks (attempts >= 1) are also ready once every dep is terminal, so a parent can collect a failed/cancelled child instead of stalling.'''
        rows = conn.execute(
            'SELECT t.id FROM tasks t WHERE t.status = ? AND ((t.attempts = 0 AND NOT EXISTS (SELECT 1 FROM task_deps d JOIN tasks dep ON dep.id = d.depends_on WHERE d.task_id = t.id AND dep.status != ?)) OR (t.attempts >= 1 AND NOT EXISTS (SELECT 1 FROM task_deps d JOIN tasks dep ON dep.id = d.depends_on WHERE d.task_id = t.id AND dep.status NOT IN (?, ?, ?)))) ORDER BY t.priority DESC, t.created_at ASC',
            ('pending', 'done', 'done', 'failed', 'cancelled'),
        ).fetchall()
        return [task for task in (store.get_task(conn, row[0]) for row in rows) if task is not None]

    def run_once(self, conn=None) -> int:
        '''Claim and run each ready task once; return how many ran.'''
        use_conn, owned = self._resolve(conn)
        try:
            store.requeue_expired(use_conn)
            store.unblock_ready(use_conn)
            self._fail_orphans(use_conn)
            worker_id = f'{self._worker_id(0)}-{uuid.uuid4().hex}'
            ran = 0
            for task in self._ready_tasks(use_conn):
                if store.claim_task(use_conn, task['id'], worker_id, self.lease_seconds):
                    self.execute(use_conn, task, worker_id)
                    ran += 1
            return ran
        finally:
            if owned:
                use_conn.close()

    def run_until_idle(self, conn=None, max_rounds: int | None = None) -> int:
        '''Loop run_once until nothing runs; return the total executed.'''
        use_conn, owned = self._resolve(conn)
        try:
            total = 0
            rounds = 0
            while max_rounds is None or rounds < max_rounds:
                ran = self.run_once(use_conn)
                total += ran
                rounds += 1
                if ran == 0:
                    break
            return total
        finally:
            if owned:
                use_conn.close()

    def _worker_loop(self, index: int) -> None:
        worker_id = f'{self._worker_id(index)}-{uuid.uuid4().hex}'
        conn = connect(self.db_path)
        try:
            migrate(conn)
            while not self._stop_event.is_set():
                try:
                    store.requeue_expired(conn)
                    store.unblock_ready(conn)
                    self._fail_orphans(conn)
                    claimed = False
                    for task in self._ready_tasks(conn):
                        if self._stop_event.is_set():
                            break
                        if store.claim_task(conn, task['id'], worker_id, self.lease_seconds):
                            self.execute(conn, task, worker_id)
                            claimed = True
                            break
                    if not claimed:
                        self._stop_event.wait(self.poll_interval)
                except Exception:
                    conn.rollback()
                    logging.getLogger(__name__).exception('worker iteration failed')
                    self._stop_event.wait(self.poll_interval)
        finally:
            conn.close()

    def start(self) -> None:
        '''Blocking: run worker threads until stop() is called.'''
        self._stop_event.clear()
        self._running = True
        tmp = connect(self.db_path)
        try:
            migrate(tmp)
            store.requeue_expired(tmp)
        finally:
            tmp.close()
        self._threads = []
        for index in range(self.workers):
            thread = threading.Thread(target=self._worker_loop, args=(index,), daemon=True, name='radar-worker-' + str(index))
            thread.start()
            self._threads.append(thread)
        try:
            for thread in self._threads:
                while thread.is_alive():
                    thread.join(timeout=0.5)
        finally:
            self._running = False

    def stop(self, timeout: float = 5.0) -> None:
        '''Signal worker threads to stop and join them.'''
        self._stop_event.set()
        deadline = time.monotonic() + timeout
        for thread in self._threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(timeout=remaining)
        self._running = False

    def submit(self, conn, title, skill, input=None, *, role=None, model=None, priority=0, workflow_id=None, meta=None) -> dict:
        '''Create an agent and a task assigned to it; return the task.'''
        agent = store.create_agent(conn, role=role or skill or 'generalist', skills=[skill] if skill else [], model=model, meta=meta)
        return store.create_task(conn, title, skill=skill, input=input or {}, agent_id=agent['id'], workflow_id=workflow_id, priority=priority)

    def status(self, conn) -> dict:
        '''Return worker count, running flag, task counts and agent count.'''
        use_conn, owned = self._resolve(conn)
        try:
            counts: dict[str, int] = {}
            for row in use_conn.execute('SELECT status, COUNT(*) FROM tasks GROUP BY status').fetchall():
                counts[row[0]] = row[1]
            agents = use_conn.execute('SELECT COUNT(*) FROM agents').fetchone()[0]
            from radar.agents.execution_policy import ExecutionPolicy
            return {'workers': self.workers, 'running': self._running, 'counts': counts, 'agents': agents,
                    'execution_policy': ExecutionPolicy.from_env().public()}
        finally:
            if owned:
                use_conn.close()
