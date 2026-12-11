"""Shared fixtures for Radar tests."""
from __future__ import annotations

import pytest

from radar.db import connect, migrate


@pytest.fixture
def conn():
    """Migrated in-memory connection."""
    c = connect(":memory:")
    migrate(c)
    yield c
    c.close()


@pytest.fixture
def db_path(tmp_path):
    """Migrated file database in tmp_path; yields its path."""
    path = tmp_path / "radar.db"
    c = connect(str(path))
    migrate(c)
    c.close()
    return path


@pytest.fixture
def client(db_path, monkeypatch):
    """FastAPI TestClient on the app, pointed at db_path with mock LLM."""
    monkeypatch.setenv("RADAR_DB", str(db_path))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.delenv('RADAR_AUTH', raising=False)
    monkeypatch.delenv('RADAR_SESSION_SECRET', raising=False)
    from radar.auth import hash_password
    monkeypatch.setenv('RADAR_OWNER_PASSWORD_HASH', hash_password('radar-test-password'))
    from radar.api.app import create_app

    from fastapi.testclient import TestClient

    with TestClient(create_app()) as test_client:
        response = test_client.post('/api/auth/login', json={'password': 'radar-test-password'})
        assert response.status_code == 200
        yield test_client
