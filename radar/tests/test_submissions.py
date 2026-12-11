"""Tests for radar.submissions: idempotency, approvals, execute, challenges, API."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import radar.policy.engine as policy_engine
from radar.db import connect, dumps, migrate, now
from radar.submissions import adapters, service, store
from radar.submissions.adapters import MockAdapter
from radar.submissions.mock_portal import arm_challenge, clear_challenge
from radar.submissions.playwright_adapter import PlaywrightAdapter


@pytest.fixture(autouse=True)
def _clear_mock_challenge():
    clear_challenge()
    yield
    clear_challenge()


@pytest.fixture
def fake_policy(monkeypatch):
    verdict = {"decision": "needs_approval", "reasons": ["test approval required"]}
    monkeypatch.setattr(policy_engine, "decide", lambda conn, action, ctx: dict(verdict))
    return verdict


@pytest.fixture
def seeded(conn):
    conn.execute("INSERT INTO profile (id, data, updated_at) VALUES ('me', ?, ?)", (dumps({"name": "Test Person", "email": "test@example.com", "portfolio_url": "https://example.com"}), now()))
    conn.commit()
    return conn


def _request_and_approve(conn, opp_id="opp_1"):
    sub = service.request_submission(conn, opp_id, None, "mock")
    assert sub["status"] == "awaiting_approval"
    approvals = store.list_approvals(conn, subject_id=sub["id"])
    assert len(approvals) == 1
    service.approve(conn, approvals[0]["id"], by="owner")
    return service.get(conn, sub["id"])


def _client(conn):
    from radar.db import get_conn
    from radar.submissions.api import approvals_router, challenges_router, router
    app = FastAPI()
    app.include_router(router)
    app.include_router(approvals_router)
    app.include_router(challenges_router)
    app.dependency_overrides[get_conn] = lambda: conn
    return TestClient(app)


def test_request_is_idempotent(conn, fake_policy):
    first = service.request_submission(conn, "opp_1", None, "mock")
    second = service.request_submission(conn, "opp_1", None, "mock")
    assert first["id"] == second["id"]
    assert first["idempotency_key"] == second["idempotency_key"]
    assert len(store.list_submissions(conn)) == 1
    assert len(store.list_approvals(conn)) == 1


def test_policy_allow_goes_straight_to_approved(conn, fake_policy):
    fake_policy["decision"] = "allow"
    fake_policy["reasons"] = []
    sub = service.request_submission(conn, "opp_1", None, "mock")
    assert sub["status"] == "approved"
    assert store.list_approvals(conn) == []


def test_policy_deny_cancels(conn, fake_policy):
    fake_policy["decision"] = "deny"
    fake_policy["reasons"] = ["not allowed"]
    sub = service.request_submission(conn, "opp_1", None, "mock")
    assert sub["status"] == "cancelled"
    assert "not allowed" in (sub.get("error") or "")


def test_execute_before_approval_blocked(conn, fake_policy):
    sub = service.request_submission(conn, "opp_1", None, "mock")
    assert sub["status"] == "awaiting_approval"
    with pytest.raises(ValueError, match="not approved"):
        service.execute(conn, sub["id"])

def test_approve_then_execute_submits_mock(seeded, fake_policy):
    sub = _request_and_approve(seeded, "opp_1")
    assert sub["status"] == "approved"
    done = service.execute(seeded, sub["id"])
    assert done["status"] == "submitted"
    assert done["receipt"].startswith("SIMULATED-receipt-")
    assert done["attempts"] == 1


def test_duplicate_execute_is_noop(seeded, fake_policy):
    sub = _request_and_approve(seeded, "opp_1")
    first = service.execute(seeded, sub["id"])
    second = service.execute(seeded, sub["id"])
    assert first["receipt"] == second["receipt"]
    assert second["attempts"] == 1
    assert second["status"] == "submitted"


def test_rejected_approval_blocks(conn, fake_policy):
    sub = service.request_submission(conn, "opp_1", None, "mock")
    approval = store.list_approvals(conn, subject_id=sub["id"])[0]
    service.reject(conn, approval["id"], by="owner", reason="no")
    after = service.get(conn, sub["id"])
    assert after["status"] == "cancelled"
    with pytest.raises(ValueError, match="cancelled"):
        service.execute(conn, sub["id"])


def test_challenge_pause_and_resume(seeded, fake_policy):
    arm_challenge("captcha")
    sub = _request_and_approve(seeded, "opp_1")
    paused = service.execute(seeded, sub["id"])
    assert paused["status"] == "challenge"
    challenges = store.list_challenges(seeded, submission_id=sub["id"], status="open")
    assert len(challenges) == 1
    assert challenges[0]["kind"] == "captcha"
    assert challenges[0]["checkpoint"]["challenge"] == "captcha"
    resumed = service.resolve_challenge(seeded, challenges[0]["id"])
    assert resumed["status"] == "submitted"
    assert resumed["receipt"].startswith("SIMULATED-receipt-")
    assert store.list_challenges(seeded, status="resolved") != []


def test_restart_resume_new_conn_on_file_db(db_path, fake_policy):
    first_conn = connect(str(db_path))
    migrate(first_conn)
    first_conn.execute("INSERT INTO profile (id, data, updated_at) VALUES ('me', ?, ?)", (dumps({"name": "Test Person", "email": "test@example.com"}), now()))
    first_conn.commit()
    arm_challenge("mfa")
    sub = _request_and_approve(first_conn, "opp_9")
    paused = service.execute(first_conn, sub["id"])
    assert paused["status"] == "challenge"
    challenge_id = store.list_challenges(first_conn, status="open")[0]["id"]
    first_conn.close()
    second_conn = connect(str(db_path))
    migrate(second_conn)
    resumed = service.resolve_challenge(second_conn, challenge_id)
    assert resumed["status"] == "submitted"
    assert resumed["receipt"].startswith("SIMULATED-receipt-")
    second_conn.close()


def test_record_outcome(seeded, fake_policy):
    sub = _request_and_approve(seeded, "opp_1")
    service.execute(seeded, sub["id"])
    updated = service.record_outcome(seeded, sub["id"], "won")
    assert updated["outcome"] == "won"
    assert updated["status"] == "submitted"

def test_mock_adapter_validation():
    adapter = MockAdapter()
    fields = adapter.inspect({"id": "opp_1"})
    assert [f.name for f in fields] == ["full_name", "email", "cover_letter", "portfolio_url"]
    assert fields[0].required and fields[1].required
    result = adapter.submit({"id": "opp_1"}, None, {"full_name": "Test Person"})
    assert result.status == "failed"
    assert "email" in (result.error or "")


def test_mock_adapter_map_fields_from_profile():
    adapter = MockAdapter()
    fields = adapter.inspect({"id": "opp_1"})
    values = adapter.map_fields(fields, {"body_md": "Hello"}, {"name": "Test Person", "email": "test@example.com"})
    assert values["full_name"] == "Test Person"
    assert values["email"] == "test@example.com"
    assert values["cover_letter"] == "Hello"


def test_unknown_adapter_rejected(conn, fake_policy):
    with pytest.raises(ValueError, match="unknown adapter"):
        service.request_submission(conn, "opp_1", None, "nope")
    assert adapters.names() == sorted(adapters.names())
    assert "mock" in adapters.names()
    assert "playwright" in adapters.names()


def test_playwright_adapter_refuses_when_disabled():
    adapter = PlaywrightAdapter()
    assert adapter.real is True
    result = adapter.submit({"id": "opp_1", "canonical_url": "https://example.com/apply"}, None, {"full_name": "T", "email": "t@example.com"})
    assert result.status == "failed"
    assert "disabled" in (result.error or "")


def test_cancel_blocks_execute(conn, fake_policy):
    sub = service.request_submission(conn, "opp_1", None, "mock")
    cancelled = service.cancel(conn, sub["id"])
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ValueError, match="cancelled"):
        service.execute(conn, sub["id"])


def test_api_flow(seeded, fake_policy):
    client = _client(seeded)
    created = client.post("/api/submissions", json={"opportunity_id": "opp_1", "adapter": "mock"})
    assert created.status_code == 201
    sub_id = created.json()["id"]
    assert created.json()["status"] == "awaiting_approval"
    listed = client.get("/api/submissions")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    approvals = client.get("/api/approvals", params={"subject_id": sub_id}).json()
    assert len(approvals) == 1
    approved = client.post("/api/approvals/" + approvals[0]["id"] + "/approve", json={"by": "owner"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    executed = client.post("/api/submissions/" + sub_id + "/execute")
    assert executed.status_code == 200
    assert executed.json()["status"] == "submitted"
    assert executed.json()["receipt"].startswith("SIMULATED-receipt-")
    outcome = client.post("/api/submissions/" + sub_id + "/outcome", json={"outcome": "interview"})
    assert outcome.status_code == 200
    assert outcome.json()["outcome"] == "interview"
    missing = client.get("/api/submissions/nope")
    assert missing.status_code == 404
