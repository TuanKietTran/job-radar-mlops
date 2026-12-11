'''HTTP API for stored credentials.'''
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from radar.credentials import store
from radar.db import get_conn

router = APIRouter(prefix='/api/credentials', tags=['credentials'])

_PLATFORM_RE = re.compile(r'^[a-z0-9_-]{2,40}$')
_JSON_SECRET_KINDS = frozenset({'storage_state', 'cookies'})


@router.get('')
def list_credentials(platform: str | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    return store.list_credentials(conn, platform=platform)


@router.get('/platforms')
def list_platforms() -> dict[str, Any]:
    return {'platforms': sorted(store.PLATFORM_HOSTS), 'hosts': store.PLATFORM_HOSTS, 'kinds': list(store.KINDS)}


@router.post('', status_code=201)
def add_credential(body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    platform = body.get('platform')
    kind = body.get('kind')
    secret = body.get('secret')
    if not isinstance(platform, str) or (platform not in store.PLATFORM_HOSTS and not _PLATFORM_RE.match(platform)):
        raise HTTPException(status_code=422, detail='invalid platform')
    if secret is None:
        raise HTTPException(status_code=422, detail='secret is required')
    if kind in _JSON_SECRET_KINDS and isinstance(secret, str):
        try:
            secret = json.loads(secret)
        except ValueError:
            pass
    try:
        return store.add_credential(conn, platform, kind, secret, label=body.get('label'), account_hint=body.get('account_hint'), expires_at=body.get('expires_at'))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch('/{cred_id}')
def patch_credential(cred_id: str, body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    if 'enabled' not in body or not isinstance(body['enabled'], bool):
        raise HTTPException(status_code=400, detail='enabled must be a boolean')
    updated = store.set_enabled(conn, cred_id, body['enabled'])
    if updated is None:
        raise HTTPException(status_code=404, detail='credential not found')
    return updated


@router.delete('/{cred_id}', status_code=204)
def delete_credential(cred_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> None:
    if not store.delete_credential(conn, cred_id):
        raise HTTPException(status_code=404, detail='credential not found')
    return None


@router.post('/{cred_id}/verify')
def verify_credential_endpoint(cred_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    if store.get_credential(conn, cred_id) is None:
        raise HTTPException(status_code=404, detail='credential not found')
    from radar.credentials import verify
    return verify.verify_credential(conn, cred_id)
