'''HTTP API for the model gateway (no secrets in any response).'''
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..config import load_settings
from ..db import dumps, get_conn, loads, now
from . import agent_service
from .base import GatewayError, get_gateway
from .traces import get_trace, list_traces

router = APIRouter(prefix='/api/gateway', tags=['gateway'])
agent_router = APIRouter(prefix='/api/agent', tags=['agent'])


class RoutesBody(BaseModel):
    routes: dict[str, str]


class TestBody(BaseModel):
    prompt: str = 'Say hello in one short sentence.'
    model: str | None = None


class AgentSessionBody(BaseModel):
    title: str | None = None


class AgentMessageBody(BaseModel):
    content: str | None = None
    message: str | None = None


def _resolved_config(settings):
    '''Return (base_url, api_key_set, config_source) for the config endpoint.

    Env wins only when both MUSE_BASE_URL and MUSE_API_KEY are set.
    Otherwise resolve through radar.gateway.museproxy.config, which
    reads only MUSE_PROXY_CONFIG; a missing or unusable file (or no
    env/file config at all) reports no usable config. The key itself
    is never returned or logged here.'''
    if settings.muse_base_url and settings.muse_api_key:
        return settings.muse_base_url, True, 'env'
    try:
        from .museproxy.config import MuseConfigError, load_config
        config = load_config()
    except MuseConfigError:
        return settings.muse_base_url, False, 'env' if settings.muse_base_url else 'none'
    return config.base_url, True, 'file'


@router.get('/config')
def gateway_config():
    settings = load_settings()
    base_url, api_key_set, config_source = _resolved_config(settings)
    transport = 'mock' if settings.llm_provider == 'mock' else (os.environ.get('MUSE_TRANSPORT', 'session') if api_key_set else 'unconfigured')
    return {'provider': settings.llm_provider, 'model': settings.muse_model, 'base_url': base_url,
            'api_key_set': api_key_set, 'config_source': config_source,
            'timeout_seconds': settings.muse_timeout_seconds, 'allow_fallback': settings.llm_allow_fallback,
            'transport': transport, 'structured_validation': 'local JSON Schema 2020-12',
            'streaming': 'buffered completed Muse messages' if transport == 'session' else 'text deltas',
            'token_usage': 'not reported by session transport' if transport == 'session' else 'provider reported (mock estimates offline)'}


@router.get('/routes')
def gateway_routes(conn=Depends(get_conn)):
    row = conn.execute('SELECT value FROM settings_kv WHERE key = ?', ('gateway.routes',)).fetchone()
    if row is None or row[0] is None:
        return {'routes': {}}
    try:
        routes = loads(row[0])
    except (ValueError, TypeError):
        routes = {}
    return {'routes': routes if isinstance(routes, dict) else {}}


@router.put('/routes')
def set_gateway_routes(body: RoutesBody, conn=Depends(get_conn)):
    for role, model in body.routes.items():
        if not isinstance(role, str) or not isinstance(model, str) or not model:
            raise HTTPException(status_code=422, detail='routes must map role names to non-empty model names')
    conn.execute('INSERT INTO settings_kv (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at', ('gateway.routes', dumps(body.routes), now()))
    conn.commit()
    return {'routes': body.routes}


@router.get('/traces')
def gateway_traces(limit: int = 50, offset: int = 0, provider: str | None = None, status: str | None = None, conn=Depends(get_conn)):
    return {'traces': list_traces(conn, limit=limit, offset=offset, provider=provider, status=status)}


@router.get('/traces/{trace_id}')
def gateway_trace(trace_id: str, conn=Depends(get_conn)):
    trace = get_trace(conn, trace_id)
    if trace is None:
        raise HTTPException(status_code=404, detail='trace not found')
    return trace


@router.post('/test')
def gateway_test(body: TestBody, conn=Depends(get_conn)):
    settings = load_settings()
    gateway = get_gateway(settings)
    completion = gateway.complete([{'role': 'user', 'content': body.prompt}], model=body.model, conn=conn, prompt_id='gateway.test')
    return {'text': completion.text, 'model': completion.model, 'usage': completion.usage, 'cost': completion.cost, 'trace_id': completion.trace_id, 'latency_ms': completion.latency_ms}


@agent_router.post('/sessions')
def create_agent_session(body: AgentSessionBody | None = None, conn=Depends(get_conn)):
    return agent_service.create_session(conn, title=body.title if body else None)


@agent_router.get('/sessions/{session_id}')
def get_agent_session(session_id: str, conn=Depends(get_conn)):
    session = agent_service.get_session(conn, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail='agent session not found')
    return session


@agent_router.post('/sessions/{session_id}/messages')
def post_agent_message(session_id: str, body: AgentMessageBody, conn=Depends(get_conn)):
    content = (body.content or body.message or '').strip()
    if not content:
        raise HTTPException(status_code=422, detail='content is required')
    try:
        result = agent_service.post_message(conn, session_id, content)
    except ValueError:
        raise HTTPException(status_code=404, detail='agent session not found') from None
    except GatewayError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    result['text'] = result['message']['content']
    return result
