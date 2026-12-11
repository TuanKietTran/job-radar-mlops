'''Capture an authorized, user-owned job-board session into Radar.

Runs on the owner desktop and uploads a Playwright storage_state to
the Radar API. Prints only counts, cookie names and the returned
credential id, never cookie values or passwords.
'''
from __future__ import annotations
import argparse
import configparser
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
PLATFORM_HOSTS = {'itviec': ('itviec.com',), 'vietnamworks': ('vietnamworks.com',), 'topdev': ('topdev.vn',), 'linkedin': ('linkedin.com',), 'github': ('github.com',)}
LOGIN_URLS = {'itviec': 'https://itviec.com/sign_in', 'vietnamworks': 'https://www.vietnamworks.com/dang-nhap', 'topdev': 'https://topdev.vn/login'}
DEFAULT_API = 'https://bourbon.tailf9e677.ts.net:10443'
SAME_SITE = {0: 'None', 1: 'Lax', 2: 'Strict'}
ANTI_BOT_COOKIES = frozenset({'cf_clearance', '__cf_bm', '__cflb', '_cfuvid', 'cf_chl_rc_ni', 'cf_chl_2'})
def _read_password() -> str:
    path = Path.home() / '.config' / 'project-radar' / 'owner-password'
    return path.read_text(encoding='utf-8').strip()
def _host_matches(host: str, hosts: tuple[str, ...]) -> bool:
    name = host.lstrip('.').lower()
    for base in hosts:
        if name == base or name.endswith('.' + base):
            return True
    return False
def _convert(row: tuple) -> dict:
    name, value, host, path, expiry, is_secure, is_http_only, same_site = row
    expires = int(expiry) if expiry else 0
    if expires > 10 ** 11:
        expires //= 1000
    return {'name': name, 'value': value, 'domain': host, 'path': path or '/', 'expires': expires, 'httpOnly': bool(is_http_only), 'secure': bool(is_secure), 'sameSite': SAME_SITE.get(int(same_site), 'Lax')}
def _cookies_from_profile(profile_dir: Path, hosts: tuple[str, ...]) -> list[dict]:
    source = profile_dir / 'cookies.sqlite'
    if not source.exists():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp) / 'cookies.sqlite'
        shutil.copy2(source, tmp_path)
        for suffix in ('-wal', '-shm'):
            extra = profile_dir / ('cookies.sqlite' + suffix)
            if extra.exists():
                shutil.copy2(extra, Path(tmp) / ('cookies.sqlite' + suffix))
        conn = sqlite3.connect('file:' + str(tmp_path) + '?mode=ro', uri=True)
        try:
            rows = conn.execute('SELECT name, value, host, path, expiry, isSecure, isHttpOnly, sameSite FROM moz_cookies').fetchall()
        finally:
            conn.close()
    # Cloudflare bot-check cookies prove that THIS browser passed a challenge; replaying them from
    # the server would sidestep the site's anti-bot check. Radar meets the challenge itself and
    # pauses for the owner when one appears (spec section 8).
    return [_convert(row) for row in rows if _host_matches(row[2], hosts) and row[0] not in ANTI_BOT_COOKIES]
def _profile_dirs() -> list[Path]:
    base = Path.home() / '.config' / 'zen'
    ini = base / 'profiles.ini'
    dirs: list[Path] = []
    if ini.exists():
        parser = configparser.ConfigParser()
        parser.read(ini, encoding='utf-8')
        for section in parser.sections():
            if not section.lower().startswith('profile'):
                continue
            raw = parser.get(section, 'Path', fallback='')
            if not raw:
                continue
            is_relative = parser.get(section, 'IsRelative', fallback='1').strip() == '1'
            path = base / raw if is_relative else Path(raw)
            if path not in dirs:
                dirs.append(path)
    if not dirs:
        for candidate in sorted(base.glob('*.default*')):
            if (candidate / 'cookies.sqlite').exists() and candidate not in dirs:
                dirs.append(candidate)
    return dirs
def _capture_zen(platform: str, profile_dir: str | None) -> tuple[list[dict], str]:
    hosts = PLATFORM_HOSTS[platform]
    candidates = [Path(profile_dir)] if profile_dir else _profile_dirs()
    best: list[dict] = []
    best_source = ''
    for candidate in candidates:
        found = _cookies_from_profile(candidate, hosts)
        if len(found) > len(best):
            best = found
            best_source = str(candidate)
    return best, best_source
def _capture_interactive(platform: str, login_url: str | None) -> tuple[dict, str]:
    from playwright.sync_api import sync_playwright
    url = login_url or LOGIN_URLS.get(platform)
    if not url:
        raise ValueError('no login url for platform ' + platform)
    print('Sign in in the browser window, then press Enter here.')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(url)
        input('Press Enter after signing in: ')
        state = context.storage_state()
        state['cookies'] = [c for c in state.get('cookies', []) if c.get('name') not in ANTI_BOT_COOKIES]
        browser.close()
    return state, url
def _credential_id(data: object) -> str:
    if not isinstance(data, dict):
        return ''
    for key in ('id', 'credential_id'):
        if data.get(key):
            return str(data[key])
    nested = data.get('credential')
    if isinstance(nested, dict) and nested.get('id'):
        return str(nested['id'])
    return ''
def _upload(api: str, password: str, payload: dict) -> str:
    import httpx
    base = api.rstrip('/')
    with httpx.Client(timeout=30.0) as client:
        login = client.post(base + '/api/auth/login', json={'password': password})
        if login.status_code != 200:
            raise RuntimeError('login failed: ' + str(login.status_code))
        response = client.post(base + '/api/credentials', json=payload)
        if response.status_code not in (200, 201):
            raise RuntimeError('upload failed: ' + str(response.status_code))
        try:
            data = response.json()
        except Exception:
            data = {}
        return _credential_id(data)
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Capture a job-board session into Radar.')
    parser.add_argument('mode', choices=('zen', 'interactive'))
    parser.add_argument('--platform', required=True, choices=sorted(PLATFORM_HOSTS))
    parser.add_argument('--api', default=DEFAULT_API)
    parser.add_argument('--label', default=None)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--profile-dir', default=None)
    parser.add_argument('--login-url', default=None)
    args = parser.parse_args(argv)
    try:
        if args.mode == 'zen':
            cookies, source = _capture_zen(args.platform, args.profile_dir)
            state: dict = {'cookies': cookies, 'origins': []}
        else:
            state, source = _capture_interactive(args.platform, args.login_url)
            cookies = state.get('cookies', [])
        if not cookies:
            print('nothing found for ' + args.platform + ' in ' + source)
            return 2
        names = sorted({cookie.get('name', '') for cookie in cookies if cookie.get('name')})
        print('source: ' + source)
        print('cookies: ' + str(len(cookies)))
        print('names: ' + ', '.join(names))
        if args.dry_run:
            return 0
        password = _read_password()
        if not password:
            print('error: owner password file is empty', file=sys.stderr)
            return 1
        label = args.label or (args.platform + ' session')
        payload = {'platform': args.platform, 'kind': 'storage_state', 'secret': state, 'label': label, 'account_hint': str(len(cookies)) + ' cookies from ' + source}
        credential_id = _upload(args.api, password, payload)
        if credential_id:
            print('credential id: ' + credential_id)
        else:
            print('uploaded')
        return 0
    except Exception as exc:
        print('error: ' + str(exc), file=sys.stderr)
        return 1
if __name__ == '__main__':
    raise SystemExit(main())
