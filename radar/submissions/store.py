"""Persistence for submissions, approvals and challenges."""

from __future__ import annotations

import sqlite3
from typing import Any

from radar.db import dumps, new_id, now, row_to_dict

SUBMISSION_STATUSES = {"queued", "awaiting_approval", "approved", "running", "challenge", "submitted", "failed", "cancelled"}
APPROVAL_STATUSES = {"pending", "approved", "rejected"}


def _one(conn, query, params=()):
    row = conn.execute(query, params).fetchone()
    return row


def create_submission(conn, opportunity_id, proposal_id, adapter, idempotency_key, status="queued"):
    if status not in SUBMISSION_STATUSES:
        raise ValueError("unknown submission status: " + status)
    sub_id = new_id("sub")
    ts = now()
    conn.execute("INSERT INTO submissions (id, opportunity_id, proposal_id, adapter, idempotency_key, status, attempts, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)", (sub_id, opportunity_id, proposal_id, adapter, idempotency_key, status, ts, ts))
    conn.commit()
    row = get_submission(conn, sub_id)
    assert row is not None
    return row


def get_submission(conn, sub_id):
    row = _one(conn, "SELECT * FROM submissions WHERE id = ?", (sub_id,))
    return row_to_dict(row, json_fields=("review_snapshot", "checkpoint")) if row is not None else None


def get_by_idempotency_key(conn, key):
    row = _one(conn, "SELECT * FROM submissions WHERE idempotency_key = ?", (key,))
    return row_to_dict(row, json_fields=("review_snapshot", "checkpoint")) if row is not None else None


def list_submissions(conn, status=None, adapter=None, limit=50, offset=0):
    query = "SELECT * FROM submissions"
    clauses, params = [], []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if adapter is not None:
        clauses.append("adapter = ?")
        params.append(adapter)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return [row_to_dict(r, json_fields=("review_snapshot", "checkpoint")) for r in conn.execute(query, params).fetchall()]


def update_submission(conn, sub_id, **fields):
    allowed = {"status", "attempts", "receipt", "screenshot_path", "outcome", "error", "requires_reconciliation", "completed_at"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "status" in updates and updates["status"] not in SUBMISSION_STATUSES:
        raise ValueError("unknown submission status: " + str(updates["status"]))
    updates["updated_at"] = now()
    assigns = ", ".join(k + " = ?" for k in updates)
    conn.execute("UPDATE submissions SET " + assigns + " WHERE id = ?", (*updates.values(), sub_id))
    conn.commit()
    return get_submission(conn, sub_id)


def set_status(conn, sub_id, status):
    return update_submission(conn, sub_id, status=status)


def increment_attempts(conn, sub_id):
    row = get_submission(conn, sub_id)
    if row is None:
        return None
    return update_submission(conn, sub_id, attempts=int(row.get("attempts") or 0) + 1)


def create_approval(conn, subject_type, subject_id, reason=None):
    approval_id = new_id("appr")
    conn.execute("INSERT INTO approvals (id, subject_type, subject_id, status, reason, requested_at) VALUES (?, ?, ?, 'pending', ?, ?)", (approval_id, subject_type, subject_id, reason, now()))
    conn.commit()
    row = get_approval(conn, approval_id)
    assert row is not None
    return row


def get_approval(conn, approval_id):
    row = _one(conn, "SELECT * FROM approvals WHERE id = ?", (approval_id,))
    return row_to_dict(row) if row is not None else None


def list_approvals(conn, subject_id=None, status=None, limit=50, offset=0):
    query = "SELECT * FROM approvals"
    clauses, params = [], []
    if subject_id is not None:
        clauses.append("subject_id = ?")
        params.append(subject_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY requested_at DESC, id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return [row_to_dict(r) for r in conn.execute(query, params).fetchall()]


def decide_approval(conn, approval_id, status, decided_by="owner", reason=None):
    if status not in APPROVAL_STATUSES:
        raise ValueError("unknown approval status: " + status)
    conn.execute("UPDATE approvals SET status = ?, decided_at = ?, decided_by = ?, reason = ? WHERE id = ?", (status, now(), decided_by, reason, approval_id))
    conn.commit()
    return get_approval(conn, approval_id)


def create_challenge(conn, submission_id, kind, checkpoint=None):
    challenge_id = new_id("chal")
    conn.execute("INSERT INTO challenges (id, submission_id, kind, status, checkpoint, created_at) VALUES (?, ?, ?, 'open', ?, ?)", (challenge_id, submission_id, kind, dumps(checkpoint) if checkpoint is not None else None, now()))
    conn.commit()
    row = get_challenge(conn, challenge_id)
    assert row is not None
    return row


def get_challenge(conn, challenge_id):
    row = _one(conn, "SELECT * FROM challenges WHERE id = ?", (challenge_id,))
    return row_to_dict(row, json_fields=("checkpoint",)) if row is not None else None


def list_challenges(conn, submission_id=None, status=None, limit=50, offset=0):
    query = "SELECT * FROM challenges"
    clauses, params = [], []
    if submission_id is not None:
        clauses.append("submission_id = ?")
        params.append(submission_id)
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    return [row_to_dict(r, json_fields=("checkpoint",)) for r in conn.execute(query, params).fetchall()]


def resolve_challenge_row(conn, challenge_id):
    conn.execute("UPDATE challenges SET status = 'resolved', resolved_at = ? WHERE id = ?", (now(), challenge_id))
    conn.commit()
    return get_challenge(conn, challenge_id)
