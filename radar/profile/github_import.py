'''GitHub profile import: verified portfolio facts from public repos.'''
from __future__ import annotations
import json
import os
import re
import sqlite3
from typing import Any
from urllib.parse import urlsplit
from radar.db import dumps, loads
from radar.profile.store import add_portfolio_item, update_portfolio_item
PER_PAGE = 100

def github_username(value):
    text = str(value or '').strip()
    if '://' in text:
        parsed = urlsplit(text)
        if parsed.hostname not in {'github.com', 'www.github.com'}:
            raise ValueError('GitHub profile must use github.com')
        text = parsed.path.strip('/')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,38}', text):
        raise ValueError('set a GitHub username or profile URL before importing')
    return text
def _live_http():
    try:
        from radar.connectors.http import LiveHttp
        return LiveHttp()
    except Exception:
        raise RuntimeError('LiveHttp unavailable')
def _headers(token):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'radar-profile-import'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return headers
def _call_get(http, url, headers):
    try:
        return http.get(url, headers=headers)
    except TypeError:
        return http.get(url)
def _page_items(resp):
    if isinstance(resp, tuple):
        if len(resp) != 2:
            raise RuntimeError('GitHub fetch failed: unexpected response')
        status, body = resp
        if not isinstance(status, int) or status == 0:
            raise RuntimeError('GitHub fetch failed: no response')
        if status >= 400:
            raise RuntimeError('GitHub fetch failed: HTTP ' + str(status))
        if not body:
            return []
        return json.loads(body)
    if isinstance(resp, (list, dict)):
        return resp
    status = getattr(resp, 'status_code', getattr(resp, 'status', 200))
    if isinstance(status, int) and status >= 400:
        raise RuntimeError('GitHub fetch failed: HTTP ' + str(status))
    if hasattr(resp, 'json'):
        try:
            return resp.json()
        except Exception:
            pass
    text = getattr(resp, 'text', None)
    if isinstance(text, str) and text:
        return json.loads(text)
    data = getattr(resp, 'data', None)
    if isinstance(data, (list, dict)):
        return data
    raise RuntimeError('unsupported HTTP response')
def _fetch_repos(http, token, username):
    repos = []
    page = 1
    while True:
        url = 'https://api.github.com/users/' + username + '/repos?per_page=100&page=' + str(page)
        payload = _page_items(_call_get(http, url, _headers(token)))
        if isinstance(payload, dict):
            if payload.get('html_url'):
                items = [payload]
            else:
                items = payload.get('items') or payload.get('repos') or []
        else:
            items = payload
        if not isinstance(items, list):
            raise RuntimeError('GitHub fetch failed: unexpected response')
        repos.extend(items)
        if len(items) < PER_PAGE:
            break
        page += 1
    return repos
def _technologies(repo):
    techs = []
    lang = repo.get('language')
    if isinstance(lang, str) and lang:
        techs.append(lang)
    topics = repo.get('topics') or []
    if isinstance(topics, list):
        for topic in topics:
            if isinstance(topic, str) and topic and topic not in techs:
                techs.append(topic)
    return techs
def _repo_item(repo):
    if not isinstance(repo, dict):
        return None
    name = repo.get('name')
    url = repo.get('html_url')
    if not name or not url:
        return None
    summary = repo.get('description') or ''
    if not isinstance(summary, str):
        summary = str(summary)
    return {'title': str(name), 'summary': summary, 'url': str(url), 'evidence_url': str(url), 'technologies': _technologies(repo), 'verified': True, 'source': 'github'}
def import_github(conn, http=None, token=None, username=None):
    from radar.profile.store import get_profile
    username = github_username(username or (get_profile(conn) or {}).get('github') or os.environ.get('RADAR_GITHUB_USER'))
    if http is None:
        http = _live_http()
    if token is None:
        token = os.environ.get('GITHUB_TOKEN') or os.environ.get('RADAR_GITHUB_TOKEN')
    repos = _fetch_repos(http, token, username)
    added = 0
    updated = 0
    skipped = 0
    for repo in repos:
        item = _repo_item(repo)
        if item is None:
            skipped += 1
            continue
        rows = conn.execute('SELECT * FROM portfolio_items WHERE evidence_url = ? ORDER BY created_at, id', (item['evidence_url'],)).fetchall()
        github_rows = [r for r in rows if (r['source'] or '') == 'github']
        if not github_rows:
            if not rows:
                add_portfolio_item(conn, item)
                added += 1
            else:
                skipped += 1
            continue
        row = github_rows[0]
        for extra in github_rows[1:]:
            conn.execute('DELETE FROM portfolio_items WHERE id = ?', (extra['id'],))
        if len(github_rows) > 1:
            conn.commit()
        same = (row['summary'] or '') == (item.get('summary') or '') and (row['url'] or '') == (item.get('url') or '') and (loads(row['technologies']) or []) == (item.get('technologies') or [])
        if same:
            skipped += 1
            continue
        update_portfolio_item(conn, row['id'], {**item, 'verified': bool(row['verified']), 'source': row['source']})
        updated += 1
    return {'imported': len(repos), 'added': added, 'updated': updated, 'skipped': skipped}
