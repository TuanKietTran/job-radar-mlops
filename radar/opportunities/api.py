'''HTTP API for opportunities.'''

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from radar.db import get_conn
from .model import STATUSES
from .normalize import normalize
from .store import count as count_opportunities
from .store import get as get_opportunity
from .store import list_opportunities as list_stored
from .store import set_status as set_stored_status
from .store import SORTS
from .store import upsert as upsert_opportunity

router = APIRouter(prefix='/api/opportunities', tags=['opportunities'])


class StatusBody(BaseModel):
    status: str


@router.get('')
def list_endpoint(
    q: str | None = None,
    status: str | None = None,
    category: str | None = None,
    source: str | None = None,
    min_budget: float | None = Query(default=None, ge=0),
    deadline_before: str | None = None,
    min_score: float | None = Query(default=None, ge=0),
    freshness_days: int | None = Query(default=None, ge=0),
    skills: list[str] | None = Query(default=None),
    sort: str = 'freshness',
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    conn=Depends(get_conn),
):
    if status is not None and status not in STATUSES:
        raise HTTPException(status_code=422, detail='unknown status: ' + status)
    if sort not in SORTS:
        raise HTTPException(status_code=422, detail='unknown sort: ' + sort)
    parsed_skills = []
    if skills:
        for raw in skills:
            for part in str(raw).split(','):
                skill = part.strip().lower()
                if skill and skill not in parsed_skills:
                    parsed_skills.append(skill)
    filters = dict(q=q, status=status, category=category, source=source, min_budget=min_budget, deadline_before=deadline_before, min_score=min_score, freshness_days=freshness_days, skills=parsed_skills or None)
    items = list_stored(conn, limit=limit, offset=offset, sort=sort, **filters)
    total = count_opportunities(conn, **filters)
    return {'items': items, 'total': total}


@router.get('/{opp_id}')
def get_endpoint(opp_id: str, conn=Depends(get_conn)):
    opp = get_opportunity(conn, opp_id)
    if opp is None:
        raise HTTPException(status_code=404, detail='opportunity not found')
    return opp


@router.post('/{opp_id}/status')
def set_status_endpoint(opp_id: str, body: StatusBody, conn=Depends(get_conn)):
    if body.status not in STATUSES:
        raise HTTPException(status_code=422, detail='unknown status: ' + body.status)
    if not set_stored_status(conn, opp_id, body.status):
        raise HTTPException(status_code=404, detail='opportunity not found')
    return get_opportunity(conn, opp_id)


@router.post('/import')
def import_endpoint(payload: dict, conn=Depends(get_conn)):
    source = payload.get('source') or 'manual'
    opp = normalize(payload, str(source))
    opp_id, created = upsert_opportunity(conn, opp)
    return {'id': opp_id, 'created': created, 'opportunity': get_opportunity(conn, opp_id)}
