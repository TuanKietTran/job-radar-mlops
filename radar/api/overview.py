'''Overview endpoint: counts, recent opportunities, running agents, pending approvals, open challenges, policy mode.'''
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends

from radar.db import get_conn, row_to_dict

router = APIRouter(prefix='/api', tags=['overview'])

_OPP_JSON_FIELDS = ('requirements', 'deliverables', 'skills', 'raw_evidence')


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute('PRAGMA table_info(' + table + ')').fetchall()
    return any(row[1] == column for row in rows)


def _count(conn: sqlite3.Connection, table: str, where: str = '', params: tuple = ()) -> int | None:
    if not _table_exists(conn, table):
        return None
    sql = 'SELECT COUNT(*) FROM ' + table
    if where:
        sql += ' WHERE ' + where
    row = conn.execute(sql, params).fetchone()
    return int(row[0]) if row else 0


@router.get('/overview')
def overview(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    dedup_opportunities = _table_exists(conn, 'opportunities') and _has_column(conn, 'opportunities', 'duplicate_of')
    opp_where = 'duplicate_of IS NULL' if dedup_opportunities else ''
    counts = {
        'opportunities': _count(conn, 'opportunities', opp_where),
        'agents': _count(conn, 'agents'),
        'tasks': _count(conn, 'tasks'),
        'proposals': _count(conn, 'proposals'),
        'submissions': _count(conn, 'submissions'),
        'matches': _count(conn, 'matches'),
        'unread_notifications': _count(conn, 'notifications', 'read = 0'),
    }
    opportunities = None
    if _table_exists(conn, 'opportunities') and _has_column(conn, 'opportunities', 'discovered_at'):
        sql = 'SELECT * FROM opportunities'
        if dedup_opportunities:
            sql += ' WHERE duplicate_of IS NULL'
        sql += ' ORDER BY discovered_at DESC, id DESC LIMIT 10'
        rows = conn.execute(sql).fetchall()
        opportunities = [row_to_dict(row, _OPP_JSON_FIELDS) for row in rows]
    running_agents = None
    if _table_exists(conn, 'agents') and _has_column(conn, 'agents', 'status') and _has_column(conn, 'agents', 'updated_at'):
        rows = conn.execute(
            "SELECT * FROM agents WHERE status = 'running' ORDER BY updated_at DESC"
        ).fetchall()
        running_agents = [row_to_dict(row, ('skills', 'meta')) for row in rows]
    pending_approvals = None
    if _table_exists(conn, 'approvals') and _has_column(conn, 'approvals', 'status') and _has_column(conn, 'approvals', 'requested_at'):
        rows = conn.execute(
            "SELECT * FROM approvals WHERE status = 'pending' ORDER BY requested_at DESC"
        ).fetchall()
        pending_approvals = [row_to_dict(row) for row in rows]
    open_challenges = None
    if _table_exists(conn, 'challenges') and _has_column(conn, 'challenges', 'status') and _has_column(conn, 'challenges', 'created_at'):
        rows = conn.execute(
            "SELECT * FROM challenges WHERE status = 'open' ORDER BY created_at DESC"
        ).fetchall()
        open_challenges = [row_to_dict(row) for row in rows]
    policy_mode = None
    if _table_exists(conn, 'policy') and _has_column(conn, 'policy', 'mode'):
        row = conn.execute('SELECT mode FROM policy WHERE id = 1').fetchone()
        policy_mode = row[0] if row else None
    return {
        'counts': counts,
        'opportunities': opportunities,
        'running_agents': running_agents,
        'pending_approvals': pending_approvals,
        'open_challenges': open_challenges,
        'policy_mode': policy_mode,
    }
