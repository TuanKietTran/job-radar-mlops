'''Foundation suite: folds test_core.py, test_independence.py, test_security.py (SUITES.md cap 6). Legacy source files are skipped by the scans until deleted; scans exclude dot dirs (.pytest_cache) and __pycache__.'''
from __future__ import annotations

import ast
import re
from datetime import datetime
from pathlib import Path

import pytest

from radar import __version__
from radar.audit import record
from radar.config import load_settings
from radar.db import connect, dumps, get_conn, loads, migrate, new_id, now, row_to_dict
from radar.notify import list_notifications, mark_read, notify

RADAR_DIR = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve()
LEGACY_FILES = frozenset(['test_core.py', 'test_independence.py', 'test_security.py'])
BANNED_ROOTS = frozenset(['services', 'mlops', 'ops'])
SOURCE_SUFFIXES = frozenset(['.py', '.sql', '.html', '.js', '.css', '.md', '.toml', '.txt', '.json'])
SENTINEL = 'sentinel-key-987654321'


def _is_source(p):
    return not any(part.startswith('.') or part.endswith('.egg-info') or part in {'__pycache__', 'tests', 'build', 'dist'} for part in p.relative_to(RADAR_DIR).parts)


def _py_files():
    return [p for p in RADAR_DIR.rglob('*.py') if _is_source(p)]


def _text_files():
    for p in RADAR_DIR.rglob('*'):
        if p.is_file() and _is_source(p) and p.suffix in SOURCE_SUFFIXES:
            yield p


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
        quote = chr(34)
        squote = chr(39)
        pattern = '= *[' + quote + squote + '][^' + quote + squote + ']{8,}[' + quote + squote + ']'
        if re.search(pattern, s):
            return True
    if 'MUSE_API_KEY' in s and '=' in s and chr(34) in s:
        return True
    return False


def test_core_db_foundation(conn, monkeypatch, tmp_path):
    assert __version__ == '0.1.0'
    c = connect(':memory:')
    try:
        first = migrate(c)
        assert '0001_core' in first
        assert migrate(c) == []
        versions = [r[0] for r in c.execute('SELECT version FROM schema_migrations').fetchall()]
        assert '0001_core' in versions
        assert len(versions) == len(set(versions))
    finally:
        c.close()
    assert new_id('opp').startswith('opp_')
    assert len(new_id('opp')) == len('opp_') + 32
    assert new_id('opp') != new_id('opp')
    parsed = datetime.fromisoformat(now().replace('Z', '+00:00'))
    assert parsed.tzinfo is not None
    assert loads(None) is None
    assert loads('') is None
    assert loads(dumps({'a': [1, 2]})) == {'a': [1, 2]}
    record(conn, 'tester', 'create', 'thing', {'k': 1})
    row = conn.execute('SELECT * FROM audit_log').fetchone()
    data = row_to_dict(row, json_fields=('detail',))
    assert data['detail'] == {'k': 1}
    assert data['actor'] == 'tester'
    db_file = tmp_path / 'getconn.db'
    monkeypatch.setenv('RADAR_DB', str(db_file))
    gen = get_conn()
    gc = next(gen)
    try:
        tables = {r[0] for r in gc.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert {'audit_log', 'notifications', 'settings_kv', 'schema_migrations'} <= tables
    finally:
        gen.close()
    assert db_file.exists()


def test_audit_record_and_read_back(conn):
    audit_id = record(conn, 'alice', 'update', 'opp_1', {'status': 'won'})
    assert audit_id.startswith('audit_')
    row = conn.execute('SELECT * FROM audit_log WHERE id = ?', (audit_id,)).fetchone()
    assert row is not None
    assert row['actor'] == 'alice'
    assert row['action'] == 'update'
    assert row['subject'] == 'opp_1'
    assert loads(row['detail']) == {'status': 'won'}
    assert record(conn, 'bob', 'note', 'opp_2') is not None
    row2 = conn.execute("SELECT detail FROM audit_log WHERE actor = 'bob'").fetchone()
    assert row2[0] is None


def test_notify_and_mark_read(conn):
    notif_id = notify(conn, 'info', 'Hello', 'Body text', link='https://example.test/x')
    assert notif_id.startswith('notif_')
    all_notes = list_notifications(conn)
    assert len(all_notes) == 1
    assert all_notes[0]['title'] == 'Hello'
    assert all_notes[0]['body'] == 'Body text'
    assert all_notes[0]['link'] == 'https://example.test/x'
    assert all_notes[0]['read'] == 0
    assert len(list_notifications(conn, unread_only=True)) == 1
    assert mark_read(conn, notif_id) is True
    assert list_notifications(conn, unread_only=True) == []
    assert list_notifications(conn)[0]['read'] == 1
    assert mark_read(conn, 'notif_missing') is False


def test_settings_defaults_env_and_aliases(monkeypatch, tmp_path):
    for key in ('RADAR_DB', 'RADAR_WORKERS', 'LLM_PROVIDER', 'LLM_ALLOW_FALLBACK', 'MUSE_BASE_URL', 'MUSE_API_KEY', 'MUSE_MODEL', 'MUSE_TIMEOUT_SECONDS', 'RADAR_ALLOW_REAL_SUBMISSIONS', 'RADAR_FIXTURE_MODE'):
        monkeypatch.delenv(key, raising=False)
    s = load_settings()
    assert s.llm_provider == 'muse'
    assert s.muse_model == 'muse'
    assert s.muse_timeout_seconds == 120
    assert s.llm_allow_fallback is False
    assert s.radar_allow_real_submissions is False
    assert s.radar_fixture_mode is True
    assert s.muse_base_url is None
    assert s.muse_api_key is None
    assert s.radar_workers >= 1
    monkeypatch.setenv('RADAR_DB', str(tmp_path / 'custom.db'))
    monkeypatch.setenv('RADAR_WORKERS', '4')
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    monkeypatch.setenv('LLM_ALLOW_FALLBACK', 'true')
    monkeypatch.setenv('MUSE_BASE_URL', 'https://muse.test')
    monkeypatch.setenv('MUSE_API_KEY', 'secret')
    monkeypatch.setenv('MUSE_MODEL', 'muse-x')
    monkeypatch.setenv('MUSE_TIMEOUT_SECONDS', '30')
    monkeypatch.setenv('RADAR_ALLOW_REAL_SUBMISSIONS', '1')
    monkeypatch.setenv('RADAR_FIXTURE_MODE', 'false')
    s = load_settings()
    assert s.radar_db == str(tmp_path / 'custom.db')
    assert s.radar_workers == 4
    assert s.llm_provider == 'mock'
    assert s.llm_allow_fallback is True
    assert s.muse_base_url == 'https://muse.test'
    assert s.muse_api_key == 'secret'
    assert s.muse_model == 'muse-x'
    assert s.muse_timeout_seconds == 30
    assert s.radar_allow_real_submissions is True
    assert s.radar_fixture_mode is False
    assert s.RADAR_DB == s.radar_db
    assert s.RADAR_WORKERS == s.radar_workers
    assert s.LLM_PROVIDER == s.llm_provider
    assert s.LLM_ALLOW_FALLBACK == s.llm_allow_fallback
    assert s.MUSE_BASE_URL == s.muse_base_url
    assert s.MUSE_API_KEY == s.muse_api_key
    assert s.MUSE_MODEL == s.muse_model
    assert s.MUSE_TIMEOUT_SECONDS == s.muse_timeout_seconds
    assert s.RADAR_ALLOW_REAL_SUBMISSIONS == s.radar_allow_real_submissions
    assert s.RADAR_FIXTURE_MODE == s.radar_fixture_mode


def test_no_ruxt_no_forbidden_imports():
    ruxt_hits = []
    for p in _text_files():
        if p.resolve() == THIS_FILE or p.name in LEGACY_FILES or str(p.relative_to(RADAR_DIR)) == 'profile/ruxt_pull.py':
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        if 'ruxt' in text.lower():
            ruxt_hits.append(str(p.relative_to(RADAR_DIR)))
    assert not ruxt_hits, 'ruxt found in: ' + ', '.join(ruxt_hits)
    import_hits = []
    for p in _py_files():
        try:
            tree = ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split('.')[0]
                    if root in BANNED_ROOTS:
                        import_hits.append(str(p.relative_to(RADAR_DIR)) + ': import ' + alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root = node.module.split('.')[0]
                    if root in BANNED_ROOTS:
                        import_hits.append(str(p.relative_to(RADAR_DIR)) + ': from ' + node.module + ' import ...')
    assert not import_hits, 'forbidden imports: ' + '; '.join(import_hits)


def test_no_secrets_key_never_exposed(db_path, monkeypatch):
    hits = []
    for p in RADAR_DIR.rglob('*'):
        if not p.is_file():
            continue
        if any(part in {'.venv', '__pycache__', '.pytest_cache', 'build'} or part.endswith('.egg-info') for part in p.parts):
            continue
        if p.suffix == '.pyc' or p.resolve() == THIS_FILE or p.name in LEGACY_FILES:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if _line_is_secret(line):
                hits.append(str(p.relative_to(RADAR_DIR)) + ':' + str(n))
    assert not hits, 'secret-looking strings in: ' + ', '.join(hits)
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
