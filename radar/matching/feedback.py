"""Observed owner outcomes used by the explanatory history component.

This is a transparent prior, not a trained predictor. Mock submissions never
contribute evidence. A no_reply submission is the absence of an outcome, not
an observed result: it never displaces a won/lost record, and a won/lost
record displaces it. A project is counted once, using its latest observed outcome.
"""
from __future__ import annotations


def outcome_history(conn) -> list[dict]:
    from radar.submissions.adapters import is_real_adapter
    records = {}
    for row in conn.execute(
        "SELECT id, category, status, updated_at FROM opportunities "
        "WHERE duplicate_of IS NULL AND status IN ('won','lost')"
    ):
        records[row['id']] = {
            'opportunity_id': row['id'], 'category': row['category'],
            'status': row['status'], 'observed_at': row['updated_at'],
            'evidence': 'owner-recorded opportunity outcome',
        }
    for row in conn.execute(
        "SELECT s.id, s.opportunity_id, s.adapter, s.outcome, s.updated_at, o.category "
        "FROM submissions s JOIN opportunities o ON o.id=s.opportunity_id "
        "WHERE s.status='submitted' "
        "AND s.outcome IN ('won','lost','no_reply') AND o.duplicate_of IS NULL "
        "ORDER BY s.updated_at, s.id"
    ):
        if not is_real_adapter(row['adapter']):
            continue
        existing = records.get(row['opportunity_id'])
        if existing and row['outcome'] == 'no_reply' and existing.get('status') in ('won', 'lost'):
            continue
        if existing and existing.get('status') == 'no_reply' and row['outcome'] in ('won', 'lost'):
            pass
        elif existing and str(existing.get('observed_at') or '') > str(row['updated_at'] or ''):
            continue
        records[row['opportunity_id']] = {
            'opportunity_id': row['opportunity_id'], 'category': row['category'],
            'status': row['outcome'], 'observed_at': row['updated_at'],
            'evidence': 'submission:' + row['id'],
        }
    return list(records.values())
