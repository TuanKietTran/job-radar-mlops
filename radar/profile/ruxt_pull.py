'''Pull the owner's CVs from Ruxt into Radar.

Ruxt stores CV sessions local-first in the browser, but a session the owner
syncs to the cloud appears on the server as a cloud copy of kind 'session'
(app/utils/cloudSync/kinds.ts, schema 'ruxt.session/1'). The list route is
GET /api/cloud-data/export (server/routes/api/cloud-data/export.get.ts):
it returns format 'ruxt.cloud-export/1' with copies[].snapshot as a
SyncSnapshot {title, content}, where content is JSON {schema, markdown, css}.
Kind 'profile' snapshots carry {schema: 'ruxt.profile/1', profile: {...}} and
are rendered to text the same way. Each CV is imported through the existing
radar.profile.cv_import.import_cv(conn, name, text=...) - this module does
not change cv_import. Session cookies come from the credential store row
with platform 'ruxt' (radar/credentials/store.py storage_state_for).
Cookie values are never logged.
'''
from __future__ import annotations
import argparse
import json
import sqlite3
import sys
from typing import Any
import httpx
from radar.profile.cv_import import import_cv
USER_AGENT = 'ProjectRadar/0.1 (+owner job search)'
EXPORT_PATH = '/api/cloud-data/export'
SESSION_SCHEMA = 'ruxt.session/1'
PROFILE_SCHEMA = 'ruxt.profile/1'
def _cookies_to_dict(cookies: Any) -> dict[str, str]:
    if cookies is None:
        return {}
    if isinstance(cookies, dict) and 'cookies' in cookies:
        cookies = cookies.get('cookies') or []
    if isinstance(cookies, dict):
        return {str(k): str(v) for k, v in cookies.items() if v}
    out: dict[str, str] = {}
    for item in cookies or []:
        if isinstance(item, dict) and item.get('name') and item.get('value') is not None:
            out[str(item['name'])] = str(item['value'])
    return out
def _render_profile(profile: dict[str, Any]) -> str:
    lines: list[str] = []
    for key in ('label', 'name', 'fullName', 'headline', 'title', 'summary'):
        value = profile.get(key)
        if isinstance(value, str) and value.strip():
            lines.append(value.strip())
    skills = profile.get('skills')
    if isinstance(skills, list) and skills:
        lines.append('Skills: ' + ', '.join(str(s) for s in skills if s))
    for section in ('experience', 'work', 'education', 'projects'):
        entries = profile.get(section)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, str) and entry.strip():
                lines.append(entry.strip())
            elif isinstance(entry, dict):
                parts = [str(entry[k]).strip() for k in ('title', 'role', 'company', 'name', 'institution', 'period', 'dates', 'summary', 'description') if entry.get(k)]
                if parts:
                    lines.append(' - '.join(parts))
    return '\n'.join(lines).strip()
def _snapshot_text(kind: str, snapshot: Any, client_item_id: str) -> tuple[str, str] | None:
    if not isinstance(snapshot, dict):
        return None
    title = snapshot.get('title') if isinstance(snapshot.get('title'), str) else ''
    name = title.strip() if title.strip() else client_item_id
    raw = snapshot.get('content')
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        fields = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(fields, dict):
        return None
    if kind == 'session':
        if fields.get('schema') != SESSION_SCHEMA:
            return None
        markdown = fields.get('markdown')
        if not isinstance(markdown, str) or not markdown.strip():
            return None
        return name, markdown.strip()
    if kind == 'profile':
        if fields.get('schema') != PROFILE_SCHEMA:
            return None
        profile = fields.get('profile')
        if not isinstance(profile, dict):
            return None
        text = _render_profile(profile)
        if not text:
            return None
        return name, text
    return None
def _fetch_export(base_url: str, cookies: Any, client: Any = None) -> dict[str, Any]:
    url = base_url.rstrip('/') + EXPORT_PATH
    cookie_dict = _cookies_to_dict(cookies)
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=30, follow_redirects=True, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'}, cookies=cookie_dict)
    try:
        response = client.get(url)
    finally:
        if own_client:
            client.close()
    if response.status_code in (401, 403):
        raise RuntimeError('ruxt export refused: HTTP ' + str(response.status_code) + ' (session expired or not signed in)')
    if response.status_code != 200:
        raise RuntimeError('ruxt export failed: HTTP ' + str(response.status_code))
    try:
        data = response.json()
    except ValueError as exc:
        raise RuntimeError('ruxt export returned non-JSON') from exc
    if not isinstance(data, dict):
        raise RuntimeError('ruxt export returned unexpected JSON')
    fmt = data.get('format')
    if fmt and fmt != 'ruxt.cloud-export/1':
        raise RuntimeError('ruxt export format not recognised: ' + str(fmt))
    return data
def pull_cvs(conn: sqlite3.Connection, base_url: str, cookies: Any, client: Any = None) -> list[dict[str, Any]]:
    data = _fetch_export(base_url, cookies, client=client)
    copies = data.get('copies') or []
    if not isinstance(copies, list):
        raise RuntimeError('ruxt export has no copies list')
    results: list[dict[str, Any]] = []
    for copy in copies:
        if not isinstance(copy, dict):
            continue
        kind = copy.get('kind')
        if kind not in ('session', 'profile'):
            continue
        client_item_id = str(copy.get('clientItemId') or '')
        if not client_item_id:
            continue
        parsed = _snapshot_text(kind, copy.get('snapshot'), client_item_id)
        if parsed is None:
            continue
        name, text = parsed
        if name in ('Untitled CV', ''):
            name = 'Ruxt ' + client_item_id
        results.append(import_cv(conn, name, text=text, source='ruxt:' + kind + ':' + client_item_id))
    return results
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Pull the owner CVs from Ruxt cloud copies into Radar.')
    parser.add_argument('--db', default=None, help='Radar sqlite path (default: radar.db lookup)')
    parser.add_argument('--base-url', required=True, help='Ruxt base URL, e.g. https://ruxt.example.com')
    args = parser.parse_args(argv)
    try:
        from radar.credentials.store import storage_state_for
        from radar.db import connect as db_connect
        conn = db_connect(args.db)
        try:
            state = storage_state_for(conn, 'ruxt', purpose='ruxt_pull')
        except Exception as exc:
            print('error: cannot load ruxt session: ' + str(exc), file=sys.stderr)
            return 1
        if not state or not state.get('cookies'):
            print('error: no enabled ruxt credential (platform ruxt) in the credential store', file=sys.stderr)
            return 2
        results = pull_cvs(conn, args.base_url, state.get('cookies'))
        for result in results:
            print(str(result.get('id', '')) + ' ' + str(result.get('name', '')))
        print('imported: ' + str(len(results)))
        return 0
    except Exception as exc:
        print('error: ' + str(exc), file=sys.stderr)
        return 1
if __name__ == '__main__':
    raise SystemExit(main())
