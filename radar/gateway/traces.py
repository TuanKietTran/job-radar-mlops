'''Model call traces (model_traces table) and per-model pricing.

Requests are stored with each message redacted to 4000 chars.
Cost comes from the settings_kv key ``gateway.prices`` (JSON),
defaulting to 0.0 when no price is configured for a model.
'''
from __future__ import annotations

import json
import os
import re
import sqlite3
from typing import Any

from ..db import dumps, loads, new_id, now, row_to_dict

REDACT_CHARS = 4000


def redact_secrets(value: str, extra=()) -> str:
    text = str(value)
    names = ('MODEL_API_KEY', 'RADAR_VAULT_KEY', 'RADAR_OWNER_PASSWORD_HASH', 'RADAR_SESSION_SECRET')
    for secret in [os.environ.get(name) for name in names] + list(extra):
        if secret:
            text = text.replace(str(secret), '[redacted]')
    return re.sub(r'(?i)(bearer\s+)[^\s"\'<>]+', r'\1[redacted]', text)


def redact_messages(messages: Any) -> list:
    redacted: list = []
    for item in messages or []:
        if isinstance(item, dict):
            content = item.get('content', '')
            if not isinstance(content, str):
                content = json.dumps(content)
            redacted.append({'role': item.get('role', 'user'), 'content': redact_secrets(content)[:REDACT_CHARS]})
        else:
            redacted.append({'role': 'unknown', 'content': redact_secrets(str(item))[:REDACT_CHARS]})
    return redacted


def record_trace(conn: sqlite3.Connection, *, provider: str, model: str, prompt_id: str | None = None, prompt_version: str | None = None, agent_id: str | None = None, task_id: str | None = None, request: Any = None, response: str = '', tokens_in: int | None = 0, tokens_out: int | None = 0, cost: float | None = 0.0, usage_available: bool | None = None, usage_source: str | None = None, cost_available: bool | None = None, latency_ms: int = 0, status: str = 'ok', error: str | None = None) -> str:
    trace_id = new_id('trace')
    conn.execute('INSERT INTO model_traces (id, at, provider, model, prompt_id, prompt_version, agent_id, task_id, request, response, tokens_in, tokens_out, cost, usage_available, usage_source, cost_available, latency_ms, status, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (trace_id, now(), provider, model, prompt_id, prompt_version, agent_id, task_id, dumps(redact_messages(request)), redact_secrets(response), int(tokens_in or 0), int(tokens_out or 0), float(cost or 0.0), int(usage_available) if usage_available is not None else None, usage_source, int(cost_available) if cost_available is not None else None, int(latency_ms), status, redact_secrets(error) if error else None))
    conn.commit()
    return trace_id


def _normalize_trace(trace: dict) -> dict:
    '''API view of a trace: raw 0 in model_traces is a sentinel for unknown, never a measured zero. Known zero is preserved only when usage_available is set; mock rows keep word-count estimates with usage_source mock.'''
    if trace.get('usage_available') == 1 or trace.get('usage_available') is True:
        pass
    elif trace.get('usage_available') is None:
        if not trace.get('tokens_in') and not trace.get('tokens_out'):
            trace['tokens_in'] = trace['tokens_out'] = None
        if trace.get('usage_source') is None:
            trace['usage_source'] = 'mock' if trace.get('provider') == 'mock' else 'unknown'
    else:
        trace['tokens_in'] = trace['tokens_out'] = None
    if trace.get('cost_available') == 1 or trace.get('cost_available') is True:
        pass
    elif trace.get('cost_available') is None:
        if not trace.get('cost'):
            trace['cost'] = None
    else:
        trace['cost'] = None
    if trace.get('usage_source') is None:
        trace['usage_source'] = 'mock' if trace.get('provider') == 'mock' else 'unknown'
    return trace


def get_trace(conn: sqlite3.Connection, trace_id: str) -> dict | None:
    row = conn.execute('SELECT * FROM model_traces WHERE id = ?', (trace_id,)).fetchone()
    if row is None:
        return None
    return _normalize_trace(row_to_dict(row, json_fields=('request',)))


def list_traces(conn: sqlite3.Connection, limit: int = 50, offset: int = 0, provider: str | None = None, status: str | None = None) -> list[dict]:
    query = 'SELECT * FROM model_traces'
    params: list = []
    clauses: list = []
    if provider is not None:
        clauses.append('provider = ?')
        params.append(provider)
    if status is not None:
        clauses.append('status = ?')
        params.append(status)
    if clauses:
        query += ' WHERE ' + ' AND '.join(clauses)
    query += ' ORDER BY at DESC LIMIT ? OFFSET ?'
    params.extend([int(limit), int(offset)])
    rows = conn.execute(query, params).fetchall()
    return [_normalize_trace(row_to_dict(row, json_fields=('request',))) for row in rows]


def get_prices(conn: sqlite3.Connection) -> dict:
    row = conn.execute('SELECT value FROM settings_kv WHERE key = ?', ('gateway.prices',)).fetchone()
    if row is None or row[0] is None:
        return {}
    try:
        prices = loads(row[0])
    except (ValueError, TypeError):
        return {}
    return prices if isinstance(prices, dict) else {}


def set_prices(conn: sqlite3.Connection, prices: dict) -> None:
    conn.execute('INSERT INTO settings_kv (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at', ('gateway.prices', dumps(prices), now()))
    conn.commit()


def cost_for_model(conn: sqlite3.Connection, model: str, usage: dict) -> float | None:
    '''Cost for a call. Prices map model -> number (per token) or
    {input, output} / {input_per_1k, output_per_1k} (per 1000 tokens).
    No configured price defaults to 0.0.'''
    prices = get_prices(conn)
    entry = prices.get(model)
    if entry is None:
        return 0.0
    tokens_in = int(usage.get('prompt_tokens', 0) or 0)
    tokens_out = int(usage.get('completion_tokens', 0) or 0)
    if usage.get('prompt_tokens') is None or usage.get('completion_tokens') is None:
        return None
    if isinstance(entry, (int, float)):
        return float(entry) * (tokens_in + tokens_out)
    if isinstance(entry, dict):
        per_in = entry.get('input_per_1k', entry.get('input'))
        per_out = entry.get('output_per_1k', entry.get('output'))
        if per_in is None and per_out is None:
            return None
        cost = 0.0
        if per_in is not None:
            cost += tokens_in / 1000.0 * float(per_in)
        if per_out is not None:
            cost += tokens_out / 1000.0 * float(per_out)
        return cost
    return None
