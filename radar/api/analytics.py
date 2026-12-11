'''Analytics endpoint: groupings, match histogram, win rate, token/cost per day.'''
from __future__ import annotations

import math
import sqlite3

from fastapi import APIRouter, Depends

from radar.db import get_conn

router = APIRouter(prefix='/api', tags=['analytics'])

_BUCKETS = ('0-20', '20-40', '40-60', '60-80', '80-100')


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        'SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?', ('table', name)
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    if not _table_exists(conn, table):
        return set()
    return {r[1] for r in conn.execute('PRAGMA table_info(' + table + ')').fetchall()}


def _group_by(conn: sqlite3.Connection, table: str, column: str) -> dict[str, int]:
    if column not in _columns(conn, table):
        return {}
    rows = conn.execute(
        'SELECT ' + column + ', COUNT(*) FROM ' + table + ' GROUP BY ' + column
    ).fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


def _group_by_day(conn: sqlite3.Connection, table: str, column: str) -> dict[str, int]:
    if column not in _columns(conn, table):
        return {}
    rows = conn.execute(
        'SELECT substr(' + column + ', 1, 10), COUNT(*) FROM ' + table
        + ' GROUP BY substr(' + column + ', 1, 10) ORDER BY 1'
    ).fetchall()
    return {str(r[0]): int(r[1]) for r in rows}


@router.get('/analytics')
def analytics(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    histogram = {b: 0 for b in _BUCKETS}
    if 'score' in _columns(conn, 'matches'):
        for (score,) in conn.execute('SELECT score FROM matches').fetchall():
            try:
                s = float(score)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(s):
                continue
            idx = min(int(s // 20), 4) if s >= 0 else 0
            histogram[_BUCKETS[idx]] += 1
    by_outcome = _group_by(conn, 'submissions', 'outcome')
    from radar.matching.feedback import outcome_history
    history = outcome_history(conn)
    wins = sum(item['status'] == 'won' for item in history)
    losses = sum(item['status'] == 'lost' for item in history)
    no_replies = sum(item['status'] == 'no_reply' for item in history)
    win_rate = None
    if wins + losses > 0:
        win_rate = wins / (wins + losses)
    tokens_by_day: dict[str, dict[str, float]] = {}
    if _table_exists(conn, 'model_traces'):
        rows = conn.execute(
            'SELECT substr(at, 1, 10), COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0),'
            ' COALESCE(SUM(cost), 0) FROM model_traces GROUP BY substr(at, 1, 10) ORDER BY 1'
        ).fetchall()
        for day, tin, tout, cost in rows:
            tokens_by_day[str(day)] = {
                'tokens_in': int(tin),
                'tokens_out': int(tout),
                'tokens': int(tin) + int(tout),
                'cost': float(cost),
            }
    return {
        'opportunities_by_source': _group_by(conn, 'opportunities', 'source'),
        'opportunities_by_category': _group_by(conn, 'opportunities', 'category'),
        'opportunities_by_day': _group_by_day(conn, 'opportunities', 'discovered_at'),
        'opportunities_by_status': _group_by(conn, 'opportunities', 'status'),
        'match_score_histogram': histogram,
        'proposals_by_status': _group_by(conn, 'proposals', 'status'),
        'submissions_by_status': _group_by(conn, 'submissions', 'status'),
        'submissions_by_outcome': by_outcome,
        'win_rate': win_rate,
        'wins': wins,
        'losses': losses,
        'no_replies': no_replies,
        'outcome_evidence': history,
        'learning_method': 'observed category prior; no trained performance claim',
        'tokens_by_day': tokens_by_day,
    }


def _count_list(conn: sqlite3.Connection, table: str, column: str) -> list[dict]:
    grouped = _group_by(conn, table, column)
    return [{column: label, 'count': grouped[label]} for label in sorted(grouped)]


def _tasks_by_skill(conn: sqlite3.Connection) -> list[dict]:
    if 'skill' not in _columns(conn, 'tasks'):
        return []
    rows = conn.execute(
        'SELECT skill, COUNT(*), COALESCE(SUM(CASE WHEN status = ? THEN 1 ELSE 0 END), 0) '
        'FROM tasks WHERE skill IS NOT NULL GROUP BY skill ORDER BY skill',
        ('failed',),
    ).fetchall()
    out: list[dict] = []
    for skill, count, failed in rows:
        avg = 0.0
        if _table_exists(conn, 'agent_usage'):
            avg_row = conn.execute(
                'SELECT COALESCE(AVG(duration_ms), 0) FROM agent_usage '
                'JOIN tasks ON tasks.id = agent_usage.task_id WHERE tasks.skill = ?',
                (skill,),
            ).fetchone()
            if avg_row is not None:
                avg = float(avg_row[0])
        out.append({'skill': str(skill), 'count': int(count), 'failed': int(failed), 'avg_duration_ms': avg})
    return out


def _agent_usage(conn: sqlite3.Connection) -> dict:
    # Unavailable (no table) is None, not observed zero: a missing table
    # must not read as zero tokens, zero cost, or zero duration.
    if not _table_exists(conn, 'agent_usage'):
        return {'tokens_in': None, 'tokens_out': None, 'cost': None, 'duration_ms': None}
    tin, tout, cost, duration = conn.execute(
        'SELECT COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0), '
        'COALESCE(SUM(cost), 0), COALESCE(SUM(duration_ms), 0) FROM agent_usage'
    ).fetchone()
    return {'tokens_in': int(tin), 'tokens_out': int(tout), 'cost': float(cost), 'duration_ms': int(duration)}


def _max_depth(conn: sqlite3.Connection) -> int:
    if 'parent_id' not in _columns(conn, 'agents'):
        return 0
    parents: dict[str, str | None] = {}
    for agent_id, parent_id in conn.execute('SELECT id, parent_id FROM agents').fetchall():
        parents[str(agent_id)] = str(parent_id) if parent_id is not None else None
    deepest = 0
    for agent_id in parents:
        depth = 0
        seen: set[str] = set()
        current: str | None = agent_id
        while current is not None and current in parents and current not in seen:
            seen.add(current)
            depth += 1
            current = parents[current]
        deepest = max(deepest, depth)
    return deepest


@router.get('/analytics/agents')
def agents_analytics(conn: sqlite3.Connection = Depends(get_conn)) -> dict:
    return {
        'agents_by_role': _count_list(conn, 'agents', 'role'),
        'agents_by_status': _count_list(conn, 'agents', 'status'),
        'tasks_by_status': _count_list(conn, 'tasks', 'status'),
        'tasks_by_skill': _tasks_by_skill(conn),
        'usage': _agent_usage(conn),
        'max_depth': _max_depth(conn),
    }
