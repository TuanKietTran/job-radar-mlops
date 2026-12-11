'''Credential verification: tell the owner whether a stored session still works.

Reads one public page per platform with the stored cookies and looks
for logged-in / logged-out markers. Never changes anything on the site
and never prints or logs cookie values.

Markers seen live on anonymous home pages 2026-12-08:
- itviec: logged-out '/sign_in' (6 times) and 'Sign In' (2 times);
  'sign_out' / 'Sign out' did not appear (0 times).
- vietnamworks: logged-out 'Đăng nhập' (1 time, a button, no href and
  no 'login' substring in the page); 'Đăng xuất' did not appear (0 times).
Logged-in markers below are therefore assumed, not seen live: they are
the sign-out text that replaces the sign-in text when logged in.
'''

from __future__ import annotations

import smtplib
import sqlite3
import time
from urllib.parse import urlparse

import httpx

from radar.connectors.http import DEFAULT_USER_AGENT
from radar.credentials import store
from radar.db import now

PLATFORM_CHECKS: dict[str, dict] = {
    'itviec': {
        'url': 'https://itviec.com/',
        'logged_in_markers': ['sign_out', 'Sign out'],
        'logged_out_markers': ['/sign_in', 'Sign In'],
    },
    'vietnamworks': {
        'url': 'https://www.vietnamworks.com/',
        'logged_in_markers': ['Đăng xuất'],
        'logged_out_markers': ['Đăng nhập'],
    },
}

ANTI_BOT_COOKIES = frozenset({'cf_clearance', '__cf_bm', '__cflb', '_cfuvid', 'cf_chl_rc_ni', 'cf_chl_2'})


def _cookies_from_secret(secret, host: str) -> list[dict]:
    '''Normalise a stored secret to a list of cookie dicts.'''
    if isinstance(secret, dict):
        return [c for c in secret.get('cookies') or [] if isinstance(c, dict)]
    if isinstance(secret, list):
        return [c for c in secret if isinstance(c, dict)]
    if isinstance(secret, str):
        cookies: list[dict] = []
        for part in secret.split(';'):
            part = part.strip()
            if '=' not in part:
                continue
            name, value = part.split('=', 1)
            name = name.strip()
            if name:
                cookies.append({'name': name, 'value': value.strip(), 'domain': '.' + host, 'path': '/'})
        return cookies
    return []


def _domain_matches(cookie_domain, host: str) -> bool:
    domain = str(cookie_domain).lower().lstrip('.')
    host = host.lower()
    return host == domain or host.endswith('.' + domain)


def _cookie_header(cookies: list[dict], host: str) -> str:
    parts: list[str] = []
    for cookie in cookies:
        name = str(cookie.get('name') or '').strip()
        if not name or name in ANTI_BOT_COOKIES:
            continue
        domain = cookie.get('domain') or ''
        if domain and not _domain_matches(str(domain), host):
            continue
        parts.append(name + '=' + str(cookie.get('value') or ''))
    return '; '.join(parts)


def _all_expired(cookies: list[dict]) -> bool:
    expiries: list[float] = []
    for cookie in cookies:
        exp = cookie.get('expires')
        if isinstance(exp, bool):
            continue
        if isinstance(exp, str):
            try:
                exp = float(exp)
            except ValueError:
                continue
        if isinstance(exp, (int, float)) and exp > 0:
            expiries.append(float(exp))
    return bool(expiries) and all(exp <= time.time() for exp in expiries)


def _verify_cookies(conn, cred: dict, check: dict) -> tuple[str, str]:
    url = str(check['url'])
    host = urlparse(url).hostname or ''
    try:
        secret = store.load_secret(conn, cred['id'], 'verify')
    except (KeyError, PermissionError):
        return ('error', 'cannot load stored secret')
    cookies = _cookies_from_secret(secret, host)
    if _all_expired(cookies):
        return ('expired', 'all stored cookies are expired')
    header = _cookie_header(cookies, host)
    if not header:
        return ('unverifiable', 'no matching cookies stored for this platform')
    headers = {'User-Agent': DEFAULT_USER_AGENT, 'Cookie': header}
    with httpx.Client(timeout=20.0, follow_redirects=True) as client:
        resp = client.get(url, headers=headers)
    if resp.status_code != 200:
        return ('error', 'check page returned HTTP ' + str(resp.status_code))
    body = resp.text
    for marker in check['logged_in_markers']:
        if marker in body:
            return ('ok', 'logged-in marker found')
    for marker in check['logged_out_markers']:
        if marker in body:
            return ('expired', 'logged-out marker found')
    return ('unverifiable', 'neither logged-in nor logged-out marker found')


def _verify_smtp(conn, cred: dict) -> tuple[str, str]:
    try:
        secret = store.load_secret(conn, cred['id'], 'verify')
    except (KeyError, PermissionError):
        return ('error', 'cannot load stored secret')
    if not isinstance(secret, dict):
        return ('error', 'smtp secret is not a mapping')
    host = str(secret.get('host') or '').strip()
    port = secret.get('port')
    username = str(secret.get('username') or '')
    password = str(secret.get('password') or '')
    if not host or not isinstance(port, int) or isinstance(port, bool) or not username or not password:
        return ('error', 'smtp secret is missing host, port, username or password')
    server = None
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=20)
        else:
            server = smtplib.SMTP(host, port, timeout=20)
            server.ehlo()
            server.starttls()
            server.ehlo()
        server.login(username, password)
        return ('ok', 'smtp login succeeded')
    except smtplib.SMTPAuthenticationError:
        return ('expired', 'smtp authentication failed')
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass


def _check(conn, cred: dict) -> tuple[str, str]:
    kind = cred.get('kind')
    if kind in ('password', 'api_token'):
        return ('unverifiable', 'no safe automatic check for this kind')
    if kind == 'smtp':
        return _verify_smtp(conn, cred)
    if kind in ('storage_state', 'cookies'):
        check = PLATFORM_CHECKS.get(str(cred.get('platform') or ''))
        if check is None:
            return ('unverifiable', 'no check configured for this platform')
        return _verify_cookies(conn, cred, check)
    return ('unverifiable', 'no safe automatic check for this kind')


def verify_credential(conn: sqlite3.Connection, cred_id: str) -> dict:
    '''Check one stored credential and record the outcome.'''
    checked_at = now()
    cred = store.get_credential(conn, cred_id)
    if cred is None:
        return {'status': 'error', 'detail': 'unknown credential', 'checked_at': checked_at}
    try:
        status, detail = _check(conn, cred)
    except Exception as exc:
        status, detail = 'error', 'verification failed: ' + type(exc).__name__
    store.record_verification(conn, cred_id, status, detail)
    return {'status': status, 'detail': detail, 'checked_at': checked_at}
