'''SQLite store for connector sources.

One row per source: name, kind, JSON config, enabled flag,
schedule in minutes, and last-run bookkeeping. The table is
created by migration 0011_sources.sql.
'''

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from radar.db import dumps, loads, new_id, now, row_to_dict

_JSON_FIELDS = ('config',)

_FIELDS = ('name', 'kind', 'config', 'enabled', 'schedule_minutes', 'last_run_at', 'last_status', 'last_error', 'items_seen', 'last_created', 'last_duplicate', 'last_robots_status')


def _parse_time(value):
    if not value:
        return None
    try:
        text = str(value).replace('Z', '+00:00')
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def _row_to_source(row):
    if row is None:
        return None
    item = row_to_dict(row, json_fields=_JSON_FIELDS)
    item['enabled'] = bool(item.get('enabled', 1))
    if item.get('config') is None:
        item['config'] = {}
    return item


def create_source(conn, name: str, kind: str, config=None, enabled: bool = True, schedule_minutes: int = 60) -> dict:
    '''Insert a source row and return it as a dict.'''
    source_id = new_id('src')
    created = now()
    conn.execute(
        'INSERT INTO sources (id, name, kind, config, enabled, schedule_minutes, last_run_at, last_status, last_error, items_seen, created_at) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, NULL, 0, ?)',
        (source_id, name, kind, dumps(config or {}), 1 if enabled else 0, int(schedule_minutes), created),
    )
    conn.commit()
    return get_source(conn, source_id)


def get_source(conn, source_id: str):
    '''Return one source dict, or None when missing.'''
    row = conn.execute('SELECT * FROM sources WHERE id = ?', (source_id,)).fetchone()
    return _row_to_source(row)


def list_sources(conn, enabled=None) -> list[dict]:
    '''List sources, optionally filtered by enabled flag.'''
    if enabled is None:
        rows = conn.execute('SELECT * FROM sources ORDER BY created_at, name').fetchall()
    else:
        rows = conn.execute('SELECT * FROM sources WHERE enabled = ? ORDER BY created_at, name', (1 if enabled else 0,)).fetchall()
    return [_row_to_source(row) for row in rows]


def update_source(conn, source_id: str, **fields):
    '''Update allowed fields on a source and return it, or None.'''
    values = {}
    for key, value in fields.items():
        if key not in _FIELDS:
            continue
        if key == 'config':
            values[key] = dumps(value or {})
        elif key == 'enabled':
            values[key] = 1 if value else 0
        elif key in ('schedule_minutes', 'items_seen', 'last_created', 'last_duplicate'):
            values[key] = None if value is None else int(value)
        else:
            values[key] = value
    if values:
        sets = ', '.join(key + ' = ?' for key in values)
        conn.execute('UPDATE sources SET ' + sets + ' WHERE id = ?', (*values.values(), source_id))
        conn.commit()
    return get_source(conn, source_id)


def delete_source(conn, source_id: str) -> bool:
    '''Delete a source row. True when a row was removed.'''
    cur = conn.execute('DELETE FROM sources WHERE id = ?', (source_id,))
    conn.commit()
    return cur.rowcount > 0


def record_run(conn, source_id: str, status: str, error=None, items_seen=None, created=None, duplicate=None, robots_status=None):
    '''Record a finished run: last_run_at, status, error, count.'''
    fields = {'last_run_at': now(), 'last_status': status, 'last_error': error}
    if items_seen is not None:
        fields['items_seen'] = int(items_seen)
    if created is not None:
        fields['last_created'] = int(created)
    if duplicate is not None:
        fields['last_duplicate'] = int(duplicate)
    if robots_status is not None:
        fields['last_robots_status'] = robots_status
    return update_source(conn, source_id, **fields)


def due_sources(conn, now_str=None) -> list[dict]:
    '''Enabled sources whose schedule has elapsed, or never ran.'''
    current = _parse_time(now_str) or _parse_time(now())
    due = []
    for source in list_sources(conn, enabled=True):
        last = _parse_time(source.get('last_run_at'))
        if last is None:
            due.append(source)
            continue
        minutes = int(source.get('schedule_minutes') or 60)
        if last + timedelta(minutes=minutes) <= current:
            due.append(source)
    return due


create = create_source
get = get_source
list_all = list_sources
update = update_source
delete = delete_source
