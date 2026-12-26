'''Ported from muse-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Config for the muse-proxy client. Radar contract (COMMON.md):
- If MUSE_BASE_URL and MUSE_API_KEY are both set, use them and read
  no file, even if a config file was named.
- Otherwise read only the JSON file named by MUSE_PROXY_CONFIG
  (keys baseUrl and apiKey), or an explicit file argument. Never
  read the pi home config implicitly, and never fall back to a
  default host.
- A missing base URL or API key raises MuseConfigError.
- Never log or print the key: this module logs nothing, and the
  dataclass hides api_key from repr.
Defaults (COMMON.md, session.ts DEFAULT_LIMITS, recovery.ts):
max_chars 15000, rotate_turns 14, min_gap_ms 1500,
max_recoveries 4 (0 turns recovery off, clamped to 10).
Divergence from config.ts: the TS source used pi-prefixed env
names, a default base URL, and a pi home config file as the
default. Radar uses MUSE_* names only, with no defaults for
base_url, api_key, or the config file path.
'''
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

DEFAULT_MAX_CHARS = 15000
DEFAULT_ROTATE_TURNS = 14
DEFAULT_MIN_GAP_MS = 1500
DEFAULT_MAX_RECOVERIES = 4
MAX_RECOVERIES_LIMIT = 10


class MuseConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PoolEndpoint:
    '''One enabled gadget in the muse-proxy endpoint pool.'''

    name: str
    base_url: str
    api_key: str = field(repr=False)


@dataclass(frozen=True)
class MuseConfig:
    base_url: str
    api_key: str = field(repr=False)
    max_chars: int = DEFAULT_MAX_CHARS
    rotate_turns: int = DEFAULT_ROTATE_TURNS
    min_gap_ms: int = DEFAULT_MIN_GAP_MS
    max_recoveries: int = DEFAULT_MAX_RECOVERIES
    debug_path: str | None = None
    image_cmd: str | None = None
    endpoint: str = 'default'
    endpoints: tuple[PoolEndpoint, ...] = field(default=(), repr=False)


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value).strip(), 10)
    except (TypeError, ValueError):
        return None


def _read_file(file_path: str) -> dict:
    path = Path(file_path)
    if not path.exists():
        raise MuseConfigError(f'muse-proxy: cannot parse {file_path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise MuseConfigError(f'muse-proxy: cannot parse {file_path}') from None
    if not isinstance(data, dict):
        raise MuseConfigError(f'muse-proxy: cannot parse {file_path}')
    return data


def _clamp_recoveries(value: int | None) -> int:
    if value is None or value < 0:
        return DEFAULT_MAX_RECOVERIES
    return min(value, MAX_RECOVERIES_LIMIT)


def _parse_endpoints(raw: object) -> tuple[PoolEndpoint, ...]:
    '''Enabled pool entries from the config file, in file order.

    Entries missing a name, baseUrl or apiKey, duplicates, and entries
    with enabled=false are skipped; a missing enabled flag counts as
    enabled, matching the pi pool config shape.
    '''
    if not isinstance(raw, list):
        return ()
    seen: set[str] = set()
    pool: list[PoolEndpoint] = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get('enabled') is False:
            continue
        name = str(entry.get('name') or '').strip()
        base_url = str(entry.get('baseUrl') or '').strip().rstrip('/')
        api_key = str(entry.get('apiKey') or '').strip()
        if not name or not base_url or not api_key or name in seen:
            continue
        seen.add(name)
        pool.append(PoolEndpoint(name, base_url, api_key))
    return tuple(pool)


def load_config(env: Mapping[str, str] | None = None, file: str | Path | None = None) -> MuseConfig:
    if env is None:
        env = os.environ
    env_url = (env.get('MUSE_BASE_URL') or '').strip()
    env_key = (env.get('MUSE_API_KEY') or '').strip()
    endpoint_name = (env.get('MUSE_PROXY_ENDPOINT') or '').strip()
    file_path = str(file) if file is not None else env.get('MUSE_PROXY_CONFIG')
    from_file: dict = {}
    endpoint = 'default'
    pool: tuple[PoolEndpoint, ...] = ()
    if env_url and env_key:
        pass
    elif file_path:
        from_file = _read_file(file_path)
        pool = _parse_endpoints(from_file.get('endpoints'))
        if endpoint_name:
            chosen = next((e for e in pool if e.name == endpoint_name), None)
            if chosen is None:
                known_names = ', '.join(e.name for e in pool) if pool else 'none'
                raise MuseConfigError(f'muse-proxy: unknown endpoint {endpoint_name!r}. Known endpoints: {known_names}.')
            from_file = {'baseUrl': chosen.base_url, 'apiKey': chosen.api_key}
            endpoint = endpoint_name
        elif pool:
            first = pool[0]
            from_file = {'baseUrl': first.base_url, 'apiKey': first.api_key}
            endpoint = first.name
    elif endpoint_name:
        raise MuseConfigError(f'muse-proxy: unknown endpoint {endpoint_name!r}. Known endpoints: none.')
    file_label = file_path or 'MUSE_PROXY_CONFIG'
    api_key = env_key or str(from_file.get('apiKey') or '').strip()
    if not api_key:
        raise MuseConfigError(
            'muse-proxy: no API key. Set MUSE_API_KEY or put '
            f'apiKey in {file_label}.'
        )
    base_url = env_url or str(from_file.get('baseUrl') or '').strip()
    if not base_url:
        raise MuseConfigError(
            'muse-proxy: no base URL. Set MUSE_BASE_URL or put '
            f'baseUrl in {file_label}.'
        )
    max_chars = _parse_int(env.get('MUSE_MAX_CHARS'))
    rotate = _parse_int(env.get('MUSE_ROTATE_TURNS'))
    gap = _parse_int(env.get('MUSE_MIN_GAP_MS'))
    recoveries = _parse_int(env.get('MUSE_MAX_RECOVERIES'))
    return MuseConfig(
        base_url=base_url.rstrip('/'),
        api_key=api_key,
        max_chars=max_chars if max_chars is not None and max_chars > 1000 else DEFAULT_MAX_CHARS,
        rotate_turns=rotate if rotate is not None and rotate >= 2 else DEFAULT_ROTATE_TURNS,
        min_gap_ms=gap if gap is not None and gap >= 0 else DEFAULT_MIN_GAP_MS,
        max_recoveries=_clamp_recoveries(recoveries),
        debug_path=env.get('MUSE_PROXY_DEBUG') or None,
        image_cmd=env.get('MUSE_IMAGE_CMD') or None,
        endpoint=endpoint,
        endpoints=pool,
    )


def error_message_from_body(status: int, body: str) -> str:
    try:
        parsed = json.loads(body)
        detail = None
        if isinstance(parsed, dict):
            err = parsed.get('error')
            if isinstance(err, dict):
                detail = err.get('message')
            detail = detail or parsed.get('message') or parsed.get('detail')
        if isinstance(detail, str) and detail:
            return f'muse-proxy {status}: {detail}'
    except (ValueError, TypeError):
        pass
    snippet = body[:300] or 'empty response'
    return f'muse-proxy {status}: {snippet}'


__all__ = ['MuseConfig', 'MuseConfigError', 'PoolEndpoint', 'load_config', 'error_message_from_body', 'DEFAULT_MAX_CHARS', 'DEFAULT_ROTATE_TURNS', 'DEFAULT_MIN_GAP_MS', 'DEFAULT_MAX_RECOVERIES', 'MAX_RECOVERIES_LIMIT']
