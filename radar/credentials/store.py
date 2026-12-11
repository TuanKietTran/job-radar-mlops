'''Credential store for encrypted platform secrets.'''

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from radar import audit
from radar.db import new_id, now

KINDS = ('storage_state', 'cookies', 'password', 'smtp', 'api_token')

PLATFORM_HOSTS: dict[str, tuple[str, ...]] = {'itviec': ('itviec.com',), 'vietnamworks': ('vietnamworks.com',), 'topdev': ('topdev.vn',), 'linkedin': ('linkedin.com',), 'github': ('github.com',), 'gmail': ('gmail.com', 'google.com'), 'greenhouse': ('greenhouse.io',), 'lever': ('lever.co',), 'ashby': ('ashbyhq.com',), 'workable': ('workable.com',)}


def _non_empty_str(value):
    return isinstance(value, str) and value.strip() != ''


def _check_cookie(cookie):
    if not isinstance(cookie, dict):
        raise ValueError('each cookie must be a dict with name, value and domain')
    for field in ('name', 'value', 'domain'):
        if not _non_empty_str(cookie.get(field)):
            raise ValueError('each cookie must have a non-empty name, value and domain')


def _parse_cookie_header(text, host):
    cookies = []
    clean = text.strip()
    if clean.lower().startswith('cookie:'):
        clean = clean[7:].strip()
    for part in clean.split(';'):
        part = part.strip()
        if not part or '=' not in part:
            continue
        name, value = part.split('=', 1)
        name = name.strip()
        value = value.strip()
        if name:
            cookies.append({'name': name, 'value': value, 'domain': '.' + host, 'path': '/'})
    return cookies


def _cookie_list(secret):
    if isinstance(secret, dict):
        return secret.get('cookies') or []
    if isinstance(secret, list):
        return secret
    return []


def _earliest_expiry(secret):
    cookies = _cookie_list(secret)
    now_ts = datetime.now(timezone.utc).timestamp()
    best = None
    for cookie in cookies:
        if not isinstance(cookie, dict):
            continue
        exp = cookie.get('expires')
        if isinstance(exp, bool):
            continue
        if isinstance(exp, str):
            try:
                exp = float(exp)
            except ValueError:
                continue
        if not isinstance(exp, (int, float)):
            continue
        if exp > now_ts and (best is None or exp < best):
            best = exp
    if best is None:
        return None
    return datetime.fromtimestamp(best, tz=timezone.utc).isoformat().replace('+00:00', 'Z')


def platform_for_url(url: str) -> str | None:
    try:
        host = urlparse(url).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.lower()
    for platform, hosts in PLATFORM_HOSTS.items():
        for suffix in hosts:
            if host == suffix or host.endswith('.' + suffix):
                return platform
    return None


def validate_secret(kind: str, secret: Any) -> None:
    if kind not in KINDS:
        raise ValueError('unknown credential kind: ' + str(kind))
    if kind == 'storage_state':
        if not isinstance(secret, dict):
            raise ValueError('storage_state secret must be a dict with a cookies list')
        cookies = secret.get('cookies')
        if not isinstance(cookies, list):
            raise ValueError('storage_state secret must be a dict with a cookies list')
        for cookie in cookies:
            _check_cookie(cookie)
    elif kind == 'cookies':
        if isinstance(secret, list):
            if not secret:
                raise ValueError('cookies secret must be a non-empty list or header string')
            for cookie in secret:
                _check_cookie(cookie)
        elif isinstance(secret, str):
            if not secret.strip():
                raise ValueError('cookies secret must be a non-empty list or header string')
            parts = [p.strip() for p in secret.strip().split(';') if p.strip()]
            if not parts or any('=' not in p for p in parts):
                raise ValueError('cookies header string must contain name=value pairs')
        else:
            raise ValueError('cookies secret must be a non-empty list or header string')
    elif kind == 'password':
        if not isinstance(secret, dict):
            raise ValueError('password secret must be a dict with username and password')
        if not _non_empty_str(secret.get('username')) or not _non_empty_str(secret.get('password')):
            raise ValueError('password secret must have a non-empty username and password')
    elif kind == 'smtp':
        if not isinstance(secret, dict):
            raise ValueError('smtp secret must be a dict with host, port, username, password and from_addr')
        if not _non_empty_str(secret.get('host')):
            raise ValueError('smtp secret must have a non-empty host')
        port = secret.get('port')
        if isinstance(port, bool) or not isinstance(port, int) or port < 1 or port > 65535:
            raise ValueError('smtp secret must have a port between 1 and 65535')
        for field in ('username', 'password', 'from_addr'):
            if not _non_empty_str(secret.get(field)):
                raise ValueError('smtp secret must have a non-empty ' + field)
    elif kind == 'api_token':
        if isinstance(secret, str):
            if not secret.strip():
                raise ValueError('api_token secret must be a non-empty string or a dict with token')
        elif isinstance(secret, dict):
            if not _non_empty_str(secret.get('token')):
                raise ValueError('api_token secret must be a non-empty string or a dict with token')
        else:
            raise ValueError('api_token secret must be a non-empty string or a dict with token')


def _redact(row):
    if row is None:
        return None
    item = dict(row)
    item.pop('secret_enc', None)
    item['enabled'] = bool(item.get('enabled', 1))
    item['has_secret'] = True
    return item


def add_credential(conn, platform: str, kind: str, secret: Any, label: str | None = None, account_hint: str | None = None, expires_at: str | None = None) -> dict:
    if not _non_empty_str(platform):
        raise ValueError('platform must be a non-empty string')
    validate_secret(kind, secret)
    from radar.credentials import vault
    secret_enc = vault.encrypt_json(secret)
    fingerprint = vault.fingerprint(secret)
    if expires_at is None and kind in ('storage_state', 'cookies'):
        expires_at = _earliest_expiry(secret)
    cred_id = new_id('cred')
    ts = now()
    conn.execute('INSERT INTO credentials (id, platform, kind, label, account_hint, secret_enc, fingerprint, enabled, created_at, updated_at, last_used_at, last_verified_at, last_verify_status, last_verify_detail, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, NULL, NULL, NULL, NULL, ?)', (cred_id, platform, kind, label, account_hint, secret_enc, fingerprint, ts, ts, expires_at))
    audit.record(conn, 'owner', 'credential.add', cred_id, {'platform': platform, 'kind': kind, 'fingerprint': fingerprint})
    conn.commit()
    return get_credential(conn, cred_id)


def list_credentials(conn, platform: str | None = None) -> list[dict]:
    if platform is None:
        rows = conn.execute('SELECT * FROM credentials ORDER BY created_at DESC').fetchall()
    else:
        rows = conn.execute('SELECT * FROM credentials WHERE platform = ? ORDER BY created_at DESC', (platform,)).fetchall()
    return [_redact(row) for row in rows]


def get_credential(conn, cred_id: str) -> dict | None:
    row = conn.execute('SELECT * FROM credentials WHERE id = ?', (cred_id,)).fetchone()
    return _redact(row)


def find_for_platform(conn, platform: str, kind: str | None = None) -> dict | None:
    if kind is None:
        row = conn.execute('SELECT * FROM credentials WHERE platform = ? AND enabled = 1 ORDER BY created_at DESC LIMIT 1', (platform,)).fetchone()
    else:
        row = conn.execute('SELECT * FROM credentials WHERE platform = ? AND kind = ? AND enabled = 1 ORDER BY created_at DESC LIMIT 1', (platform, kind)).fetchone()
    return _redact(row)


def load_secret(conn, cred_id: str, purpose: str) -> Any:
    row = conn.execute('SELECT * FROM credentials WHERE id = ?', (cred_id,)).fetchone()
    if row is None:
        raise KeyError(cred_id)
    if not row['enabled']:
        raise PermissionError('credential is disabled: ' + cred_id)
    from radar.credentials import vault
    secret = vault.decrypt_json(row['secret_enc'])
    conn.execute('UPDATE credentials SET last_used_at = ? WHERE id = ?', (now(), cred_id))
    audit.record(conn, 'owner', 'credential.use', cred_id, {'purpose': purpose})
    conn.commit()
    return secret


def storage_state_for(conn, platform: str, purpose: str) -> dict | None:
    row = conn.execute('SELECT * FROM credentials WHERE platform = ? AND enabled = 1 AND kind IN (?, ?) ORDER BY created_at DESC LIMIT 1', (platform, 'storage_state', 'cookies')).fetchone()
    if row is None:
        return None
    secret = load_secret(conn, row['id'], purpose)
    if isinstance(secret, dict):
        cookies, origins = secret.get('cookies') or [], secret.get('origins') or []
    elif isinstance(secret, list):
        cookies, origins = secret, []
    elif isinstance(secret, str):
        hosts = PLATFORM_HOSTS.get(platform)
        host = hosts[0] if hosts else platform
        cookies, origins = _parse_cookie_header(secret, host), []
    else:
        return None
    # Never replay another browser's bot-check clearance: Radar meets challenges itself and
    # pauses for the owner (spec section 8).
    cookies = [c for c in cookies if not (isinstance(c, dict) and c.get('name') in ANTI_BOT_COOKIES)]
    return {'cookies': cookies, 'origins': origins}


ANTI_BOT_COOKIES = frozenset({'cf_clearance', '__cf_bm', '__cflb', '_cfuvid', 'cf_chl_rc_ni', 'cf_chl_2'})


def set_enabled(conn, cred_id: str, enabled: bool) -> dict | None:
    current = get_credential(conn, cred_id)
    if current is None:
        return None
    conn.execute('UPDATE credentials SET enabled = ?, updated_at = ? WHERE id = ?', (1 if enabled else 0, now(), cred_id))
    action = 'credential.enable' if enabled else 'credential.disable'
    audit.record(conn, 'owner', action, cred_id, {'platform': current['platform'], 'kind': current['kind']})
    conn.commit()
    return get_credential(conn, cred_id)


def delete_credential(conn, cred_id: str) -> bool:
    current = get_credential(conn, cred_id)
    if current is None:
        return False
    conn.execute('DELETE FROM credentials WHERE id = ?', (cred_id,))
    conn.commit()
    audit.record(conn, 'owner', 'credential.delete', cred_id, {'platform': current['platform'], 'kind': current['kind']})
    return True


def record_verification(conn, cred_id: str, status: str, detail: str | None = None) -> dict | None:
    current = get_credential(conn, cred_id)
    if current is None:
        return None
    ts = now()
    conn.execute('UPDATE credentials SET last_verified_at = ?, last_verify_status = ?, last_verify_detail = ?, updated_at = ? WHERE id = ?', (ts, status, detail, ts, cred_id))
    conn.commit()
    return get_credential(conn, cred_id)
