"""Audit log: append-only record of who did what."""
from __future__ import annotations

import sqlite3

from .db import dumps, new_id, now


def record(conn: sqlite3.Connection, actor: str, action: str, subject: str, detail: dict | None = None) -> str:
    """Append an audit row and return its id."""
    audit_id = new_id("audit")
    conn.execute(
        "INSERT INTO audit_log (id, at, actor, action, subject, detail) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (audit_id, now(), actor, action, subject, dumps(detail) if detail is not None else None),
    )
    conn.commit()
    return audit_id
