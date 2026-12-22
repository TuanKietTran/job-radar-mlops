"""Offline evidence for approval, dispatch and restart guarantees.

Fixture adapters marked real exercise production gates without networking.
They are never evidence that a live board accepted an application.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from radar.db import connect, dumps, now
from radar.opportunities import store as opportunities
from radar.policy import engine as policy
from radar.proposals import store as proposals
from radar.submissions import adapters, service, store
from radar.submissions.base import Result, SubmissionAdapter
from radar.submissions.mock_portal import arm_challenge, clear_challenge
from radar.workflows import engine, pipeline


def seed(conn, name="one"):
    oid, _ = opportunities.upsert(conn, {
        "source": "recorded", "external_id": name, "title": "Recorded " + name,
        "organization": "Fixture", "canonical_url": "https://fixture.invalid/" + name,
        "description": "Offline fixture, not an actual opportunity", "category": "software", "extraction_confidence": 0.0,
    })
    conn.execute("INSERT OR REPLACE INTO profile (id,data,updated_at) VALUES ('me',?,?)",
                 (dumps({"name": "Fixture Applicant", "email": "fixture@example.invalid"}), now()))
    conn.commit()
    prop = proposals.create_proposal(conn, oid)
    proposals.add_version(conn, prop["id"], body_md="Reviewed original proposal.")
    policy.set_mode(conn, "ASSISTED")
    return oid, prop["id"]


def approved(conn, oid, pid, adapter="mock"):
    sub = service.request_submission(conn, oid, pid, adapter)
    approval = store.list_approvals(conn, subject_id=sub["id"], status="pending")[0]
    service.approve(conn, approval["id"])
    return service.get(conn, sub["id"])


@pytest.fixture(autouse=True)
def reset_mock():
    clear_challenge()
    yield
    clear_challenge()


def test_approved_snapshot_keeps_reviewed_version(conn, monkeypatch):
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid)
    proposals.add_version(conn, pid, body_md="New unreviewed proposal.")
    observed = []
    original = adapters.MockAdapter.submit

    def observe(self, opp, proposal, values, checkpoint=None):
        observed.append(proposal["body_md"])
        return original(self, opp, proposal, values, checkpoint)

    monkeypatch.setattr(adapters.MockAdapter, "submit", observe)
    assert service.execute(conn, sub["id"])["status"] == "submitted"
    assert observed == ["Reviewed original proposal."]


def test_destination_change_invalidates_existing_approval(conn):
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid)
    conn.execute("UPDATE opportunities SET canonical_url='https://fixture.invalid/changed' WHERE id=?", (oid,))
    conn.commit()
    with pytest.raises(ValueError, match="destination changed"):
        service.execute(conn, sub["id"])
    assert service.get(conn, sub["id"])["attempts"] == 0


def test_proposal_cannot_cross_opportunities(conn):
    oid, pid = seed(conn)
    other, _ = seed(conn, "other")
    with pytest.raises(ValueError, match="does not belong"):
        service.request_submission(conn, other, pid)
    assert store.list_submissions(conn) == []


def test_request_and_dispatch_are_exclusive_across_connections(db_path, monkeypatch):
    conn = connect(str(db_path))
    oid, pid = seed(conn)
    conn.close()
    gate = threading.Barrier(4)

    def request():
        c = connect(str(db_path))
        try:
            gate.wait()
            return service.request_submission(c, oid, pid)["id"]
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(lambda _: request(), range(4)))
    assert len(set(ids)) == 1
    conn = connect(str(db_path))
    sub = approved(conn, oid, pid)
    calls = []
    entered, release = threading.Event(), threading.Event()

    def submit(self, opp, proposal, values, checkpoint=None):
        calls.append(opp["idempotency_key"])
        entered.set()
        assert release.wait(5)
        return Result(status="submitted", receipt="SIMULATED-exclusive")

    monkeypatch.setattr(adapters.MockAdapter, "submit", submit)

    def execute():
        c = connect(str(db_path))
        try:
            return service.execute(c, sub["id"])
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(execute)
        assert entered.wait(5)
        assert execute()["status"] == "running"
        release.set()
        assert first.result(timeout=5)["status"] == "submitted"
    assert len(calls) == 1
    assert service.execute(conn, sub["id"])["attempts"] == 1
    conn.close()


def test_challenge_checkpoint_and_receipt_survive_restart(db_path):
    conn = connect(str(db_path))
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid)
    arm_challenge("mfa")
    assert service.execute(conn, sub["id"])["status"] == "challenge"
    challenge = store.list_challenges(conn, submission_id=sub["id"], status="open")[0]
    conn.close()
    conn = connect(str(db_path))
    resumed = service.resolve_challenge(conn, challenge["id"], {"confirmed": True})
    assert resumed["status"] == "submitted"
    assert resumed["checkpoint"]["answers"] == {"confirmed": True}
    receipt = resumed["receipt"]
    conn.close()
    conn = connect(str(db_path))
    assert service.execute(conn, sub["id"])["receipt"] == receipt
    assert service.get(conn, sub["id"])["attempts"] == 2
    conn.close()


def test_running_after_crash_requires_explicit_reconciliation(db_path):
    conn = connect(str(db_path))
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid)
    conn.execute("UPDATE submissions SET status='running', attempts=1, dispatch_token='lost-worker' WHERE id=?", (sub["id"],))
    conn.commit()
    conn.close()
    conn = connect(str(db_path))
    assert service.execute(conn, sub["id"])["status"] == "running"
    with pytest.raises(ValueError, match="stop the original worker"):
        service.reconcile(conn, sub["id"], submitted=False, evidence="Fixture provider shows no dispatch")
    reconciled = service.reconcile(conn, sub["id"], submitted=False,
        evidence="Original process stopped; fixture provider shows no application", acknowledge_worker_stopped=True)
    assert reconciled["status"] == "awaiting_approval"
    with pytest.raises(ValueError, match="not approved"):
        service.execute(conn, sub["id"])
    service.approve(conn, store.list_approvals(conn, subject_id=sub["id"], status="pending")[0]["id"])
    assert service.execute(conn, sub["id"])["status"] == "submitted"
    assert service.get(conn, sub["id"])["attempts"] == 2
    conn.close()


def test_ambiguous_failure_is_not_retried_and_receipt_can_be_recorded(conn, monkeypatch):
    class FixtureRemote(SubmissionAdapter):
        name, real = "fixture_remote", True

        def submit(self, *args):
            raise TimeoutError("Response lost after fixture accepted the request")

    monkeypatch.setitem(adapters._REGISTRY, FixtureRemote.name, FixtureRemote)
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "true")
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid, FixtureRemote.name)
    failed = service.execute(conn, sub["id"])
    assert failed["status"] == "failed" and failed["requires_reconciliation"] == 1
    with pytest.raises(ValueError, match="failed"):
        service.execute(conn, sub["id"])
    confirmed = service.reconcile(conn, sub["id"], submitted=True,
        evidence="Recorded provider receipt checked by owner", receipt="RECORDED-provider-42")
    assert confirmed["status"] == "submitted"
    assert confirmed["attempts"] == 1
    assert service.execute(conn, sub["id"])["receipt"] == "RECORDED-provider-42"


def test_real_submission_stays_disabled_and_cross_adapter_duplicate_is_blocked(conn, monkeypatch):
    class FixtureRemote(SubmissionAdapter):
        name, real = "fixture_remote", True

        def submit(self, *args):
            return Result(status="submitted", receipt="RECORDED-only")

    class OtherFixture(FixtureRemote):
        name = "other_fixture_remote"

    for adapter in (FixtureRemote, OtherFixture):
        monkeypatch.setitem(adapters._REGISTRY, adapter.name, adapter)
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid, FixtureRemote.name)
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "false")
    with pytest.raises(ValueError, match="disabled"):
        service.execute(conn, sub["id"])
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "true")
    assert service.execute(conn, sub["id"])["status"] == "submitted"
    other = approved(conn, oid, pid, OtherFixture.name)
    with pytest.raises(ValueError, match="another application"):
        service.execute(conn, other["id"])


def test_global_and_workflow_pause_block_an_already_approved_attempt(conn):
    oid, pid = seed(conn)
    sub = service.request_submission(conn, oid, pid, workflow_id="wf_scope")
    service.approve(conn, store.list_approvals(conn, subject_id=sub["id"])[0]["id"])
    for scope in ("all", "wf_scope"):
        policy.pause(conn, scope)
        with pytest.raises(ValueError, match="execution denied"):
            service.execute(conn, sub["id"])
        assert service.get(conn, sub["id"])["attempts"] == 0
        policy.resume(conn, scope)
    assert service.execute(conn, sub["id"])["status"] == "submitted"


def test_outcomes_require_submission_and_update_opportunity(conn, monkeypatch):
    class FixtureRemote(SubmissionAdapter):
        name, real = 'fixture_remote', True

        def submit(self, *args):
            return Result(status='submitted', receipt='RECORDED-only')

    monkeypatch.setitem(adapters._REGISTRY, FixtureRemote.name, FixtureRemote)
    monkeypatch.setenv('RADAR_ALLOW_REAL_SUBMISSIONS', 'true')
    oid, pid = seed(conn)
    sub = approved(conn, oid, pid, FixtureRemote.name)
    with pytest.raises(ValueError, match="confirmed submission"):
        service.record_outcome(conn, sub["id"], "won")
    service.execute(conn, sub["id"])
    service.record_outcome(conn, sub["id"], "won")
    assert opportunities.get(conn, oid)["status"] == "won"
    service.record_outcome(conn, sub["id"], "no_reply")
    assert opportunities.get(conn, oid)["status"] == "won"
    service.record_outcome(conn, sub["id"], "lost")
    assert opportunities.get(conn, oid)["status"] == "lost"
    mock_oid, mock_pid = seed(conn, 'two')
    mock_sub = approved(conn, mock_oid, mock_pid)
    service.execute(conn, mock_sub["id"])
    assert service.record_outcome(conn, mock_sub["id"], "won")["outcome"] == "won"
    assert opportunities.get(conn, mock_oid)["status"] == "new"


def test_workflow_exclusive_lease_is_renewed(db_path):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def blocked_step(conn, state):
        calls.append("one")
        entered.set()
        assert release.wait(5)
        return {"checkpointed": True}

    engine.define("exclusive-fixture", [("one", blocked_step)])
    conn = connect(str(db_path))
    wid = engine.start(conn, "exclusive-fixture")

    def run():
        c = connect(str(db_path))
        try:
            return engine.run(c, wid, lease_seconds=0.3)
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        running = pool.submit(run)
        assert entered.wait(5)
        time.sleep(0.5)  # Cross the original lease deadline; heartbeat must renew.
        assert engine.run(conn, wid)["status"] == "running"
        release.set()
        assert running.result(timeout=5)["status"] == "done"
    assert calls == ["one"]
    conn.close()


def test_stale_workflow_lease_recovers_without_repeating_completed_step(db_path):
    calls = []
    engine.define("recover-fixture", [
        ("first", lambda c, s: calls.append("first") or {"a": 1}),
        ("second", lambda c, s: calls.append("second") or {"b": s["a"] + 1}),
    ])
    conn = connect(str(db_path))
    wid = engine.start(conn, "recover-fixture")
    conn.execute("UPDATE workflow_steps SET status='done', output=? WHERE workflow_id=? AND idx=0", (dumps({"a": 1}), wid))
    conn.execute("UPDATE workflows SET status='running', state=?, worker_id='lost', lease_until='2000-01-01T00:00:00Z' WHERE id=?", (dumps({"a": 1}), wid))
    conn.commit()
    conn.close()
    conn = connect(str(db_path))
    result = engine.run(conn, wid)
    assert result["status"] == "done"
    assert result["state"] == {"a": 1, "b": 2}
    assert calls == ["second"]
    conn.close()


@pytest.mark.parametrize("action", ["pause", "cancel"])
def test_control_change_during_workflow_step_is_not_overwritten(conn, action):
    calls = []

    def first(c, state):
        calls.append("first")
        getattr(engine, action)(c, state["workflow_id"])
        return {"completed_first": True}

    engine.define("control-" + action, [("first", first), ("second", lambda c, s: calls.append("second") or {})])
    wid = engine.start(conn, "control-" + action)
    result = engine.run(conn, wid)
    assert result["status"] == ("paused" if action == "pause" else "cancelled")
    assert calls == ["first"]
    if action == "pause":
        engine.resume(conn, wid)
        assert engine.run(conn, wid)["status"] == "done"
        assert calls == ["first", "second"]
    else:
        assert all(s["status"] == "cancelled" for s in result["steps"])


def test_pipeline_reads_current_approval_and_never_invents_success(conn):
    oid, pid = seed(conn)
    sub = service.request_submission(conn, oid, pid)
    state = {"submission_id": sub["id"], "submission": sub, "approved": True}
    assert pipeline.wait_for_approval_step(conn, state) == {"__wait__": "human"}
    service.approve(conn, store.list_approvals(conn, subject_id=sub["id"])[0]["id"])
    assert pipeline.wait_for_approval_step(conn, state) == {"approved": True}
    with pytest.raises(ValueError, match="without confirmation"):
        pipeline.track_step(conn, {"execution": {"status": "failed"}})


def test_resource_batch_is_configurable_without_architecture_ceiling(conn):
    updated = policy.update_policy(conn, autopilot_batch=200, submission_target_total=5000,
                                   daily_submission_limit=None, weekly_submission_limit=None)
    assert updated["config"]["autopilot_batch"] == 200
    assert updated["config"]["submission_target_total"] == 5000


def test_policy_initialization_does_not_commit_callers_claim(conn):
    conn.execute("DELETE FROM policy")
    conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    policy.get_policy(conn)
    assert conn.in_transaction
    conn.rollback()
    assert conn.execute("SELECT COUNT(*) FROM policy").fetchone()[0] == 0
