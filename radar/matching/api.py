'''FastAPI router for matches.'''
from __future__ import annotations

import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Query

try:
    from radar.db import get_conn
except ImportError:  # pragma: no cover - radar.db lands with model-core
    def get_conn():
        raise RuntimeError('radar.db not available')

from .scorer import score as _score
from .store import _load_opportunities, _load_profile, _load_history, get_match as _get_match, list_matches, rank as _rank, save_match

router = APIRouter(prefix='/api/matches', tags=['matches'])


@router.get('')
def list_matches_endpoint(min_score: float = Query(0), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), conn: sqlite3.Connection = Depends(get_conn)):
    return list_matches(conn, min_score=min_score, limit=limit, offset=offset)


@router.post('/rank')
def rank_endpoint(min_score: float = Query(0), limit: int = Query(50, ge=1, le=200), conn: sqlite3.Connection = Depends(get_conn)):
    return _rank(conn, min_score=min_score, limit=limit)


@router.get('/{opp_id}')
def get_match_endpoint(opp_id: str, conn: sqlite3.Connection = Depends(get_conn)):
    saved = _get_match(conn, opp_id)
    if saved is not None:
        return saved
    for opp in _load_opportunities(conn):
        if opp.get('id') == opp_id:
            profile = _load_profile(conn) or {}
            history = _load_history(conn)
            result = _score(opp, profile, history)
            return save_match(conn, opp_id, result)
    raise HTTPException(status_code=404, detail='match not found')
