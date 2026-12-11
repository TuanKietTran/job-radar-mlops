'''Demo seed for Project Radar.

Loads the fictional example profile and creates fixture sources from
sources.example.json. Idempotent: re-running it creates nothing twice.
All data is simulated; nothing here performs a real submission.
'''
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

_DEMO_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _DEMO_DIR.parents[1]

__all__ = ['seed']


def _resolve_config_path(value: Any) -> str:
    path = Path(str(value))
    if path.is_absolute():
        return str(path)
    candidate = _REPO_ROOT / path
    return str(candidate) if candidate.exists() else str(value)


def _load_sources(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding='utf-8'))
    if isinstance(data, dict):
        items = data.get('sources') or data.get('items') or []
        return [item for item in items if isinstance(item, dict)]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    return []


def seed(conn: sqlite3.Connection, sources_path: str | Path | None = None, profile_path: str | Path | None = None) -> dict[str, int]:
    counts = {'profile': 0, 'portfolio': 0, 'sources': 0, 'sources_total': 0}
    profile_file = Path(profile_path) if profile_path else _DEMO_DIR / 'profile.example.json'
    if profile_file.exists():
        from radar.profile.store import get_profile, import_profile, list_portfolio

        if get_profile(conn) is None:
            result = import_profile(conn, profile_file)
            counts['profile'] = 1
            counts['portfolio'] = len(result.get('portfolio') or [])
        else:
            counts['profile'] = 1
            counts['portfolio'] = len(list_portfolio(conn))
    sources_file = Path(sources_path) if sources_path else _DEMO_DIR / 'sources.example.json'
    if sources_file.exists():
        from radar.connectors.store import create_source, list_sources

        existing = {str(item.get('name')) for item in list_sources(conn)}
        for entry in _load_sources(sources_file):
            name = str(entry.get('name') or '')
            kind = str(entry.get('kind') or '')
            if not name or not kind or name in existing:
                continue
            config = dict(entry.get('config') or {})
            if config.get('path'):
                config['path'] = _resolve_config_path(config['path'])
            create_source(conn, name=name, kind=kind, config=config, enabled=bool(entry.get('enabled', True)), schedule_minutes=int(entry.get('schedule_minutes') or 60))
            counts['sources'] += 1
            existing.add(name)
        counts['sources_total'] = len(existing)
    conn.commit()
    return counts
