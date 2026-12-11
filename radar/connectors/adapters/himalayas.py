'''Himalayas public jobs API adapter.

Live API: https://himalayas.app/jobs/api (200, 2026-12-08).
Docs: https://himalayas.app/api (Remote Jobs API).
Browse endpoint returns an object {jobs, nextCursor, limit, totalCount};
limit max 20 per request, cursor pagination preferred, offset deprecated.
Search endpoint GET /jobs/api/search supports q, country, seniority,
employment_type, company, timezone, sort and page; fetch() uses the browse
endpoint and filters locally so one call covers the configured keywords.
No API key required; a free key raises limits to 60/min and 10,000/day,
keyless requests have lower limits, cached responses do not count.
API terms (2026-12-08, https://himalayas.app/api and terms): free for
personal and commercial use, no prior approval needed, provided every
Apply action uses applicationLink unchanged, Himalayas is credited visibly
with a link to the job or himalayas.app, jobs are shown only on sites and
apps you operate (never passed to other job boards, aggregators, Google
Jobs or LinkedIn Jobs, including via feeds or JobPosting structured data),
and expired jobs are removed. This adapter is owner-only personal job
search in self-hosted Project Radar, so it meets those conditions.
robots.txt: GET https://himalayas.app/robots.txt on 2026-12-08 returned
403 from a Cloudflare bot check, so robots.txt could not be verified
directly; the API itself is the documented public feed, used as above.
'''
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote_plus

from radar.connectors.base import Connector
from radar.connectors.registry import register

API_URL = 'https://himalayas.app/jobs/api'
MAX_LIMIT = 20
DEFAULT_KEYWORDS = ['devops', 'python', 'backend', 'cloud', 'sre']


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


def _iso_epoch(value: Any) -> str | None:
    try:
        stamp = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()


def _slug(url: Any) -> str:
    text = str(url or '').rstrip('/').split('?')[0]
    return text.rsplit('/', 1)[-1] if text else ''


def _haystack(job: dict) -> str:
    parts = [str(job.get('title') or '')]
    for key in ('categories', 'parentCategories'):
        parts.extend(str(t) for t in (job.get(key) or []))
    parts.append(str(job.get('excerpt') or ''))
    return ' '.join(parts).lower().replace('-', ' ')


@register
class HimalayasConnector(Connector):
    kind = 'himalayas'
    description = 'Himalayas public jobs API; config {url, limit, tags, keywords, exclude_tags}.'
    last_skipped = 0

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url') or API_URL
        try:
            limit = int(config.get('limit') or config.get('count') or MAX_LIMIT)
        except (TypeError, ValueError):
            limit = MAX_LIMIT
        limit = min(max(limit, 1), MAX_LIMIT)
        sep = '&' if '?' in url else '?'
        url = url + sep + 'limit=' + quote_plus(str(limit))
        status, body = http.get(url)
        if status != 200:
            raise RuntimeError('Himalayas fetch failed: HTTP ' + str(status) + ' for ' + url)
        if not body:
            raise RuntimeError('Himalayas fetch failed: empty body for ' + url)
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ValueError('Himalayas fetch failed: invalid JSON for ' + url) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get('jobs'), list):
            raise ValueError('Himalayas fetch failed: expected a JSON object with jobs for ' + url)
        jobs = [item for item in payload['jobs'] if isinstance(item, dict) and item.get('guid')]
        include = {str(t).strip().lower() for t in (config.get('tags') or config.get('keywords') or DEFAULT_KEYWORDS) if str(t).strip()}
        exclude = {str(t).strip().lower() for t in (config.get('exclude_tags') or []) if str(t).strip()}
        if not include and not exclude:
            self.last_skipped = 0
            return jobs
        kept = []
        skipped = 0
        for item in jobs:
            hay = _haystack(item)
            if include and not any(word in hay for word in include):
                skipped += 1
                continue
            if exclude and any(word in hay for word in exclude):
                skipped += 1
                continue
            kept.append(item)
        self.last_skipped = skipped
        return kept

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        salary_min = _salary(raw.get('minSalary'))
        salary_max = _salary(raw.get('maxSalary'))
        currency = str(raw.get('currency') or '').strip() or None
        if salary_min is None and salary_max is None:
            currency = None
        guid = raw.get('guid') or ''
        apply_link = raw.get('applicationLink') or ''
        url = guid or apply_link
        slug = _slug(guid) or _slug(apply_link)
        restrictions = [str(r).strip() for r in (raw.get('locationRestrictions') or []) if str(r).strip()]
        skills: list[str] = []
        for key in ('categories', 'parentCategories'):
            for tag in (raw.get(key) or []):
                tag = str(tag).strip().lower()
                if tag and tag not in skills:
                    skills.append(tag)
        return {
            'source': 'himalayas',
            'external_id': 'himalayas-' + slug if slug else url,
            'canonical_url': url,
            'title': _clean(raw.get('title')),
            'description': _clean(raw.get('description')),
            'organization': _clean(raw.get('companyName')) or None,
            'budget_min': salary_min,
            'budget_max': salary_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': skills,
            'deadline': _iso_epoch(raw.get('expiryDate')),
            'eligibility': None,
            'location': ', '.join(restrictions) if restrictions else None,
            'remote': True,
            'category': config.get('category') or 'job',
            'published_at': _iso_epoch(raw.get('pubDate')),
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
