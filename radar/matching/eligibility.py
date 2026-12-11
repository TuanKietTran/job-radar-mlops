'''Eligibility: can the owner, based in Vietnam, take this job?

Deterministic text rules only, no scoring and no guessing.
Remote OK jobs are remote with a location string; Himalayas jobs are
remote with locationRestrictions as the location. ITviec and
VietnamWorks jobs are Vietnam jobs by definition.
'''

from __future__ import annotations

import re
import unicodedata

VIETNAM_MARKERS = (
    'vietnam',
    'viet nam',
    'ho chi minh',
    'hcmc',
    'saigon',
    'hanoi',
    'ha noi',
    'da nang',
    'danang',
)

WORLDWIDE_MARKERS = (
    'worldwide',
    'anywhere',
    'global',
    'apac',
    'asia',
    'southeast asia',
    'south east asia',
    'asia pacific',
    'gmt+7',
    'utc+7',
    'gmt +7',
    'utc +7',
)

SPONSORSHIP_PHRASES = (
    'visa sponsorship',
    'we sponsor visas',
    'sponsor visas',
    'visa sponsored',
    'relocation support',
    'relocation assistance',
)

NEGATED_SPONSORSHIP_PHRASES = (
    'no visa sponsorship',
    'no sponsorship',
    'do not sponsor',
    'does not sponsor',
    'cannot sponsor',
    'unable to sponsor',
    'sponsorship not available',
    'we do not provide visa',
    'do not provide visa',
    'no visa support',
)

EXCLUSION_PHRASES = (
    'us only',
    'usa only',
    'u s only',
    'eu only',
    'europe only',
    'uk only',
    'north america',
    'latin america',
    'latam',
    'americas',
    'right to work in',
    'must be based in',
    'must reside in',
    'must live in',
    'based in the us',
    'based in the eu',
    'based in the uk',
    'based in europe',
    'based in canada',
    'based in north america',
)

PREFERRED_REGION_PHRASES = (
    'us based preferred',
    'usa based preferred',
    'u s based preferred',
    'us preferred',
    'usa preferred',
    'u s preferred',
    'eu based preferred',
    'eu preferred',
    'europe based preferred',
    'europe preferred',
    'uk based preferred',
    'uk preferred',
    'preferably in the us',
    'preferably in the usa',
    'preferably in the eu',
    'preferably in europe',
    'preferably in the uk',
    'us candidates preferred',
    'eu candidates preferred',
)

KNOWN_REGIONS = {
    'united states',
    'us',
    'usa',
    'canada',
    'united kingdom',
    'uk',
    'england',
    'europe',
    'eu',
    'germany',
    'france',
    'netherlands',
    'spain',
    'italy',
    'poland',
    'ireland',
    'switzerland',
    'australia',
    'new zealand',
    'japan',
    'south korea',
    'korea',
    'singapore',
    'india',
    'brazil',
    'mexico',
    'north america',
    'latin america',
    'latam',
    'americas',
    'middle east',
    'africa',
    'berlin',
    'london',
    'paris',
    'amsterdam',
    'sydney',
    'toronto',
    'new york',
    'san francisco',
    'los angeles',
}


def _norm(value: object) -> str:
    '''Lowercase, strip accents, and collapse punctuation to spaces.'''
    if value is None:
        return ''
    text = str(value).lower()
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    for char in '-_/;:()[]{}<>.':
        text = text.replace(char, ' ')
    return ' '.join(text.split())


def _contains(hay: str, phrase: str) -> bool:
    '''Word-boundary substring check on already normalised text.'''
    return (' ' + phrase + ' ') in (' ' + hay + ' ')


def _as_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [_norm(item) for item in value if str(item).strip()]
    text = _norm(value)
    return [text] if text else []


def _evidence(opp: dict) -> dict:
    raw = opp.get('raw_evidence')
    return raw if isinstance(raw, dict) else {}


def _haystack(opp: dict, raw: dict) -> str:
    parts = [
        _norm(opp.get('title')),
        _norm(opp.get('location')),
        _norm(opp.get('description')),
    ]
    for key in ('locationRestrictions', 'location', 'candidate_required_location', 'region'):
        parts.extend(_as_list(raw.get(key)))
    parts.append(_norm(raw.get('timezone')))
    return ' '.join(part for part in parts if part)


def _restrictions(opp: dict, raw: dict) -> list[str]:
    values: list[str] = []
    for key in ('locationRestrictions', 'candidate_required_location', 'region'):
        values.extend(_as_list(raw.get(key)))
    return values


def _sponsored(opp: dict, raw: dict, hay: str) -> bool:
    for value in (opp.get('visa_sponsorship'), raw.get('visa_sponsorship')):
        if value is True:
            return True
        if isinstance(value, str) and _norm(value) == 'true':
            return True
    return any(_contains(hay, phrase) for phrase in SPONSORSHIP_PHRASES)


def _location_scope(opp: dict, raw: dict) -> str:
    parts = [_norm(opp.get('location'))]
    for key in ('locationRestrictions', 'candidate_required_location', 'region'):
        parts.extend(_as_list(raw.get(key)))
    parts.append(_norm(raw.get('timezone')))
    return ' '.join(part for part in parts if part)


def _title_location_text(opp: dict) -> str:
    title = str(opp.get('title') or '')
    parens = re.findall(r'\(([^)]*)\)', title)
    return ' '.join(_norm(p) for p in parens if p.strip())


def _negated_sponsorship(hay: str) -> bool:
    return any(_contains(hay, phrase) for phrase in NEGATED_SPONSORSHIP_PHRASES)


def _region_preferred(hay: str) -> bool:
    return any(_contains(hay, phrase) for phrase in PREFERRED_REGION_PHRASES)


def _scope_excludes_vn(scope: str) -> bool:
    if not scope:
        return False
    if any(_contains(scope, marker) for marker in VIETNAM_MARKERS):
        return False
    if any(_contains(scope, marker) for marker in WORLDWIDE_MARKERS):
        return False
    if any(_contains(scope, token) for token in KNOWN_REGIONS):
        return True
    if _contains(scope, 'amer') or _contains(scope, 'emea'):
        return True
    return False


def _utc_range_excludes_vn(opp: dict) -> bool:
    text = ' '.join(str(opp.get(k) or '') for k in ('title', 'location', 'description')).lower()
    ranges = re.findall(r'(?:utc|gmt)\s*([+-]?\d+)\s*(?:to|-)\s*(?:utc|gmt)\s*([+-]?\d+)', text)
    if not ranges:
        return False
    for low, high in ranges:
        lo, hi = int(low), int(high)
        if lo > hi:
            lo, hi = hi, lo
        if lo <= 7 <= hi:
            return False
    return True


def eligible(opp: dict, profile: dict | None = None) -> tuple[bool, str]:
    profile = profile or {}
    country = _norm(profile.get('country') or profile.get('location'))
    if country == 'vn' or any(_contains(country, marker) for marker in VIETNAM_MARKERS):
        return _eligible_vietnam(opp)
    locations = _as_list(profile.get('locations'))
    location = _norm(opp.get('location'))
    if locations and location and not opp.get('remote'):
        if not any(_contains(location, area) or _contains(area, location) for area in locations):
            return False, 'On-site location is outside the profile locations.'
    return True, 'No configured location rule excludes this opportunity.'


def _eligible_vietnam(opp: dict) -> tuple[bool, str]:
    '''Return (True, reason) when the owner in Vietnam can take the job.'''
    if not isinstance(opp, dict):
        return (True, 'no location restriction stated.')
    raw = _evidence(opp)
    hay = _haystack(opp, raw)
    source = _norm(opp.get('source'))
    if source in ('itviec', 'vietnamworks'):
        return (True, 'source is a Vietnam job board.')
    if any(_contains(hay, marker) for marker in VIETNAM_MARKERS):
        return (True, 'job mentions Vietnam or a Vietnamese city.')
    if _contains(hay, 'security clearance') or _contains(hay, 'us citizens') or _contains(hay, 'u s citizens'):
        return (False, 'job requires US citizenship or security clearance.')
    scope = _location_scope(opp, raw)
    title_scope = _title_location_text(opp)
    remote = bool(opp.get('remote'))
    if remote and (_scope_excludes_vn(scope) or _scope_excludes_vn(title_scope)):
        return (False, 'job is restricted to a region that excludes Vietnam.')
    if _utc_range_excludes_vn(opp):
        return (False, 'job timezone range excludes Vietnam (UTC+7).')
    location = _norm(opp.get('location') or raw.get('location'))
    if _contains(hay, 'on site') or _contains(hay, 'onsite') or _contains(hay, 'hybrid') or _contains(hay, 'in office') or _contains(hay, 'office based'):
        if _negated_sponsorship(hay):
            return (False, 'on-site or hybrid job outside Vietnam without visa sponsorship.')
        if _sponsored(opp, raw, hay):
            return (True, 'visa sponsorship or relocation support is offered.')
        return (False, 'on-site or hybrid job outside Vietnam.')
    if _region_preferred(hay):
        if not any(_contains(s, marker) for s in (scope, title_scope) for marker in VIETNAM_MARKERS + WORLDWIDE_MARKERS):
            return (False, 'job prefers candidates in a region that excludes Vietnam.')
    if _negated_sponsorship(hay):
        sponsored = False
    else:
        sponsored = _sponsored(opp, raw, hay)
    if sponsored:
        return (True, 'visa sponsorship or relocation support is offered.')
    if any(_contains(scope, marker) for marker in WORLDWIDE_MARKERS) or any(_contains(title_scope, marker) for marker in WORLDWIDE_MARKERS):
        return (True, 'job is open worldwide or across Asia and APAC.')
    location = _norm(opp.get('location') or raw.get('location'))
    restrictions = _restrictions(opp, raw)
    remote = bool(opp.get('remote'))
    if remote and not location and not restrictions:
        return (True, 'remote job with no location stated.')
    for phrase in EXCLUSION_PHRASES:
        if _contains(hay, phrase):
            return (False, 'job is restricted to a region that excludes Vietnam.')
    if restrictions:
        geo = [item for item in restrictions if item in KNOWN_REGIONS or item not in ('remote', 'anywhere', 'worldwide', 'global')]
        if geo:
            return (False, 'job location is restricted to ' + ', '.join(restrictions) + '.')
    raw_location = str(opp.get('location') or raw.get('location') or '')
    parts = [_norm(part) for part in raw_location.split(',') if part.strip()]
    if len(parts) > 1 and all(part in KNOWN_REGIONS for part in parts):
        return (False, 'job location is a list of countries without Vietnam.')
    if not remote and location:
        return (False, 'job is based outside Vietnam without sponsorship.')
    return (True, 'no location restriction stated.')
