'''SQLite store for canonical opportunities: upsert, dedup, list, status, expiry.'''

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from radar.db import dumps, new_id, now, row_to_dict
from .model import STATUSES, fingerprint

_JSON_FIELDS = ('requirements', 'deliverables', 'skills', 'raw_evidence')

_EXPIRABLE = ('new', 'shortlisted')

SORTS = ('freshness', 'score', 'budget', 'deadline')

_SORTS = {
    'freshness': 'o.discovered_at DESC, o.id ASC',
    'score': 'm.score IS NULL, m.score DESC, o.discovered_at DESC, o.id ASC',
    'budget': 'COALESCE(o.budget_max, o.budget_min) IS NULL, COALESCE(o.budget_max, o.budget_min) DESC, o.discovered_at DESC, o.id ASC',
    'deadline': 'o.deadline IS NULL, o.deadline ASC, o.discovered_at DESC, o.id ASC',
}


def _to_opp(row: sqlite3.Row) -> dict[str, Any]:
    data = row_to_dict(row, _JSON_FIELDS)
    data['remote'] = bool(data.get('remote'))
    for field in ('requirements', 'deliverables', 'skills'):
        if data.get(field) is None:
            data[field] = []
    if data.get('raw_evidence') is None:
        data['raw_evidence'] = {}
    return data


def _row_values(opp: dict[str, Any]) -> dict[str, Any]:
    return {
        'id': opp['id'],
        'source': opp['source'],
        'external_id': opp['external_id'],
        'canonical_url': opp.get('canonical_url'),
        'title': opp.get('title') or '',
        'description': opp.get('description') or '',
        'organization': opp.get('organization') or '',
        'budget_min': opp.get('budget_min'),
        'budget_max': opp.get('budget_max'),
        'currency': opp.get('currency'),
        'requirements': dumps(opp.get('requirements') or []),
        'deliverables': dumps(opp.get('deliverables') or []),
        'skills': dumps(opp.get('skills') or []),
        'deadline': opp.get('deadline'),
        'eligibility': opp.get('eligibility'),
        'location': opp.get('location'),
        'remote': 1 if opp.get('remote') else 0,
        'category': opp.get('category'),
        'published_at': opp.get('published_at'),
        'discovered_at': opp.get('discovered_at') or now(),
        'extraction_confidence': opp.get('extraction_confidence') if isinstance(opp.get('extraction_confidence'), (int, float)) else 0.0,
        'raw_evidence': dumps(opp.get('raw_evidence') or {}),
        'fingerprint': opp.get('fingerprint')
        or fingerprint(opp.get('title') or '', opp.get('organization') or ''),
        'duplicate_of': opp.get('duplicate_of'),
        'status': opp.get('status') or 'new',
        'updated_at': opp.get('updated_at') or now(),
    }


def _insert(conn, values):
    columns = ', '.join(values.keys())
    placeholders = ', '.join('?' * len(values))
    conn.execute(
        'INSERT INTO opportunities (' + columns + ') VALUES (' + placeholders + ')',
        tuple(values.values()),
    )


def _update_row(conn, values):
    opp_id = values['id']
    rest = {key: val for key, val in values.items() if key != 'id'}
    assignments = ', '.join(key + ' = ?' for key in rest.keys())
    conn.execute(
        'UPDATE opportunities SET ' + assignments + ' WHERE id = ?',
        (*rest.values(), opp_id),
    )


def _find_exact(conn, source, external_id):
    row = conn.execute(
        'SELECT * FROM opportunities WHERE source = ? AND external_id = ?',
        (source, external_id),
    ).fetchone()
    return _to_opp(row) if row is not None else None


def _find_duplicate(conn, opp):
    url = opp.get('canonical_url')
    if url:
        row = conn.execute(
            'SELECT * FROM opportunities WHERE canonical_url = ? ORDER BY discovered_at ASC, id ASC LIMIT 1',
            (url,),
        ).fetchone()
        if row is not None:
            return _to_opp(row)
    fp = opp.get('fingerprint')
    if fp:
        row = conn.execute(
            'SELECT * FROM opportunities WHERE fingerprint = ? ORDER BY discovered_at ASC, id ASC LIMIT 1',
            (fp,),
        ).fetchone()
        if row is not None:
            return _to_opp(row)
    return None


def _is_missing(value):
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) == 0
    return False


def _merge_evidence(existing, candidate):
    existing_evidence = existing.get('raw_evidence')
    if existing_evidence is None:
        existing_evidence = {}
    elif not isinstance(existing_evidence, dict):
        existing_evidence = {'value': existing_evidence}
    candidate_evidence = candidate.get('raw_evidence')
    if _is_missing(candidate_evidence):
        return existing_evidence
    base = {key: val for key, val in existing_evidence.items() if key != 'duplicates'}
    if not base:
        return candidate_evidence if isinstance(candidate_evidence, dict) else {'value': candidate_evidence}
    duplicates = existing_evidence.get('duplicates')
    if duplicates is None:
        duplicates = []
    elif isinstance(duplicates, list):
        duplicates = list(duplicates)
    else:
        duplicates = [duplicates]
    if candidate_evidence != base and candidate_evidence not in duplicates:
        duplicates.append(candidate_evidence)
    if not duplicates:
        return base
    merged_evidence = dict(base)
    merged_evidence['duplicates'] = duplicates
    return merged_evidence


def _refresh_update(conn, existing, candidate, refresh_content=False):
    merged = dict(existing)
    for key, value in candidate.items():
        if key in ('id', 'discovered_at', 'status', 'duplicate_of', 'updated_at', 'raw_evidence'):
            continue
        if refresh_content:
            if not _is_missing(value) and value != merged.get(key):
                merged[key] = value
            continue
        if _is_missing(merged.get(key)) and not _is_missing(value):
            merged[key] = value
    if refresh_content and not _is_missing(candidate.get('raw_evidence')):
        merged['raw_evidence'] = candidate['raw_evidence']
    else:
        merged['raw_evidence'] = _merge_evidence(existing, candidate)
    merged['id'] = existing['id']
    merged['discovered_at'] = existing['discovered_at']
    merged['status'] = existing['status']
    merged['duplicate_of'] = existing.get('duplicate_of')
    merged['updated_at'] = now()
    _update_row(conn, _row_values(merged))
    conn.commit()
    return existing['id']


def upsert(conn, opp: dict[str, Any]) -> tuple[str, bool]:
    '''Insert or update an opportunity.

    Dedup order: (source, external_id), then canonical_url, then fingerprint.
    An exact (source, external_id) re-import updates in place, keeping
    discovered_at and status. A cross-source match inserts a new row with
    duplicate_of pointing at the first matching row. Returns (id, created).
    '''
    candidate = dict(opp)
    candidate.setdefault('id', new_id('opp'))
    if not candidate.get('source'):
        raise ValueError('opportunity requires a source')
    if not candidate.get('external_id'):
        candidate['external_id'] = candidate.get('fingerprint') or fingerprint(
            candidate.get('title') or '', candidate.get('organization') or ''
        )
    if not candidate.get('fingerprint'):
        candidate['fingerprint'] = fingerprint(
            candidate.get('title') or '', candidate.get('organization') or ''
        )
    if candidate.get('status') not in STATUSES:
        candidate['status'] = 'new'
    exact = _find_exact(conn, candidate['source'], candidate['external_id'])
    if exact is not None:
        return _refresh_update(conn, exact, candidate, refresh_content=True), False
    existing = _find_duplicate(conn, candidate)
    if existing is not None:
        primary_id = existing.get('duplicate_of') or existing['id']
        if existing.get('duplicate_of') is None and existing.get('source') == candidate['source']:
            return _refresh_update(conn, existing, candidate), False
        candidate['duplicate_of'] = primary_id
    candidate['discovered_at'] = candidate.get('discovered_at') or now()
    candidate['updated_at'] = now()
    _insert(conn, _row_values(candidate))
    conn.commit()
    return candidate['id'], True


def get(conn, opp_id: str) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM opportunities WHERE id = ?', (opp_id,)).fetchone()
    return _to_opp(row) if row is not None else None


def _escape_like(value):
    return value.replace('!', '!!').replace('%', '!%').replace('_', '!_')


def _where(q=None, status=None, category=None, source=None, min_budget=None, deadline_before=None, min_score=None, freshness_days=None, include_duplicates=False, skills=None):
    conditions: list[str] = []
    params: list[Any] = []
    if not include_duplicates:
        conditions.append('o.duplicate_of IS NULL')
    if status is not None:
        if status not in STATUSES:
            raise ValueError('unknown status: ' + status)
        conditions.append('o.status = ?')
        params.append(status)
    if category is not None:
        conditions.append('o.category = ?')
        params.append(category)
    if source is not None:
        conditions.append('o.source = ?')
        params.append(source)
    if min_budget is not None:
        conditions.append('COALESCE(o.budget_max, o.budget_min) >= ?')
        params.append(min_budget)
    if deadline_before is not None:
        conditions.append('o.deadline IS NOT NULL AND o.deadline < ?')
        params.append(deadline_before)
    if min_score is not None:
        conditions.append('m.score >= ?')
        params.append(min_score)
    if freshness_days is not None:
        if freshness_days < 0:
            raise ValueError('freshness_days must be >= 0')
        cutoff = (datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=freshness_days)).isoformat().replace('+00:00', 'Z')
        conditions.append('o.discovered_at >= ?')
        params.append(cutoff)
    if q:
        like = '%' + _escape_like(q) + '%'
        conditions.append('(o.title LIKE ? ESCAPE ' + chr(39) + chr(33) + chr(39) + ' OR o.description LIKE ? ESCAPE ' + chr(39) + chr(33) + chr(39) + ' OR o.organization LIKE ? ESCAPE ' + chr(39) + chr(33) + chr(39) + ' OR o.skills LIKE ? ESCAPE ' + chr(39) + chr(33) + chr(39) + ')')
        params.extend((like, like, like, like))
    if skills:
        if isinstance(skills, str):
            skills = [skills]
        cleaned = []
        for skill in skills:
            item = str(skill).strip().lower()
            if item and item not in cleaned:
                cleaned.append(item)
        if cleaned:
            quote = chr(34)
            conditions.append('(' + ' OR '.join(['lower(o.skills) LIKE ? ESCAPE ' + chr(39) + chr(33) + chr(39)] * len(cleaned)) + ')')
            params.extend(['%' + quote + _escape_like(item) + quote + '%' for item in cleaned])
    where = ''
    if conditions:
        where = 'WHERE ' + ' AND '.join(conditions)
    return where, params


def list_opportunities(conn, q=None, status=None, category=None, source=None, min_budget=None, deadline_before=None, min_score=None, freshness_days=None, sort='freshness', limit=50, offset=0, include_duplicates=False, skills=None):
    '''List opportunities, newest discovered first; duplicates excluded by default.'''
    if sort not in _SORTS:
        raise ValueError('unknown sort: ' + str(sort))
    where, params = _where(q, status, category, source, min_budget, deadline_before, min_score, freshness_days, include_duplicates, skills)
    join = ''
    if min_score is not None or sort == 'score':
        join = ' LEFT JOIN matches m ON m.opportunity_id = o.id'
    rows = conn.execute(
        'SELECT o.* FROM opportunities o' + join + ' ' + where + ' ORDER BY ' + _SORTS[sort] + ' LIMIT ? OFFSET ?',
        (*params, limit, offset),
    ).fetchall()
    return [_to_opp(row) for row in rows]


def count(conn, **filters) -> int:
    where, params = _where(
        filters.get('q'),
        filters.get('status'),
        filters.get('category'),
        filters.get('source'),
        filters.get('min_budget'),
        filters.get('deadline_before'),
        filters.get('min_score'),
        filters.get('freshness_days'),
        filters.get('include_duplicates', False),
        filters.get('skills'),
    )
    join = ''
    if filters.get('min_score') is not None:
        join = ' LEFT JOIN matches m ON m.opportunity_id = o.id'
    row = conn.execute('SELECT COUNT(*) FROM opportunities o' + join + ' ' + where, params).fetchone()
    return int(row[0])


def set_status(conn, opp_id: str, status: str) -> bool:
    if status not in STATUSES:
        raise ValueError('unknown status: ' + status)
    cursor = conn.execute(
        'UPDATE opportunities SET status = ?, updated_at = ? WHERE id = ?',
        (status, now(), opp_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def expire_stale(conn, at: str | None = None) -> int:
    '''Mark new/shortlisted opportunities with a past deadline as expired.'''
    stamp = at or now()
    cursor = conn.execute(
        'UPDATE opportunities SET status = ?, updated_at = ? '
        'WHERE deadline IS NOT NULL AND deadline < ? AND status IN (?, ?)',
        ('expired', stamp, stamp, _EXPIRABLE[0], _EXPIRABLE[1]),
    )
    conn.commit()
    return cursor.rowcount
