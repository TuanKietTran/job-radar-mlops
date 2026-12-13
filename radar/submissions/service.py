"""Submission workflow: idempotent request, approval, execute, challenge resume."""

from __future__ import annotations

import hashlib
import importlib
import inspect
import sqlite3
from typing import Any

from radar.audit import record as _audit_record
from radar.db import dumps, new_id, now, row_to_dict
from radar.notify import notify as _send_notification

from . import store as sub_store
from .adapters import cls_for, get as get_adapter, is_real_adapter


def _idempotency_key(opportunity_id: str, adapter: str) -> str:
    raw = opportunity_id + "|" + adapter
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _decide(conn: sqlite3.Connection, opportunity_id: str, adapter: str, workflow_id: str | None = None) -> dict[str, Any]:
    """Ask policy; a missing policy module means human approval is needed."""
    try:
        from radar.policy import engine as policy_engine
    except ImportError:
        return {"decision": "deny", "reasons": ["policy module not available"]}
    opp = _load_opportunity(conn, opportunity_id)
    try:
        from radar.matching import store as match_store

        match = match_store.get_match(conn, opportunity_id)
    except Exception:  # noqa: BLE001 - a missing match must not block the decision
        match = None
    ctx = {
        "opportunity_id": opportunity_id,
        "adapter": adapter,
        "platform": adapter,
        "score": match.get("score") if isinstance(match, dict) else None,
        "category": opp.get("category"),
        "location": opp.get("location"),
        "currency": opp.get("currency"),
        "budget_min": opp.get("budget_min"),
        "workflow_id": workflow_id,
    }
    try:
        result = policy_engine.decide(conn, "submit", ctx)
    except Exception as exc:  # noqa: BLE001 - fail closed to human approval
        return {"decision": "deny", "reasons": ["policy check failed: " + str(exc)]}
    if not isinstance(result, dict) or result.get("decision") not in ("allow", "needs_approval", "deny"):
        return {"decision": "deny", "reasons": ["policy returned an unknown decision"]}
    return result


def _audit(conn: sqlite3.Connection, action: str, subject: str, detail: dict[str, Any] | None = None) -> None:
    try:
        _audit_record(conn, "system", action, subject, detail)
    except Exception:  # noqa: BLE001 - audit must never break the workflow
        pass


def _notify(conn: sqlite3.Connection, kind: str, title: str, body: str = "") -> None:
    try:
        _send_notification(conn, kind, title, body)
    except Exception:  # noqa: BLE001 - notify must never break the workflow
        pass


def _load_opportunity(conn: sqlite3.Connection, opportunity_id: str) -> dict[str, Any]:
    try:
        from radar.opportunities import store as opp_store

        opp = opp_store.get(conn, opportunity_id)
        if opp is not None:
            return opp
    except Exception:  # noqa: BLE001 - fall back to a raw read
        pass
    try:
        row = conn.execute("SELECT * FROM opportunities WHERE id = ?", (opportunity_id,)).fetchone()
        if row is not None:
            return row_to_dict(row)
    except Exception:  # noqa: BLE001 - table may not exist yet
        pass
    return {"id": opportunity_id}


def _load_proposal(conn: sqlite3.Connection, proposal_id: str | None) -> dict[str, Any]:
    if not proposal_id:
        return {}
    try:
        from radar.proposals import store as prop_store

        proposal = prop_store.get_proposal(conn, proposal_id)
        if proposal is not None:
            return proposal
    except Exception:  # noqa: BLE001 - fall back to a raw read
        pass
    try:
        row = conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        if row is not None:
            return row_to_dict(row)
    except Exception:  # noqa: BLE001 - table may not exist yet
        pass
    return {"id": proposal_id}


def _load_profile(conn: sqlite3.Connection) -> dict[str, Any]:
    try:
        from radar.profile import store as profile_store

        profile = profile_store.get_profile(conn)
        if profile is not None:
            return profile
    except Exception:  # noqa: BLE001 - fall back to a raw read
        pass
    try:
        row = conn.execute("SELECT * FROM profile LIMIT 1").fetchone()
        if row is not None:
            return row_to_dict(row)
    except Exception:  # noqa: BLE001 - table may not exist yet
        pass
    return {}


OWNER_GATE_REASON = "real applications always wait for the owner's approval"
_NON_OWNER_DECIDERS = frozenset(["system", "agent", "autopilot", "policy", "worker"])


def _owner_approved(conn: sqlite3.Connection, submission_id: str) -> bool:
    """True when the newest approval for this submission was approved by the owner.

    Policy can never stand in for this: a real application is sent only after
    a person approved the exact reviewed snapshot.
    """
    approvals = sub_store.list_approvals(conn, subject_id=submission_id, limit=1)
    if not approvals:
        return False
    latest = approvals[0]
    decided_by = str(latest.get("decided_by") or "").strip().lower()
    return latest.get("status") == "approved" and bool(decided_by) and decided_by not in _NON_OWNER_DECIDERS


def get(conn: sqlite3.Connection, submission_id: str) -> dict[str, Any] | None:
    return sub_store.get_submission(conn, submission_id)


def _review_snapshot(conn, opportunity_id, proposal_id, version, adapter):
    """Bind dispatch to the exact text and destination reviewed by the owner."""
    from radar.proposals.store import get_version
    opp = _load_opportunity(conn, opportunity_id)
    proposal = get_version(conn, proposal_id, version) if proposal_id and version else None
    return {
        "opportunity_id": opportunity_id,
        "destination": opp.get("apply_url") or opp.get("canonical_url") or opp.get("url"),
        "adapter": adapter,
        "proposal_id": proposal_id,
        "proposal_version": version,
        "body_md": (proposal or {}).get("body_md"),
    }


def request_submission(
    conn: sqlite3.Connection,
    opportunity_id: str,
    proposal_id: str | None = None,
    adapter: str = "mock",
    workflow_id: str | None = None,
) -> dict[str, Any]:
    """Idempotent request: same (opportunity, adapter) returns the same row."""
    key = _idempotency_key(opportunity_id, adapter)
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = sub_store.get_by_idempotency_key(conn, key)
        if existing is not None:
            return existing
        selected = get_adapter(adapter)
        proposal = _load_proposal(conn, proposal_id)
        if proposal_id and proposal.get("opportunity_id") != opportunity_id:
            raise ValueError("proposal does not belong to this opportunity")
        version = proposal.get("current_version")
        if selected.real and not version:
            raise ValueError("real submissions require a versioned proposal")
        snapshot = _review_snapshot(conn, opportunity_id, proposal_id, version, adapter)
        decision = _decide(conn, opportunity_id, adapter, workflow_id)
        verdict = decision["decision"]
        reasons = list(decision.get("reasons") or [])
        if selected.real and verdict == "allow":
            verdict = "needs_approval"
            reasons.append(OWNER_GATE_REASON)
        reason = ", ".join(reasons)
        status = {"allow": "approved", "deny": "cancelled", "needs_approval": "awaiting_approval"}[verdict]
        sid = new_id("sub")
        stamp = now()
        conn.execute(
            "INSERT INTO submissions (id, opportunity_id, proposal_id, proposal_version, adapter,"
            " idempotency_key, status, error, created_at, updated_at, review_snapshot, workflow_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, opportunity_id, proposal_id, version, adapter, key, status,
             "denied by policy: " + reason if verdict == "deny" else None, stamp, stamp, dumps(snapshot), workflow_id),
        )
        if status == "awaiting_approval":
            _request_approval(conn, sid, reason)
    if status == "awaiting_approval":
        _notify(conn, "approval_needed", "Submission needs approval", "Opportunity " + opportunity_id + " via " + adapter)
    _audit(conn, "submission.requested", sid, {"opportunity_id": opportunity_id, "adapter": adapter, "decision": verdict})
    return sub_store.get_submission(conn, sid)


def _request_approval(conn, submission_id, reason):
    conn.execute(
        "INSERT INTO approvals (id, subject_type, subject_id, status, reason, requested_at)"
        " VALUES (?, 'submission', ?, 'pending', ?, ?)",
        (new_id("appr"), submission_id, reason, now()),
    )


def _review(conn, approval_id, by, status, reason=None):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        approval = sub_store.get_approval(conn, approval_id)
        if approval is None:
            raise ValueError("unknown approval: " + approval_id)
        if approval["status"] != "pending":
            raise ValueError("approval already decided: " + approval_id)
        sid = approval["subject_id"]
        changed = conn.execute(
            "UPDATE submissions SET status=?, updated_at=? WHERE id=? AND status='awaiting_approval'",
            ("approved" if status == "approved" else "cancelled", now(), sid),
        )
        if not changed.rowcount:
            raise ValueError("submission is no longer awaiting approval")
        conn.execute("UPDATE approvals SET status=?, decided_at=?, decided_by=?, reason=COALESCE(?,reason) WHERE id=?",
                     (status, now(), by, reason, approval_id))
    _audit(conn, "submission." + status, sid, {"approval_id": approval_id, "by": by, "reason": reason})
    return sub_store.get_approval(conn, approval_id)


def approve(conn: sqlite3.Connection, approval_id: str, by: str = "owner") -> dict[str, Any]:
    return _review(conn, approval_id, by, "approved")


def reject(conn: sqlite3.Connection, approval_id: str, by: str = "owner", reason: str | None = None) -> dict[str, Any]:
    return _review(conn, approval_id, by, "rejected", reason)


def _adapter_cls(adapter_name):
    from . import adapters as _adapters
    if adapter_name == 'mock':
        return _adapters.MockAdapter
    if adapter_name == 'playwright':
        from .playwright_adapter import PlaywrightAdapter
        return PlaywrightAdapter
    cls = _adapters._REGISTRY.get(adapter_name)
    if cls is not None:
        return cls
    for _mod in ('ats_adapter', 'email_adapter'):
        try:
            importlib.import_module('radar.submissions.' + _mod)
        except Exception:
            pass
        cls = _adapters._REGISTRY.get(adapter_name)
        if cls is not None:
            return cls
    return None


def _filter_kwargs(cls, kw):
    if cls is None:
        return dict(kw)
    try:
        params = inspect.signature(cls.__init__).parameters
    except (ValueError, TypeError):
        return dict(kw)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(kw)
    return {k: v for k, v in kw.items() if k in params}


def _accepts(cls, key):
    if cls is None:
        return False
    try:
        params = inspect.signature(cls.__init__).parameters
    except (ValueError, TypeError):
        return False
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return True
    return key in params


def _adapter_kwargs(conn, opp, adapter_name, submission_id):
    kw = {}
    try:
        from radar.workflows.autopilot import adapter_kwargs as _autopilot_kwargs
        result = _autopilot_kwargs(conn, opp, adapter_name)
        if isinstance(result, dict):
            kw = dict(result)
    except Exception:
        kw = {}
    cls = None
    try:
        cls = _adapter_cls(adapter_name)
    except Exception:
        cls = None
    if _accepts(cls, 'storage_state'):
        platform = kw.get('platform')
        if not platform:
            try:
                from radar.credentials import store as cred_store
                platform = cred_store.platform_for_url(opp.get('canonical_url') or opp.get('url') or '')
            except Exception:
                platform = None
        if platform:
            try:
                from radar.credentials import store as cred_store
                state = cred_store.storage_state_for(conn, platform, purpose='submit:' + submission_id)
            except Exception:
                state = None
            if state is not None:
                kw['storage_state'] = state
    return _filter_kwargs(cls, kw)


def execute(
    conn: sqlite3.Connection,
    submission_id: str,
    checkpoint: dict[str, Any] | None = None,
    adapter_kwargs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Claim once before external I/O. Uncertain attempts need receipt reconciliation.

    A crashed worker leaves a durable running row; it is never automatically
    retried, because a remote service may already have accepted the application.
    """
    from radar.config import load_settings
    from radar.policy.engine import get_policy
    from radar.proposals.store import get_version

    with conn:
        conn.execute("BEGIN IMMEDIATE")
        sub = sub_store.get_submission(conn, submission_id)
        if sub is None:
            raise ValueError("unknown submission: " + submission_id)
        status = sub["status"]
        if status in ("submitted", "running", "challenge"):
            return sub
        if status == "awaiting_approval":
            raise ValueError("submission not approved: " + submission_id)
        if status != "approved":
            raise ValueError("submission " + status + ": " + submission_id)
        decision = _decide(conn, sub["opportunity_id"], sub["adapter"], sub.get("workflow_id"))
        if decision["decision"] == "deny":
            raise ValueError("execution denied: " + ", ".join(decision["reasons"]))
        if decision["decision"] == "needs_approval" and not sub_store.list_approvals(
                conn, subject_id=submission_id, status="approved"):
            _request_approval(conn, submission_id, ", ".join(decision["reasons"]))
            conn.execute("UPDATE submissions SET status='awaiting_approval', updated_at=? WHERE id=?", (now(), submission_id))
            return sub_store.get_submission(conn, submission_id)
        selected = get_adapter(sub["adapter"])
        snapshot = sub.get("review_snapshot")
        current_snapshot = _review_snapshot(conn, sub["opportunity_id"], sub.get("proposal_id"), sub.get("proposal_version"), sub["adapter"])
        if snapshot is not None and snapshot != current_snapshot:
            raise ValueError("reviewed proposal or submission destination changed; create a fresh review")
        if selected.real:
            if not load_settings().radar_allow_real_submissions:
                raise ValueError("real submissions are disabled")
            if not _owner_approved(conn, submission_id):
                _request_approval(conn, submission_id, OWNER_GATE_REASON)
                conn.execute("UPDATE submissions SET status='awaiting_approval', updated_at=? WHERE id=?", (now(), submission_id))
                return sub_store.get_submission(conn, submission_id)
            if not sub.get("proposal_version"):
                raise ValueError("this submission needs a reviewed proposal version")
            if snapshot is None or not current_snapshot.get("body_md"):
                raise ValueError("this submission needs a reviewed proposal snapshot")
            candidates = conn.execute(
                "SELECT adapter FROM submissions WHERE id != ? AND opportunity_id=?"
                " AND (status IN ('running','submitted','challenge') OR requires_reconciliation=1)",
                (submission_id, sub["opportunity_id"]),
            ).fetchall()
            duplicate = False
            for (candidate_adapter,) in candidates:
                if not candidate_adapter:
                    duplicate = True
                    break
                try:
                    cls = cls_for(candidate_adapter)
                except Exception:
                    duplicate = True
                    break
                if cls is None or bool(getattr(cls, "real", False)):
                    duplicate = True
                    break
            if duplicate:
                raise ValueError("another application to this opportunity requires reconciliation")
        attachment_policy = get_policy(conn)["config"]["attachment_policy"]
        if checkpoint is None:
            checkpoint = sub.get("checkpoint")
        if checkpoint is None:
            resolved = sub_store.list_challenges(conn, submission_id=submission_id, status="resolved", limit=1)
            if resolved:
                checkpoint = resolved[0]["checkpoint"]
        proposal = get_version(conn, sub["proposal_id"], sub["proposal_version"]) if sub.get("proposal_version") else {}
        dispatch_token = new_id("dispatch")
        conn.execute("UPDATE submissions SET status='running', attempts=attempts+1, updated_at=?, dispatch_token=?, checkpoint=? WHERE id=?",
                     (now(), dispatch_token, dumps(checkpoint), submission_id))
    # The durable claim precedes any adapter access. A process lost from this
    # point leaves the attempt in running state for receipt reconciliation.
    dispatched = False
    try:
        opp = _load_opportunity(conn, sub["opportunity_id"])
        # API adapters can forward this stable key to providers that support
        # idempotency. The durable local claim remains necessary for browsers.
        opp = {**opp, "submission_id": submission_id, "idempotency_key": sub["idempotency_key"]}
        profile = _load_profile(conn)
        if adapter_kwargs is None:
            adapter_kwargs = _adapter_kwargs(conn, opp, sub["adapter"], submission_id)
        if selected.real and adapter_kwargs.get("cv_file") and attachment_policy != "any":
            raise ValueError("policy excludes CV attachments")
        adapter = get_adapter(sub["adapter"], **adapter_kwargs)
        fields = adapter.inspect(opp)
        values = adapter.map_fields(fields, proposal, profile)
        dispatched = True
        result = adapter.submit(opp, proposal, values, checkpoint)
    except Exception as exc:
        _finish_attempt(conn, submission_id, dispatch_token, status="failed", error=f"{type(exc).__name__}: {exc}",
                        requires_reconciliation=int(selected.real and dispatched))
        _audit(conn, "submission.failed", submission_id, {"error": str(exc), "reconciliation_required": bool(selected.real and dispatched)})
        return sub_store.get_submission(conn, submission_id)
    if result.status == "submitted":
        if selected.real and not result.receipt:
            _finish_attempt(conn, submission_id, dispatch_token, status="failed", error="adapter reported success without a receipt", requires_reconciliation=1)
            return sub_store.get_submission(conn, submission_id)
        updated = _finish_attempt(conn, submission_id, dispatch_token, status="submitted", receipt=result.receipt, screenshot_path=result.screenshot_path, error=None, completed_at=now())
        _audit(conn, "submission.submitted", submission_id, {"receipt": result.receipt})
        _notify(conn, "submission_submitted", "Submission completed", "Receipt " + str(result.receipt))
    elif result.status == "challenge":
        with conn:
            changed = conn.execute("UPDATE submissions SET status='challenge', checkpoint=?, screenshot_path=?, updated_at=? WHERE id=? AND status='running' AND dispatch_token=?",
                                   (dumps(result.checkpoint), result.screenshot_path, now(), submission_id, dispatch_token))
            if changed.rowcount:
                conn.execute("INSERT INTO challenges (id, submission_id, kind, status, checkpoint, created_at) VALUES (?,?,?,'open',?,?)",
                             (new_id("chal"), submission_id, result.challenge_kind or "verification", dumps(result.checkpoint), now()))
        updated = sub_store.get_submission(conn, submission_id)
        _audit(conn, "submission.challenge", submission_id, {"kind": result.challenge_kind})
        _notify(conn, "challenge", "Submission paused for verification", "Kind: " + str(result.challenge_kind))
    else:
        uncertain = selected.real and (result.checkpoint or {}).get("dispatch_started") is not False
        updated = _finish_attempt(conn, submission_id, dispatch_token, status="failed", error=result.error or "adapter failed",
                                  screenshot_path=result.screenshot_path, checkpoint=dumps(result.checkpoint), requires_reconciliation=int(uncertain))
        _audit(conn, "submission.failed", submission_id, {"error": result.error})
    assert updated is not None
    return updated


def _finish_attempt(conn, submission_id, dispatch_token, **fields):
    """Fence late results from a worker whose attempt was reconciled by owner."""
    fields["updated_at"] = now()
    with conn:
        conn.execute("UPDATE submissions SET " + ", ".join(key + "=?" for key in fields) +
                     " WHERE id=? AND status='running' AND dispatch_token=?",
                     (*fields.values(), submission_id, dispatch_token))
    return sub_store.get_submission(conn, submission_id)


def reconcile(conn, submission_id: str, *, submitted: bool, evidence: str,
              receipt: str | None = None, acknowledge_worker_stopped: bool = False, by: str = "owner"):
    """Owner records a provider receipt or explicitly proves no dispatch occurred.

    Running attempts require the owner to stop the original worker first.
    A confirmed non-submission creates a fresh approval, never an automatic retry.
    """
    if not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("receipt reconciliation requires evidence")
    if submitted and not receipt:
        raise ValueError("a confirmed submission requires a provider receipt")
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        sub = sub_store.get_submission(conn, submission_id)
        if sub is None:
            raise ValueError("unknown submission: " + submission_id)
        if sub["status"] == "running" and not acknowledge_worker_stopped:
            raise ValueError("stop the original worker and acknowledge_worker_stopped before reconciling")
        if sub["status"] != "running" and not sub.get("requires_reconciliation"):
            raise ValueError("submission does not require receipt reconciliation")
        conn.execute("UPDATE submissions SET status=?, receipt=?, error=?, requires_reconciliation=0, dispatch_token=NULL, completed_at=?, updated_at=? WHERE id=?",
                     ("submitted" if submitted else "awaiting_approval", receipt if submitted else None,
                      None if submitted else "owner confirmed no submission: " + evidence, now() if submitted else None, now(), submission_id))
        if not submitted:
            # Old approvals authorized the earlier attempt, not this retry.
            _request_approval(conn, submission_id, "Reconciled attempt; review before retry: " + evidence)
    _audit(conn, "submission.reconciled", submission_id, {"submitted": submitted, "receipt": receipt, "evidence": evidence, "by": by})
    return sub_store.get_submission(conn, submission_id)


def resolve_challenge(conn: sqlite3.Connection, challenge_id: str, answers: dict | None = None) -> dict[str, Any]:
    """Mark a challenge resolved by a human, then resume from its checkpoint."""
    challenge = sub_store.get_challenge(conn, challenge_id)
    if challenge is None:
        raise ValueError("unknown challenge: " + challenge_id)
    if challenge.get("status") != "open":
        raise ValueError("challenge already resolved: " + challenge_id)
    submission_id = challenge["submission_id"]
    resume_checkpoint = dict(challenge.get("checkpoint") or {})
    resume_checkpoint["challenge_resolved"] = True
    if answers:
        existing = resume_checkpoint.get('answers')
        if isinstance(existing, dict):
            merged = dict(existing)
            merged.update(answers)
            resume_checkpoint['answers'] = merged
        else:
            resume_checkpoint['answers'] = dict(answers)
    with conn:
        changed = conn.execute(
            "UPDATE submissions SET status='approved', updated_at=? WHERE id=? AND status='challenge'",
            (now(), submission_id),
        )
        if not changed.rowcount:
            raise ValueError("submission is no longer awaiting verification")
        changed = conn.execute(
            "UPDATE challenges SET status='resolved', resolved_at=?, checkpoint=? WHERE id=? AND status='open'",
            (now(), dumps(resume_checkpoint), challenge_id),
        )
        if not changed.rowcount:
            raise ValueError("challenge already resolved: " + challenge_id)
        conn.execute("UPDATE submissions SET checkpoint=? WHERE id=?", (dumps(resume_checkpoint), submission_id))
    _audit(conn, "submission.challenge_resolved", submission_id, {"challenge_id": challenge_id})
    return execute(conn, submission_id)



def preview(conn: sqlite3.Connection, submission_id: str) -> dict[str, Any]:
    sub = sub_store.get_submission(conn, submission_id)
    if sub is None:
        raise ValueError('unknown submission: ' + submission_id)
    opp = _load_opportunity(conn, sub['opportunity_id'])
    from radar.proposals.store import get_version
    proposal = get_version(conn, sub['proposal_id'], sub['proposal_version']) if sub.get('proposal_version') else {}
    profile = _load_profile(conn)
    cls = None
    try:
        cls = _adapter_cls(sub['adapter'])
    except Exception:
        cls = None
    if cls is None:
        get_adapter(sub['adapter'])
    if not _accepts(cls, 'dry_run'):
        raise ValueError('adapter has no dry run')
    kw = _adapter_kwargs(conn, opp, sub['adapter'], submission_id)
    kw['dry_run'] = True
    kw = _filter_kwargs(cls, kw)
    adapter = get_adapter(sub['adapter'], **kw)
    fields = adapter.inspect(opp)
    values = adapter.map_fields(fields, proposal, profile)
    result = adapter.submit(opp, proposal, values, None)
    if result.screenshot_path:
        sub_store.update_submission(conn, submission_id, screenshot_path=result.screenshot_path)
    checkpoint = dict(result.checkpoint or {})
    checkpoint.pop('values', None)
    _audit(conn, 'submission.preview', submission_id, {'status': result.status})
    return {'status': result.status, 'challenge_kind': result.challenge_kind, 'checkpoint': checkpoint, 'screenshot_path': result.screenshot_path}


def record_outcome(conn: sqlite3.Connection, submission_id: str, outcome: str) -> dict[str, Any]:
    # Canonical outcomes are won, lost, no_reply. Other non-empty strings
    # (e.g. interview) are legacy values and are preserved, not rejected.
    # Reject only empty / non-string outcomes, before any write or audit.
    if not isinstance(outcome, str) or not outcome.strip():
        raise ValueError('invalid outcome: outcome must be a non-empty string')
    outcome = outcome.strip()
    sub = sub_store.get_submission(conn, submission_id)
    if sub is None:
        raise ValueError("unknown submission: " + submission_id)
    if sub["status"] != "submitted":
        raise ValueError("outcomes require a confirmed submission")
    updated = sub_store.update_submission(conn, submission_id, outcome=outcome)
    # Mock/simulated submissions never contribute evidence: feedback.py
    # already filters them, but opportunity.status is itself read as
    # owner-recorded evidence, so only a real adapter may write won/lost.
    # The submission outcome is still stored above; manual owner status
    # via the opportunities API remains the legitimate manual path.
    if outcome in ('won', 'lost') and is_real_adapter(sub.get('adapter')):
        from radar.opportunities import store as opportunity_store
        if opportunity_store.get(conn, sub['opportunity_id']) is not None:
            opportunity_store.set_status(conn, sub['opportunity_id'], outcome)
    _audit(conn, "submission.outcome", submission_id, {"outcome": outcome})
    assert updated is not None
    return updated


def cancel(conn: sqlite3.Connection, submission_id: str) -> dict[str, Any]:
    sub = sub_store.get_submission(conn, submission_id)
    if sub is None:
        raise ValueError("unknown submission: " + submission_id)
    with conn:
        changed = conn.execute(
            "UPDATE submissions SET status='cancelled', updated_at=? WHERE id=? AND status NOT IN ('running','submitted')",
            (now(), submission_id),
        )
        if not changed.rowcount:
            raise ValueError("a running or submitted application cannot be cancelled")
        conn.execute("UPDATE approvals SET status='rejected', decided_at=?, reason='submission cancelled' WHERE subject_id=? AND status='pending'", (now(), submission_id))
    updated = sub_store.get_submission(conn, submission_id)
    _audit(conn, "submission.cancelled", submission_id, {})
    assert updated is not None
    return updated
