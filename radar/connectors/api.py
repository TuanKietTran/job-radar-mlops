'''HTTP API for connector sources.'''

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from radar.db import get_conn
from radar.connectors import registry as registry_mod
from radar.connectors.runner import run_source
from radar.connectors.store import create_source, delete_source, get_source, list_sources, update_source

router = APIRouter(prefix='/api/sources', tags=['sources'])


class SourceCreate(BaseModel):
    name: str
    kind: str
    config: dict = Field(default_factory=dict)
    enabled: bool = True
    schedule_minutes: int = 60


class SourceUpdate(BaseModel):
    name: str | None = None
    kind: str | None = None
    config: dict | None = None
    enabled: bool | None = None
    schedule_minutes: int | None = None


@router.get('/kinds')
def list_kinds():
    '''List registered connector kinds with descriptions.'''
    registry_mod.load_builtin()
    kinds = []
    for kind in registry_mod.list_kinds():
        try:
            connector = registry_mod.get(kind)
            description = connector.description or ''
        except Exception:
            description = ''
        kinds.append({'kind': kind, 'description': description})
    return kinds


@router.get('')
def list_all(conn=Depends(get_conn)):
    return list_sources(conn)


@router.post('', status_code=201)
def create(payload: SourceCreate, conn=Depends(get_conn)):
    return create_source(conn, payload.name, payload.kind, config=payload.config, enabled=payload.enabled, schedule_minutes=payload.schedule_minutes)


@router.get('/{source_id}')
def get_one(source_id: str, conn=Depends(get_conn)):
    found = get_source(conn, source_id)
    if found is None:
        raise HTTPException(status_code=404, detail='source not found')
    return found


@router.patch('/{source_id}')
def patch_one(source_id: str, payload: SourceUpdate, conn=Depends(get_conn)):
    found = get_source(conn, source_id)
    if found is None:
        raise HTTPException(status_code=404, detail='source not found')
    fields = payload.model_dump(exclude_unset=True)
    return update_source(conn, source_id, **fields)


@router.delete('/{source_id}')
def delete_one(source_id: str, conn=Depends(get_conn)):
    found = get_source(conn, source_id)
    if found is None:
        raise HTTPException(status_code=404, detail='source not found')
    delete_source(conn, source_id)
    return {'deleted': True, 'id': source_id}


@router.post('/{source_id}/run')
def run_one(source_id: str, conn=Depends(get_conn)):
    found = get_source(conn, source_id)
    if found is None:
        raise HTTPException(status_code=404, detail='source not found')
    registry_mod.load_builtin()
    result = run_source(conn, source_id)
    if result.get('status') == 'skipped':
        raise HTTPException(status_code=409, detail='source disabled')
    if result.get('status') == 'error':
        errors = result.get('errors') or []
        raise HTTPException(status_code=502, detail=errors[0] if errors else 'source run failed')
    return result
