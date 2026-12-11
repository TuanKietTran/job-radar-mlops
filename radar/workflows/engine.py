"""Persistent resumable workflows.

A workflow is a named kind with an ordered list of steps. Each step is a
``fn(conn, wf_state) -> dict``; the returned dict is merged into the
workflow state and checkpointed to SQLite after every step, so a run can
resume after a crash by skipping steps already marked done.

A step returning ``{"__wait__": "human"}`` pauses the workflow in
``waiting_human`` status; ``resume()`` + ``run()`` re-executes that step.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..db import dumps, loads, new_id, now, row_to_dict

StepFn = Callable[[sqlite3.Connection, dict[str, Any]], dict[str, Any]]

_REGISTRY: dict[str, list[tuple[str, StepFn]]] = {}

DEFAULT_RETRIES = 2
WORKFLOW_STATUSES = (
    "pending", "running", "paused", "waiting_human", "done", "failed", "cancelled",
)
STEP_STATUSES = (
    "pending", "running", "done", "failed", "waiting_human", "cancelled",
)


def define(kind: str, steps: list[tuple[str, StepFn]]) -> None:
    """Register (or replace) the step list for a workflow kind."""
    _REGISTRY[kind] = list(steps)


def kinds() -> list[str]:
    return sorted(_REGISTRY)


def _policy_paused(conn: sqlite3.Connection, workflow_id: str | None = None) -> bool:
    """True when the policy engine pauses all work; missing module = not paused."""
    try:
        from ..policy.engine import is_paused
    except Exception:
        return True
    try:
        return bool(is_paused(conn, workflow_id or "all"))
    except Exception:
        return True


def _row(conn: sqlite3.Connection, workflow_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM workflows WHERE id = ?", (workflow_id,)
    ).fetchone()


def _steps(conn: sqlite3.Connection, workflow_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM workflow_steps WHERE workflow_id = ? ORDER BY idx",
        (workflow_id,),
    ).fetchall()


def _step_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = row_to_dict(row, json_fields=("output",))
    return data


def _set_workflow(conn: sqlite3.Connection, workflow_id: str, **fields: Any) -> None:
    fields["updated_at"] = now()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE workflows SET {assignments} WHERE id = ?",
        (*fields.values(), workflow_id),
    )


def _set_step(conn: sqlite3.Connection, step_id: str, **fields: Any) -> None:
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE workflow_steps SET {assignments} WHERE id = ?",
        (*fields.values(), step_id),
    )


def start(conn: sqlite3.Connection, kind: str, input: dict[str, Any] | None = None, due_at: datetime | str | None = None) -> str:
    """Create a workflow of ``kind`` and return its id."""
    if kind not in _REGISTRY:
        raise ValueError(f"unknown workflow kind: {kind}")
    workflow_id = new_id("wf")
    ts = now()
    payload = dict(input or {})
    if due_at is None:
        due_str = None
    elif isinstance(due_at, datetime):
        due_str = due_at.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z') if due_at.tzinfo is not None else due_at.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')
    elif isinstance(due_at, str):
        parsed = datetime.fromisoformat(due_at.strip().replace('Z', '+00:00'))
        due_str = parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z') if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc).isoformat().replace('+00:00', 'Z')
    else:
        raise ValueError('due_at must be a datetime, ISO string, or None')
    conn.execute(
        "INSERT INTO workflows (id, kind, status, input, state, error, created_at, updated_at)"
        " VALUES (?, ?, 'pending', ?, ?, NULL, ?, ?)",
        (workflow_id, kind, dumps(payload), dumps(payload), ts, ts),
    )
    if due_str is not None:
        conn.execute('UPDATE workflows SET due_at = ? WHERE id = ?', (due_str, workflow_id))
    for idx, (name, _fn) in enumerate(_REGISTRY[kind]):
        conn.execute(
            "INSERT INTO workflow_steps (id, workflow_id, name, idx, status, attempts)"
            " VALUES (?, ?, ?, ?, 'pending', 0)",
            (new_id("wfs"), workflow_id, name, idx),
        )
    conn.commit()
    return workflow_id


def get(conn: sqlite3.Connection, workflow_id: str) -> dict[str, Any] | None:
    """Return a workflow dict (with ``steps``) or None."""
    row = _row(conn, workflow_id)
    if row is None:
        return None
    data = row_to_dict(row, json_fields=("input", "state"))
    data["steps"] = [_step_dict(step) for step in _steps(conn, workflow_id)]
    return data


def list_workflows(
    conn: sqlite3.Connection,
    status: str | None = None,
    kind: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict[str, Any]]:
    query = "SELECT * FROM workflows"
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if kind is not None:
        clauses.append("kind = ?")
        params.append(kind)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    rows = conn.execute(query, params).fetchall()
    result = []
    for row in rows:
        data = row_to_dict(row, json_fields=("input", "state"))
        data["steps"] = [_step_dict(s) for s in _steps(conn, row["id"])]
        result.append(data)
    return result


def _lease_deadline(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


@contextmanager
def _renew_workflow_lease(conn, workflow_id, worker_id, lease_seconds):
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    stopped = threading.Event()

    def heartbeat():
        from radar.db import connect
        heartbeat_conn = connect(path)
        try:
            while not stopped.wait(lease_seconds / 3):
                with heartbeat_conn:
                    changed = heartbeat_conn.execute(
                        "UPDATE workflows SET lease_until=? WHERE id=? AND worker_id=? AND status='running'",
                        (_lease_deadline(lease_seconds), workflow_id, worker_id),
                    )
                if not changed.rowcount:
                    return
        except sqlite3.Error:
            logging.getLogger(__name__).exception("workflow lease renewal failed for %s", workflow_id)
        finally:
            heartbeat_conn.close()

    thread = None
    if path:
        thread = threading.Thread(target=heartbeat, name="radar-workflow-heartbeat", daemon=True)
        thread.start()
    try:
        yield
    finally:
        stopped.set()
        if thread:
            thread.join()
        with conn:
            conn.execute("UPDATE workflows SET worker_id=NULL, lease_until=NULL WHERE id=? AND worker_id=?",
                         (workflow_id, worker_id))


def run(
    conn: sqlite3.Connection,
    workflow_id: str,
    retries: int = DEFAULT_RETRIES,
    sleep_fn: Callable[[float], None] | None = None,
    lease_seconds: float | None = None,
) -> dict[str, Any]:
    """Exclusively lease and resume a persisted workflow.

    Completed steps and their state commit together. A live runner renews its
    lease; after a crash another runner may reclaim it. External effects must
    use the submission service's durable idempotency claim. Pausing or
    cancellation takes effect before the next step or retry.
    """
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 0:
        raise ValueError("retries must be a non-negative integer")
    lease_seconds = float(lease_seconds if lease_seconds is not None else os.getenv("RADAR_WORKFLOW_LEASE_SECONDS", "300"))
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    token = new_id("runner")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        wf = get(conn, workflow_id)
        if wf is None:
            raise ValueError(f"unknown workflow: {workflow_id}")
        if wf["status"] in ("done", "cancelled", "paused", "waiting_human"):
            return wf
        # A resumed workflow may still have a running step winding down.
        if wf.get('due_at'):
            due_dt = datetime.fromisoformat(wf['due_at'].replace('Z', '+00:00'))
            if due_dt.tzinfo is None:
                due_dt = due_dt.replace(tzinfo=timezone.utc)
            if due_dt > datetime.now(timezone.utc):
                return wf
        if wf.get("worker_id") and (wf.get("lease_until") or "") > now():
            return wf
        if _policy_paused(conn, workflow_id):
            _set_workflow(conn, workflow_id, status="paused")
            return get(conn, workflow_id)
        _set_workflow(conn, workflow_id, status="running", error=None,
                      worker_id=token, lease_until=_lease_deadline(lease_seconds))
    state = dict(wf["state"] or {})
    step_fns = dict(_REGISTRY.get(wf["kind"], []))

    def ready():
        current = _row(conn, workflow_id)
        if current["worker_id"] != token or current["status"] != "running":
            return False
        if not current["lease_until"] or current["lease_until"] <= now():
            return False
        if _policy_paused(conn, workflow_id):
            with conn:
                conn.execute("UPDATE workflows SET status='paused', updated_at=? WHERE id=? AND worker_id=? AND status='running'",
                             (now(), workflow_id, token))
            return False
        return True

    with _renew_workflow_lease(conn, workflow_id, token, lease_seconds):
        for step_row in _steps(conn, workflow_id):
            if step_row["status"] == "done":
                continue
            if not ready():
                return get(conn, workflow_id)
            fn = step_fns.get(step_row["name"])
            if fn is None:
                with conn:
                    _set_workflow(conn, workflow_id, status="failed", error=f"no step function for {step_row['name']!r}")
                return get(conn, workflow_id)
            with conn:
                _set_step(conn, step_row["id"], status="running", started_at=now(), error=None)
            result = {}
            last_error = None
            for attempt in range(retries + 1):
                if not ready():
                    return get(conn, workflow_id)
                with conn:
                    conn.execute("UPDATE workflow_steps SET attempts=attempts+1 WHERE id=?", (step_row["id"],))
                try:
                    outcome = fn(conn, {**state, "workflow_id": workflow_id})
                    if outcome is None:
                        outcome = {}
                    if not isinstance(outcome, dict):
                        raise TypeError(f"step {step_row['name']!r} must return a dict")
                    result = dict(outcome)
                    last_error = None
                    break
                except Exception as exc:
                    conn.rollback()
                    last_error = exc
                    if attempt < retries and ready():
                        (sleep_fn or time.sleep)(0.5 * (2**attempt))
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                current = _row(conn, workflow_id)
                if current["worker_id"] != token or current["status"] not in ("running", "paused"):
                    return get(conn, workflow_id)
                if last_error is not None:
                    _set_step(conn, step_row["id"], status="failed", error=str(last_error), finished_at=now())
                    if current["status"] == "running":
                        _set_workflow(conn, workflow_id, status="failed", error=str(last_error))
                    return get(conn, workflow_id)
                wait = result.pop("__wait__", None)
                state.update(result)
                _set_step(conn, step_row["id"], status="waiting_human" if wait else "done",
                          output=dumps(result), finished_at=now())
                status = current["status"]
                if wait and status == "running":
                    status = "waiting_human"
                _set_workflow(conn, workflow_id, status=status, state=dumps(state))
            if status != "running":
                return get(conn, workflow_id)
        with conn:
            conn.execute("UPDATE workflows SET status='done', error=NULL, updated_at=? WHERE id=? AND status='running' AND worker_id=?",
                         (now(), workflow_id, token))
    return get(conn, workflow_id)


def pause(conn: sqlite3.Connection, workflow_id: str) -> dict[str, Any] | None:
    wf = get(conn, workflow_id)
    if wf is None:
        return None
    if wf["status"] in ("pending", "running", "waiting_human"):
        _set_workflow(conn, workflow_id, status="paused")
        conn.commit()
    return get(conn, workflow_id)


def resume(
    conn: sqlite3.Connection,
    workflow_id: str,
    state_update: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Return a paused / waiting / failed workflow to ``pending``.

    ``state_update`` (e.g. ``{"approved": True}``) is merged into the
    workflow state before the next ``run()``.
    """
    wf = get(conn, workflow_id)
    if wf is None:
        return None
    if wf["status"] in ("paused", "waiting_human", "failed"):
        state: dict[str, Any] = dict(wf["state"] or {})
        if state_update:
            state.update(state_update)
        _set_workflow(conn, workflow_id, status="pending", error=None, state=dumps(state),
                      worker_id=None, lease_until=None)
        # A step left 'running' by a crashed runner, or 'failed' by the
        # previous run, is not in flight and is not failed any more: the
        # next run() re-executes it. Reset it to pending and clear its
        # stale error/timestamps so the persisted record does not claim
        # work is running, or a failure still stands, after the resume.
        # Steps marked 'waiting_human' are left alone: run() re-executes
        # the waiting step and overwrites its record then.
        for step in _steps(conn, workflow_id):
            if step['status'] in ('running', 'failed'):
                _set_step(conn, step['id'], status='pending', error=None,
                          started_at=None, finished_at=None)
        conn.commit()
    return get(conn, workflow_id)


def cancel(conn: sqlite3.Connection, workflow_id: str) -> dict[str, Any] | None:
    wf = get(conn, workflow_id)
    if wf is None:
        return None
    if wf["status"] not in ("done", "cancelled"):
        for step in _steps(conn, workflow_id):
            if step["status"] not in ("done", "cancelled"):
                _set_step(conn, step["id"], status="cancelled", finished_at=now())
        # Release ownership: a cancelled workflow must not keep a stale
        # lease from a runner that crashed before its lease-release
        # finally block ran. The in-flight runner's post-step guard
        # already refuses to checkpoint once status is cancelled.
        _set_workflow(conn, workflow_id, status="cancelled",
                      worker_id=None, lease_until=None)
        conn.commit()
    return get(conn, workflow_id)
