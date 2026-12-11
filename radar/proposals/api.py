'''HTTP API for proposals.'''
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from radar import audit
from radar.db import get_conn
from radar.gateway.base import GatewayError, get_gateway
from radar.opportunities import store as opportunities_store
from radar.proposals import store
from radar.proposals.research import research as research_notes

router = APIRouter(prefix='/api/proposals', tags=['proposals'])


def _proposal_or_404(proposal: dict[str, Any] | None) -> dict[str, Any]:
    if proposal is None:
        raise HTTPException(status_code=404, detail='proposal not found')
    return proposal


@router.get('')
def list_proposals(status: str | None = None, opportunity_id: str | None = None, limit: int = 50, offset: int = 0, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return {'items': store.list_proposals(conn, status=status, opportunity_id=opportunity_id, limit=limit, offset=offset)}


@router.post('', status_code=201)
def create_proposal(body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    from radar.proposals import engine

    opportunity_id = body.get('opportunity_id')
    if not opportunity_id:
        raise HTTPException(status_code=400, detail='opportunity_id is required')
    try:
        proposal = engine.draft(conn, opportunity_id, created_by='user')
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    audit.record(conn, 'user', 'proposal.create', proposal['id'])
    return proposal


@router.post('/research/{opportunity_id}')
def research_opportunity(opportunity_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    opp = opportunities_store.get(conn, opportunity_id)
    if opp is None:
        raise HTTPException(status_code=404, detail='opportunity not found')
    try:
        notes = research_notes(conn, opp, get_gateway())
    except GatewayError as exc:
        raise HTTPException(status_code=502, detail='provider failed') from exc
    source_url = opp.get('canonical_url')
    return {'opportunity_id': opportunity_id, 'notes': notes, 'research': notes, 'source_url': source_url, 'source_citation_url': source_url, 'title': opp.get('title'), 'source': opp.get('source')}


@router.get('/{proposal_id}')
def get_proposal(proposal_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    proposal = _proposal_or_404(store.get_proposal(conn, proposal_id))
    return {**proposal, 'versions': store.list_versions(conn, proposal_id), 'current': store.get_current_version(conn, proposal_id)}


@router.get('/{proposal_id}/versions/{n}')
def get_proposal_version(proposal_id: str, n: int, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    version = store.get_version(conn, proposal_id, n)
    if version is None:
        raise HTTPException(status_code=404, detail='proposal version not found')
    return version


@router.post('/{proposal_id}/versions', status_code=201)
def add_proposal_version(proposal_id: str, body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    _proposal_or_404(store.get_proposal(conn, proposal_id))
    current = store.get_current_version(conn, proposal_id)
    try:
        version = store.add_version(
            conn,
            proposal_id,
            body_md=body.get('body_md', ''),
            sections=body.get('sections'),
            pricing=body.get('pricing'),
            claims=current.get('claims') if current else None,
            unsupported=current.get('unsupported') if current else None,
            created_by='user',
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    audit.record(conn, 'user', 'proposal.version_add', proposal_id)
    return version


@router.post('/{proposal_id}/revise')
def revise_proposal(proposal_id: str, body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    from radar.proposals import engine

    instructions = body.get('instructions')
    if not instructions or not str(instructions).strip():
        raise HTTPException(status_code=400, detail='instructions is required')
    try:
        proposal = engine.revise(conn, proposal_id, instructions, created_by='user')
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    audit.record(conn, 'user', 'proposal.revise', proposal_id)
    return proposal


@router.post('/{proposal_id}/status')
def set_proposal_status(proposal_id: str, body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        updated = store.set_status(conn, proposal_id, body.get('status'))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit.record(conn, 'user', 'proposal.status', proposal_id)
    return updated
