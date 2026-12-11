'''Autopilot plan API: what the autopilot would do next.'''
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, Query

try:
    from radar.db import get_conn, loads
except ImportError:
    def get_conn():
        raise RuntimeError('radar.db not available')
    def loads(value):
        import json
        return json.loads(value)

from radar.matching.eligibility import eligible
from radar.matching.store import _load_opportunities, list_matches
from radar.profile.cv_import import best_variant_for
from radar.workflows.autopilot import choose_adapter

router = APIRouter(prefix='/api/autopilot', tags=['autopilot'])

_IN_FLIGHT = ('approved', 'running', 'awaiting_approval', 'challenge')


def _count(conn, statuses):
    try:
        placeholders = ', '.join(['?'] * len(statuses))
        row = conn.execute('SELECT COUNT(*) FROM submissions WHERE status IN (' + placeholders + ')', tuple(statuses)).fetchone()
        return int(row[0])
    except Exception:
        return 0


def _target(conn):
    try:
        from radar.policy.engine import get_policy
        target = (get_policy(conn).get('config') or {}).get('submission_target_total')
        return int(target) if target is not None else None
    except Exception:
        return None


def _plan_item(conn, opp, score):
    ok, reason = eligible(opp)
    route, route_reason = choose_adapter(conn, opp)
    variant = None
    try:
        variant = best_variant_for(conn, opp)
    except Exception:
        variant = None
    cv = None
    if variant is not None:
        cv = {'name': variant.get('name'), 'fit_score': variant.get('fit_score')}
    return {
        'opportunity_id': opp.get('id'),
        'title': opp.get('title'),
        'organization': opp.get('organization') or opp.get('company'),
        'source': opp.get('source'),
        'score': score,
        'eligible': ok,
        'eligibility_reason': reason,
        'route': route,
        'route_reason': route_reason,
        'cv': cv,
    }


@router.get('/plan')
def plan_endpoint(limit: int = Query(40, ge=1, le=200), conn: sqlite3.Connection = Depends(get_conn)):
    opps = {opp.get('id'): opp for opp in _load_opportunities(conn)}
    items = []
    for match in list_matches(conn, limit=limit):
        opp = opps.get(match.get('opportunity_id'))
        if opp is None:
            continue
        items.append(_plan_item(conn, opp, match.get('score')))
    counts = {
        'eligible_with_route': sum(1 for item in items if item['eligible'] and item['route']),
        'submitted': _count(conn, ('submitted',)),
        'in_flight': _count(conn, _IN_FLIGHT),
        'target': _target(conn),
    }
    return {'items': items, 'counts': counts}


@router.get('/runs')
def runs_endpoint(limit: int = Query(10, ge=1, le=50), conn: sqlite3.Connection = Depends(get_conn)):
    items = []
    try:
        rows = conn.execute(
            'SELECT at, detail FROM audit_log WHERE action = ? ORDER BY at DESC LIMIT ?',
            ('autopilot.run', int(limit)),
        ).fetchall()
        for row in rows:
            detail = row['detail']
            if isinstance(detail, str):
                try:
                    detail = loads(detail)
                except Exception:
                    detail = {}
            if not isinstance(detail, dict):
                detail = {}
            items.append({'at': row['at'], 'detail': detail})
    except Exception:
        items = []
    return {'items': items}
