"""Acquisition pipeline: workflow kind ``acquire``.

Input: {source_id?, opportunity_id?, adapter="mock"}. Steps: discover ->
match -> select -> decide -> draft -> request_submission ->
wait_for_approval -> execute -> track. Other modules are imported lazily
inside the steps so this module stays importable while they land.

Step functions are dispatched through ``globals()`` at call time, so tests
can monkeypatch e.g. ``pipeline.discover_step`` without re-registering.
"""
from __future__ import annotations

import sqlite3
from typing import Any

from . import engine
from ..db import now

PIPELINE_STEPS = [
    "discover", "match", "select", "decide", "draft",
    "request_submission", "wait_for_approval", "execute", "track",
]


def _score_of(match: dict[str, Any]) -> float | None:
    for key in ("score",):
        if isinstance(match.get(key), (int, float)):
            return float(match[key])
    for nested in ("result", "match"):
        inner = match.get(nested)
        if isinstance(inner, dict) and isinstance(inner.get("score"), (int, float)):
            return float(inner["score"])
    return None


def _opp_id_of(match: dict[str, Any]) -> str | None:
    for key in ("opportunity_id", "id"):
        if match.get(key):
            return str(match[key])
    opp = match.get("opportunity")
    if isinstance(opp, dict) and opp.get("id"):
        return str(opp["id"])
    return None


def discover_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..connectors.runner import run_due, run_source

    source_id = state.get('source_id')
    if not source_id:
        results = run_due(conn)
        errors: list[str] = []
        for result in results:
            errors.extend(result.get('errors') or [])
        return {'discovered': {'seen': sum(r.get('fetched', 0) for r in results), 'created': sum(r.get('created', 0) for r in results), 'duplicates': sum(r.get('updated', 0) for r in results), 'errors': errors, 'sources': len(results)}}
    result = run_source(conn, source_id)
    return {'discovered': {**result, 'seen': result.get('fetched', 0), 'created': result.get('created', 0), 'duplicates': result.get('updated', 0), 'errors': result.get('errors') or [], 'sources': 1}}


def match_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..matching.store import rank

    matches = rank(conn, min_score=0, limit=50)
    opp_id = state.get("opportunity_id")
    if opp_id:
        matches = [m for m in matches if _opp_id_of(m) == opp_id]
    return {"matches": matches, "top_match": matches[0] if matches else None}


def select_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    threshold = 50
    try:
        from ..policy.engine import get_policy

        policy = get_policy(conn) or {}
        threshold = policy.get("config", {}).get("min_match_score", threshold)
    except Exception:
        pass
    matches = state.get("matches") or []
    top = matches[0] if matches else None
    if top is None:
        return {"selected_opportunity_id": None, "selected_score": None, "min_match_score": threshold}
    score = _score_of(top)
    if score is not None and score < threshold:
        return {"selected_opportunity_id": None, "selected_score": score, "min_match_score": threshold}
    return {
        "selected_opportunity_id": _opp_id_of(top),
        "selected_score": score,
        "min_match_score": threshold,
    }


def decide_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    selected = state.get("selected_opportunity_id")
    if not selected:
        raise ValueError("no opportunity selected: top match below min_match_score or none found")
    try:
        from ..policy.engine import decide

        decision = decide(conn, "draft_proposal", {"opportunity_id": selected, "score": state.get("selected_score"), "workflow_id": state.get("workflow_id")})
    except ImportError:
        decision = {"decision": "deny", "reasons": ["policy module unavailable"]}
    if decision.get("decision") == "deny":
        raise ValueError(f"policy denied draft_proposal: {decision.get('reasons')}")
    if decision.get("decision") == "needs_approval":
        return {"__wait__": "human", "policy_decision": decision}
    return {"policy_decision": decision}


def draft_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..proposals.engine import draft

    proposal = draft(conn, state["selected_opportunity_id"])
    return {"proposal_id": proposal.get("id"), "proposal": proposal}


def request_submission_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..submissions.service import request_submission

    submission = request_submission(
        conn, state["selected_opportunity_id"], state["proposal_id"],
        state.get("adapter", "mock"),
        workflow_id=state.get("workflow_id"),
    )
    return {"submission_id": submission.get("id"), "submission": submission}


def wait_for_approval_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..submissions.store import get_submission
    submission = get_submission(conn, state["submission_id"]) or {}
    if submission.get("status") in ("cancelled", "failed"):
        raise ValueError("submission requires review: " + str(submission.get("error") or submission.get("status")))
    if submission.get("status") in ("approved", "running", "submitted"):
        return {"approved": True}
    return {"__wait__": "human"}


def execute_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    from ..submissions.service import execute

    result = execute(conn, state["submission_id"])
    if isinstance(result, dict) and (
        result.get("challenge_id") or result.get("status") in ("challenge", "awaiting_challenge", "awaiting_approval", "running")
    ):
        return {"__wait__": "human", "execution": result}
    if result.get("status") != "submitted":
        raise ValueError("submission did not complete: " + str(result.get("error") or result.get("status")))
    return {"execution": result}


def track_step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
    execution = state.get("execution") or {}
    if execution.get("status") != "submitted":
        raise ValueError("cannot track a submission without confirmation")
    return {"tracked": True, "tracked_at": now(), "pipeline_status": execution["status"]}


def _make_step(fn_name: str):
    def _step(conn: sqlite3.Connection, state: dict[str, Any]) -> dict[str, Any]:
        return globals()[fn_name](conn, state)

    _step.__name__ = fn_name
    return _step


def register_pipeline() -> None:
    engine.define("acquire", [(name, _make_step(f"{name}_step")) for name in PIPELINE_STEPS])


register_pipeline()
