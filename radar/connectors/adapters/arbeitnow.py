'''Arbeitnow public Job Board API adapter.

Live API: https://www.arbeitnow.com/api/job-board-api (checked 2026-12-08).
Brief URL https://arbeitnow.app/jobs/api does NOT resolve: web_fetch on
2026-12-08 returned getaddrinfo ENOTFOUND arbeitnow.app, twice; the live
host is arbeitnow.com, so this module uses the .com API.
Docs: https://www.arbeitnow.com/blog/job-board-api (last updated 2026-08-01,
originally 2021-11-19) and Postman docs at
https://documenter.getpostman.com/view/18545278/UVJbJdKh .
robots.txt: https://www.arbeitnow.com/robots.txt (200, 2026-12-08):
User-agent * Disallow: (empty, i.e. allow all) plus Disallow: /*?__hstc ;
the API path is allowed.
API terms, from the response meta field (2026-12-08): 'This is a free
public API for jobs, please do not abuse. I would appreciate linking
back to the site. By using the API, you agree to the terms of service
present on Arbeitnow.com'. Attribution rule: linking back to the site
is appreciated, not a hard requirement; commercial use needs a monthly
fee agreed with the operator, donations welcome. No API key required.
Jobs update every hour, ordered by created_at; paginate with ?page=;
per_page is 100 in the documented example; live it is 300 on 2026-12-08.
No remote/visa pre-filter here: visa_sponsorship is absent from all 300
records on page 1 on 2026-12-08 (0 keys), and only 8/300 are remote, so
gating on remote-or-visa would drop 14 of 15 keyword matches. Eligibility
(radar/matching/eligibility.py) decides remote/visa/location downstream.
The API carries no salary field, so budget fields stay None unless a
salary field is present in a record.
'''
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register

API_URL = 'https://www.arbeitnow.com/api/job-board-api'
DEFAULT_KEYWORDS = ('devops', 'python', 'backend', 'cloud', 'sre')
DEFAULT_LIMIT = 100
MAX_PAGES = 10


def _clean(text: Any) -> str:
    if text is None:
        return ''
    text = re.sub(r'<[^>]+>', ' ', str(text))
    return ' '.join(html.unescape(text).split())


def _salary(value: Any) -> float | None:
    try:
        amount = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return amount if amount > 0 else None


def _published(value: Any) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    try:
        stamp = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()


def _keywords(config: dict) -> set[str]:
    raw = config.get('keywords') or DEFAULT_KEYWORDS
    return {str(t).strip().lower() for t in raw if str(t).strip()}


def _matches(item: dict, keywords: set[str]) -> bool:
    parts = [str(item.get('title') or '')]
    parts += [str(t) for t in (item.get('tags') or [])]
    parts += [str(t) for t in (item.get('job_types') or [])]
    haystack = ' '.join(parts).lower()
    return any(word in haystack for word in keywords)


@register
class ArbeitnowConnector(Connector):
    kind = 'arbeitnow'
    description = 'Arbeitnow public Job Board API; config {url, keywords, limit, category}.'
    last_skipped = 0

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url') or API_URL
        try:
            limit = int(config.get('limit') or DEFAULT_LIMIT)
        except (TypeError, ValueError):
            limit = DEFAULT_LIMIT
        if limit <= 0:
            limit = DEFAULT_LIMIT
        keywords = _keywords(config)
        kept: list[dict] = []
        skipped = 0
        pages = 0
        while url and len(kept) < limit and pages < MAX_PAGES:
            pages += 1
            status, body = http.get(url)
            if status != 200:
                raise RuntimeError('Arbeitnow fetch failed: HTTP ' + str(status) + ' for ' + url)
            if not body:
                raise RuntimeError('Arbeitnow fetch failed: empty body for ' + url)
            try:
                payload = json.loads(body)
            except ValueError as exc:
                raise ValueError('Arbeitnow fetch failed: invalid JSON for ' + url) from exc
            if not isinstance(payload, dict):
                raise ValueError('Arbeitnow fetch failed: expected a JSON object for ' + url)
            jobs = payload.get('data') or []
            if not isinstance(jobs, list):
                raise ValueError('Arbeitnow fetch failed: expected data to be a JSON list for ' + url)
            for item in jobs:
                if not isinstance(item, dict) or not item.get('slug'):
                    skipped += 1
                    continue
                if not _matches(item, keywords):
                    skipped += 1
                    continue
                kept.append(item)
                if len(kept) >= limit:
                    break
            links = payload.get('links') or {}
            nxt = links.get('next') if isinstance(links, dict) else None
            url = nxt if isinstance(nxt, str) and nxt else None
        self.last_skipped = skipped
        return kept

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        slug = raw.get('slug') or ''
        url = raw.get('url') or ''
        salary_min = _salary(raw.get('salary_min'))
        salary_max = _salary(raw.get('salary_max'))
        tags = raw.get('tags') or []
        location = raw.get('location')
        return {
            'source': 'arbeitnow',
            'external_id': 'arbeitnow-' + str(slug) if slug else url,
            'canonical_url': url,
            'title': _clean(raw.get('title')),
            'description': _clean(raw.get('description')),
            'organization': _clean(raw.get('company_name')) or None,
            'budget_min': salary_min,
            'budget_max': salary_max,
            'currency': None,
            'requirements': [],
            'deliverables': [],
            'skills': [str(t).strip().lower() for t in tags if str(t).strip() and str(t).strip().lower() != 'remote'],
            'deadline': None,
            'eligibility': None,
            'location': location if isinstance(location, str) and location else None,
            'remote': bool(raw.get('remote')),
            'category': config.get('category') or 'job',
            'published_at': _published(raw.get('created_at')),
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
