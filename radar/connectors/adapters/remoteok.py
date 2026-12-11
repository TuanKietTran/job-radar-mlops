'''Remote OK public API adapter.

Live API: https://remoteok.com/api (200, 2026-12-08).
First record is a legal notice, not a job; fetch() drops it by
requiring an id. API terms in that notice: link back (follow,
without nofollow) to the Remote OK URL and mention Remote OK as
the source, or API access may be suspended; do not use the logo
without written permission. No rate limit is stated in the API
notice or at https://remoteok.com/legal (updated 2026-10-26).
robots.txt: User-agent * Allow: /, Content-Signal
search=yes, ai-train=no, use=reference.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote_plus

from radar.connectors.base import Connector
from radar.connectors.registry import register

API_URL = 'https://remoteok.com/api'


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


@register
class RemoteOkConnector(Connector):
    kind = 'remoteok'
    description = 'Remote OK public API; config {url, tag, category, tags, exclude_tags}.'
    last_skipped = 0

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url') or API_URL
        tag = config.get('tag')
        if tag:
            sep = '&' if '?' in url else '?'
            url = url + sep + 'tag=' + quote_plus(str(tag))
        status, body = http.get(url)
        if status != 200:
            raise RuntimeError('RemoteOK fetch failed: HTTP ' + str(status) + ' for ' + url)
        if not body:
            raise RuntimeError('RemoteOK fetch failed: empty body for ' + url)
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ValueError('RemoteOK fetch failed: invalid JSON for ' + url) from exc
        if not isinstance(payload, list):
            raise ValueError('RemoteOK fetch failed: expected a JSON list for ' + url)
        jobs = [item for item in payload if isinstance(item, dict) and item.get('id')]
        include = {str(t).strip().lower() for t in (config.get('tags') or []) if str(t).strip()}
        exclude = {str(t).strip().lower() for t in (config.get('exclude_tags') or []) if str(t).strip()}
        if not include and not exclude:
            self.last_skipped = 0
            return jobs
        kept = []
        skipped = 0
        for item in jobs:
            job_tags = {str(t).strip().lower() for t in (item.get('tags') or []) if str(t).strip()}
            if include and not (job_tags & include):
                skipped += 1
                continue
            if exclude and (job_tags & exclude):
                skipped += 1
                continue
            kept.append(item)
        self.last_skipped = skipped
        return kept

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        salary_min = _salary(raw.get('salary_min'))
        salary_max = _salary(raw.get('salary_max'))
        url = raw.get('url') or ''
        job_id = raw.get('id')
        tags = raw.get('tags') or []
        return {
            'source': 'remoteok',
            'external_id': 'remoteok-' + str(job_id) if job_id is not None else url,
            'canonical_url': url,
            'title': _clean(raw.get('position')),
            'description': _clean(raw.get('description')),
            'organization': _clean(raw.get('company')) or None,
            'budget_min': salary_min,
            'budget_max': salary_max,
            'currency': 'USD' if salary_min is not None or salary_max is not None else None,
            'requirements': [],
            'deliverables': [],
            'skills': [str(t).strip().lower() for t in tags if str(t).strip()],
            'deadline': None,
            'eligibility': None,
            'location': _clean(raw.get('location')) or None,
            'remote': True,
            'category': config.get('category') or 'job',
            'published_at': raw.get('date'),
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
