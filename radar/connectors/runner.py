'''Run connector sources: fetch, convert, normalize, upsert.

run_source fetches raw records with the registered connector,
converts each one with to_opportunity, normalizes it, and
upserts it. Per-item errors are collected and never abort
the whole run. Source status and an audit record are updated.
run_due runs every enabled source whose schedule has elapsed.
'''

from __future__ import annotations

import os
from pathlib import Path

from radar.audit import record as audit_record
from radar.config import load_settings
from radar.connectors.http import FixtureHttp, LiveHttp
from radar.connectors.registry import get as get_connector, load_builtin
from radar.connectors.store import due_sources, get_source, record_run
from radar.opportunities.normalize import normalize
from radar.opportunities.store import get as get_opportunity, upsert


def _fixture_mode(settings) -> bool:
    if settings is None:
        return True
    value = getattr(settings, 'RADAR_FIXTURE_MODE', None)
    if value is None:
        value = getattr(settings, 'radar_fixture_mode', True)
    return bool(value)


def default_http(settings=None):
    '''Default HTTP client: fixtures in fixture mode, live otherwise.'''
    if settings is None:
        try:
            settings = load_settings()
        except Exception:
            settings = None
    if _fixture_mode(settings):
        root = os.environ.get('RADAR_FIXTURES')
        if not root:
            candidate = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures'
            root = str(candidate) if candidate.is_dir() else 'radar/tests/fixtures'
        return FixtureHttp(root)
    return LiveHttp()


def _resolve_source(conn, source):
    if isinstance(source, dict):
        return source
    found = get_source(conn, source)
    if found is None:
        raise ValueError('unknown source: ' + str(source))
    return found


def _last_skipped(connector):
    value = getattr(connector, 'last_skipped', None)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


_ROBOTS_STATUSES = frozenset({'allowed', 'blocked', 'unknown'})


def _robots_status_value(client) -> str:
    value = getattr(client, 'robots_status', None)
    return value if value in _ROBOTS_STATUSES else 'unknown'


class _RobotsTrackingHttp:
    '''Wrap an HTTP client, remembering any robots-blocked decision.

    LiveHttp.robots_status is last-write-wins: a blocked host followed
    by an allowed host ends as 'allowed', hiding the block. Observing
    the status after every get/post aggregates instead: any blocked
    decision returns 'blocked'; otherwise any unknown or invalid
    status on a request returns 'unknown'; only every observed
    decision allowed returns 'allowed'. Clients without a
    robots_status attribute count as unknown on a request. When no
    call was made, there is no decision to aggregate, so the property
    falls back to the client's current status, so a pre-set
    allowed/blocked/unknown is preserved.
    '''

    def __init__(self, client):
        self._client = client
        self._blocked_seen = False
        self._allowed_seen = False
        self._unknown_seen = False

    def _observe(self):
        raw = getattr(self._client, 'robots_status', None)
        if raw == 'blocked':
            self._blocked_seen = True
        elif raw == 'allowed':
            self._allowed_seen = True
        else:
            self._unknown_seen = True

    @property
    def robots_status(self):
        if self._blocked_seen:
            return 'blocked'
        if self._unknown_seen:
            return 'unknown'
        if self._allowed_seen:
            return 'allowed'
        return _robots_status_value(self._client)

    def get(self, *args, **kwargs):
        try:
            return self._client.get(*args, **kwargs)
        finally:
            self._observe()

    def post(self, *args, **kwargs):
        try:
            return self._client.post(*args, **kwargs)
        finally:
            self._observe()

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, '_client'), name)


def run_source(conn, source, http=None, settings=None) -> dict:
    '''Run one source and return counts, errors, and status.'''
    load_builtin()
    source_dict = _resolve_source(conn, source)
    source_id = source_dict['id']
    kind = source_dict['kind']
    config = source_dict.get('config') or {}
    result = {'source_id': source_id, 'kind': kind, 'fetched': 0, 'created': 0, 'updated': 0, 'duplicate': 0, 'errors': [], 'status': 'ok'}
    if not source_dict.get('enabled', True):
        result['status'] = 'skipped'
        return result
    try:
        connector = get_connector(kind)
    except KeyError as exc:
        result['status'] = 'error'
        result['errors'] = [str(exc)]
        record_run(conn, source_id, 'error', error=str(exc), items_seen=0, created=0, duplicate=0, robots_status='unknown')
        return result
    client = _RobotsTrackingHttp(http if http is not None else default_http(settings))
    try:
        raw_items = connector.fetch(config, client)
    except Exception as exc:
        result['status'] = 'error'
        result['errors'] = [str(exc)]
        record_run(conn, source_id, 'error', error=str(exc), items_seen=0, created=0, duplicate=0, robots_status=client.robots_status)
        skipped = _last_skipped(connector)
        if skipped is not None:
            result['skipped'] = skipped
        try:
            audit_record(conn, 'system', 'source.run', source_id, {'kind': kind, 'status': 'error', 'error': str(exc), 'skipped': skipped} if skipped is not None else {'kind': kind, 'status': 'error', 'error': str(exc)})
        except Exception:
            pass
        return result
    if raw_items is None:
        raw_items = []
    skipped = _last_skipped(connector)
    if skipped is not None:
        result['skipped'] = skipped
    result['fetched'] = len(raw_items) + (skipped or 0)
    for raw in raw_items:
        try:
            opp_raw = connector.to_opportunity(raw, config)
            if not isinstance(opp_raw, dict):
                raise TypeError('to_opportunity did not return a dict')
            opp = normalize(opp_raw, kind)
            if not opp.get('source'):
                opp['source'] = kind
            _opp_id, created = upsert(conn, opp)
            stored = get_opportunity(conn, _opp_id)
            if stored is not None and stored.get('duplicate_of'):
                result['duplicate'] += 1
            elif created:
                result['created'] += 1
            else:
                result['updated'] += 1
        except Exception as exc:
            result['errors'].append(str(exc))
    if result['errors'] and result['created'] + result['updated'] + result['duplicate'] == 0:
        result['status'] = 'error'
    elif result['errors']:
        result['status'] = 'partial'
    else:
        result['status'] = 'ok'
    skipped = _last_skipped(connector)
    if skipped is not None:
        result['skipped'] = skipped
    record_run(conn, source_id, result['status'], error=result['errors'][0] if result['errors'] else None, items_seen=result['fetched'], created=result['created'], duplicate=result['duplicate'], robots_status=client.robots_status)
    try:
        audit_payload = {'kind': kind, 'status': result['status'], 'fetched': result['fetched'], 'created': result['created'], 'updated': result['updated'], 'duplicate': result['duplicate'], 'errors': result['errors']}
        if skipped is not None:
            audit_payload['skipped'] = skipped
        audit_record(conn, 'system', 'source.run', source_id, audit_payload)
    except Exception:
        pass
    return result


def run_due(conn, http=None, settings=None) -> list[dict]:
    '''Run every enabled source whose schedule has elapsed.'''
    load_builtin()
    results = []
    for source in due_sources(conn):
        results.append(run_source(conn, source, http=http, settings=settings))
    return results


run_all = run_due
