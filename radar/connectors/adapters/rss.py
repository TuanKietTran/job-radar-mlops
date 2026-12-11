'''RSS 2.0 and Atom feed adapter (xml.etree).'''
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register


def _clean(text: Any) -> str:
    if text is None:
        return ''
    text = re.sub(r'<[^>]+>', ' ', str(text))
    return ' '.join(html.unescape(text).split())


_SYMBOLS = {'$': 'USD', '€': 'EUR', '£': 'GBP'}
_CODES = ('USD', 'EUR', 'GBP', 'VND')
_AMOUNT = re.compile(r'([$€£]?)\s*(\d[\d,]*\.?\d*)\s*(k)?', re.IGNORECASE)


def _parse_budget(value: Any) -> tuple[float | None, float | None, str | None]:
    if value is None:
        return (None, None, None)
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


def _local(tag: str) -> str:
    return tag.split('}')[-1]


def _child_text(elem: ET.Element, name: str) -> str:
    for child in elem:
        if _local(child.tag) == name:
            return (child.text or '').strip()
    return ''


def _child_attr(elem: ET.Element, name: str, attr: str) -> str:
    for child in elem:
        if _local(child.tag) == name:
            return (child.get(attr) or '').strip()
    return ''


def _children(elem: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in elem if _local(child.tag) == name]


@register
class RssConnector(Connector):
    kind = 'rss'
    description = 'RSS 2.0 and Atom feeds; config {url, category}.'

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url')
        if not url:
            return []
        status, body = http.get(url)
        if status != 200 or not body:
            return []
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            return []
        items: list[dict] = []
        if _local(root.tag) == 'rss':
            channels = _children(root, 'channel')
            channel = channels[0] if channels else root
            for item in _children(channel, 'item'):
                items.append({
                    'title': _child_text(item, 'title'),
                    'url': _child_text(item, 'link'),
                    'description': _child_text(item, 'description'),
                    'published_at': _child_text(item, 'pubDate'),
                    'external_id': _child_text(item, 'guid') or _child_text(item, 'link'),
                    'categories': [c.text.strip() for c in _children(item, 'category') if c.text],
                })
        elif _local(root.tag) == 'feed':
            for entry in _children(root, 'entry'):
                description = _child_text(entry, 'summary') or _child_text(entry, 'content')
                items.append({
                    'title': _child_text(entry, 'title'),
                    'url': _child_attr(entry, 'link', 'href'),
                    'description': description,
                    'published_at': _child_text(entry, 'updated') or _child_text(entry, 'published'),
                    'external_id': _child_text(entry, 'id') or _child_attr(entry, 'link', 'href'),
                    'categories': [c.get('term', '') for c in _children(entry, 'category') if c.get('term')],
                })
        return items

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        description = _clean(raw.get('description'))
        budget_min, budget_max, currency = _parse_budget(description)
        categories = raw.get('categories') or []
        category = config.get('category') or (categories[0] if categories else None)
        url = raw.get('url') or ''
        return {
            'source': 'rss',
            'external_id': raw.get('external_id') or url,
            'canonical_url': url,
            'title': _clean(raw.get('title')),
            'description': description,
            'organization': None,
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': [],
            'deadline': None,
            'eligibility': None,
            'location': None,
            'remote': False,
            'category': category,
            'published_at': raw.get('published_at') or None,
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
