'''Release auth tests: configured login/session/bearer/logout, fail-closed unconfigured auth.

Source-only authoring for the smoke selector (radar/tests/smoke_nodes.json).
No test is executed here; packaging runs the selector later.
'''

from __future__ import annotations

from fastapi.testclient import TestClient

from radar.api.app import create_app
from radar.auth import hash_password

PASSWORD = 'release-auth-test-password'
SESSION_SECRET = 'release-auth-test-secret'
PROTECTED_API = '/api/opportunities'


def _app_client(monkeypatch, db_path, password=None):
    '''TestClient on a fresh app pointed at db_path.

    password=None leaves auth unconfigured (no hash). Otherwise a fresh
    hash is generated for that password only. The session secret is fixed
    so a token minted by one app instance verifies on another.
    '''
    monkeypatch.setenv('RADAR_DB', str(db_path))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    monkeypatch.delenv('RADAR_AUTH', raising=False)
    monkeypatch.setenv('RADAR_SESSION_SECRET', SESSION_SECRET)
    if password is None:
        monkeypatch.delenv('RADAR_OWNER_PASSWORD_HASH', raising=False)
    else:
        monkeypatch.setenv('RADAR_OWNER_PASSWORD_HASH', hash_password(password))
    return TestClient(create_app())


def test_auth_login_session_bearer_and_logout(db_path, monkeypatch):
    client = _app_client(monkeypatch, db_path, password=PASSWORD)

    # Unauthenticated: session reports not authenticated, protected API 401,
    # browser root redirects to the login page.
    session = client.get('/api/auth/session')
    assert session.status_code == 200
    assert session.json() == {'authenticated': False, 'auth_enabled': True, 'configured': True}
    assert client.get(PROTECTED_API).status_code == 401
    root = client.get('/', follow_redirects=False)
    assert root.status_code == 303
    assert root.headers['location'] == '/login.html?next=/'

    # Wrong password is rejected for both login and token minting.
    assert client.post('/api/auth/login', json={'password': 'wrong-password'}).status_code == 401
    assert client.post('/api/auth/token', json={'password': 'wrong-password'}).status_code == 401

    # A forged bearer token is rejected on a protected API.
    forged = client.get(PROTECTED_API, headers={'Authorization': 'Bearer invalid-token'})
    assert forged.status_code == 401

    # Correct login sets a session cookie and authenticates the client.
    login = client.post('/api/auth/login', json={'password': PASSWORD})
    assert login.status_code == 200
    assert login.json()['authenticated'] is True
    assert client.cookies.get('radar_session')
    assert client.get('/api/auth/session').json()['authenticated'] is True
    assert client.get(PROTECTED_API).status_code == 200

    # An authenticated browser is redirected off the login page.
    login_page = client.get('/login.html', follow_redirects=False)
    assert login_page.status_code == 303
    assert login_page.headers['location'] == '/'

    # A minted bearer token authenticates a separate client with no cookies.
    token_resp = client.post('/api/auth/token', json={'password': PASSWORD})
    assert token_resp.status_code == 200
    token = token_resp.json()['token']
    assert token_resp.json()['expires_at'] > 0
    bearer_client = _app_client(monkeypatch, db_path, password=PASSWORD)
    bearer = bearer_client.get(PROTECTED_API, headers={'Authorization': 'Bearer ' + token})
    assert bearer.status_code == 200
    bearer_session = bearer_client.get('/api/auth/session', headers={'Authorization': 'Bearer ' + token})
    assert bearer_session.json()['authenticated'] is True

    # Logout clears the session: the same client is unauthenticated again.
    logout = client.post('/api/auth/logout')
    assert logout.status_code == 200
    assert logout.json()['authenticated'] is False
    assert client.get('/api/auth/session').json()['authenticated'] is False
    assert client.get(PROTECTED_API).status_code == 401


def test_auth_unconfigured_fails_closed(db_path, monkeypatch):
    client = _app_client(monkeypatch, db_path)

    # No hash configured: session reports unconfigured, login/token refuse.
    session = client.get('/api/auth/session')
    assert session.status_code == 200
    assert session.json() == {'authenticated': False, 'auth_enabled': True, 'configured': False}
    assert client.post('/api/auth/login', json={'password': PASSWORD}).status_code == 503
    assert client.post('/api/auth/token', json={'password': PASSWORD}).status_code == 503

    # Protected API stays closed, browser pages redirect to login.
    assert client.get(PROTECTED_API).status_code == 401
    root = client.get('/', follow_redirects=False)
    assert root.status_code == 303
    assert root.headers['location'] == '/login.html?next=/'

    # Public surfaces still work: health and the login page itself.
    assert client.get('/api/health').status_code == 200
    assert client.get('/login.html').status_code == 200
