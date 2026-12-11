'''Manual URL adapter: fetch one page, extract title/meta/JSON-LD.'''
from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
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


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.title_parts: list[str] = []
        self.in_title = False
        self.meta: dict[str, str] = {}
        self.json_ld: list[Any] = []
        self._in_ld = False
        self._ld_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_d = dict(attrs)
        if tag == 'title':
            self.in_title = True
        elif tag == 'meta':
            name = attrs_d.get('name') or attrs_d.get('property')
            if name and attrs_d.get('content'):
                self.meta[name.lower()] = attrs_d['content']
        elif tag == 'script' and attrs_d.get('type') == 'application/ld+json':
            self._in_ld = True
            self._ld_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == 'title':
            self.in_title = False
        elif tag == 'script' and self._in_ld:
            self._in_ld = False
            text = ''.join(self._ld_parts).strip()
            if text:
                try:
                    self.json_ld.append(json.loads(text))
                except ValueError:
                    pass

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self._in_ld:
            self._ld_parts.append(data)


def _find_job_posting(node: Any) -> dict | None:
    if isinstance(node, dict):
        type_value = node.get('@type')
        types = type_value if isinstance(type_value, list) else [type_value]
        if 'JobPosting' in types:
            return node
        if node.get('@graph') is not None:
            return _find_job_posting(node.get('@graph'))
        return None
    if isinstance(node, list):
        for item in node:
            found = _find_job_posting(item)
            if found is not None:
                return found
    return None


def parse_page_html(html_text: str, url: str) -> dict:
    parser = _PageParser()
    parser.feed(html_text)
    job = None
    for block in parser.json_ld:
        job = _find_job_posting(block)
        if job is not None:
            break
    title = _clean(''.join(parser.title_parts))
    description = parser.meta.get('description') or parser.meta.get('og:description') or ''
    return {'url': url, 'title': title, 'description': _clean(description), 'json_ld': job}


def page_to_opportunity(raw: dict, config: dict, source: str = 'manual_url') -> dict:
    ld = raw.get('json_ld') or {}
    title = _clean(ld.get('title')) or raw.get('title') or ''
    description = _clean(ld.get('description')) or raw.get('description') or ''
    org = None
    hiring = ld.get('hiringOrganization')
    if isinstance(hiring, dict):
        org = hiring.get('name')
    elif isinstance(hiring, str):
        org = hiring
    budget_min = budget_max = currency = None
    salary = ld.get('baseSalary')
    if isinstance(salary, dict):
        currency = salary.get('currency')
        value = salary.get('value')
        if isinstance(value, dict):
            budget_min = _num(value.get('minValue'))
            budget_max = _num(value.get('maxValue'))
        elif isinstance(value, (int, float)):
            budget_min = budget_max = float(value)
        elif isinstance(value, str):
            budget_min, budget_max, cur = _parse_budget(value)
            currency = currency or cur
    elif isinstance(salary, (int, float, str)):
        budget_min, budget_max, cur = _parse_budget(salary)
        currency = currency or cur
    if budget_min is None and budget_max is None:
        budget_min, budget_max, cur = _parse_budget(description)
        currency = currency or cur
    remote = ld.get('jobLocationType') == 'TELECOMMUTE'
    location = 'Remote' if remote else None
    if isinstance(ld.get('jobLocation'), dict):
        address = ld['jobLocation'].get('address')
        if isinstance(address, dict) and address.get('addressLocality'):
            location = address['addressLocality']
    return {
        'source': source,
        'external_id': raw.get('url') or '',
        'canonical_url': raw.get('url') or '',
        'title': title,
        'description': description,
        'organization': org,
        'budget_min': budget_min,
        'budget_max': budget_max,
        'currency': currency,
        'requirements': [],
        'deliverables': [],
        'skills': [],
        'deadline': ld.get('validThrough'),
        'eligibility': None,
        'location': location,
        'remote': remote,
        'category': config.get('category') if isinstance(config, dict) else None,
        'published_at': ld.get('datePosted') or raw.get('published_at'),
        'extraction_confidence': 0.9 if ld else 0.6,
        'raw_evidence': raw,
    }


@register
class ManualUrlConnector(Connector):
    kind = 'manual_url'
    description = 'Fetch a single page: title, meta description, JSON-LD JobPosting if present.'

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url')
        if not url:
            return []
        status, body = http.get(url)
        if status != 200 or not body:
            return []
        return [parse_page_html(body, url)]

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        return page_to_opportunity(raw, config, source='manual_url')
