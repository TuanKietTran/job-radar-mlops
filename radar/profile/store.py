"""Professional profile and portfolio storage.

Only verified data becomes facts: skills, experience, links and
availability come from the stored profile itself, while portfolio
items appear in facts only when ``verified`` is true.
Unknown keys in profile data are kept in storage but ignored by facts.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from radar.db import dumps, loads, new_id, now

PROFILE_ID = "me"

_KNOWN_LIST_STR_FIELDS = (
    "links",
    "preferred_categories",
    "preferred_technologies",
    "excluded_categories",
    "locations",
)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "unnamed"


def validate_profile(data: dict[str, Any]) -> None:
    """Validate known profile fields; raise ValueError on bad values."""
    if not isinstance(data, dict):
        raise ValueError("profile data must be a JSON object")
    skills = data.get("skills")
    if skills is not None:
        if not isinstance(skills, list):
            raise ValueError("skills must be a list")
        for skill in skills:
            if not isinstance(skill, dict) or not skill.get("name"):
                raise ValueError("each skill needs a non-empty name")
            level = skill.get("level")
            if level is not None and (not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 5):
                raise ValueError("skill level must be an integer from 1 to 5")
            years = skill.get("years")
            if years is not None and (not _is_number(years) or years < 0):
                raise ValueError("skill years must be >= 0")
    experience = data.get("experience")
    if experience is not None:
        if not isinstance(experience, list):
            raise ValueError("experience must be a list")
        for entry in experience:
            if not isinstance(entry, dict):
                raise ValueError("each experience entry must be an object")
            years = entry.get("years")
            if years is not None and (not _is_number(years) or years < 0):
                raise ValueError("experience years must be >= 0")
    for field in _KNOWN_LIST_STR_FIELDS:
        value = data.get(field)
        if value is not None and (not isinstance(value, list) or not all(isinstance(v, str) for v in value)):
            raise ValueError(f"{field} must be a list of strings")
    hours = data.get("availability_hours_per_week")
    if hours is not None and (not _is_number(hours) or hours < 0):
        raise ValueError("availability_hours_per_week must be >= 0")
    rate = data.get("rate_min")
    if rate is not None and (not _is_number(rate) or rate < 0):
        raise ValueError("rate_min must be >= 0")


def _profile_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    data = loads(row["data"]) or {}
    result: dict[str, Any] = {"id": row["id"], "updated_at": row["updated_at"]}
    result.update(data)
    return result


def get_profile(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Return the stored profile as a flat dict, or None if not set."""
    row = conn.execute("SELECT id, data, updated_at FROM profile WHERE id = ?", (PROFILE_ID,)).fetchone()
    if row is None:
        return None
    return _profile_row_to_dict(row)


def upsert_profile(conn: sqlite3.Connection, data: dict[str, Any], *, commit: bool = True) -> dict[str, Any]:
    """Validate and store the profile (single row id 'me'); return it."""
    validate_profile(data)
    stored = dict(data)
    stored.pop("id", None)
    stored.pop("updated_at", None)
    updated_at = now()
    conn.execute(
        "INSERT INTO profile (id, data, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
        (PROFILE_ID, dumps(stored), updated_at),
    )
    if commit:
        conn.commit()
    profile = get_profile(conn)
    assert profile is not None
    return profile


def _portfolio_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "summary": row["summary"],
        "url": row["url"],
        "evidence_url": row["evidence_url"],
        "technologies": loads(row["technologies"]) or [],
        "verified": bool(row["verified"]),
        "source": row["source"],
        "created_at": row["created_at"],
    }


def add_portfolio_item(conn: sqlite3.Connection, item: dict[str, Any], *, commit: bool = True) -> dict[str, Any]:
    """Insert a portfolio item; title is required. Return the stored item."""
    if not isinstance(item, dict) or not item.get("title"):
        raise ValueError("portfolio item needs a non-empty title")
    technologies = item.get("technologies") or []
    if not isinstance(technologies, list) or not all(isinstance(t, str) for t in technologies):
        raise ValueError("technologies must be a list of strings")
    item_id = new_id("portfolio")
    created_at = now()
    conn.execute(
        "INSERT INTO portfolio_items (id, title, summary, url, evidence_url, technologies, verified, source, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            item_id,
            item["title"],
            item.get("summary") or "",
            item.get("url"),
            item.get("evidence_url"),
            dumps(list(technologies)),
            1 if item.get("verified") else 0,
            item.get("source"),
            created_at,
        ),
    )
    if commit:
        conn.commit()
    created = get_portfolio_item(conn, item_id)
    assert created is not None
    return created


def update_portfolio_item(conn, item_id, item):
    if not isinstance(item, dict) or not item.get('title'):
        raise ValueError('portfolio item needs a non-empty title')
    technologies = item.get('technologies') or []
    if not isinstance(technologies, list) or not all(isinstance(t, str) for t in technologies):
        raise ValueError('technologies must be a list of strings')
    cursor = conn.execute('UPDATE portfolio_items SET title = ?, summary = ?, url = ?, evidence_url = ?, technologies = ?, verified = ?, source = ? WHERE id = ?', (item['title'], item.get('summary') or '', item.get('url'), item.get('evidence_url'), dumps(list(technologies)), 1 if item.get('verified') else 0, item.get('source'), item_id))
    conn.commit()
    if cursor.rowcount == 0:
        return None
    updated = get_portfolio_item(conn, item_id)
    assert updated is not None
    return updated


def get_portfolio_item(conn: sqlite3.Connection, item_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM portfolio_items WHERE id = ?", (item_id,)).fetchone()
    return _portfolio_row_to_dict(row) if row is not None else None


def list_portfolio(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM portfolio_items ORDER BY created_at, id").fetchall()
    return [_portfolio_row_to_dict(row) for row in rows]


def set_portfolio_verified(conn: sqlite3.Connection, item_id: str, verified: bool) -> dict[str, Any] | None:
    """Toggle the verified flag on a portfolio item; None if unknown id."""
    cursor = conn.execute(
        "UPDATE portfolio_items SET verified = ? WHERE id = ?", (1 if verified else 0, item_id)
    )
    conn.commit()
    if cursor.rowcount == 0:
        return None
    return get_portfolio_item(conn, item_id)


def _portfolio_facts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Verified portfolio facts only; independent of any profile row."""
    result: list[dict[str, Any]] = []
    for item in list_portfolio(conn):
        if not item.get("verified"):
            continue
        text = f"Portfolio: {item['title']}"
        if item.get("summary"):
            text += f" - {item['summary']}"
        result.append(
            {
                "id": f"portfolio:{item['id']}",
                "kind": "portfolio",
                "text": text,
                "source": item.get("evidence_url") or item.get("url") or "portfolio",
            }
        )
    return result


def facts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Only verified data, as plain factual sentences with stable ids."""
    profile = get_profile(conn)
    result: list[dict[str, Any]] = []
    if profile is None:
        return _portfolio_facts(conn)
    for skill in profile.get("skills") or []:
        if not isinstance(skill, dict) or not skill.get("name"):
            continue
        name = str(skill["name"])
        text = f"Skill: {name}"
        details: list[str] = []
        if skill.get("level") is not None:
            details.append(f"level {skill['level']}")
        if skill.get("years") is not None:
            details.append(f"{skill['years']} years")
        if details:
            text += f" ({', '.join(details)})"
        result.append({"id": f"skill:{_slug(name)}", "kind": "skill", "text": text, "source": "profile"})
    for index, entry in enumerate(profile.get("experience") or []):
        if not isinstance(entry, dict):
            continue
        title = entry.get("title") or ""
        org = entry.get("org") or ""
        text = "Experience: " + (f"{title} at {org}" if title and org else title or org or "")
        dates = "-".join(part for part in (entry.get("start"), entry.get("end")) if part)
        if dates:
            text += f" ({dates})"
        if entry.get("summary"):
            text += f" - {entry['summary']}"
        if text == "Experience: ":
            continue
        result.append({"id": f"exp:{index}", "kind": "experience", "text": text, "source": "profile"})
    for index, link in enumerate(profile.get("links") or []):
        if not isinstance(link, str) or not link:
            continue
        result.append({"id": f"link:{index}", "kind": "link", "text": f"Link: {link}", "source": "profile"})
    hours = profile.get("availability_hours_per_week")
    if hours is not None:
        text = f"Availability: {hours} hours per week"
        if profile.get("rate_min") is not None:
            currency = profile.get("rate_currency") or ""
            text += f"; rate from {profile['rate_min']} {currency}".rstrip()
        result.append({"id": "availability", "kind": "availability", "text": text, "source": "profile"})
    result.extend(_portfolio_facts(conn))
    return result


def upsert_portfolio_item(conn: sqlite3.Connection, item: dict[str, Any], *, commit: bool = True) -> dict[str, Any]:
    '''Upsert one portfolio item by (title, url), preserving its stable id.'''
    if not isinstance(item, dict) or not item.get('title'):
        raise ValueError('portfolio item needs a non-empty title')
    technologies = item.get('technologies') or []
    if not isinstance(technologies, list) or not all(isinstance(t, str) for t in technologies):
        raise ValueError('technologies must be a list of strings')
    url = item.get('url')
    row = conn.execute('SELECT id FROM portfolio_items WHERE title = ? AND url IS ?', (item['title'], url)).fetchone()
    if row is None:
        return add_portfolio_item(conn, item, commit=commit)
    conn.execute('UPDATE portfolio_items SET summary = ?, evidence_url = ?, technologies = ?, verified = ?, source = ? WHERE id = ?', (item.get('summary') or '', item.get('evidence_url'), dumps(list(technologies)), 1 if item.get('verified') else 0, item.get('source'), row['id']))
    if commit:
        conn.commit()
    updated = get_portfolio_item(conn, row['id'])
    assert updated is not None
    return updated


def replace_portfolio(conn: sqlite3.Connection, portfolio: list[dict[str, Any]], *, commit: bool = True) -> list[dict[str, Any]]:
    '''Sync the portfolio to exactly the given items.'''
    if not isinstance(portfolio, list):
        raise ValueError('portfolio must be a list')
    keys = set()
    for item in portfolio:
        upserted = upsert_portfolio_item(conn, item, commit=False)
        keys.add((upserted['title'], upserted['url']))
    for existing in list_portfolio(conn):
        if (existing['title'], existing['url']) not in keys:
            conn.execute('DELETE FROM portfolio_items WHERE id = ?', (existing['id'],))
    if commit:
        conn.commit()
    return list_portfolio(conn)


def import_profile(conn: sqlite3.Connection, path: str | Path) -> dict[str, Any]:
    """Import a profile JSON file; return {'profile': ..., 'portfolio': [...]}."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return import_data(conn, raw)


def import_data(conn: sqlite3.Connection, raw: dict[str, Any]) -> dict[str, Any]:
    """Atomically import supplied fields; omitted portfolio preserves its items."""
    if not isinstance(raw, dict):
        raise ValueError("profile JSON must be an object")
    profile_data = dict(raw.get("data")) if isinstance(raw.get("data"), dict) else {k: v for k, v in raw.items() if k != "portfolio"}
    portfolio = raw.get('portfolio')
    if 'portfolio' in raw and not isinstance(portfolio, list):
        raise ValueError("portfolio must be a list")
    with conn:
        profile = upsert_profile(conn, profile_data, commit=False) if profile_data else get_profile(conn)
        if 'portfolio' in raw:
            replace_portfolio(conn, portfolio, commit=False)
    return {"profile": profile, "portfolio": list_portfolio(conn)}
