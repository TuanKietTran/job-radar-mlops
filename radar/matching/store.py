'''Match persistence and ranking.

Reads opportunities through radar.opportunities.store when it exists,
otherwise directly from the opportunities table (column-aware, so a
later 0002 schema still works). Reads the profile through
radar.profile.store.get_profile with a direct-SQL fallback.
'''
from __future__ import annotations

import sqlite3
from typing import Any

from radar.db import dumps, loads, now

from .scorer import score as _score

_JSON_FIELDS = ('requirements', 'deliverables', 'skills', 'eligibility', 'raw_evidence')


def _table_exists(conn, name):
    row = conn.execute('SELECT 1 FROM sqlite_master WHERE type = ? AND name = ?', ('table', name)).fetchone()
    return row is not None


def _opp_table(conn):
    for name in ('opportunities', 'opps'):
        if _table_exists(conn, name):
            return name
    return None


def _decode_opp(row):
    opp = dict(row)
    for field in _JSON_FIELDS:
        if field in opp and isinstance(opp[field], str):
            try:
                opp[field] = loads(opp[field])
            except Exception:
                opp[field] = []
    if 'remote' in opp and opp['remote'] is not None:
        opp['remote'] = bool(opp['remote'])
    return opp


def _load_opportunities(conn):
    try:
        from radar.opportunities.store import list_opportunities

        return list_opportunities(conn, limit=-1)
    except Exception:
        pass
    table = _opp_table(conn)
    if table is None:
        return []
    rows = conn.execute('SELECT * FROM ' + table).fetchall()
    return [_decode_opp(row) for row in rows]


def _load_profile(conn):
    profile = None
    try:
        from radar.profile.store import get_profile

        profile = get_profile(conn)
    except Exception:
        pass
    if profile is None and _table_exists(conn, 'profile'):
        row = conn.execute('SELECT data FROM profile WHERE id = ?', ('me',)).fetchone()
        if row is not None:
            data = loads(row['data']) or {}
            data.setdefault('id', 'me')
            profile = data
    if profile is None:
        profile = {}
    if 'portfolio' not in profile:
        try:
            from radar.profile.store import list_portfolio

            profile['portfolio'] = [item for item in list_portfolio(conn) if item.get('verified')]
        except Exception:
            pass
    _merge_cv_variants(conn, profile)
    return profile


def _merge_cv_variants(conn, profile):
    '''Add the owner's CV variants (their own documents) to the scoring profile:
    CV skills join the skill map, CV text joins the summary used for similarity.'''
    if not _table_exists(conn, 'profile_variants'):
        return
    rows = conn.execute('SELECT headline, skills, cv_text FROM profile_variants').fetchall()
    if not rows:
        return
    skills = list(profile.get('skills') or [])
    known = {str(s.get('name', '')).lower() for s in skills if isinstance(s, dict)}
    texts = [profile.get('summary') or '']
    for row in rows:
        for name in loads(row['skills']) or []:
            if isinstance(name, str) and name.strip() and name.lower() not in known:
                skills.append({'name': name, 'level': 3, 'years': 0})
                known.add(name.lower())
        texts.append(row['headline'] or '')
        texts.append(row['cv_text'] or '')
    profile['skills'] = skills
    profile['summary'] = ' '.join(t for t in texts if t)


def _load_history(conn):
    from .feedback import outcome_history
    return [item for item in outcome_history(conn) if item['status'] in ('won', 'lost')]


def save_match(conn, opp_id, result):
    scored_at = result.get('scored_at') or now()
    stored = dict(result)
    stored['scored_at'] = scored_at
    conn.execute(
        'INSERT INTO matches (opportunity_id, score, result, scored_at) VALUES (?, ?, ?, ?) '
        'ON CONFLICT(opportunity_id) DO UPDATE SET score = excluded.score, result = excluded.result, scored_at = excluded.scored_at',
        (opp_id, float(result.get('score', 0.0)), dumps(stored), scored_at),
    )
    conn.commit()
    return get_match(conn, opp_id)


def get_match(conn, opp_id):
    row = conn.execute('SELECT opportunity_id, score, result, scored_at FROM matches WHERE opportunity_id = ?', (opp_id,)).fetchone()
    if row is None:
        return None
    return {
        'opportunity_id': row['opportunity_id'],
        'score': row['score'],
        'result': loads(row['result']),
        'scored_at': row['scored_at'],
    }


def list_matches(conn, min_score=0, limit=50, offset=0):
    rows = conn.execute(
        'SELECT opportunity_id, score, result, scored_at FROM matches WHERE score >= ? ORDER BY score DESC LIMIT ? OFFSET ?',
        (float(min_score), int(limit), int(offset)),
    ).fetchall()
    return [
        {
            'opportunity_id': row['opportunity_id'],
            'score': row['score'],
            'result': loads(row['result']),
            'scored_at': row['scored_at'],
        }
        for row in rows
    ]


def rank(conn, min_score=0, limit=50):
    profile = _load_profile(conn) or {}
    opps = _load_opportunities(conn)
    history = _load_history(conn)
    ranked = []
    for opp in opps:
        if str(opp.get('status') or '').lower() == 'ignored':
            continue
        if opp.get('duplicate_of'):
            continue
        opp_id = opp.get('id')
        if not opp_id:
            continue
        result = _score(opp, profile, history)
        saved = save_match(conn, opp_id, result)
        entry = dict(saved)
        entry['title'] = opp.get('title')
        entry['category'] = opp.get('category')
        entry['status'] = opp.get('status')
        ranked.append(entry)
    ranked.sort(key=lambda item: item['score'], reverse=True)
    return [item for item in ranked if item['score'] >= float(min_score)][: int(limit)]
