"""HTTP API for submissions, approvals and challenges."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from radar.config import load_settings
from radar.db import get_conn

from . import service, store

router = APIRouter(prefix="/api/submissions", tags=["submissions"])
approvals_router = APIRouter(prefix="/api/approvals", tags=["approvals"])
challenges_router = APIRouter(prefix="/api/challenges", tags=["challenges"])


class CreateSubmissionRequest(BaseModel):
    opportunity_id: str
    proposal_id: str | None = None
    adapter: str = "mock"


class OutcomeRequest(BaseModel):
    outcome: str


class ResolveRequest(BaseModel):
    answers: dict[str, Any] | None = None


class ExecuteRequest(BaseModel):
    adapter_kwargs: dict[str, Any] | None = None


class ReconcileRequest(BaseModel):
    submitted: bool
    evidence: str
    receipt: str | None = None
    acknowledge_worker_stopped: bool = False


class ApproveRequest(BaseModel):
    by: str = "owner"


class RejectRequest(BaseModel):
    by: str = "owner"
    reason: str | None = None


def _fail(exc: ValueError) -> HTTPException:
    message = str(exc)
    if message.startswith("unknown"):
        return HTTPException(status_code=404, detail=message)
    return HTTPException(status_code=400, detail=message)


@router.get("")
def list_submissions(
    status: str | None = None,
    adapter: str | None = None,
    limit: int = 50,
    offset: int = 0,
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict[str, Any]]:
    return store.list_submissions(conn, status=status, adapter=adapter, limit=limit, offset=offset)


@router.post("", status_code=201)
def create_submission(body: CreateSubmissionRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.request_submission(conn, body.opportunity_id, body.proposal_id, body.adapter)
    except ValueError as exc:
        raise _fail(exc) from exc


@router.get("/{submission_id}")
def get_submission(submission_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    sub = store.get_submission(conn, submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="unknown submission: " + submission_id)
    return sub


@router.post("/{submission_id}/execute")
def execute_submission(submission_id: str, body: ExecuteRequest | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.execute(conn, submission_id, adapter_kwargs=body.adapter_kwargs if body else None)
    except ValueError as exc:
        raise _fail(exc) from exc


@router.post("/{submission_id}/outcome")
def set_outcome(submission_id: str, body: OutcomeRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.record_outcome(conn, submission_id, body.outcome)
    except ValueError as exc:
        raise _fail(exc) from exc


@router.post("/{submission_id}/reconcile")
def reconcile_submission(submission_id: str, body: ReconcileRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.reconcile(conn, submission_id, **body.model_dump())
    except ValueError as exc:
        raise _fail(exc) from exc


@router.post("/{submission_id}/cancel")
def cancel_submission(submission_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.cancel(conn, submission_id)
    except ValueError as exc:
        raise _fail(exc) from exc


@approvals_router.get("")
def list_approvals(
    subject_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict[str, Any]]:
    return store.list_approvals(conn, subject_id=subject_id, status=status, limit=limit, offset=offset)


@approvals_router.get("/{approval_id}")
def get_approval(approval_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    approval = store.get_approval(conn, approval_id)
    if approval is None:
        raise HTTPException(status_code=404, detail="unknown approval: " + approval_id)
    return approval


@approvals_router.post("/{approval_id}/approve")
def approve_approval(approval_id: str, body: ApproveRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.approve(conn, approval_id, by=body.by)
    except ValueError as exc:
        raise _fail(exc) from exc


@approvals_router.post("/{approval_id}/reject")
def reject_approval(approval_id: str, body: RejectRequest, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.reject(conn, approval_id, by=body.by, reason=body.reason)
    except ValueError as exc:
        raise _fail(exc) from exc


@challenges_router.get("")
def list_challenges(
    submission_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    conn: sqlite3.Connection = Depends(get_conn),
) -> list[dict[str, Any]]:
    return store.list_challenges(conn, submission_id=submission_id, status=status, limit=limit, offset=offset)


@challenges_router.get("/{challenge_id}")
def get_challenge(challenge_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    challenge = store.get_challenge(conn, challenge_id)
    if challenge is None:
        raise HTTPException(status_code=404, detail="unknown challenge: " + challenge_id)
    return challenge


@challenges_router.post("/{challenge_id}/resolve")
def resolve_challenge(challenge_id: str, body: ResolveRequest | None = None, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.resolve_challenge(conn, challenge_id, answers=body.answers if body else None)
    except ValueError as exc:
        raise _fail(exc) from exc


@router.post('/{submission_id}/preview')
def preview_submission(submission_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    try:
        return service.preview(conn, submission_id)
    except ValueError as exc:
        raise _fail(exc) from exc


@router.get('/{submission_id}/screenshot')
def get_screenshot(submission_id: str, conn: sqlite3.Connection = Depends(get_conn)):
    sub = store.get_submission(conn, submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail='unknown submission: ' + submission_id)
    stored = sub.get('screenshot_path')
    if not stored:
        raise HTTPException(status_code=404, detail='no screenshot')
    base = Path(load_settings().radar_db).parent / 'receipts'
    path = Path(stored)
    if not path.is_absolute():
        path = base / path
    try:
        resolved = path.resolve()
        base_resolved = base.resolve()
    except OSError:
        raise HTTPException(status_code=404, detail='no screenshot') from None
    if not resolved.is_relative_to(base_resolved) or not resolved.is_file():
        raise HTTPException(status_code=404, detail='no screenshot')
    return FileResponse(path=resolved, media_type='image/png')
