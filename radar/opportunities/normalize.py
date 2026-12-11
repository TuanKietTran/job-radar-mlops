'''Normalize raw opportunity payloads to the canonical dict.'''

from __future__ import annotations

from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from radar.db import new_id, now
from .model import CANONICAL_FIELDS, STATUSES, fingerprint
from .skills import extract_skills

_DROP_PARAMS = frozenset(('ref', 'fbclid', 'gclid', 'msclkid'))

_CURRENCY_SYMBOLS = {'$': 'USD', '\u20ac': 'EUR', '\u00a3': 'GBP', '\u00a5': 'JPY'}

_CURRENCY_CODES = frozenset(
    ('USD', 'EUR', 'GBP', 'JPY', 'VND', 'INR', 'AUD', 'CAD', 'SGD', 'CHF', 'CNY', 'KRW')
)

_DATE_FORMATS = (
    '%Y-%m-%dT%H:%M:%S%z',
    '%Y-%m-%dT%H:%M:%S',
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%d',
    '%d/%m/%Y',
    '%d-%m-%Y',
    '%b %d, %Y',
    '%B %d, %Y',
    '%d %b %Y',
    '%d %B %Y',
)

_KEY_FIELDS = (
    'title',
    'organization',
    'description',
    'canonical_url',
    'budget_min',
    'deadline',
    'location',
    'skills',
)

_ISO_FORMAT = '%Y-%m-%dT%H:%M:%SZ'


def collapse_whitespace(text: str | None) -> str:
    return ' '.join(str(text or '').split())


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def get_text(self) -> str:
        return ' '.join(self.parts)


def strip_html(text: str | None) -> str:
    if not text:
        return ''
    parser = _TextExtractor()
    parser.feed(str(text))
    return collapse_whitespace(unescape(parser.get_text()))


def canonical_url(url: str | None) -> str | None:
    '''Lowercase scheme+host, drop fragment and tracking params, drop trailing slash.'''
    if not url:
        return None
    text = str(url).strip()
    if not text:
        return None
    parsed = urlsplit(text)
    host = (parsed.hostname or '').lower()
    if not host:
        return None
    scheme = (parsed.scheme or 'https').lower()
    try:
        port = parsed.port
    except ValueError:
        port = None
    netloc = host
    if port is not None and (scheme, port) not in (('http', 80), ('https', 443)):
        netloc = host + ':' + str(port)
    path = parsed.path.rstrip('/')
    kept = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=False)
        if key.lower() not in _DROP_PARAMS and not key.lower().startswith('utm_')
    ]
    kept.sort()
    query = urlencode(kept, doseq=True)
    return urlunsplit((scheme, netloc, path, query, ''))


def _to_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _amount_value(token: str, suffix: str) -> float | None:
    cleaned = token.replace(',', '').strip()
    if not cleaned:
        return None
    try:
        amount = float(cleaned)
    except ValueError:
        return None
    if suffix == 'k':
        amount *= 1000
    elif suffix == 'm':
        amount *= 1000000
    return amount


def _find_amounts(text: str) -> list[float]:
    amounts: list[float] = []
    i = 0
    while i < len(text):
        if text[i].isdigit():
            j = i
            while j < len(text) and (text[j].isdigit() or text[j] in ',.'):
                j += 1
            suffix = ''
            if j < len(text) and text[j] in 'kKmM':
                suffix = text[j].lower()
                j += 1
            token = text[i:j] if suffix == '' else text[i:j - 1]
            amount = _amount_value(token, suffix)
            if amount is not None:
                amounts.append(amount)
            i = j
        else:
            i += 1
    return amounts


def parse_budget(value) -> tuple[float | None, float | None, str | None]:
    '''Parse budgets like $5k-$10k, 5,000 USD, EUR 800/day, up to 2000.'''
    if value is None or isinstance(value, bool):
        return (None, None, None)
    if isinstance(value, (int, float)):
        return (float(value), float(value), None)
    if isinstance(value, dict):
        currency = value.get('currency')
        return (
            _to_float(value.get('budget_min')),
            _to_float(value.get('budget_max')),
            str(currency).strip().upper() if currency else None,
        )
    text = str(value).strip()
    if not text:
        return (None, None, None)
    currency = None
    for symbol, code in _CURRENCY_SYMBOLS.items():
        if symbol in text:
            currency = code
            break
    if currency is None:
        for token in text.upper().replace(',', ' ').split():
            if token in _CURRENCY_CODES:
                currency = token
                break
    amounts = _find_amounts(text)
    if not amounts:
        return (None, None, currency)
    lowered = text.lower()
    if 'up to' in lowered or 'maximum' in lowered or lowered.startswith('max '):
        return (None, amounts[-1], currency)
    if (
        lowered.startswith('from')
        or 'starting' in lowered
        or 'minimum' in lowered
        or 'at least' in lowered
        or text.endswith('+')
    ):
        return (amounts[0], None, currency)
    if len(amounts) >= 2:
        low, high = amounts[0], amounts[1]
        return (min(low, high), max(low, high), currency)
    return (amounts[0], amounts[0], currency)


def _format_utc(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime(_ISO_FORMAT)


def parse_date(value) -> str | None:
    '''Parse a date/datetime into an ISO-8601 UTC string, or None.'''
    if value is None:
        return None
    if isinstance(value, datetime):
        return _format_utc(value)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc).strftime(_ISO_FORMAT)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
        if seconds > 4102444800:
            seconds /= 1000
        if 0 <= seconds <= 4102444800:
            return _format_utc(datetime.fromtimestamp(seconds, tz=timezone.utc))
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit() and len(text) in (10, 13):
        seconds = int(text) / 1000 if len(text) == 13 else int(text)
        return _format_utc(datetime.fromtimestamp(seconds, tz=timezone.utc))
    iso_text = text[:-1] + '+00:00' if text.endswith('Z') else text
    try:
        return _format_utc(datetime.fromisoformat(iso_text))
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        if parsed is not None:
            return _format_utc(parsed)
    except (TypeError, ValueError, OverflowError):
        pass
    for fmt in _DATE_FORMATS:
        try:
            return _format_utc(datetime.strptime(text, fmt))
        except ValueError:
            continue
    return None


def _split_items(value, split_commas: bool = False, lower: bool = False) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        pieces: list[str] = []
        for line in value.splitlines():
            for chunk in line.split(';'):
                if split_commas:
                    pieces.extend(chunk.split(','))
                else:
                    pieces.append(chunk)
        raw_items = pieces
    elif isinstance(value, (list, tuple)):
        raw_items = [str(item) for item in value]
    else:
        raw_items = [str(value)]
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        text = collapse_whitespace(strip_html(item))
        if lower:
            text = text.lower()
        if not text or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
    return cleaned


def normalize(raw: dict, source: str) -> dict:
    '''Build a canonical opportunity dict from a raw payload. Raw kept in raw_evidence.'''
    if not isinstance(raw, dict):
        raise TypeError('raw must be a dict')
    stamp = now()
    title = collapse_whitespace(strip_html(raw.get('title') or raw.get('position') or raw.get('job_title') or ''))
    organization = collapse_whitespace(
        strip_html(raw.get('organization') or raw.get('company') or raw.get('company_name') or raw.get('employer') or '')
    )
    description = collapse_whitespace(strip_html(raw.get('description') or raw.get('summary') or ''))
    url = canonical_url(raw.get('canonical_url') or raw.get('url') or raw.get('link') or raw.get('source_url') or '')
    fp = fingerprint(title, organization)
    external = raw.get('external_id') or raw.get('id') or raw.get('code') or raw.get('job_id')
    external_id = str(external).strip() if external is not None else fp
    budget_min: float | None = None
    budget_max: float | None = None
    currency: str | None = None
    budget_text = raw.get('budget') or raw.get('salary') or raw.get('pay') or raw.get('salary_text')
    if budget_text is not None:
        budget_min, budget_max, currency = parse_budget(budget_text)
    if raw.get('budget_min') is not None:
        budget_min = _to_float(raw.get('budget_min'))
    if raw.get('budget_max') is not None:
        budget_max = _to_float(raw.get('budget_max'))
    if raw.get('currency'):
        currency = str(raw.get('currency')).strip().upper() or currency
    location = collapse_whitespace(raw.get('location') or raw.get('city') or raw.get('place') or '')
    remote_raw = raw.get('remote')
    if isinstance(remote_raw, bool):
        remote = remote_raw
    elif isinstance(remote_raw, str):
        remote = remote_raw.strip().lower() in ('true', 'yes', '1', 'remote')
    elif remote_raw is not None:
        remote = bool(remote_raw)
    else:
        remote = 'remote' in location.lower() or 'remote' in str(raw.get('work_mode') or '').lower()
    category = collapse_whitespace(raw.get('category') or raw.get('field') or raw.get('sector') or '').lower()
    status = raw.get('status') if raw.get('status') in STATUSES else 'new'
    skills = _split_items(raw.get('skills') or raw.get('skill_set') or raw.get('tags'), split_commas=True, lower=True)
    if not skills:
        skills = extract_skills(title, description)
    requirements = _split_items(raw.get('requirements'))
    deliverables = _split_items(raw.get('deliverables'))
    opp = {
        'id': raw.get('id') if isinstance(raw.get('id'), str) and raw.get('id').startswith('opp_') else new_id('opp'),
        'source': source,
        'external_id': external_id,
        'canonical_url': url,
        'title': title,
        'description': description,
        'organization': organization,
        'budget_min': budget_min,
        'budget_max': budget_max,
        'currency': currency,
        'requirements': requirements,
        'deliverables': deliverables,
        'skills': skills,
        'deadline': parse_date(raw.get('deadline') or raw.get('apply_before')),
        'eligibility': collapse_whitespace(raw.get('eligibility') or '') or None,
        'location': location or None,
        'remote': remote,
        'category': category or None,
        'published_at': parse_date(raw.get('published_at') or raw.get('posted_date') or raw.get('date_posted') or raw.get('posted')),
        'discovered_at': parse_date(raw.get('discovered_at')) or stamp,
        'extraction_confidence': 0.0,
        'raw_evidence': raw,
        'fingerprint': fp,
        'duplicate_of': raw.get('duplicate_of') or None,
        'status': status,
        'updated_at': stamp,
    }
    present = 0
    for field in _KEY_FIELDS:
        value = opp[field]
        if isinstance(value, list):
            if value:
                present += 1
        elif value is not None and value != '':
            present += 1
    opp['extraction_confidence'] = round(present / len(_KEY_FIELDS), 4)
    return {field: opp[field] for field in CANONICAL_FIELDS}
