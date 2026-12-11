'''System endpoints: health, Prometheus metrics, notifications, audit.'''
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from radar import notify as notify_mod
from radar.db import connect, get_conn, row_to_dict

router = APIRouter(prefix='/api', tags=['system'])


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _count(conn: sqlite3.Connection, table: str, where: str = '', params: tuple = ()) -> int:
    if not _table_exists(conn, table):
        return 0
    sql = 'SELECT COUNT(*) FROM ' + table
    if where:
        sql += ' WHERE ' + where
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


def _count_by(conn: sqlite3.Connection, table: str, column: str) -> dict[str, int]:
    if not _table_exists(conn, table):
        return {}
    rows = conn.execute(
        'SELECT ' + column + ', COUNT(*) FROM ' + table + ' GROUP BY ' + column
    ).fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


def _db_ok() -> bool:
    try:
        conn = connect()
        try:
            conn.execute('SELECT 1').fetchone()
        finally:
            conn.close()
        return True
    except Exception:
        return False


@router.get('/health')
def health(request: Request) -> dict:
    missing = list(getattr(request.app.state, 'routers_missing', []))
    db_ok = _db_ok()
    if not db_ok:
        status = 'error'
    elif missing:
        status = 'degraded'
    else:
        status = 'ok'
    return {
        'status': status,
        'version': request.app.version,
        'db': 'ok' if db_ok else 'unavailable',
        'db_ok': db_ok,
        'routers_loaded': list(getattr(request.app.state, 'routers_loaded', [])),
        'routers_missing': missing,
    }


@router.get('/metrics', response_class=PlainTextResponse)
def metrics(conn: sqlite3.Connection = Depends(get_conn)) -> PlainTextResponse:
    q = chr(34)
    lines: list[str] = []

    def gauge(name: str, help_text: str, value: object) -> None:
        lines.append('# HELP ' + name + ' ' + help_text)
        lines.append('# TYPE ' + name + ' gauge')
        lines.append(name + ' ' + str(value))

    gauge('radar_opportunities_total', 'Total opportunities.', _count(conn, 'opportunities'))
    for status, n in sorted(_count_by(conn, 'agents', 'status').items()):
        lines.append('radar_agents_by_status{status=' + q + status + q + '} ' + str(n))
    for status, n in sorted(_count_by(conn, 'tasks', 'status').items()):
        lines.append('radar_tasks_by_status{status=' + q + status + q + '} ' + str(n))
    for status, n in sorted(_count_by(conn, 'submissions', 'status').items()):
        lines.append('radar_submissions_by_status{status=' + q + status + q + '} ' + str(n))
    gauge('radar_model_traces_total', 'Total model traces.', _count(conn, 'model_traces'))
    if _table_exists(conn, 'model_traces'):
        row = conn.execute(
            'SELECT COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0), COALESCE(SUM(cost), 0) FROM model_traces'
        ).fetchone()
        gauge('radar_tokens_in_total', 'Total input tokens.', int(row[0]))
        gauge('radar_tokens_out_total', 'Total output tokens.', int(row[1]))
        gauge('radar_tokens_total', 'Total tokens.', int(row[0]) + int(row[1]))
        gauge('radar_model_cost_total', 'Total model cost.', float(row[2]))
    else:
        gauge('radar_tokens_in_total', 'Total input tokens.', 0)
        gauge('radar_tokens_out_total', 'Total output tokens.', 0)
        gauge('radar_tokens_total', 'Total tokens.', 0)
        gauge('radar_model_cost_total', 'Total model cost.', 0.0)
    return PlainTextResponse('\n'.join(lines) + '\n', media_type='text/plain; version=0.0.4')


class NotificationIn(BaseModel):
    kind: str
    title: str
    body: str = ''
    link: str | None = None


@router.get('/notifications')
def list_notifications_ep(
    unread_only: bool = False,
    limit: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict]:
    # No limit returns all rows, as before; explicit limit/offset page in SQL.
    return notify_mod.list_notifications(conn, unread_only=unread_only, limit=limit, offset=offset)


@router.post('/notifications', status_code=201)
def create_notification(payload: NotificationIn, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    notif_id = notify_mod.notify(conn, payload.kind, payload.title, payload.body, payload.link)
    row = conn.execute('SELECT * FROM notifications WHERE id = ?', (notif_id,)).fetchone()
    return row_to_dict(row)


@router.post('/notifications/{notif_id}/read')
def read_notification(notif_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    if not notify_mod.mark_read(conn, notif_id):
        raise HTTPException(status_code=404, detail='notification not found')
    row = conn.execute('SELECT * FROM notifications WHERE id = ?', (notif_id,)).fetchone()
    return row_to_dict(row)


@router.get('/audit')
def list_audit(limit: int = Query(50, ge=1, le=200), conn: sqlite3.Connection = Depends(get_conn)) -> list[dict]:
    if not _table_exists(conn, 'audit_log'):
        return []
    rows = conn.execute(
        'SELECT * FROM audit_log ORDER BY at DESC, id DESC LIMIT ?', (limit,)
    ).fetchall()
    return [row_to_dict(row, ('detail',)) for row in rows]
