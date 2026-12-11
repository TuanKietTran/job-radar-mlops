'''File import adapter: CSV or JSON file on disk.'''
from __future__ import annotations

import csv
import html
import json
import re
from pathlib import Path
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register


def _clean(text: Any) -> str:
    if text is None:
        return ''
    text = re.sub(r'<[^>]+>', ' ', str(text))
    return ' '.join(html.unescape(text).split())


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


_SYMBOLS = {'$': 'USD', '€': 'EUR', '£': 'GBP'}
_CODES = ('USD', 'EUR', 'GBP', 'VND')
_AMOUNT = re.compile(r'([$€£]?)\s*(\d[\d,]*\.?\d*)\s*(k)?', re.IGNORECASE)


def _parse_budget(value: Any) -> tuple[float | None, float | None, str | None]:
    if value is None:
        return (None, None, None)
    if isinstance(value, dict):
        lo = value.get('min', value.get('minValue'))
        hi = value.get('max', value.get('maxValue'))
        return (_num(lo), _num(hi), value.get('currency'))
    if isinstance(value, (int, float)):
        return (float(value), float(value), None)
    text = str(value)
    currency = None
    for sym, code in _SYMBOLS.items():
        if sym in text:
            currency = code
            break
    if currency is None:
        for code in _CODES:
            if code in text.upper():
                currency = code
                break
    amounts: list[float] = []
    for _sym, num, k in _AMOUNT.findall(text):
        try:
            amt = float(num.replace(',', ''))
        except ValueError:
            continue
        if k:
            amt *= 1000
        amounts.append(amt)
    if not amounts:
        return (None, None, currency)
    if len(amounts) >= 2:
        return (amounts[0], amounts[1], currency)
    if 'up to' in text.lower():
        return (None, amounts[0], currency)
    return (amounts[0], amounts[0], currency)


def _split_skills(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(s).strip() for s in value if str(s).strip()]
    if isinstance(value, str):
        return [s.strip() for s in value.split(',') if s.strip()]
    return []


def _pick(raw: dict, keys: list[str]) -> Any:
    for key in keys:
        value = raw.get(key)
        if value is not None and value != '':
            return value
    return None


@register
class FileImportConnector(Connector):
    kind = 'file_import'
    description = 'CSV or JSON file import; config {path, format}.'

    def fetch(self, config: dict, http) -> list[dict]:
        path = config.get('path')
        if not path:
            raise ValueError('file_import fetch failed: missing path in source config; set config.path to a CSV or JSON file')
        fmt = (config.get('format') or '').strip().lower().lstrip('.')
        if not fmt:
            fmt = Path(str(path)).suffix.lstrip('.').lower()
        if fmt not in ('csv', 'json'):
            raise ValueError('file_import fetch failed: unsupported format ' + repr(fmt) + ' for ' + str(path) + '; supported formats are csv and json')
        try:
            if fmt == 'csv':
                with open(path, newline='', encoding='utf-8') as f:
                    rows = [dict(row) for row in csv.DictReader(f)]
                return [row for row in rows if any(v not in (None, '') for v in row.values())]
            if fmt == 'json':
                with open(path, encoding='utf-8') as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    if 'items' in data:
                        items = data['items']
                    elif 'data' in data:
                        items = data['data']
                    else:
                        items = [data]
                elif isinstance(data, list):
                    items = data
                else:
                    raise ValueError('file_import fetch failed: expected a JSON object or list in ' + str(path))
                if not isinstance(items, list):
                    raise ValueError('file_import fetch failed: expected items/data to be a JSON list in ' + str(path))
                if any(not isinstance(item, dict) for item in items):
                    raise ValueError('file_import fetch failed: expected every item to be a JSON object in ' + str(path))
                return [item for item in items if isinstance(item, dict)]
        except (OSError, UnicodeDecodeError) as exc:
            raise RuntimeError('file_import fetch failed: cannot read ' + str(path) + ': ' + str(exc)) from exc
        except csv.Error as exc:
            raise ValueError('file_import fetch failed: invalid CSV in ' + str(path) + ': ' + str(exc)) from exc
        except json.JSONDecodeError as exc:
            raise ValueError('file_import fetch failed: invalid JSON in ' + str(path) + ': ' + str(exc)) from exc

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        budget_min = budget_max = currency = None
        budget = _pick(raw, ['budget'])
        if budget is not None:
            budget_min, budget_max, currency = _parse_budget(budget)
        else:
            budget_min = _num(_pick(raw, ['budget_min']))
            budget_max = _num(_pick(raw, ['budget_max']))
            currency = _pick(raw, ['currency'])
        url = _pick(raw, ['url', 'canonical_url', 'link']) or ''
        external = _pick(raw, ['external_id', 'id'])
        location = _pick(raw, ['location'])
        return {
            'source': 'file_import',
            'external_id': str(external) if external is not None else url,
            'canonical_url': url,
            'title': _clean(_pick(raw, ['title'])),
            'description': _clean(_pick(raw, ['description'])),
            'organization': _pick(raw, ['organization', 'org', 'company']),
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': _split_skills(_pick(raw, ['skills'])),
            'deadline': _pick(raw, ['deadline', 'due']),
            'eligibility': None,
            'location': location,
            'remote': isinstance(location, str) and location.strip().lower() == 'remote',
            'category': config.get('category') or _pick(raw, ['category']),
            'published_at': _pick(raw, ['published_at', 'date_posted', 'date']),
            'extraction_confidence': 0.7,
            'raw_evidence': raw,
        }
