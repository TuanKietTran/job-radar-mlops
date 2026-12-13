'''Seed the verified-live connector sources for Project Radar.

Seeds the sources verified live: GitHub bounties, Hacker News hiring
threads, Remote OK (attribution shown), ITviec
(robots and terms checked 2026-12-08; personal-use retrieval),
Himalayas, Jobicy and Arbeitnow (public APIs checked 2026-12-08).
No fixtures or fake opportunities are created here.

Idempotent: re-running creates nothing twice and never deletes or
alters an existing source.
'''
from __future__ import annotations

import sqlite3
from typing import Any

from radar.connectors.store import create_source, list_sources

__all__ = ['seed_live', 'LIVE_SOURCES']

LIVE_SOURCES: tuple[dict[str, Any], ...] = (
    {
        'name': 'GitHub Bounties',
        'kind': 'github_bounties',
        'config': {'query': 'label:"' + chr(0x1F48E) + ' Bounty" state:open is:issue', 'per_page': 30},
        'schedule_minutes': 60,
    },
    {
        'name': 'Hacker News: Who is hiring + Freelancer (monthly)',
        'kind': 'hn_freelance',
        'config': {'threads': ['hiring', 'freelancer'], 'max_comments': 300},
        'schedule_minutes': 720,
    },
    {
        'name': 'Remote OK',
        'kind': 'remoteok',
        'config': {},
        'schedule_minutes': 720,
    },
    {
        'name': 'ITviec (Vietnam IT jobs)',
        'kind': 'itviec',
        'config': {'keywords': ['devops', 'python', 'backend', 'cloud', 'sre', 'golang'], 'max_details': 40},
        'schedule_minutes': 360,
    },
    {
        'name': 'Himalayas',
        'kind': 'himalayas',
        'config': {'keywords': ['devops', 'python', 'backend', 'cloud', 'sre']},
        'schedule_minutes': 360,
    },
    {
        'name': 'Jobicy',
        'kind': 'jobicy',
        'config': {'keywords': ['devops', 'python', 'backend', 'cloud', 'sre']},
        'schedule_minutes': 360,
    },
    {
        'name': 'Arbeitnow',
        'kind': 'arbeitnow',
        'config': {'keywords': ['devops', 'python', 'backend', 'cloud', 'sre']},
        'schedule_minutes': 360,
    },
)


def seed_live(conn: sqlite3.Connection) -> list[dict]:
    '''Seed the verified-live sources; return the live source rows.

    Returns the existing row when a matching source (same kind and
    config query) already exists, without creating a duplicate or
    changing it.
    '''
    sources: list[dict] = []
    existing = list_sources(conn)
    for entry in LIVE_SOURCES:
        if entry['kind'] == 'github_bounties':
            match = next(
                (item for item in existing if item.get('kind') == entry['kind'] and (item.get('config') or {}).get('query') == entry['config']['query']),
                None,
            )
        else:
            match = next(
                (item for item in existing if item.get('kind') == entry['kind']),
                None,
            )
        if match is not None:
            sources.append(match)
            continue
        created = create_source(
            conn,
            name=entry['name'],
            kind=entry['kind'],
            config=dict(entry['config']),
            enabled=True,
            schedule_minutes=int(entry['schedule_minutes']),
        )
        sources.append(created)
        existing.append(created)
    conn.commit()
    return sources
