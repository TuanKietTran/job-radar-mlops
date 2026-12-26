"""Tests for model-core: db, audit, notify, config."""
from __future__ import annotations

from datetime import datetime

from radar import __version__
from radar.audit import record
from radar.config import load_settings
from radar.db import connect, dumps, get_conn, loads, migrate, new_id, now, row_to_dict
from radar.notify import list_notifications, mark_read, notify


def test_version():
    assert __version__ == "0.1.0"


def test_migrate_idempotent_and_recorded():
    conn = connect(":memory:")
    try:
        first = migrate(conn)
        assert "0001_core" in first
        assert migrate(conn) == []
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        versions = [r[0] for r in rows]
        assert "0001_core" in versions
        assert len(versions) == len(set(versions))
    finally:
        conn.close()


def test_new_id_prefix():
    assert new_id("opp").startswith("opp_")
    assert len(new_id("opp")) == len("opp_") + 32
    assert new_id("opp") != new_id("opp")


def test_now_is_iso_utc():
    parsed = datetime.fromisoformat(now().replace("Z", "+00:00"))
    assert parsed.tzinfo is not None


def test_dumps_loads_none_safe():
    assert loads(None) is None
    assert loads("") is None
    assert loads(dumps({"a": [1, 2]})) == {"a": [1, 2]}


def test_row_to_dict_decodes_json(conn):
    record(conn, "tester", "create", "thing", {"k": 1})
    row = conn.execute("SELECT * FROM audit_log").fetchone()
    data = row_to_dict(row, json_fields=("detail",))
    assert data["detail"] == {"k": 1}
    assert data["actor"] == "tester"


def test_audit_record_and_read_back(conn):
    audit_id = record(conn, "alice", "update", "opp_1", {"status": "won"})
    assert audit_id.startswith("audit_")
    row = conn.execute("SELECT * FROM audit_log WHERE id = ?", (audit_id,)).fetchone()
    assert row is not None
    assert row["actor"] == "alice"
    assert row["action"] == "update"
    assert row["subject"] == "opp_1"
    assert loads(row["detail"]) == {"status": "won"}
    assert record(conn, "bob", "note", "opp_2") is not None
    row2 = conn.execute("SELECT detail FROM audit_log WHERE actor = 'bob'").fetchone()
    assert row2[0] is None


def test_notify_and_mark_read(conn):
    notif_id = notify(conn, "info", "Hello", "Body text", link="https://example.test/x")
    assert notif_id.startswith("notif_")
    all_notes = list_notifications(conn)
    assert len(all_notes) == 1
    assert all_notes[0]["title"] == "Hello"
    assert all_notes[0]["body"] == "Body text"
    assert all_notes[0]["link"] == "https://example.test/x"
    assert all_notes[0]["read"] == 0
    assert len(list_notifications(conn, unread_only=True)) == 1
    assert mark_read(conn, notif_id) is True
    assert list_notifications(conn, unread_only=True) == []
    assert list_notifications(conn)[0]["read"] == 1
    assert mark_read(conn, "notif_missing") is False


def test_settings_defaults(monkeypatch):
    for key in ("RADAR_DB", "RADAR_WORKERS", "LLM_PROVIDER", "LLM_ALLOW_FALLBACK",
                "MODEL_BASE_URL", "MODEL_API_KEY", "MODEL_NAME", "MODEL_TIMEOUT_SECONDS",
                "RADAR_ALLOW_REAL_SUBMISSIONS", "RADAR_FIXTURE_MODE"):
        monkeypatch.delenv(key, raising=False)
    s = load_settings()
    assert s.llm_provider == "model"
    assert s.model_name == "model"
    assert s.model_timeout_seconds == 120
    assert s.llm_allow_fallback is False
    assert s.radar_allow_real_submissions is False
    assert s.radar_fixture_mode is True
    assert s.model_base_url is None
    assert s.model_api_key is None
    assert s.radar_workers >= 1


def test_settings_env_parsing(monkeypatch, tmp_path):
    monkeypatch.setenv("RADAR_DB", str(tmp_path / "custom.db"))
    monkeypatch.setenv("RADAR_WORKERS", "4")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("LLM_ALLOW_FALLBACK", "true")
    monkeypatch.setenv("MODEL_BASE_URL", "https://model.test")
    monkeypatch.setenv("MODEL_API_KEY", "secret")
    monkeypatch.setenv("MODEL_NAME", "model-x")
    monkeypatch.setenv("MODEL_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "1")
    monkeypatch.setenv("RADAR_FIXTURE_MODE", "false")
    s = load_settings()
    assert s.radar_db == str(tmp_path / "custom.db")
    assert s.radar_workers == 4
    assert s.llm_provider == "mock"
    assert s.llm_allow_fallback is True
    assert s.model_base_url == "https://model.test"
    assert s.model_api_key == "secret"
    assert s.model_name == "model-x"
    assert s.model_timeout_seconds == 30
    assert s.radar_allow_real_submissions is True
    assert s.radar_fixture_mode is False


def test_settings_uppercase_aliases(monkeypatch, tmp_path):
    monkeypatch.setenv("RADAR_DB", str(tmp_path / "alias.db"))
    monkeypatch.setenv("RADAR_WORKERS", "4")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("LLM_ALLOW_FALLBACK", "true")
    monkeypatch.setenv("MODEL_BASE_URL", "https://model.test")
    monkeypatch.setenv("MODEL_API_KEY", "secret")
    monkeypatch.setenv("MODEL_NAME", "model-x")
    monkeypatch.setenv("MODEL_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("RADAR_ALLOW_REAL_SUBMISSIONS", "1")
    monkeypatch.setenv("RADAR_FIXTURE_MODE", "false")
    s = load_settings()
    assert s.RADAR_DB == s.radar_db
    assert s.RADAR_WORKERS == s.radar_workers
    assert s.LLM_PROVIDER == s.llm_provider
    assert s.LLM_ALLOW_FALLBACK == s.llm_allow_fallback
    assert s.MODEL_BASE_URL == s.model_base_url
    assert s.MODEL_API_KEY == s.model_api_key
    assert s.MODEL_NAME == s.model_name
    assert s.MODEL_TIMEOUT_SECONDS == s.model_timeout_seconds
    assert s.RADAR_ALLOW_REAL_SUBMISSIONS == s.radar_allow_real_submissions
    assert s.RADAR_FIXTURE_MODE == s.radar_fixture_mode


def test_get_conn_yields_migrated_conn(monkeypatch, tmp_path):
    db_file = tmp_path / "getconn.db"
    monkeypatch.setenv("RADAR_DB", str(db_file))
    gen = get_conn()
    c = next(gen)
    try:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "audit_log" in tables
        assert "notifications" in tables
        assert "settings_kv" in tables
        assert "schema_migrations" in tables
    finally:
        gen.close()
    assert db_file.exists()
