'''HTTP API for the autonomy policy engine.'''
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from radar.db import get_conn
from radar.policy import engine

router = APIRouter(prefix='/api/policy', tags=['policy'])


def _policy_or_400(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get('')
@router.get('/')
def get_policy(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return engine.get_policy(conn)


@router.put('')
@router.put('/')
def put_policy(payload: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return _policy_or_400(engine.update_policy, conn, **payload)


@router.post('/mode')
def set_mode(payload: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    mode = payload.get('mode')
    if not mode:
        raise HTTPException(status_code=400, detail='mode is required.')
    return _policy_or_400(engine.set_mode, conn, mode, payload.get('owner_confirmed', False))


@router.post('/pause')
def pause_policy(payload: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return engine.pause(conn, payload.get('scope', 'all'), payload.get('reason'))


@router.post('/resume')
def resume_policy(payload: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return engine.resume(conn, payload.get('scope', 'all'))


@router.post('/decide')
def decide(payload: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    action = payload.get('action')
    if not action:
        raise HTTPException(status_code=400, detail='action is required.')
    ctx: dict[str, Any] = {}
    ctx.update(payload.get('ctx') or {})
    ctx.update(payload.get('context') or {})
    for key, value in payload.items():
        if key not in ('action', 'ctx', 'context'):
            ctx.setdefault(key, value)
    return engine.decide(conn, action, ctx)
