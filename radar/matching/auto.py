'''Auto-rank open opportunities and notify once per strong match.'''
from __future__ import annotations

import sqlite3
from typing import Any

from radar.matching.store import rank as _rank
from radar.notify import list_notifications, notify as _notify


def _threshold(conn: sqlite3.Connection, min_score: float | None) -> float:
    if min_score is not None:
        return float(min_score)
    try:
        from radar.policy.engine import get_policy

        return float(get_policy(conn)['config'].get('min_match_score', 70))
    except Exception:
        return 70.0


def _body(result: dict[str, Any]) -> str:
    explanation = (result or {}).get('explanation') or []
    if isinstance(explanation, str):
        explanation = [explanation]
    return ' '.join(str(s).strip() for s in explanation[:2] if str(s).strip())


def rank_and_notify(conn: sqlite3.Connection, min_score: float | None = None) -> dict:
    threshold = _threshold(conn, min_score)
    ranked = _rank(conn, limit=10000)
    notified_links = {n.get('link') for n in list_notifications(conn) if n.get('link')}
    notified = 0
    for entry in ranked:
        score = float(entry.get('score', 0) or 0)
        if score < threshold:
            continue
        opp_id = entry.get('opportunity_id')
        if not opp_id:
            continue
        link = f'opportunity.html?id={opp_id}'
        if link in notified_links:
            continue
        title = f"{score:g} match: {entry.get('title') or opp_id}"
        _notify(conn, 'match', title, _body(entry.get('result') or {}), link)
        notified_links.add(link)
        notified += 1
    return {'ranked': len(ranked), 'notified': notified, 'threshold': threshold}
