"""HTTP API for the professional profile and portfolio."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from radar import audit
from radar.db import get_conn
from radar.profile import store
from radar.profile import github_import

router = APIRouter(prefix="/api/profile", tags=["profile"])


def _profile_or_404(profile: dict[str, Any] | None) -> dict[str, Any]:
    if profile is None:
        raise HTTPException(status_code=404, detail="profile not set")
    return profile


@router.get("")
def get_profile(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return _profile_or_404(store.get_profile(conn))


@router.put("")
def put_profile(body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return store.upsert_profile(conn, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/portfolio")
def list_portfolio(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    return store.list_portfolio(conn)


@router.post("/portfolio", status_code=201)
def add_portfolio_item(body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return store.add_portfolio_item(conn, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/portfolio/{item_id}")
def patch_portfolio_item(item_id: str, body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    if "verified" not in body or not isinstance(body["verified"], bool):
        raise HTTPException(status_code=400, detail="verified must be a boolean")
    updated = store.set_portfolio_verified(conn, item_id, body["verified"])
    if updated is None:
        raise HTTPException(status_code=404, detail="portfolio item not found")
    return updated


@router.post("/import-github")
def import_github_endpoint(body: dict[str, Any] = Body(default={}), conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        result = github_import.import_github(conn, username=body.get('username'))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    audit.record(conn, 'user', 'profile.import_github', str(result.get('imported', 0)))
    return {**result, 'portfolio': store.list_portfolio(conn)}


@router.get("/facts")
def get_facts(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return {"facts": store.facts(conn)}


@router.post("/import")
def import_profile(body: dict[str, Any], conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    path = body.get('path')
    if isinstance(path, str) and path and 'data' not in body:
        resolved = Path(path).expanduser().resolve()
        try:
            resolved.relative_to(Path.home())
        except ValueError:
            raise HTTPException(status_code=400, detail='path outside home') from None
        try:
            result = store.import_profile(conn, str(resolved))
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        audit.record(conn, 'user', 'profile.import', path)
        return result
    try:
        result = store.import_data(conn, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit.record(conn, 'user', 'profile.import', 'me')
    return result
