"""Notifications: create, list, and mark read."""
from __future__ import annotations

import sqlite3
from typing import Any

from .db import new_id, now, row_to_dict


def notify(conn: sqlite3.Connection, kind: str, title: str, body: str = "", link: str | None = None) -> str:
    """Create a notification and return its id."""
    notif_id = new_id("notif")
    conn.execute(
        "INSERT INTO notifications (id, at, kind, title, body, link, read) "
        "VALUES (?, ?, ?, ?, ?, ?, 0)",
        (notif_id, now(), kind, title, body, link),
    )
    conn.commit()
    return notif_id


def list_notifications(conn: sqlite3.Connection, unread_only: bool = False, limit: int | None = None, offset: int = 0) -> list[dict[str, Any]]:
    '''List notifications, newest first; unread only when asked. No limit returns all rows; explicit limit/offset page at SQL level.'''
    if limit is not None and limit < 1:
        raise ValueError('limit must be at least 1')
    if offset < 0:
        raise ValueError('offset must be at least 0')
    sql = 'SELECT * FROM notifications'
    if unread_only:
        sql += ' WHERE read = 0'
    sql += ' ORDER BY at DESC, id DESC'
    params = []
    if limit is not None:
        sql += ' LIMIT ? OFFSET ?'
        params = [limit, offset]
    elif offset:
        sql += ' LIMIT -1 OFFSET ?'
        params = [offset]
    rows = conn.execute(sql, params).fetchall()
    return [row_to_dict(row) for row in rows]


def mark_read(conn: sqlite3.Connection, id: str) -> bool:
    """Mark a notification read; return True if a row was updated."""
    cur = conn.execute("UPDATE notifications SET read = 1 WHERE id = ?", (id,))
    conn.commit()
    return cur.rowcount > 0
