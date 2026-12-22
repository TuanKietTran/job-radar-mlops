"""FastAPI application assembly for Project Radar."""
from __future__ import annotations

import importlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware
from radar.auth import LOGIN_PATH, PUBLIC_API_PATHS, auth_disabled, is_authenticated, is_public_browser_path, router as auth_router, safe_next

logger = logging.getLogger(__name__)

__version__ = "0.1.0"

# (label, [(module, attribute), ...]) — first importable candidate wins.
# Labels are the router names reported by GET /api/health.
_ROUTERS: list[tuple[str, list[tuple[str, str]]]] = [
    ("system", [("radar.api.system", "router")]),
    ("overview", [("radar.api.overview", "router")]),
    ("analytics", [("radar.api.analytics", "router")]),
    ("mlops", [("radar.api.mlops", "router")]),
    ("opportunities", [("radar.opportunities.api", "router")]),
    ("sources", [("radar.connectors.api", "router"), ("radar.sources.api", "router")]),
    ("profile", [("radar.profile.api", "router")]),
    ("profile_variants", [("radar.profile.variants_api", "router")]),
    ("credentials", [("radar.credentials.api", "router")]),
    ("matches", [("radar.matching.api", "router"), ("radar.matches.api", "router"), ("radar.match.api", "router")]),
    ("agents", [("radar.agents.api", "router")]),
    ("tasks", [("radar.agents.api", "tasks_router")]),
    ("gateway", [("radar.gateway.api", "router")]),
    ("agent", [("radar.gateway.api", "agent_router")]),
    ("proposals", [("radar.proposals.api", "router")]),
    ("submissions", [("radar.submissions.api", "router"), ("radar.submit.api", "router")]),
    ("approvals", [("radar.submissions.api", "approvals_router")]),
    ("challenges", [("radar.submissions.api", "challenges_router")]),
    ("policy", [("radar.policy.api", "router")]),
    ("workflows", [("radar.workflows.api", "router")]),
    ("autopilot", [("radar.workflows.plan_api", "router")]),
]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    from radar.db import connect, migrate

    conn = connect()
    try:
        migrate(conn)
    finally:
        conn.close()
    yield


class _NoCacheStaticFiles(StaticFiles):
    '''Static files that force revalidation for html/js/css.'''

    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        if Path(full_path).suffix.lower() in {'.html', '.js', '.css'}:
            response.headers['Cache-Control'] = 'no-cache'
        return response


def create_app() -> FastAPI:
    """Build the Project Radar FastAPI app.

    Fail-closed: every router in _ROUTERS is required, and a router that
    cannot be loaded from any candidate raises RuntimeError instead of
    being skipped. GET /api/health reports routers_missing, which is
    empty on a successful build. CORS origins come from RADAR_CORS_ORIGINS.
    """
    app = FastAPI(title="Project Radar", version=__version__, lifespan=_lifespan)
    cors_origins = [o.strip() for o in os.environ.get('RADAR_CORS_ORIGINS', 'tauri://localhost,http://tauri.localhost,https://tauri.localhost').split(',') if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
        allow_headers=['Authorization', 'Content-Type'],
    )
    app.include_router(auth_router)
    @app.middleware('http')
    async def _auth_middleware(request, call_next):
        if request.method == 'OPTIONS':
            return await call_next(request)
        path = request.url.path
        if path.startswith('/api/'):
            public = path.rstrip('/') in PUBLIC_API_PATHS
            if not public and not auth_disabled() and not is_authenticated(request):
                return JSONResponse(status_code=401, content={'detail': 'authentication required'})
            return await call_next(request)
        if auth_disabled() or is_authenticated(request):
            if path == LOGIN_PATH:
                return RedirectResponse(url=safe_next(request.query_params.get('next')), status_code=303)
            return await call_next(request)
        if is_public_browser_path(path):
            return await call_next(request)
        if path == '/' or path.endswith('.html'):
            return RedirectResponse(url=LOGIN_PATH + '?next=' + path, status_code=303)
        return await call_next(request)
    loaded: list[str] = []
    missing: list[str] = []
    for label, candidates in _ROUTERS:
        router = None
        last_exc = None
        for module_name, attr in candidates:
            try:
                module = importlib.import_module(module_name)
                router = getattr(module, attr)
                break
            except (ImportError, AttributeError) as exc:
                logger.warning("router %s: cannot load %s.%s: %s", label, module_name, attr, exc)
                last_exc = exc
                continue
            except Exception as exc:
                logger.warning("router %s: failed to load %s.%s", label, module_name, attr, exc_info=True)
                last_exc = exc
                continue
        if router is None:
            raise RuntimeError(f"required router {label} failed to load from {candidates}") from last_exc
        app.include_router(router)
        loaded.append(label)
    app.state.routers_loaded = loaded
    app.state.routers_missing = missing
    web_dir = Path(__file__).resolve().parent.parent / "web"
    if web_dir.is_dir():
        app.mount("/", _NoCacheStaticFiles(directory=str(web_dir), html=True), name="web")
    else:
        logger.warning("static frontend dir %s missing; serving API only", web_dir)
    return app
