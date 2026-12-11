'''JobsGo (jobsgo.vn) Vietnamese IT job board adapter.

Source facts checked 2026-12-08:
- https://jobsgo.vn/robots.txt allows everything except /candidate*,
  /access/*, /site/phone, /blog/search*, /wp*, /*?ssid= .
  Job listing and detail pages are not disallowed for *.
- Listing page https://jobsgo.vn/viec-lam-lap-trinh-phat-trien-phan-mem.html
  returned 200 with 58 unique job links at Step 2; detail pages carry a
  JobPosting JSON-LD block (title, hiringOrganization, jobLocation,
  baseSalary in VND). Prefer JSON-LD when present.
- Detail URL pattern, verified from search results 2026-12-08:
  /viec-lam/<slug>-<digits>.html, e.g.
  /viec-lam/lap-trinh-vien-phan-mem-nhan-su-29958505802.html
- Origin was down while this adapter was written (Cloudflare 502 on the
  listing at 11:30, 524 on /viec-lam.html at 11:32), so the Step 4 live
  run could not be completed yet; see the vn-source2 report.
- No keyword search URL was verified, so fetch() uses fixed IT listing
  pages (config listings overrides the default) instead of inventing one.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any

from radar.connectors.base import Connector
from radar.connectors.registry import register

BASE_URL = 'https://jobsgo.vn'
DEFAULT_LISTINGS = (
    '/viec-lam-lap-trinh-phat-trien-phan-mem.html',
    '/viec-lam-lap-trinh-vien.html',
)
_JOB_URL_RE = re.compile(r'/viec-lam/([a-z0-9][a-z0-9-]*-[0-9]+)[.]html')
_LD_JSON_RE = re.compile(r'<script type=.application/ld.json.>(.*?)</script>', re.S)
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


def _slug_from_url(url: str) -> str:
    path = url.split('?')[0].rstrip('/')
    match = _JOB_URL_RE.search(path)
    return match.group(1) if match else ''


def _listing_urls(body: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for block in _json_ld_blocks(body):
        if block.get('@type') != 'ItemList':
            continue
        for item in block.get('itemListElement') or []:
            url = item.get('url') if isinstance(item, dict) else None
            if isinstance(url, str) and url.startswith(BASE_URL + '/viec-lam/'):
                slug = _slug_from_url(url)
                if slug and slug not in seen:
                    seen.add(slug)
                    urls.append(BASE_URL + '/viec-lam/' + slug + '.html')
    if urls:
        return urls
    for match in _JOB_URL_RE.finditer(body):
        slug = match.group(1)
        if slug not in seen:
            seen.add(slug)
            urls.append(BASE_URL + '/viec-lam/' + slug + '.html')
    return urls


def _job_posting(body: str) -> dict:
    for block in _json_ld_blocks(body):
        if block.get('@type') == 'JobPosting':
            return block
    return {}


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
        for key in ('minValue', 'maxValue'):
            inner = value.get(key)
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
    raw_value = base.get('value')
    if isinstance(raw_value, str):
        lowered = raw_value.lower()
        if 'trieu' in lowered or 'tri' in lowered and 'u' in lowered:
            numbers = [n * 1000000 if n < 10000 else n for n in numbers]
    currency = base.get('currency')
    currency = str(currency).strip().upper() if currency else None
    if len(numbers) >= 2:
        return min(numbers), max(numbers), currency
    return numbers[0], numbers[0], currency


def _humanize_slug(slug: str) -> str:
    core = re.sub(r'-[0-9]+$', '', slug)
    return core.replace('-', ' ').strip().title()


def _remote(job: dict) -> bool:
    text = (_clean(job.get('employmentType')) + ' ' + _clean(job.get('description'))).lower()
    return 'remote' in text or 'tu xa' in text


@register
class JobsGoConnector(Connector):
    kind = 'jobsgo'
    description = 'JobsGo job board; config {listings, max_details, category}.'

    def fetch(self, config: dict, http) -> list[dict]:
        listings = config.get('listings') or DEFAULT_LISTINGS
        listings = [str(p).strip() for p in listings if str(p).strip()]
        max_details = int(config.get('max_details') or 40)
        raws: list[dict] = []
        seen: set[str] = set()
        for listing in listings:
            url = listing if listing.startswith('http') else BASE_URL + listing
            status, body = http.get(url)
            if status != 200:
                raise RuntimeError('JobsGo fetch failed: HTTP ' + str(status) + ' for ' + url)
            for job_url in _listing_urls(body):
                slug = _slug_from_url(job_url)
                if not slug or slug in seen:
                    continue
                seen.add(slug)
                raws.append({'slug': slug, 'url': job_url, 'listing': listing, 'position': len(raws) + 1})
        count = 0
        for raw in raws:
            if count >= max_details:
                break
            status, body = http.get(raw['url'])
            if status != 200:
                raise RuntimeError('JobsGo fetch failed: HTTP ' + str(status) + ' for ' + raw['url'])
            job = _job_posting(body)
            raw['job'] = job
            raw['has_json_ld'] = bool(job)
            count += 1
        return raws

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        job = raw.get('job') or {}
        slug = raw.get('slug') or _slug_from_url(raw.get('url') or '')
        url = raw.get('url') or (BASE_URL + '/viec-lam/' + slug + '.html' if slug else '')
        org = job.get('hiringOrganization') or {}
        org_name = _clean(org.get('name')) if isinstance(org, dict) else ''
        budget_min, budget_max, currency = _salary(job)
        return {
            'source': 'jobsgo',
            'external_id': 'jobsgo-' + slug if slug else url,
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
            'deadline': job.get('validThrough') or None,
            'eligibility': None,
            'location': _location(job),
            'remote': _remote(job),
            'category': config.get('category') or 'job',
            'published_at': job.get('datePosted') or None,
            'extraction_confidence': 0.85 if raw.get('has_json_ld') else 0.7,
            'raw_evidence': {'url': url, 'listing': raw.get('listing'), 'position': raw.get('position')},
        }
