'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Config for the model-proxy client. Radar contract (COMMON.md):
- If MODEL_BASE_URL and MODEL_API_KEY are both set, use them and read
  no file, even if a config file was named.
- Otherwise read only the JSON file named by MODEL_PROXY_CONFIG
  (keys baseUrl and apiKey), or an explicit file argument. Never
  read the harness home config implicitly, and never fall back to a
  default host.
- A missing base URL or API key raises ModelConfigError.
- Never log or print the key: this module logs nothing, and the
  dataclass hides api_key from repr.
Defaults (COMMON.md, session.ts DEFAULT_LIMITS, recovery.ts):
max_chars 15000, rotate_turns 14, min_gap_ms 1500,
max_recoveries 4 (0 turns recovery off, clamped to 10).
Divergence from config.ts: the TS source used harness-prefixed env
names, a default base URL, and a harness home config file as the
default. Radar uses MODEL_* names only, with no defaults for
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


class ModelConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    api_key: str = field(repr=False)
    max_chars: int = DEFAULT_MAX_CHARS
    rotate_turns: int = DEFAULT_ROTATE_TURNS
    min_gap_ms: int = DEFAULT_MIN_GAP_MS
    max_recoveries: int = DEFAULT_MAX_RECOVERIES
    debug_path: str | None = None
    image_cmd: str | None = None
    endpoint: str = 'default'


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
        raise ModelConfigError(f'model-proxy: cannot parse {file_path}')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise ModelConfigError(f'model-proxy: cannot parse {file_path}') from None
    if not isinstance(data, dict):
        raise ModelConfigError(f'model-proxy: cannot parse {file_path}')
    return data


def _clamp_recoveries(value: int | None) -> int:
    if value is None or value < 0:
        return DEFAULT_MAX_RECOVERIES
    return min(value, MAX_RECOVERIES_LIMIT)


def load_config(env: Mapping[str, str] | None = None, file: str | Path | None = None) -> ModelConfig:
    if env is None:
        env = os.environ
    env_url = (env.get('MODEL_BASE_URL') or '').strip()
    env_key = (env.get('MODEL_API_KEY') or '').strip()
    endpoint_name = (env.get('MODEL_PROXY_ENDPOINT') or '').strip()
    file_path = str(file) if file is not None else env.get('MODEL_PROXY_CONFIG')
    from_file: dict = {}
    endpoint = 'default'
    if env_url and env_key:
        pass
    elif file_path:
        from_file = _read_file(file_path)
        if endpoint_name:
            endpoints = from_file.get('endpoints')
            known = [str(e.get('name')) for e in endpoints if isinstance(e, dict) and e.get('name')] if isinstance(endpoints, list) else []
            chosen = next((e for e in endpoints if isinstance(e, dict) and str(e.get('name') or '') == endpoint_name), None) if isinstance(endpoints, list) else None
            if chosen is None:
                known_names = ', '.join(known) if known else 'none'
                raise ModelConfigError(f'model-proxy: unknown endpoint {endpoint_name!r}. Known endpoints: {known_names}.')
            from_file = chosen
            endpoint = endpoint_name
    elif endpoint_name:
        raise ModelConfigError(f'model-proxy: unknown endpoint {endpoint_name!r}. Known endpoints: none.')
    file_label = file_path or 'MODEL_PROXY_CONFIG'
    api_key = env_key or str(from_file.get('apiKey') or '').strip()
    if not api_key:
        raise ModelConfigError(
            'model-proxy: no API key. Set MODEL_API_KEY or put '
            f'apiKey in {file_label}.'
        )
    base_url = env_url or str(from_file.get('baseUrl') or '').strip()
    if not base_url:
        raise ModelConfigError(
            'model-proxy: no base URL. Set MODEL_BASE_URL or put '
            f'baseUrl in {file_label}.'
        )
    max_chars = _parse_int(env.get('MODEL_MAX_CHARS'))
    rotate = _parse_int(env.get('MODEL_ROTATE_TURNS'))
    gap = _parse_int(env.get('MODEL_MIN_GAP_MS'))
    recoveries = _parse_int(env.get('MODEL_MAX_RECOVERIES'))
    return ModelConfig(
        base_url=base_url.rstrip('/'),
        api_key=api_key,
        max_chars=max_chars if max_chars is not None and max_chars > 1000 else DEFAULT_MAX_CHARS,
        rotate_turns=rotate if rotate is not None and rotate >= 2 else DEFAULT_ROTATE_TURNS,
        min_gap_ms=gap if gap is not None and gap >= 0 else DEFAULT_MIN_GAP_MS,
        max_recoveries=_clamp_recoveries(recoveries),
        debug_path=env.get('MODEL_PROXY_DEBUG') or None,
        image_cmd=env.get('MODEL_IMAGE_CMD') or None,
        endpoint=endpoint,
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
            return f'model-proxy {status}: {detail}'
    except (ValueError, TypeError):
        pass
    snippet = body[:300] or 'empty response'
    return f'model-proxy {status}: {snippet}'


__all__ = ['ModelConfig', 'ModelConfigError', 'load_config', 'error_message_from_body', 'DEFAULT_MAX_CHARS', 'DEFAULT_ROTATE_TURNS', 'DEFAULT_MIN_GAP_MS', 'DEFAULT_MAX_RECOVERIES', 'MAX_RECOVERIES_LIMIT']
