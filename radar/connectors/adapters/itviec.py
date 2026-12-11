'''ITviec (itviec.com) Vietnamese IT job board adapter.

Source facts checked 2026-12-08:
- https://itviec.com/robots.txt allows everything except /subscriptions/new.
- Terms 2.2 allow retrieval insofar as necessary for reasonable personal use;
  Radar is the owner private, login-gated job search tool.
- Listing pages carry an ItemList JSON-LD block with the job URLs (20 per page)
  and a rel=next link for pagination; detail pages carry a JobPosting
  JSON-LD block (title, hiringOrganization, jobLocation, skills, datePosted,
  validThrough, description as HTML, baseSalary). Prefer JSON-LD when present.
- Salary is often hidden behind sign-in: baseSalary value is then a
  non-numeric string such as a slogan, and the adapter returns no budget.
- Work mode (At office / Hybrid / Remote) is read from the detail header
  div, not from a body-wide search, so company names such as Hybrid One
  and sidebar jobs cannot misclassify it.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote

from radar.connectors.base import Connector
from radar.connectors.registry import register

BASE_URL = 'https://itviec.com'
DEFAULT_KEYWORDS = ['devops', 'python', 'backend', 'cloud', 'sre']
_JOB_URL_RE = re.compile(r'/it-jobs/([a-z0-9][a-z0-9-]*-[0-9]+)')
_LD_JSON_RE = re.compile(r'<script type=.application/ld.json.>(.*?)</script>', re.S)
_MODE_RE = re.compile(r'text-rich-grey flex-shrink-0[^>]*>[ ]*(At office|Hybrid|Remote)[ ]*<')
_NUMBER_RE = re.compile(r'[0-9][0-9,]*')


def _clean(text: Any) -> str:
    if text is None:
        return ''
    text = re.sub(r'<[^>]+>', ' ', str(text))
    return ' '.join(html.unescape(text).split())


def _json_ld_blocks(body: str) -> list[dict]:
    blocks: list[dict] = []
    for match in _LD_JSON_RE.finditer(body):
        try:
            data = json.loads(match.group(1))
        except ValueError:
            continue
        if isinstance(data, dict):
            blocks.append(data)
        elif isinstance(data, list):
            blocks.extend([d for d in data if isinstance(d, dict)])
    return blocks


def _listing_urls(body: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for block in _json_ld_blocks(body):
        if block.get('@type') != 'ItemList':
            continue
        for item in block.get('itemListElement') or []:
            url = item.get('url') if isinstance(item, dict) else None
            if isinstance(url, str) and url.startswith(BASE_URL + '/it-jobs/'):
                slug = _slug_from_url(url)
                if slug and slug not in seen:
                    seen.add(slug)
                    urls.append(url)
    if urls:
        return urls
    for match in _JOB_URL_RE.finditer(body):
        slug = match.group(1)
        if slug not in seen:
            seen.add(slug)
            urls.append(BASE_URL + '/it-jobs/' + slug)
    return urls


def _slug_from_url(url: str) -> str:
    path = url.split('?')[0].rstrip('/')
    slug = path.rsplit('/', 1)[-1]
    return slug if _JOB_URL_RE.search('/it-jobs/' + slug) else ''


def _job_posting(body: str) -> dict:
    for block in _json_ld_blocks(body):
        if block.get('@type') == 'JobPosting':
            return block
    return {}


def _work_mode(body: str) -> str:
    match = _MODE_RE.search(body)
    return match.group(1) if match else ''


def _skills(value: Any) -> list[str]:
    if isinstance(value, str):
        parts = value.split(',')
    elif isinstance(value, list):
        parts = [str(v) for v in value]
    else:
        return []
    return [p.strip().lower() for p in parts if p.strip()]


def _location(job: dict) -> str | None:
    locs = job.get('jobLocation')
    if isinstance(locs, dict):
        locs = [locs]
    if not isinstance(locs, list):
        return None
    parts: list[str] = []
    for loc in locs:
        addr = loc.get('address') if isinstance(loc, dict) else None
        if not isinstance(addr, dict):
            continue
        for key in ('addressLocality', 'addressRegion'):
            val = _clean(addr.get(key))
            if val and val not in parts:
                parts.append(val)
    return ', '.join(parts) if parts else None


def _salary_numbers(value: Any) -> list[float]:
    if isinstance(value, (int, float)):
        return [float(value)] if value > 0 else []
    if isinstance(value, dict):
        inner = value.get('value')
        if inner is not None:
            return _salary_numbers(inner)
        return []
    if not isinstance(value, str):
        return []
    out: list[float] = []
    for num in _NUMBER_RE.findall(value):
        try:
            amount = float(num.replace(',', ''))
        except ValueError:
            continue
        if amount > 0:
            out.append(amount)
    return out


def _salary(job: dict) -> tuple[float | None, float | None, str | None]:
    base = job.get('baseSalary')
    if not isinstance(base, dict):
        return None, None, None
    numbers = _salary_numbers(base.get('value'))
    if not numbers:
        return None, None, None
    currency = base.get('currency')
    currency = str(currency).strip().upper() if currency else None
    if len(numbers) >= 2:
        return min(numbers), max(numbers), currency
    return numbers[0], numbers[0], currency


def _humanize_slug(slug: str) -> str:
    core = re.sub(r'-[0-9]+$', '', slug)
    return core.replace('-', ' ').strip().title()


@register
class ItviecConnector(Connector):
    kind = 'itviec'
    description = 'ITviec job board; config {keywords, city, max_pages, max_details, category}.'

    def fetch(self, config: dict, http) -> list[dict]:
        keywords = config.get('keywords') or DEFAULT_KEYWORDS
        keywords = [str(k).strip() for k in keywords if str(k).strip()]
        city = str(config.get('city') or '').strip().strip('/')
        max_pages = int(config.get('max_pages') or 2)
        max_details = int(config.get('max_details') or 80)
        raws: list[dict] = []
        seen: set[str] = set()
        for keyword in keywords:
            for page in range(1, max_pages + 1):
                url = BASE_URL + '/it-jobs/' + quote(keyword)
                if city:
                    url += '/' + quote(city)
                if page > 1:
                    url += '?page=' + str(page)
                status, body = http.get(url)
                if status != 200:
                    raise RuntimeError('ITviec fetch failed: HTTP ' + str(status) + ' for ' + url)
                new = 0
                for job_url in _listing_urls(body):
                    slug = _slug_from_url(job_url)
                    if not slug or slug in seen:
                        continue
                    seen.add(slug)
                    raws.append({'slug': slug, 'url': job_url, 'keyword': keyword, 'position': len(raws) + 1})
                    new += 1
                if new == 0:
                    break
        by_keyword: dict[str, list[dict]] = {}
        for raw in raws:
            by_keyword.setdefault(str(raw.get('keyword') or ''), []).append(raw)
        ordered: list[dict] = []
        while any(by_keyword.values()):
            for group in by_keyword.values():
                if group:
                    ordered.append(group.pop(0))
        fetched: set[str] = set()
        count = 0
        for raw in ordered:
            if count >= max_details:
                break
            slug = raw.get('slug') or ''
            if slug in fetched:
                continue
            fetched.add(slug)
            status, body = http.get(raw['url'])
            if status != 200:
                raise RuntimeError('ITviec fetch failed: HTTP ' + str(status) + ' for ' + raw['url'])
            job = _job_posting(body)
            raw['job'] = job
            raw['work_mode'] = _work_mode(body)
            raw['has_json_ld'] = bool(job)
            count += 1
        return raws

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        job = raw.get('job') or {}
        slug = raw.get('slug') or _slug_from_url(raw.get('url') or '')
        url = raw.get('url') or (BASE_URL + '/it-jobs/' + slug if slug else '')
        org = job.get('hiringOrganization') or {}
        org_name = _clean(org.get('name')) if isinstance(org, dict) else ''
        budget_min, budget_max, currency = _salary(job)
        work_mode = raw.get('work_mode') or ''
        return {
            'source': 'itviec',
            'external_id': 'itviec-' + slug if slug else url,
            'canonical_url': url,
            'title': _clean(job.get('title')) or _humanize_slug(slug),
            'description': _clean(job.get('description')),
            'organization': org_name or None,
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': _skills(job.get('skills')),
            'deadline': None,
            'eligibility': None,
            'location': _location(job),
            'remote': work_mode == 'Remote',
            'category': config.get('category') or 'job',
            'published_at': job.get('datePosted') or None,
            'extraction_confidence': 0.85 if raw.get('has_json_ld') else 0.7,
            'raw_evidence': {'url': url, 'keyword': raw.get('keyword'), 'position': raw.get('position'), 'work_mode': work_mode or None},
        }
