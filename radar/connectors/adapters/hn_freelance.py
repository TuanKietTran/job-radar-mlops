'''Hacker News freelance adapter via the Algolia HN Search API.

Live verification 2026-12-08:
- Algolia search_by_date, Freelancer query: 200, nbHits 378; latest is
  Ask HN: Freelancer? Seeking freelancer? (December 2026), id 50716611, author jon_north.
- Algolia search_by_date, Who is hiring query: 200, nbHits 1979; latest canonical is
  Ask HN: Who is hiring? (December 2026), id 50716606, author whoishiring.
- Canonical authors: freelancer whoishiring to Oct 2025, jon_north Apr-Dec 2026; hiring whoishiring. Fake copies (e.g. jbeard4 Sep 2026) excluded by author allowlist.
- Algolia items 50716611: 200, 18 top-level comments, real SEEKING WORK posts.
- news.ycombinator.com/robots.txt: 200, allows item pages, Crawl-delay 30.
- hn.algolia.com/robots.txt: 404, no disallow.
- hn.algolia.com/api docs: no auth, rate limit 10000 requests per hour per IP.
- Attribution: each record links to its original HN comment; Hacker News is the source.
Read-only: no posting, no login, no scraping of news.ycombinator.com pages.
'''
from __future__ import annotations

import html
import json
import re
from typing import Any
from urllib.parse import quote_plus

from radar.connectors.base import Connector
from radar.connectors.registry import register

_API = 'https://hn.algolia.com/api/v1'
_THREADS = {
    'freelancer': ('Freelancer? Seeking freelancer?', 'Ask HN: Freelancer? Seeking freelancer? ('),
    'hiring': ('Who is hiring?', 'Ask HN: Who is hiring? ('),
}
_CANONICAL_AUTHORS = {
    'freelancer': {'whoishiring', 'jon_north'},
    'hiring': {'whoishiring'},
}
_BUDGET = re.compile(r'budget\s*(?::|is|of|-|–|—)?\s*(?:up\s+to\s+|around\s+|approx\.?\s+|about\s+)?\$([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k|K)?(?:\s*[-–—]\s*\$?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k|K)?)?', re.IGNORECASE)


def _amount(value, suffix):
    try:
        amount = float(value.replace(',', ''))
    except (TypeError, ValueError):
        return None
    if suffix:
        amount = amount * 1000.0
    return amount


def _is_seeking_freelancer(text):
    return _clean(text).lower().startswith('seeking freelancer')


def _expand_anchors(text):
    src = str(text or '')
    low = src.lower()
    parts = []
    links = []
    pos = 0
    while True:
        start = low.find('<a ', pos)
        if start < 0:
            break
        href_at = low.find('href=', start)
        if href_at < 0:
            break
        end_tag = src.find('>', href_at)
        if end_tag < 0:
            break
        if href_at > end_tag:
            pos = end_tag + 1
            continue
        q_at = href_at + 5
        while q_at < end_tag and src[q_at] == ' ':
            q_at = q_at + 1
        quote = src[q_at] if q_at < end_tag else ''
        if quote != chr(34) and quote != chr(39):
            pos = end_tag + 1
            continue
        close_q = src.find(quote, q_at + 1)
        if close_q < 0 or close_q > end_tag:
            pos = end_tag + 1
            continue
        url = html.unescape(src[q_at + 1:close_q])
        close_a = low.find('</a>', end_tag)
        if close_a < 0:
            pos = end_tag + 1
            continue
        parts.append(src[pos:start])
        parts.append(url)
        if url:
            links.append(url)
        pos = close_a + 4
    parts.append(src[pos:])
    return ''.join(parts), links


def _clean(text: Any) -> str:
    if text is None:
        return ''
    expanded, _links = _expand_anchors(text)
    stripped = re.sub('<[^>]+>', ' ', expanded)
    return ' '.join(html.unescape(stripped).split())


def _parse_budget(body: str) -> tuple:
    match = _BUDGET.search(body)
    if match is None:
        return (None, None, None)
    low = _amount(match.group(1), match.group(2))
    if low is None:
        return (None, None, None)
    high = _amount(match.group(3), match.group(4)) if match.group(3) else low
    if high is None:
        return (None, None, None)
    return (min(low, high), max(low, high), 'USD')


def _parse_location(body: str) -> str | None:
    idx = body.find('Location:')
    if idx < 0:
        return None
    rest = body[idx + 9:]
    for marker in ('Remote:', 'Email:', 'Contact:', 'Website:', 'Portfolio:'):
        cut = rest.find(marker)
        if cut >= 0:
            rest = rest[:cut]
    location = rest.strip()[:80].strip(', ')
    return location or None


def _tokens(text):
    cleaned = text.lower()
    for ch in '.,()/-_:;':
        cleaned = cleaned.replace(ch, ' ')
    return set(cleaned.split())


def _strip_lead(segment):
    text = segment.strip()
    while text and not (text[0].isalnum() or text[0] in '&$' + chr(8364) + chr(163)):
        text = text[1:].lstrip()
    return text


def _first_line(text):
    raw = str(text or '')
    for chunk in raw.split('</p>'):
        for part in chunk.splitlines():
            line = _clean(part)
            if line:
                return line
    return ''


def _is_role(segment):
    roles = frozenset(('engineer', 'engineers', 'developer', 'developers', 'designer', 'designers', 'manager', 'managers', 'analyst', 'analysts', 'scientist', 'scientists', 'lead', 'senior', 'junior', 'staff', 'principal', 'architect', 'architects', 'qa', 'devops', 'product', 'data', 'ml', 'ai', 'fullstack', 'frontend', 'backend', 'intern', 'interns', 'internship', 'founder', 'cto', 'ceo', 'researcher', 'researchers', 'writer', 'writers', 'support', 'sales', 'marketing', 'operations', 'role', 'roles', 'specialist', 'specialists', 'consultant', 'consultants', 'technician', 'technicians', 'nurse', 'nurses', 'teacher', 'teachers', 'swe', 'sde', 'pm'))
    return bool(_tokens(segment) & roles)


def _employment(segment):
    low = segment.lower()
    if 'full-time' in low or 'full time' in low:
        return 'full-time'
    if 'part-time' in low or 'part time' in low:
        return 'part-time'
    if 'contract' in low:
        return 'contract'
    tokens = _tokens(segment)
    if 'intern' in tokens or 'internship' in tokens or 'interns' in tokens:
        return 'intern'
    return None


def _is_money(segment):
    if '$' in segment:
        return True
    if chr(8364) in segment:
        return True
    if chr(163) in segment:
        return True
    upper = segment.upper()
    for code in ('USD', 'EUR', 'GBP', 'VND'):
        if code in upper:
            return True
    return False


_SYMBOLS = {'$': 'USD', chr(8364): 'EUR', chr(163): 'GBP'}
_CODES = ('USD', 'EUR', 'GBP', 'VND')


def _parse_header_budget(text):
    if not text:
        return (None, None, None)
    text = text[:120]
    if not _is_money(text):
        return (None, None, None)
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
    amounts = []
    prev_has_k = False
    last_end = 0
    i = 0
    n = len(text)
    while i < n and len(amounts) < 2:
        if not text[i].isdigit():
            i = i + 1
            continue
        j = i
        while j < n and (text[j].isdigit() or text[j] == '.' or text[j] == ','):
            j = j + 1
        raw = text[i:j].replace(',', '')
        try:
            amt = float(raw)
        except ValueError:
            i = j
            continue
        back = i
        while back > 0 and text[back - 1] == ' ':
            back = back - 1
        prefix_sym = back > 0 and text[back - 1] in _SYMBOLS
        prefix_code = text[max(0, back - 3):back].upper() in _CODES
        fwd = j
        while fwd < n and text[fwd] == ' ':
            fwd = fwd + 1
        has_k = fwd < n and text[fwd].lower() == 'k' and (fwd + 1 >= n or not text[fwd + 1].isalpha())
        has_code = text[fwd:fwd + 3].upper() in _CODES
        suffix_mb = fwd < n and text[fwd].lower() in ('m', 'b') and (fwd + 1 >= n or not text[fwd + 1].isalpha())
        if suffix_mb or amt == 0:
            i = fwd + 1
            continue
        core = ''
        for ch in text[last_end:i]:
            if ch not in _SYMBOLS and ch != ' ':
                core = core + ch
        gap = text[last_end:i]
        is_range = bool(amounts) and (core in ('-', '–', '—', 'to') or ' - ' in gap or ' – ' in gap or ' — ' in gap or gap.strip().startswith(('-', '–', '—')) or '-$' in gap or ' to ' in gap.lower())
        sentence_before = '. ' in text[:i]
        plus_count = has_k and fwd + 1 < n and text[fwd + 1] == '+'
        anchored = prefix_sym or prefix_code or is_range or (not amounts and not sentence_before and not plus_count and (has_k or has_code))
        if not anchored:
            i = j
            continue
        if amounts and not is_range:
            i = j
            continue
        if has_k:
            amt = amt * 1000.0
        elif is_range and prev_has_k:
            amt = amt * 1000.0
        if is_range and has_k and amounts and amounts[0] < 1000:
            amounts[0] = amounts[0] * 1000.0
        amounts.append(amt)
        prev_has_k = has_k or (is_range and prev_has_k)
        last_end = fwd + 1 if has_k else j
        i = last_end
    if not amounts:
        return (None, None, None)
    if len(amounts) >= 2:
        return (min(amounts), max(amounts), currency)
    return (amounts[0], amounts[0], currency)


def _is_location(segment):
    low = segment.lower()
    if 'remote' in low or 'onsite' in low or 'on-site' in low or 'hybrid' in low or 'worldwide' in low:
        return True
    if ',' in segment:
        return True
    tokens = _tokens(segment)
    if len(tokens) == 0 or len(tokens) > 2:
        return False
    if tokens & {'visa', 'sponsorship', 'sponsored', 'only', 'preferred', 'required', 'must', 'experience', 'years', 'year'}:
        return False
    return segment.replace(',', '').replace(' ', '').replace('-', '').isalpha()


def _get_json(http: Any, url: str, label: str) -> dict:
    status, body = http.get(url)
    if status == 0:
        raise RuntimeError('hn_freelance: transport error fetching ' + label)
    if status in (403, 429):
        raise RuntimeError('hn_freelance: Algolia API refused request (HTTP ' + str(status) + '); rate-limited/blocked, do not retry immediately')
    if status != 200:
        raise RuntimeError('hn_freelance: Algolia API returned HTTP ' + str(status) + ' for ' + label)
    if not body:
        raise RuntimeError('hn_freelance: Algolia API returned an empty body for ' + label)
    try:
        payload = json.loads(body)
    except ValueError:
        raise RuntimeError('hn_freelance: Algolia API returned invalid JSON for ' + label)
    if not isinstance(payload, dict):
        raise RuntimeError('hn_freelance: Algolia API returned a non-object payload for ' + label)
    return payload


def _discover_thread(http: Any, kind: str, month: str | None) -> tuple:
    query, prefix = _THREADS[kind]
    url = _API + '/search_by_date?query=' + quote_plus(query) + '&tags=ask_hn&hitsPerPage=50'
    payload = _get_json(http, url, 'thread search ' + kind)
    for hit in payload.get('hits') or []:
        if hit.get('author') not in _CANONICAL_AUTHORS[kind]:
            continue
        title = str(hit.get('title') or '')
        if not title.startswith(prefix):
            continue
        if month and month not in title:
            continue
        if hit.get('objectID') is None:
            continue
        return (int(hit['objectID']), title, hit.get('created_at'))
    raise RuntimeError('hn_freelance: no monthly thread found for ' + kind)


@register
class HnFreelanceConnector(Connector):
    kind = 'hn_freelance'
    description = 'Hacker News Algolia API for monthly Freelancer and Who is hiring threads; config {threads, thread_ids, max_comments, month, category}. No auth; Algolia rate 10000 req/hour/IP.'

    def fetch(self, config: dict, http: Any) -> list[dict]:
        threads = config.get('threads') or ['freelancer', 'hiring']
        if isinstance(threads, str):
            threads = [t.strip() for t in threads.split(',') if t.strip()]
        try:
            max_comments = int(config.get('max_comments', 300))
        except (TypeError, ValueError):
            max_comments = 300
        max_comments = max(1, min(1000, max_comments))
        month = config.get('month')
        thread_ids = config.get('thread_ids') or config.get('thread_id')
        if thread_ids is not None and not isinstance(thread_ids, list):
            thread_ids = [thread_ids]
        records: list[dict] = []
        for pos, kind in enumerate(threads):
            if kind not in _THREADS:
                raise RuntimeError('hn_freelance: unknown thread ' + str(kind))
            if thread_ids is not None:
                try:
                    thread_id = int(thread_ids[pos])
                except (IndexError, TypeError, ValueError):
                    raise RuntimeError('hn_freelance: thread_ids does not cover thread ' + str(kind))
                thread_title = ''
                thread_created = None
            else:
                thread_id, thread_title, thread_created = _discover_thread(http, kind, month)
            payload = _get_json(http, _API + '/items/' + str(thread_id), 'thread ' + str(thread_id))
            if not thread_title:
                thread_title = str(payload.get('title') or '')
                thread_created = payload.get('created_at')
            children = payload.get('children') or []
            taken = 0
            for child in children:
                if taken >= max_comments:
                    break
                if not isinstance(child, dict):
                    continue
                if child.get('parent_id') != thread_id:
                    continue
                if child.get('id') is None:
                    continue
                if not str(child.get('text') or '').strip():
                    continue
                if kind == 'freelancer' and not _is_seeking_freelancer(child.get('text')):
                    continue
                raw = dict(child)
                raw['_thread_id'] = thread_id
                raw['_thread_title'] = thread_title
                raw['_thread_kind'] = kind
                raw['_thread_created_at'] = thread_created
                records.append(raw)
                taken += 1
        if not records:
            return []
        return records

    def to_opportunity(self, raw: dict, config: dict) -> dict:
        comment_id = raw.get('id')
        if comment_id is None:
            raise ValueError('hn_freelance: raw record has no id')
        url = 'https://news.ycombinator.com/item?id=' + str(comment_id)
        body = _clean(raw.get('text'))
        _expanded, links = _expand_anchors(raw.get('text'))
        raw['links'] = links
        if not body:
            raise ValueError('hn_freelance: raw record has no text')
        title = body[:120]
        if len(body) > 120:
            cut = title.rfind(' ')
            if cut > 40:
                title = title[:cut]
        budget_min, budget_max, currency = _parse_budget(body)
        location = _parse_location(body)
        thread_kind = raw.get('_thread_kind') or 'freelancer'
        category = config.get('category') or ('freelance' if thread_kind == 'freelancer' else 'job')
        organization = None
        skills = []
        first = _first_line(raw.get('text'))
        if '|' in first:
            segments = [_strip_lead(s) for s in first.split('|')]
            segments = [s for s in segments if s]
            if len(segments) >= 2:
                seeking = segments[0].lower().startswith('seeking freelancer')
                if not seeking:
                    organization = segments[0][:80] or None
                role_idx = None
                for idx in range(1, len(segments)):
                    seg = segments[idx]
                    if _is_money(seg) or _employment(seg) is not None:
                        continue
                    if _is_role(seg):
                        role_idx = idx
                        break
                if role_idx is not None:
                    title = segments[role_idx]
                elif not _is_money(segments[1]) and _employment(segments[1]) is None and not _is_location(segments[1]):
                    title = segments[1]
                loc_parts = []
                for idx in range(1, len(segments)):
                    if idx == role_idx:
                        continue
                    seg = segments[idx]
                    if _is_money(seg) or _employment(seg) is not None:
                        continue
                    if _is_location(seg):
                        loc_parts.append(seg)
                if loc_parts:
                    location = ' | '.join(loc_parts)
                for seg in segments:
                    if _is_money(seg):
                        lo, hi, cur = _parse_header_budget(seg)
                        if lo is not None:
                            budget_min, budget_max, currency = lo, hi, cur
                            break
                for seg in segments:
                    emp = _employment(seg)
                    if emp is not None:
                        category = emp
                        break
        remote = 'remote' in body.lower()
        return {
            'external_id': 'hn:' + str(comment_id),
            'canonical_url': url,
            'title': title,
            'description': body,
            'organization': organization,
            'budget_min': budget_min,
            'budget_max': budget_max,
            'currency': currency,
            'requirements': [],
            'deliverables': [],
            'skills': skills,
            'deadline': None,
            'eligibility': None,
            'location': location,
            'remote': remote,
            'category': category,
            'published_at': raw.get('created_at'),
            'extraction_confidence': 0.75 if budget_min is not None or location else 0.6,
            'raw_evidence': raw,
        }
