"""Job application drafting and the owner gate on real applications.

All data is invented. No board is contacted.
"""
from __future__ import annotations

import pytest

from radar.db import dumps, now
from radar.gateway.base import Gateway
from radar.gateway.mock import MockProvider
from radar.opportunities import store as opportunities
from radar.policy import engine as policy
from radar.profile import cv_import
from radar.proposals import application, engine
from radar.proposals import store as proposals
from radar.submissions import adapters, service, store
from radar.submissions.base import Result, SubmissionAdapter

CV_TEXT = "\n".join([
    "Fixture Applicant",
    "Full-stack engineer, ASP.NET Core and Vue",
    "Built an order service on ASP.NET Core handling 2,000 requests per minute",
    "Moved CI and CD for six services to Azure DevOps pipelines",
    "Holds an Azure DevOps Engineer Expert certificate",
])


@pytest.fixture(autouse=True)
def _clean_mock():
    MockProvider.clear()
    yield
    MockProvider.clear()


def _job(conn, **extra):
    data = {
        "source": "recorded", "external_id": "job-1", "title": "Senior .NET Engineer",
        "organization": "Fixture Co", "canonical_url": "https://fixture.invalid/job-1",
        "description": "ASP.NET Core, Azure DevOps, Vue. Offline fixture, not an actual post.",
        "category": "job",
    }
    data.update(extra)
    oid, _ = opportunities.upsert(conn, data)
    return opportunities.get(conn, oid)


def _variant(conn):
    return cv_import.import_cv(conn, "dotnet", text=CV_TEXT)


def test_ground_keeps_cited_paragraphs_and_routes_owner_questions():
    facts = [{"id": "f1", "text": "Built an order service"}, {"id": "f2", "text": "Azure certificate"}]
    data = {
        "cover_letter": [
            {"text": "I am applying for the role.", "fact_ids": [], "claim_free": True},
            {"text": "I built an order service.", "fact_ids": ["f1"], "claim_free": False},
            {"text": "I led a team of forty.", "fact_ids": ["f9"], "claim_free": False},
            {"text": "I have ten years of Go.", "fact_ids": [], "claim_free": False},
            {"text": "Thanks for reading.", "fact_ids": [], "claim_free": True},
            {"text": "One more free line.", "fact_ids": [], "claim_free": True},
        ],
        "screening_answers": [
            {"question": "Do you hold an Azure certificate?", "answer": "Yes.", "fact_ids": ["f2"], "needs_owner": False},
            {"question": "What is your expected salary?", "answer": "Negotiable", "fact_ids": ["f1"], "needs_owner": False},
            {"question": "Do you agree to the privacy terms?", "answer": "Yes", "fact_ids": ["f1"], "needs_owner": False},
            {"question": "Years of Kubernetes?", "answer": "5", "fact_ids": [], "needs_owner": False},
        ],
        "cv_fit": "Matches the stack.", "gaps": ["Kubernetes"], "owner_questions": [], "language": "en",
    }
    grounded = application.ground(data, facts)
    texts = [p["text"] for p in grounded["paragraphs"]]
    assert texts == ["I am applying for the role.", "I built an order service.", "Thanks for reading."]
    assert len(grounded["dropped"]) == 3
    assert [a["question"] for a in grounded["screening_answers"]] == ["Do you hold an Azure certificate?"]
    assert grounded["owner_questions"] == [
        "What is your expected salary?", "Do you agree to the privacy terms?", "Years of Kubernetes?",
    ]
    assert {c["fact_id"] for c in grounded["claims"]} == {"f1", "f2"}


def test_owner_only_questions_are_word_bounded():
    assert application.owner_only("Please sign the declaration")
    assert application.owner_only("Mức lương mong muốn?")
    assert not application.owner_only("Describe a system you designed")
    assert not application.owner_only("Do you hold an Azure certification?")


def test_letter_renders_greeting_and_sign_off_only_around_kept_text():
    grounded = {"paragraphs": [{"text": "Body one.", "fact_ids": ["f1"]}], "language": "vi"}
    letter = application.render_letter(grounded, "Fixture Co", "Fixture Applicant")
    assert letter.splitlines()[0].startswith("Kính gửi")
    assert "Fixture Co" in letter
    assert letter.rstrip().endswith("Fixture Applicant")
    assert "Verification" not in letter


def test_job_draft_uses_application_prompt_and_picked_cv(conn):
    variant = _variant(conn)
    opp = _job(conn)
    fact_id = cv_import.variant_facts(conn, variant["id"])[1]["id"]
    MockProvider.register(application.PROMPT_ID, {
        "cover_letter": [
            {"text": "I am applying for the Senior .NET Engineer role at Fixture Co.", "fact_ids": [], "claim_free": True},
            {"text": "I built an order service on ASP.NET Core.", "fact_ids": [fact_id], "claim_free": False},
            {"text": "I also ran a platform team of twenty.", "fact_ids": ["made-up"], "claim_free": False},
        ],
        "screening_answers": [{"question": "Notice period?", "answer": "Two weeks", "fact_ids": [fact_id], "needs_owner": False}],
        "cv_fit": "The dotnet CV matches the stack.", "gaps": [], "owner_questions": [], "language": "en",
    })
    seen = []

    class Recording(MockProvider):
        def complete(self, messages, **kwargs):
            seen.append(kwargs.get("prompt_id"))
            if kwargs.get("prompt_id") == application.PROMPT_ID:
                assert messages[0]["content"] == application.SYSTEM_PROMPT
                assert "CV picked for this post: dotnet" in messages[1]["content"]
            return super().complete(messages, **kwargs)

    result = engine.draft(conn, opp["id"], gateway=Gateway(Recording()))
    assert application.PROMPT_ID in seen
    version = proposals.get_current_version(conn, result["id"])
    body = version["body_md"]
    assert body.startswith("Dear Fixture Co hiring team,")
    assert "order service" in body
    assert "platform team" not in body
    assert "## " not in body
    sections = version["sections"]
    assert sections["kind"] == "application"
    assert sections["_cv_profile"]["name"] == "dotnet"
    assert sections["owner_questions"] == ["Notice period?"]
    assert sections["verification"]["paragraphs_dropped"] == 1


def test_reimport_from_text_keeps_attached_cv_file(conn, tmp_path, monkeypatch):
    variant = _variant(conn)
    pdf = tmp_path / "dotnet.pdf"
    pdf.write_bytes(b"%PDF-1.4 fixture")
    conn.execute("UPDATE profile_variants SET cv_file=? WHERE id=?", (str(pdf), variant["id"]))
    conn.commit()
    again = cv_import.import_cv(conn, "dotnet", text=CV_TEXT + "\nUpdated line long enough to be a fact")
    assert again["cv_file"] == str(pdf)


class FixtureRemote(SubmissionAdapter):
    name, real = "fixture_remote_gate", True

    def submit(self, *args):
        return Result(status="submitted", receipt="RECORDED-only")


def _seed_reviewed(conn):
    opp = _job(conn)
    conn.execute("INSERT OR REPLACE INTO profile (id,data,updated_at) VALUES ('me',?,?)",
                 (dumps({"name": "Fixture Applicant", "email": "fixture@example.invalid"}), now()))
    conn.commit()
    prop = proposals.create_proposal(conn, opp["id"])
    proposals.add_version(conn, prop["id"], body_md="Reviewed cover letter.")
    return opp["id"], prop["id"]


def test_real_application_waits_for_owner_even_when_policy_allows(conn, monkeypatch):
    monkeypatch.setitem(adapters._REGISTRY, FixtureRemote.name, FixtureRemote)
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "true")
    monkeypatch.setattr(policy, "decide", lambda conn, action, ctx: {"decision": "allow", "reasons": []})
    oid, pid = _seed_reviewed(conn)
    sub = service.request_submission(conn, oid, pid, FixtureRemote.name)
    assert sub["status"] == "awaiting_approval"
    pending = store.list_approvals(conn, subject_id=sub["id"], status="pending")
    assert pending and service.OWNER_GATE_REASON in pending[0]["reason"]
    with pytest.raises(ValueError, match="not approved"):
        service.execute(conn, sub["id"])
    service.approve(conn, pending[0]["id"], by="owner")
    assert service.execute(conn, sub["id"])["status"] == "submitted"


def test_real_application_approved_without_owner_row_is_sent_back(conn, monkeypatch):
    monkeypatch.setitem(adapters._REGISTRY, FixtureRemote.name, FixtureRemote)
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "true")
    monkeypatch.setattr(policy, "decide", lambda conn, action, ctx: {"decision": "allow", "reasons": []})
    oid, pid = _seed_reviewed(conn)
    sub = service.request_submission(conn, oid, pid, FixtureRemote.name)
    conn.execute("UPDATE submissions SET status='approved' WHERE id=?", (sub["id"],))
    conn.execute("UPDATE approvals SET status='approved', decided_by='autopilot' WHERE subject_id=?", (sub["id"],))
    conn.commit()
    after = service.execute(conn, sub["id"])
    assert after["status"] == "awaiting_approval"
    assert after["attempts"] == 0
