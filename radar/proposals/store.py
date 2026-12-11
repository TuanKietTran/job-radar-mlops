'''Proposal and proposal-version storage.'''
from __future__ import annotations
import sqlite3
from typing import Any
from radar.db import dumps, loads, new_id, now, row_to_dict
STATUSES = ('draft', 'ready', 'submitted', 'won', 'lost', 'archived')
VERSION_JSON = ('sections', 'claims', 'unsupported')

def _version_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = row_to_dict(row, json_fields=VERSION_JSON)
    if data.get('pricing') is not None:
        data['pricing'] = loads(data['pricing'])
    return data

def _proposal_row(conn: sqlite3.Connection, proposal_id: str):
    return conn.execute('SELECT * FROM proposals WHERE id = ?', (proposal_id,)).fetchone()

def create_proposal(conn: sqlite3.Connection, opportunity_id: str) -> dict[str, Any]:
    pid = new_id('prop')
    ts = now()
    conn.execute('INSERT INTO proposals (id, opportunity_id, status, current_version, created_at, updated_at) VALUES (?, ?, ?, 0, ?, ?)', (pid, opportunity_id, 'draft', ts, ts))
    conn.commit()
    return get_proposal(conn, pid)

def get_proposal(conn: sqlite3.Connection, proposal_id: str) -> dict[str, Any] | None:
    row = _proposal_row(conn, proposal_id)
    if row is None:
        return None
    data = row_to_dict(row)
    data['version'] = get_current_version(conn, proposal_id)
    return data

def list_proposals(conn: sqlite3.Connection, status: str | None = None, opportunity_id: str | None = None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    query = 'SELECT * FROM proposals'
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append('status = ?')
        params.append(status)
    if opportunity_id is not None:
        clauses.append('opportunity_id = ?')
        params.append(opportunity_id)
    if clauses:
        query += ' WHERE ' + ' AND '.join(clauses)
    query += ' ORDER BY created_at DESC LIMIT ? OFFSET ?'
    params.extend([limit, offset])
    return [row_to_dict(r) for r in conn.execute(query, params).fetchall()]

def set_status(conn: sqlite3.Connection, proposal_id: str, status: str) -> dict[str, Any]:
    if status not in STATUSES:
        raise ValueError('unknown proposal status')
    if _proposal_row(conn, proposal_id) is None:
        raise ValueError('proposal not found')
    conn.execute('UPDATE proposals SET status = ?, updated_at = ? WHERE id = ?', (status, now(), proposal_id))
    conn.commit()
    result = get_proposal(conn, proposal_id)
    assert result is not None
    return result

def add_version(conn: sqlite3.Connection, proposal_id: str, body_md: str = '', sections: dict | None = None, pricing: dict | None = None, claims: list | None = None, unsupported: list | None = None, trace_id: str | None = None, created_by: str = 'agent') -> dict[str, Any]:
    row = _proposal_row(conn, proposal_id)
    if row is None:
        raise ValueError('proposal not found')
    n = int(row['current_version']) + 1
    vid = new_id('pver')
    conn.execute('INSERT INTO proposal_versions (id, proposal_id, n, body_md, sections, pricing, claims, unsupported, trace_id, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (vid, proposal_id, n, body_md, dumps(sections or {}), dumps(pricing) if pricing is not None else None, dumps(claims or []), dumps(unsupported or []), trace_id, created_by, now()))
    conn.execute('UPDATE proposals SET current_version = ?, updated_at = ? WHERE id = ?', (n, now(), proposal_id))
    conn.commit()
    result = get_version(conn, proposal_id, n)
    assert result is not None
    return result

def get_version(conn: sqlite3.Connection, proposal_id: str, n: int) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM proposal_versions WHERE proposal_id = ? AND n = ?', (proposal_id, n)).fetchone()
    if row is None:
        return None
    return _version_dict(row)

def get_current_version(conn: sqlite3.Connection, proposal_id: str) -> dict[str, Any] | None:
    row = _proposal_row(conn, proposal_id)
    if row is None or int(row['current_version']) == 0:
        return None
    return get_version(conn, proposal_id, int(row['current_version']))

def list_versions(conn: sqlite3.Connection, proposal_id: str) -> list[dict[str, Any]]:
    rows = conn.execute('SELECT * FROM proposal_versions WHERE proposal_id = ? ORDER BY n ASC', (proposal_id,)).fetchall()
    return [_version_dict(r) for r in rows]
