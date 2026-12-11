'''Sitemap adapter: urlset entries fetched as manual_url-style pages.'''
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register

from .manual_url import page_to_opportunity, parse_page_html


def _local(tag: str) -> str:
    return tag.split('}')[-1]


def _child_text(elem: ET.Element, name: str) -> str:
    for child in elem:
        if _local(child.tag) == name:
            return (child.text or '').strip()
    return ''


@register
class SitemapConnector(Connector):
    kind = 'sitemap'
    description = 'Sitemap urlset, each page parsed like manual_url; config {url, include_regex, limit}.'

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
        entries: list[tuple[str, str]] = []
        for url_elem in root:
            if _local(url_elem.tag) != 'url':
                continue
            loc = _child_text(url_elem, 'loc')
            lastmod = _child_text(url_elem, 'lastmod')
            if loc:
                entries.append((loc, lastmod))
        include_regex = config.get('include_regex')
        if include_regex:
            try:
                pattern = re.compile(include_regex)
            except re.error:
                pattern = None
            if pattern is not None:
                entries = [(loc, lm) for loc, lm in entries if pattern.search(loc)]
        try:
            limit = int(config.get('limit', 100))
        except (TypeError, ValueError):
            limit = 100
        raws: list[dict] = []
        for loc, lastmod in entries[:limit]:
            page_status, page_body = http.get(loc)
            if page_status != 200 or not page_body:
                continue
            raw = parse_page_html(page_body, loc)
            raw['published_at'] = lastmod or raw.get('published_at')
            raws.append(raw)
        return raws

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        return page_to_opportunity(raw, config, source='sitemap')
