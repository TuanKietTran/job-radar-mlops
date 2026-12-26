'''GitHub search-issues adapter for open bounty issues.'''
from __future__ import annotations

import html
import json
import os
import re
from typing import Any
from urllib.parse import quote_plus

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


_BUDGET_WORDS = ('bounty', 'budget', 'reward', 'prize', 'paid', 'price', 'payment')


def _is_budget_label(name: str) -> bool:
    text = name.lower()
    if any(sym in name for sym in _SYMBOLS):
        return True
    if any(code in text.upper() for code in _CODES):
        return True
    return any(word in text for word in _BUDGET_WORDS)


_ISSUE_URL = re.compile(r'https://github\.com/([^/]+)/([^/]+)/issues/(\d+)')


def _external_id(raw: dict) -> str:
    url = raw.get('html_url') or ''
    match = _ISSUE_URL.match(url)
    if match:
        owner, repo, number = match.groups()
        return 'github:' + owner + '/' + repo + '#' + number
    if raw.get('id') is not None:
        return 'github:id:' + str(raw.get('id'))
    return url


def _owner_from_urls(raw: dict) -> str | None:
    html_url = raw.get('html_url') or ''
    parts = html_url.split('/')
    if len(parts) >= 4 and parts[2] == 'github.com':
        return parts[3] or None
    repo_url = raw.get('repository_url') or ''
    if '/repos/' in repo_url:
        tail = repo_url.split('/repos/', 1)[1]
        return tail.split('/')[0] or None
    return None


def _repo_key(raw: dict) -> str | None:
    url = raw.get('html_url') or ''
    match = _ISSUE_URL.match(url)
    if match:
        return match.group(1) + '/' + match.group(2)
    repo_url = raw.get('repository_url') or ''
    if '/repos/' in repo_url:
        tail = repo_url.split('/repos/', 1)[1]
        parts = tail.split('/')
        if len(parts) >= 2:
            return parts[0] + '/' + parts[1]
    return None


_BUDGET_CONTEXT = re.compile(r'(?:/bounty|bounty|algora(?:\s+reward)?|reward|prize)\s*:?\s*(?:is\s+|of\s+|for\s+)?((?:[$€£]\s*\d[\d,]*\.?\d*\s*k?\s*(?:USD|EUR|GBP|VND)?|\d[\d,]*\.?\d*\s*k?\s*(?:USD|EUR|GBP|VND))(?:\s*(?:-|to)\s*[$€£]?\s*\d[\d,]*\.?\d*\s*k?\s*(?:USD|EUR|GBP|VND)?)?)', re.IGNORECASE)
_BUDGET_CONTEXT_REV = re.compile(r'([$€£]\s*\d[\d,]*\.?\d*\s*k?\s*(?:USD|EUR|GBP|VND)?)\s*(?:bounty|reward|prize)', re.IGNORECASE)


def _parse_body_budget(body: str) -> tuple[float | None, float | None, str | None]:
    match = _BUDGET_CONTEXT.search(body)
    if match:
        return _parse_budget(match.group(1))
    match = _BUDGET_CONTEXT_REV.search(body)
    if match:
        return _parse_budget(match.group(1))
    return (None, None, None)


_Q = chr(34)
_DEFAULT_QUERIES = [
    'label:' + _Q + '' + chr(0x1F48E) + ' Bounty' + _Q + ' state:open is:issue',
    'label:bounty state:open is:issue',
    'label:' + _Q + 'Bounty' + _Q + ' state:open is:issue',
    _Q + 'bounty' + _Q + ' in:title state:open is:issue',
    'label:' + _Q + '$' + _Q + ' state:open is:issue',
]


def _queries_for(config: dict) -> list[str]:
    raw = config.get('queries')
    if isinstance(raw, (list, tuple)):
        queries = [str(q).strip() for q in raw if str(q).strip()]
        if queries:
            return queries
    if config.get('query'):
        return [str(config.get('query'))]
    return list(_DEFAULT_QUERIES)


def _template_key(title):
    text = str(title or '').lower()
    parts = text.split('`')
    text = ' '.join(parts[::2])
    chars = []
    for ch in text:
        if ch.isalnum() or ch == ' ':
            chars.append('#' if ch.isdigit() else ch)
        else:
            chars.append(' ')
    return ' '.join(''.join(chars).split())


def _junk_ids(items):
    groups = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _clean(item.get('title'))
        if len(title) < 20:
            continue
        key = _template_key(title)
        if not key:
            continue
        repo = _repo_key(item) or ''
        author = (item.get('user') or {}).get('login') or ''
        if not repo and not author:
            continue
        for gkey in {(repo, author, key), (repo, author, key[:40])}:
            groups.setdefault(gkey, []).append(item)
    junk = set()
    for members in groups.values():
        if len(members) >= 2:
            for item in members[1:]:
                junk.add(id(item))
    return junk


def _is_junk(item, junk):
    title = _clean(item.get('title'))
    body = _clean(item.get('body'))
    words = title.lower().split()
    if len(words) >= 6 and words[:4] == ['we', 'want', 'to', 'make'] and words[4].startswith('1') and '000' in words[4] and 'by' in words[5:8] and len(body) < 200:
        return True
    return id(item) in junk


@register
class GithubBountiesConnector(Connector):
    kind = 'github_bounties'
    description = 'GitHub search issues API for open bounty issues; config {query, per_page, token?, max_per_repo? (default 3)}. Token optional: config token/github_token or GITHUB_TOKEN env; unauthenticated search 10 req/min, authenticated 30 req/min.'
    last_skipped = 0
    last_junk: list[str] = []

    def fetch(self, config: dict, http) -> list[dict]:
        queries = _queries_for(config)
        try:
            pages = int(config.get('pages', 1))
        except (TypeError, ValueError):
            pages = 1
        pages = max(1, min(3, pages))
        self.last_skipped = 0
        self.last_junk = []
        all_items: list[dict] = []
        try:
            max_per_repo = int(config.get('max_per_repo', 3))
        except (TypeError, ValueError):
            max_per_repo = 3
        max_per_repo = max(1, max_per_repo)
        try:
            per_page = int(config.get('per_page', 30))
        except (TypeError, ValueError):
            per_page = 30
        per_page = max(1, min(100, per_page))
        token = config.get('token') or config.get('github_token') or os.environ.get('GITHUB_TOKEN')
        headers = {'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'}
        if token:
            headers['Authorization'] = 'Bearer ' + str(token).strip()
        limit = 8 if not token else len(queries) * pages
        sent = 0
        stopped = False
        for query in queries:
            if stopped:
                break
            for page in range(1, pages + 1):
                if sent >= limit:
                    stopped = True
                    break
                url = 'https://api.github.com/search/issues?q=' + quote_plus(query, safe=':') + '&sort=updated&order=desc&per_page=' + str(per_page) + '&page=' + str(page)
                status, body = http.get(url, headers=headers)
                sent += 1
                if status in (403, 429):
                    stopped = True
                    break
                if status == 0:
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: transport error fetching GitHub search API')
                if status != 200:
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: GitHub API returned HTTP ' + str(status))
                if not body:
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: GitHub API returned an empty body')
                try:
                    payload = json.loads(body)
                except ValueError:
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: GitHub API returned invalid JSON') from None
                if not isinstance(payload, dict):
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: GitHub API returned a non-object payload')
                items = payload.get('items', [])
                if not isinstance(items, list):
                    if all_items:
                        stopped = True
                        break
                    raise RuntimeError('github_bounties: GitHub API payload has no items list')
                all_items.extend([i for i in items if isinstance(i, dict)])
        seen: set[str] = set()
        unique: list[dict] = []
        for item in all_items:
            if not isinstance(item, dict):
                continue
            url = item.get('html_url') or ''
            if url:
                if url in seen:
                    self.last_skipped += 1
                    continue
                seen.add(url)
            unique.append(item)
        self.last_junk = []
        if config.get('junk_filter', True) is not False:
            junk = _junk_ids(unique)
            filtered: list[dict] = []
            for item in unique:
                if _is_junk(item, junk):
                    self.last_skipped += 1
                    self.last_junk.append(_clean(item.get('title')))
                    continue
                filtered.append(item)
            unique = filtered
        kept: list[dict] = []
        counts: dict[str, int] = {}
        for item in unique:
            key = _repo_key(item)
            if key is not None and counts.get(key, 0) >= max_per_repo:
                self.last_skipped += 1
                continue
            if key is not None:
                counts[key] = counts.get(key, 0) + 1
            kept.append(item)
        return kept

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        body = _clean(raw.get('body'))
        labels = raw.get('labels') or []
        label_names = [l.get('name') for l in labels if isinstance(l, dict) and l.get('name')]
        budget_min = budget_max = currency = None
        budget_labels: set[str] = set()
        for name in label_names:
            if not _is_budget_label(name):
                continue
            lo, hi, cur = _parse_budget(name)
            if lo is not None or hi is not None:
                budget_min, budget_max, currency = lo, hi, cur
                budget_labels.add(name)
                break
        # Body budget only from explicit money context (e.g. bounty: $500,
        # /bounty $500, Algora reward $500). Unrelated amounts stay None.
        if budget_min is None:
            lo, hi, cur = _parse_body_budget(body)
            if lo is not None or hi is not None:
                budget_min, budget_max, currency = lo, hi, cur
        skills = [n.lower() for n in label_names if n not in budget_labels and n.lower() != 'bounty']
        url = raw.get('html_url') or ''
        return {
            'source': 'github_bounties',
            'external_id': _external_id(raw),
            'canonical_url': url,
            'title': _clean(raw.get('title')),
            'description': body,
            'organization': _owner_from_urls(raw),
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': skills,
            'deadline': None,
            'eligibility': None,
            'location': None,
            'remote': False,
            'category': 'bounty',
            'published_at': raw.get('created_at'),
            'extraction_confidence': 0.7 if budget_min is not None else 0.6,
            'raw_evidence': raw,
        }
