'''TopDev (topdev.vn) Vietnamese IT job board adapter.

Robots/terms checked 2026-12-08:
- https://topdev.vn/robots.txt (200 via curl with a browser UA; the
  LiveHttp/httpx fetch and web_fetch both reset, see below):
  User-agent: * Allow: /; Disallow: /job-seeker/login,
  /employers/search, /partners/, /job/getApply, /affiliate/,
  /challenge/, /topdemy/, /socket.io, /td/v2/promotions,
  /td/v2/users, /td/v2/activities/tracking,
  /td/v2/users/me/progress, /blog/wp-admin, /oauth2.
  User-agent: Yeti Disallow: /. Adsbot-Google and Googlebot-Mobile
  Allow: /. Sitemap: https://topdev.vn/sitemap.xml.
  Job list pages (/viec-lam-it/...) are not disallowed for *.
- https://api.topdev.vn/robots.txt (200 via LiveHttp):
  User-agent: * Disallow: / (Googlebot Allow: /*, with the same
  /td/v2/... disallows). The public API host is therefore not used.
- https://topdev.vn/term-of-services: could not be read on
  2026-12-08 (web_fetch ECONNRESET; curl TLS unexpected-EOF).
  No terms clause forbidding automated retrieval for personal use
  was found, because the page was never retrieved; this is
  recorded, not assumed.
- LiveHttp note: in this environment httpx (ProjectRadar UA) gets
  its connection reset by topdev.vn, so _robots_parser returns
  None and LiveHttp returns synthetic 403 for topdev.vn URLs,
  while curl with a browser UA got robots.txt 200. fetch()
  therefore raises RuntimeError naming the URL when the http
  object cannot fetch it, per the non-200 rule below.

Data path: the job list page https://topdev.vn/viec-lam-it/<kw>-kt
(Next.js; jobs are taken from its embedded __NEXT_DATA__ JSON,
JSON-LD JobPosting blocks, or, as a last resort, job links in
the HTML). No api.topdev.vn call is made. One GET per keyword.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote, urljoin

from radar.connectors.base import Connector
from radar.connectors.registry import register

BASE = 'https://topdev.vn'

_JOB_KEYS = ('title', 'job_title', 'jobTitle', 'name')
_ORG_KEYS = ('company', 'company_name', 'companyName', 'employer', 'organization')
_ID_KEYS = ('id', 'job_id', 'jobId', 'slug')
_URL_KEYS = ('url', 'job_url', 'jobUrl', 'link', 'alias', 'slug')
_DESC_KEYS = ('description', 'job_description', 'jobDescription', 'summary')
_LOC_KEYS = ('location', 'address', 'city', 'job_location', 'jobLocation')
_SKILL_KEYS = ('skills', 'skill', 'tags', 'technologies', 'tech_stack')
_DATE_KEYS = ('published_at', 'date_posted', 'datePosted', 'created_at', 'createdAt', 'posted_date')
_DEADLINE_KEYS = ('deadline', 'valid_through', 'validThrough', 'expired_date', 'expiredDate', 'expiry_date')
_SALARY_KEYS = ('salary', 'salary_text', 'salaryText', 'base_salary', 'baseSalary')


def _clean(text: Any) -> str:
    if text is None:
        return ''
    text = re.sub(r'<[^>]+>', ' ', str(text))
    return ' '.join(html.unescape(text).split())


def _first(mapping: dict, keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value not in (None, '', [], {}):
            return value
    return None


def _slug(keyword: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', str(keyword).strip().lower()).strip('-')
    return slug or 'devops'


def _salary(text: Any) -> tuple[float | None, float | None, str | None]:
    raw = _clean(text)
    if not raw or raw.lower() in ('thoa thuan', 'negotiable', 'thỏa thuận'):
        return None, None, None
    currency = None
    if '$' in raw or 'usd' in raw.lower():
        currency = 'USD'
    elif 'vnd' in raw.lower() or 'đ' in raw or 'dong' in raw.lower():
        currency = 'VND'
    nums = [float(n.replace(',', '')) for n in re.findall(r'\d[\d,]*\.?\d*', raw)]
    if not nums:
        return None, None, None
    if len(nums) >= 2:
        return min(nums), max(nums), currency
    return nums[0], nums[0], currency


def _looks_like_job(item: dict) -> bool:
    title = _clean(_first(item, _JOB_KEYS))
    if not title or len(title) < 3 or len(title) > 200:
        return False
    if _first(item, _ORG_KEYS) is None and _first(item, _URL_KEYS) is None:
        return False
    return True


def _walk(node: Any, out: list[dict]) -> None:
    if isinstance(node, dict):
        if _looks_like_job(node):
            out.append(node)
        for value in node.values():
            _walk(value, out)
    elif isinstance(node, list):
        for value in node:
            _walk(value, out)


def _from_next_data(body: str) -> list[dict]:
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', body, re.S)
    if not match:
        return []
    try:
        payload = json.loads(match.group(1))
    except ValueError:
        return []
    found: list[dict] = []
    _walk(payload, found)
    return found


def _from_json_ld(body: str) -> list[dict]:
    found: list[dict] = []
    for match in re.finditer(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', body, re.S):
        try:
            payload = json.loads(match.group(1))
        except ValueError:
            continue
        _walk(payload, found)
    return found


def _from_links(body: str) -> list[dict]:
    seen: set[str] = set()
    found: list[dict] = []
    for href, title in re.findall(r'href="(/viec-lam-it/[^"]+)"[^>]*>(.*?)<', body, re.S):
        if href in seen or '/viec-lam-it/' not in href:
            continue
        text = _clean(title)
        if len(text) < 3:
            continue
        seen.add(href)
        found.append({'title': text, 'url': href, 'slug': href.rsplit('/', 1)[-1]})
    return found


def _parse_list_page(body: str) -> list[dict]:
    for parser in (_from_next_data, _from_json_ld):
        found = parser(body)
        if found:
            return found
    return _from_links(body)


@register
class TopDevConnector(Connector):
    kind = 'topdev'
    description = 'TopDev job list pages; config {keywords, max_per_keyword, category}.'

    def fetch(self, config: dict, http) -> list[dict]:
        keywords = config.get('keywords') or ['devops', 'python', 'backend', 'cloud']
        if isinstance(keywords, str):
            keywords = [keywords]
        try:
            limit = int(config.get('max_per_keyword', 50))
        except (TypeError, ValueError):
            limit = 50
        raws: list[dict] = []
        seen: set[str] = set()
        for keyword in keywords:
            url = BASE + '/viec-lam-it/' + quote(_slug(keyword)) + '-kt'
            status, body = http.get(url)
            if status != 200:
                raise RuntimeError('TopDev fetch failed: HTTP ' + str(status) + ' for ' + url)
            if not body:
                raise RuntimeError('TopDev fetch failed: empty body for ' + url)
            for item in _parse_list_page(body)[:limit]:
                job_id = _first(item, _ID_KEYS)
                key = str(job_id) if job_id is not None else _clean(_first(item, _URL_KEYS))
                if key in seen:
                    continue
                seen.add(key)
                raws.append(item)
        return raws

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        job_id = _first(raw, _ID_KEYS)
        href = _clean(_first(raw, _URL_KEYS))
        if href.startswith('http'):
            url = href
        elif href:
            url = urljoin(BASE + '/', href.lstrip('/'))
        elif job_id is not None:
            url = BASE + '/viec-lam-it/' + quote(str(job_id))
        else:
            url = BASE
        org = raw.get('hiringOrganization')
        if isinstance(org, dict):
            org_name = _clean(org.get('name'))
        else:
            org_name = _clean(_first(raw, _ORG_KEYS))
        loc = raw.get('jobLocation')
        if isinstance(loc, dict):
            addr = loc.get('address')
            location = _clean(addr.get('addressLocality') if isinstance(addr, dict) else addr)
        elif isinstance(loc, list) and loc:
            first = loc[0]
            location = _clean(first.get('addressLocality') if isinstance(first, dict) else first)
        else:
            location = _clean(_first(raw, _LOC_KEYS))
        skills_raw = _first(raw, _SKILL_KEYS)
        if isinstance(skills_raw, str):
            skills = [s.strip().lower() for s in re.split(r'[,;|]', skills_raw) if s.strip()]
        elif isinstance(skills_raw, list):
            skills = [str(s).strip().lower() for s in skills_raw if str(s).strip()]
        else:
            skills = []
        salary_raw = _first(raw, _SALARY_KEYS)
        if isinstance(salary_raw, dict):
            value = salary_raw.get('value')
            salary_raw = value.get('value') if isinstance(value, dict) else value
        budget_min, budget_max, currency = _salary(salary_raw)
        text = (location + ' ' + _clean(raw.get('work_mode')) + ' ' + _clean(raw.get('employmentType'))).lower()
        remote = 'remote' in text or 'từ xa' in text or 'tu xa' in text
        return {
            'source': 'topdev',
            'external_id': 'topdev-' + str(job_id) if job_id is not None else url,
            'canonical_url': url,
            'title': _clean(_first(raw, _JOB_KEYS)),
            'description': _clean(_first(raw, _DESC_KEYS)),
            'organization': org_name or None,
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': skills,
            'deadline': _first(raw, _DEADLINE_KEYS),
            'eligibility': None,
            'location': location or None,
            'remote': remote,
            'category': config.get('category') or 'job',
            'published_at': _first(raw, _DATE_KEYS),
            'extraction_confidence': 0.8,
            'raw_evidence': raw,
        }
