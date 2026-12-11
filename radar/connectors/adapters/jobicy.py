'''Jobicy public remote jobs API adapter.

Live API: https://jobicy.com/api/v2/remote-jobs (200, 2026-12-08, 100 jobs).
Docs: https://jobicy.com/jobs-rss-feed (Remote Jobs API, updated 2026-11-26)
and https://github.com/Jobicy/remote-jobs-api (README).
Response is a JSON object {jobs, nextCursor, hasMore, jobCount, ...}; each
job has id, url, jobSlug, jobTitle, companySlug, companyName, companyLogo,
jobIndustry, jobType, jobTypeSlugs, jobLevelSlugs, jobGeo, jobLevel,
jobExcerpt, jobDescription (HTML), pubDate and expiryDate (ISO strings).
29 of the 100 jobs on 2026-12-08 also carry salaryMin, salaryMax,
salaryCurrency and salaryPeriod; the rest carry no salary fields.
robots.txt: GET https://jobicy.com/robots.txt on 2026-12-08, User-agent *,
Disallow list covers search/query paths, /go/, /feed and account pages;
no Disallow for /api/ or /api/v2/remote-jobs. Content-Signal ai-train=yes,
search=yes, ai-input=yes. Sitemap https://jobicy.com/sitemap.xml.
Terms (2026-12-08, docs and README): public REST API, no API key required,
up to 100 jobs per page, cursor pagination via nextCursor, listings
published in the last 7 days with about a 3 hour delay, rate limit 30
requests per second per IP, keep the Jobicy listing URL when displaying
a listing. An optional Commercial API Bearer key returns the direct ATS
URL in url at $0.01 per job with a direct URL; this adapter uses no key,
so url is always the Jobicy listing. The legacy /api/v2/remote-jobs
endpoint supports the same parameters as /api/jobs and is the briefed
source, so it is used here.
This adapter is owner-only personal job search in self-hosted Project
Radar, so it meets those conditions.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote_plus

from radar.connectors.base import Connector
from radar.connectors.registry import register

API_URL = 'https://jobicy.com/api/v2/remote-jobs'
MAX_COUNT = 100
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


def _haystack(job: dict) -> str:
    parts = [str(job.get('jobTitle') or ''), str(job.get('jobExcerpt') or '')]
    parts.append(_clean(job.get('jobDescription')))
    for key in ('jobIndustry', 'jobType', 'jobTypeSlugs', 'jobLevelSlugs'):
        parts.extend(str(t) for t in (job.get(key) or []))
    parts.append(str(job.get('jobLevel') or ''))
    parts.append(str(job.get('jobGeo') or ''))
    return ' '.join(parts).lower().replace('-', ' ')


@register
class JobicyConnector(Connector):
    kind = 'jobicy'
    description = 'Jobicy public remote jobs API; config {url, count, tags, keywords, exclude_tags}.'
    last_skipped = 0

    def fetch(self, config: dict, http) -> list[dict]:
        url = config.get('url') or API_URL
        try:
            count = int(config.get('count') or config.get('limit') or MAX_COUNT)
        except (TypeError, ValueError):
            count = MAX_COUNT
        count = min(max(count, 1), MAX_COUNT)
        sep = '&' if '?' in url else '?'
        url = url + sep + 'count=' + quote_plus(str(count))
        status, body = http.get(url)
        if status != 200:
            raise RuntimeError('Jobicy fetch failed: HTTP ' + str(status) + ' for ' + url)
        if not body:
            raise RuntimeError('Jobicy fetch failed: empty body for ' + url)
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ValueError('Jobicy fetch failed: invalid JSON for ' + url) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get('jobs'), list):
            raise ValueError('Jobicy fetch failed: expected a JSON object with jobs for ' + url)
        jobs = [item for item in payload['jobs'] if isinstance(item, dict) and item.get('id')]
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
        salary_min = _salary(raw.get('salaryMin'))
        salary_max = _salary(raw.get('salaryMax'))
        currency = str(raw.get('salaryCurrency') or '').strip() or None
        if salary_min is None and salary_max is None:
            currency = None
        url = raw.get('url') or ''
        job_id = raw.get('id')
        skills: list[str] = []
        for key in ('jobIndustry', 'jobTypeSlugs', 'jobLevelSlugs'):
            for tag in (raw.get(key) or []):
                tag = str(tag).strip().lower()
                if tag and tag not in skills:
                    skills.append(tag)
        description = _clean(raw.get('jobDescription')) or _clean(raw.get('jobExcerpt'))
        return {
            'source': 'jobicy',
            'external_id': 'jobicy-' + str(job_id) if job_id is not None else url,
            'canonical_url': url,
            'title': _clean(raw.get('jobTitle')),
            'description': description,
            'organization': _clean(raw.get('companyName')) or None,
            'budget_min': salary_min,
            'budget_max': salary_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': skills,
            'deadline': raw.get('expiryDate') or None,
            'eligibility': None,
            'location': _clean(raw.get('jobGeo')) or None,
            'remote': True,
            'category': config.get('category') or 'job',
            'published_at': raw.get('pubDate') or None,
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
