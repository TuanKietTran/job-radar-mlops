'''Generic JSON API adapter: config {url, items_path, fields}.'''
from __future__ import annotations

import html
import json
import re
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register

_DEFAULT_FIELDS = {
    'external_id': 'id',
    'title': 'title',
    'url': 'url',
    'description': 'description',
    'budget': 'budget',
    'organization': 'organization',
    'skills': 'skills',
    'location': 'location',
    'deadline': 'deadline',
    'category': 'category',
    'published_at': 'published_at',
}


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


@register
class JsonApiConnector(Connector):
    kind = 'json_api'
    description = 'Generic JSON API; config {url, items_path "a.b", fields {...}}.'

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url')
        if not url:
            return []
        status, body = http.get(url)
        if status != 200 or not body:
            return []
        try:
            payload = json.loads(body)
        except ValueError:
            return []
        data: Any = payload
        for part in (config.get('items_path') or '').split('.'):
            if not part:
                continue
            if isinstance(data, dict):
                data = data.get(part)
            elif isinstance(data, list) and part.isdigit():
                idx = int(part)
                data = data[idx] if idx < len(data) else None
            else:
                return []
            if data is None:
                return []
        if isinstance(data, dict):
            return [data]
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        return []

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        fields = dict(_DEFAULT_FIELDS)
        fields.update(config.get('fields') or {})
        def pick(key: str) -> Any:
            return raw.get(fields.get(key, key))
        budget_min, budget_max, currency = _parse_budget(pick('budget'))
        org = pick('organization') or raw.get('org')
        url = pick('url') or raw.get('link') or ''
        external = pick('external_id')
        location = pick('location')
        return {
            'source': 'json_api',
            'external_id': str(external) if external is not None else url,
            'canonical_url': url,
            'title': _clean(pick('title')),
            'description': _clean(pick('description')),
            'organization': org,
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': _split_skills(pick('skills')),
            'deadline': pick('deadline'),
            'eligibility': None,
            'location': location,
            'remote': isinstance(location, str) and location.strip().lower() == 'remote',
            'category': pick('category') or config.get('category'),
            'published_at': pick('published_at'),
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
