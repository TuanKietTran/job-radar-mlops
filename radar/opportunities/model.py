'''Canonical opportunity model: statuses, field list, fingerprint.'''

from __future__ import annotations

import hashlib

STATUSES = ('new', 'shortlisted', 'ignored', 'applied', 'won', 'lost', 'expired')

CANONICAL_FIELDS = (
    'id',
    'source',
    'external_id',
    'canonical_url',
    'title',
    'description',
    'organization',
    'budget_min',
    'budget_max',
    'currency',
    'requirements',
    'deliverables',
    'skills',
    'deadline',
    'eligibility',
    'location',
    'remote',
    'category',
    'published_at',
    'discovered_at',
    'extraction_confidence',
    'raw_evidence',
    'fingerprint',
    'duplicate_of',
    'status',
    'updated_at',
)

STOPWORDS = frozenset(
    (
        'a',
        'an',
        'the',
        'and',
        'or',
        'for',
        'of',
        'to',
        'in',
        'on',
        'at',
        'with',
        'by',
        'from',
        'as',
        'is',
        'are',
    )
)


def _tokens(text: str | None) -> list[str]:
    lowered = (text or '').lower()
    cleaned = ''.join(ch if ch.isalnum() or ch.isspace() else ' ' for ch in lowered)
    return [token for token in cleaned.split() if token not in STOPWORDS]


def fingerprint(title: str | None, organization: str | None) -> str:
    '''Stable 16-hex fingerprint of title + organization.

    Lowercases, strips punctuation and stopwords, then sha1[:16].
    Returns '' when either side has no substantive token: with no
    title or no organization there is no identity to hash, and the
    old sha1('') value made every such row collide. Callers treat a
    falsy fingerprint as absent (store skips fingerprint dedup).
    Fingerprints for title+organization pairs are unchanged.
    '''
    title_tokens = _tokens(title)
    org_tokens = _tokens(organization)
    if not title_tokens or not org_tokens:
        return ''
    joined = ' '.join(title_tokens + org_tokens)
    return hashlib.sha1(joined.encode('utf-8')).hexdigest()[:16]
