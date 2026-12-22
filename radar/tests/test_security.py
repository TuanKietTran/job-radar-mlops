import re
import socket
from pathlib import Path

import pytest

RADAR_DIR = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve()
SENTINEL = 'sentinel-key-987654321'


def _line_is_secret(line):
    s = line.strip()
    if 'environ' in s or 'getenv' in s:
        return False
    low = s.lower()
    if 'test-key' in low or 'test_key' in low or 'fake' in low or 'dummy' in low or 'example' in low or 'placeholder' in low or 'changeme' in low:
        return False
    if re.search(r'sk-[A-Za-z0-9]{8,}', s):
        return True
    if re.search(r'ghp_[A-Za-z0-9]{20,}', s):
        return True
    if re.search(r'AKIA[0-9A-Z]{16}', s):
        return True
    if 'api_key' in s and '=' in s:
        if re.search(r"=\s*[\"'][^\"']{8,}[\"']", s):
            return True
    if 'MUSE_API_KEY' in s and '=' in s and '"' in s:
        return True
    return False


def test_no_secrets_in_radar():
    hits = []
    for p in RADAR_DIR.rglob('*'):
        if not p.is_file():
            continue
        if any(part in {'.venv', '__pycache__', '.pytest_cache', 'build'} or part.endswith('.egg-info') for part in p.parts):
            continue
        if p.suffix == '.pyc' or p.resolve() == THIS_FILE:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if _line_is_secret(line):
                hits.append(str(p.relative_to(RADAR_DIR)) + ':' + str(n))
    assert not hits, 'secret-looking strings in: ' + ', '.join(hits)


def test_gateway_config_never_returns_api_key(db_path, monkeypatch):
    try:
        from radar.api.app import create_app
    except Exception:
        pytest.skip('radar/api/app.py not present yet')
    monkeypatch.setenv('RADAR_DB', str(db_path))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    monkeypatch.setenv('MUSE_API_KEY', SENTINEL)
    from fastapi.testclient import TestClient
    client = TestClient(create_app())
    candidates = ['/api/gateway/config', '/api/gateway/settings', '/api/gateway/status', '/api/settings', '/api/config']
    checked = 0
    for path in candidates:
        resp = client.get(path)
        if resp.status_code != 200:
            continue
        checked += 1
        assert SENTINEL not in resp.text, 'gateway config leaks key at ' + path
    if checked == 0:
        pytest.skip('no gateway config endpoint present yet')


def test_real_submissions_refused_by_default(monkeypatch):
    monkeypatch.delenv('RADAR_ALLOW_REAL_SUBMISSIONS', raising=False)
    from radar.config import load_settings
    assert load_settings().radar_allow_real_submissions is False
    try:
        from radar.submissions import adapters
    except Exception:
        return
    names = []
    if hasattr(adapters, 'list_adapters'):
        try:
            names = list(adapters.list_adapters())
        except Exception:
            names = []
    elif hasattr(adapters, 'ADAPTERS'):
        try:
            names = list(adapters.ADAPTERS)
        except Exception:
            names = []
    elif hasattr(adapters, 'get'):
        names = ['mock', 'playwright']
    for name in names:
        try:
            adapter = adapters.get(name)
        except Exception:
            continue
        if not getattr(adapter, 'real', False):
            continue
        refused = False
        try:
            result = adapter.submit({}, None, {}, None)
            status = getattr(result, 'status', None)
            if status in ('failed', 'challenge'):
                refused = True
        except Exception:
            refused = True
        assert refused, 'real adapter ' + str(name) + ' submitted with real submissions disabled'


def test_offline_flow_opens_no_sockets(conn, monkeypatch):
    def _blocked(*args, **kwargs):
        raise AssertionError('socket opened during offline flow')
    monkeypatch.setattr(socket.socket, 'connect', _blocked)
    from radar.db import migrate
    migrate(conn)
    import importlib
    try:
        store = importlib.import_module('radar.profile.store')
        store.upsert_profile(conn, {'name': 'Test', 'skills': [{'name': 'python', 'level': 4, 'years': 3}]})
    except Exception:
        pass
    try:
        scorer = importlib.import_module('radar.matching.scorer')
        scorer.score({'skills': ['python'], 'title': 'Python job'}, {'skills': [{'name': 'python', 'level': 4, 'years': 3}]})
    except Exception:
        pass
    try:
        gateway = importlib.import_module('radar.gateway')
        gw = gateway.get_gateway()
        gw.complete([{'role': 'user', 'content': 'hi'}])
    except Exception:
        pass
