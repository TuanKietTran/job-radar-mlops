"""HTTP API for workflows."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..db import get_conn
from . import engine

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


class CreateWorkflow(BaseModel):
    kind: str
    input: dict[str, Any] = Field(default_factory=dict)
    due_at: datetime | None = None


class ResumeWorkflow(BaseModel):
    state_update: dict[str, Any] | None = None


def _require(conn: sqlite3.Connection, workflow_id: str) -> dict[str, Any]:
    wf = engine.get(conn, workflow_id)
    if wf is None:
        raise HTTPException(status_code=404, detail=f"workflow not found: {workflow_id}")
    return wf


@router.post("", status_code=201)
def create_workflow(body: CreateWorkflow, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        workflow_id = engine.start(conn, body.kind, body.input, due_at=body.due_at)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return engine.get(conn, workflow_id)  # type: ignore[return-value]


@router.get("")
def list_workflows(
    status: str | None = None,
    kind: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict[str, Any]]:
    return engine.list_workflows(conn, status=status, kind=kind, limit=limit, offset=offset)


@router.get("/{workflow_id}")
def get_workflow(workflow_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return _require(conn, workflow_id)


@router.post("/{workflow_id}/run")
def run_workflow(workflow_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    _require(conn, workflow_id)
    try:
        return engine.run(conn, workflow_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{workflow_id}/pause")
def pause_workflow(workflow_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    result = engine.pause(conn, workflow_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"workflow not found: {workflow_id}")
    return result


@router.post("/{workflow_id}/resume")
def resume_workflow(
    workflow_id: str, body: ResumeWorkflow | None = None, conn: sqlite3.Connection = Depends(get_conn)
) -> dict[str, Any]:
    result = engine.resume(conn, workflow_id, state_update=body.state_update if body else None)
    if result is None:
        raise HTTPException(status_code=404, detail=f"workflow not found: {workflow_id}")
    return result


@router.post("/{workflow_id}/cancel")
def cancel_workflow(workflow_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    result = engine.cancel(conn, workflow_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"workflow not found: {workflow_id}")
    return result
