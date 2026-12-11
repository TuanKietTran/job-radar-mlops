'''Autonomy policy engine for Project Radar.

Single-row policy (id 1) plus a pauses table. Modes:
DISCOVER_ONLY (default), ASSISTED, AUTONOMOUS. AUTONOMOUS may only be
entered with explicit owner confirmation.

decide() is the gate every outward action passes through. Low match
scores deny outright (never mass-submit); every other failed check in
AUTONOMOUS needs human approval instead of silently allowing.
'''
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from radar.db import dumps, loads, now

MODES = ('DISCOVER_ONLY', 'ASSISTED', 'AUTONOMOUS')
ACTIONS = ('discover', 'draft_proposal', 'submit', 'external_message')
ATTACHMENT_POLICIES = ('none', 'portfolio_only', 'any')

DEFAULT_CONFIG: dict[str, Any] = {
    'approved_platforms': [],
    'categories': [],
    'excluded_categories': [],
    'min_match_score': 70,
    'budget_min': None,
    'currencies': [],
    'daily_submission_limit': 3,
    'weekly_submission_limit': 10,
    'submission_target_total': None,
    'autopilot_batch': 5,
    'proposal_template': None,
    'attachment_policy': 'none',
    'allowed_locations': [],
    'require_approval_for': ['submit'],
}

_CONFIG_KEYS = frozenset(DEFAULT_CONFIG)
_TS_COLUMNS = ('submitted_at', 'updated_at', 'created_at')


def _ensure_row(conn: sqlite3.Connection) -> None:
    nested = conn.in_transaction
    conn.execute(
        'INSERT OR IGNORE INTO policy'
        ' (id, mode, config, owner_confirmed, updated_at)'
        ' VALUES (1, ?, ?, 0, ?)',
        ('DISCOVER_ONLY', dumps({}), now()),
    )
    if not nested:
        conn.commit()


def _merged_config(raw: Any) -> dict[str, Any]:
    config = dict(DEFAULT_CONFIG)
    if isinstance(raw, dict):
        for key, value in raw.items():
            if key in _CONFIG_KEYS:
                config[key] = value
    return config


def _policy_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        'id': row['id'],
        'mode': row['mode'],
        'config': _merged_config(loads(row['config'])),
        'owner_confirmed': bool(row['owner_confirmed']),
        'updated_at': row['updated_at'],
    }


def get_policy(conn: sqlite3.Connection) -> dict[str, Any]:
    '''Return the single policy row, creating the default if missing.'''
    row = conn.execute('SELECT * FROM policy WHERE id = 1').fetchone()
    if row is None:
        _ensure_row(conn)
        row = conn.execute('SELECT * FROM policy WHERE id = 1').fetchone()
    return _policy_dict(row)


def _save(conn: sqlite3.Connection, mode: str, config: dict[str, Any], owner_confirmed: bool) -> dict[str, Any]:
    _ensure_row(conn)
    conn.execute(
        'UPDATE policy SET mode = ?, config = ?, owner_confirmed = ?, updated_at = ? WHERE id = 1',
        (mode, dumps(config), 1 if owner_confirmed else 0, now()),
    )
    conn.commit()
    return get_policy(conn)


def set_mode(conn: sqlite3.Connection, mode: str, owner_confirmed: bool = False) -> dict[str, Any]:
    '''Set the autonomy mode. AUTONOMOUS needs owner_confirmed=True.'''
    if mode not in MODES:
        raise ValueError(f'Unknown policy mode: {mode!r}. Expected one of {list(MODES)}.')
    if mode == 'AUTONOMOUS' and not owner_confirmed:
        raise ValueError('AUTONOMOUS mode requires owner_confirmed=True.')
    current = get_policy(conn)
    return _save(conn, mode, current['config'], owner_confirmed)


def update_policy(conn: sqlite3.Connection, **fields: Any) -> dict[str, Any]:
    '''Update config keys (flat or nested under config=), mode, or owner_confirmed.

    Unknown fields raise ValueError so typos fail loudly instead of
    silently doing nothing.
    '''
    current = get_policy(conn)
    config = dict(current['config'])
    mode = current['mode']
    owner_confirmed = current['owner_confirmed']
    nested = fields.pop('config', None)
    if nested is not None:
        if not isinstance(nested, dict):
            raise ValueError('config must be a dict.')
        fields.update(nested)
    for key, value in fields.items():
        if key == 'mode':
            if value not in MODES:
                raise ValueError(f'Unknown policy mode: {value!r}.')
            if value == 'AUTONOMOUS' and not fields.get('owner_confirmed', owner_confirmed):
                raise ValueError('AUTONOMOUS mode requires owner_confirmed=True.')
            mode = value
        elif key == 'owner_confirmed':
            if not isinstance(value, bool):
                raise ValueError('owner_confirmed must be a boolean.')
            owner_confirmed = value
        elif key in _CONFIG_KEYS:
            config[key] = value
        else:
            raise ValueError(f'Unknown policy field: {key!r}.')
    if config.get('attachment_policy') not in ATTACHMENT_POLICIES:
        raise ValueError(f"attachment_policy must be one of {list(ATTACHMENT_POLICIES)}.")
    score = config.get('min_match_score')
    if score is not None and not (0 <= score <= 100):
        raise ValueError('min_match_score must be between 0 and 100.')
    for limit_key in ('daily_submission_limit', 'weekly_submission_limit'):
        limit = config.get(limit_key)
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 0):
            raise ValueError(f'{limit_key} must be None or a non-negative integer.')
    target = config.get('submission_target_total')
    if target is not None and (not isinstance(target, int) or isinstance(target, bool) or target < 1):
        raise ValueError('submission_target_total must be None or a positive integer.')
    batch = config.get('autopilot_batch')
    if not isinstance(batch, int) or isinstance(batch, bool) or batch < 1:
        raise ValueError('autopilot_batch must be a positive integer.')
    if mode == 'AUTONOMOUS' and not owner_confirmed:
        raise ValueError('AUTONOMOUS mode requires owner_confirmed=True.')
    return _save(conn, mode, config, owner_confirmed)


def pause(conn: sqlite3.Connection, scope: str = 'all', reason: str | None = None) -> dict[str, Any]:
    '''Pause a scope ('all' or a workflow id). Idempotent.'''
    _ensure_row(conn)
    conn.execute(
        'INSERT OR REPLACE INTO pauses (scope, paused_at, reason) VALUES (?, ?, ?)',
        (scope, now(), reason),
    )
    conn.commit()
    return {'scope': scope, 'paused': True, 'reason': reason}


def resume(conn: sqlite3.Connection, scope: str = 'all') -> dict[str, Any]:
    '''Resume a scope. Resuming a scope that was never paused is a no-op.'''
    conn.execute('DELETE FROM pauses WHERE scope = ?', (scope,))
    conn.commit()
    return {'scope': scope, 'paused': False}


def is_paused(conn: sqlite3.Connection, scope: str) -> bool:
    '''True when scope itself is paused, or everything is paused.'''
    rows = conn.execute('SELECT scope FROM pauses').fetchall()
    scopes = {row['scope'] for row in rows}
    return 'all' in scopes or scope in scopes


def _parse_ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace('Z', '+00:00'))


def _cutoff(days: int) -> str:
    stamp = now()
    moment = _parse_ts(stamp) - timedelta(days=days)
    if stamp.endswith('Z'):
        return moment.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    return moment.isoformat()


def _count_submissions(conn: sqlite3.Connection, days: int) -> int:
    '''Count rows in submissions with status submitted in the last N days.

    Tolerates a missing submissions table (other owners may not have
    migrated yet) and any timestamp column the table happens to use.
    '''
    try:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'submissions'"
        ).fetchone()
        if table is None:
            return 0
        columns = {row[1] for row in conn.execute('PRAGMA table_info(submissions)')}
        ts_col = next((col for col in _TS_COLUMNS if col in columns), None)
        if ts_col is None or 'status' not in columns:
            return conn.execute(
                "SELECT COUNT(*) FROM submissions WHERE status IN ('submitted','running')"
            ).fetchone()[0]
        return conn.execute(
            f"SELECT COUNT(*) FROM submissions WHERE status IN ('submitted','running') AND {ts_col} >= ?",
            (_cutoff(days),),
        ).fetchone()[0]
    except sqlite3.Error:
        return 0


def _count_submitted_total(conn: sqlite3.Connection) -> int:
    '''Count submissions with status submitted, all time.'''
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM submissions WHERE status IN ('submitted','running')"
        ).fetchone()[0]
    except sqlite3.Error:
        return 0


def _ctx_value(ctx: dict[str, Any], *names: str) -> Any:
    for name in names:
        if ctx.get(name) is not None:
            return ctx[name]
    return None


def decide(conn: sqlite3.Connection, action: str, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    '''Gate an action. Returns {'decision': allow|needs_approval|deny, 'reasons': [str]}.'''
    ctx = dict(ctx or {})
    workflow_id = _ctx_value(ctx, 'workflow_id')
    if action not in ACTIONS:
        return {'decision': 'deny', 'reasons': [f'Unknown action: {action}. No policy covers it, so it is denied.']}
    if is_paused(conn, 'all') or (workflow_id and is_paused(conn, str(workflow_id))):
        scope = 'all' if is_paused(conn, 'all') else str(workflow_id)
        return {'decision': 'deny', 'reasons': [f'Policy is paused for scope {scope!r}, so {action} is denied.']}
    policy = get_policy(conn)
    mode = policy['mode']
    config = policy['config']
    if mode == 'DISCOVER_ONLY':
        if action == 'discover':
            return {'decision': 'allow', 'reasons': ['Discovery is always allowed.']}
        return {'decision': 'deny', 'reasons': [f'DISCOVER_ONLY mode denies {action}. Switch to ASSISTED or AUTONOMOUS to allow it.']}
    if mode == 'ASSISTED':
        if action in ('discover', 'draft_proposal'):
            return {'decision': 'allow', 'reasons': [f'{action} is allowed in ASSISTED mode.']}
        return {'decision': 'needs_approval', 'reasons': [f'{action} needs owner approval in ASSISTED mode.']}
    # AUTONOMOUS
    if not policy['owner_confirmed']:
        return {'decision': 'deny', 'reasons': ['AUTONOMOUS mode requires explicit owner confirmation.']}
    if action == 'discover':
        return {'decision': 'allow', 'reasons': ['Discovery is always allowed.']}
    if action in ('draft_proposal', 'external_message'):
        if action in config.get('require_approval_for', []):
            return {'decision': 'needs_approval', 'reasons': [f'{action} is listed in require_approval_for, so it needs owner approval.']}
        return {'decision': 'allow', 'reasons': [f'{action} is allowed in AUTONOMOUS mode.']}
    # submit in AUTONOMOUS: every listed condition must hold, else approval;
    # a low match score denies outright so weak leads are never mass-submitted.
    target_total = config.get('submission_target_total')
    if target_total is not None and _count_submitted_total(conn) >= target_total:
        return {'decision': 'deny', 'reasons': [f'Submission target of {target_total} reached.']}
    reasons: list[str] = []
    needs_approval = False
    score = _ctx_value(ctx, 'score', 'match_score')
    min_score = config.get('min_match_score', 70)
    if score is None:
        return {'decision': 'needs_approval', 'reasons': ['No match score was provided, so the submission needs owner approval.']}
    if score < min_score:
        return {'decision': 'deny', 'reasons': [f'Match score {score} is below the minimum {min_score}, so the submission is denied.']}
    if 'submit' in config.get('require_approval_for', []):
        return {'decision': 'needs_approval', 'reasons': ["'submit' is listed in require_approval_for, so the submission needs owner approval."]}
    platform = _ctx_value(ctx, 'platform', 'adapter', 'adapter_platform')
    approved = config.get('approved_platforms') or []
    if approved:
        if platform is None:
            needs_approval = True
            reasons.append('No platform was provided, so the submission needs owner approval.')
        elif platform not in approved:
            needs_approval = True
            reasons.append(f"Platform {platform!r} is not in the approved platforms list, so the submission needs owner approval.")
    category = _ctx_value(ctx, 'category')
    if category in (config.get('excluded_categories') or []):
        needs_approval = True
        reasons.append(f"Category {category!r} is excluded, so the submission needs owner approval.")
    elif config.get('categories') and category not in config['categories']:
        needs_approval = True
        reasons.append(f"Category {category!r} is not in the allowed categories, so the submission needs owner approval.")
    budget = _ctx_value(ctx, 'budget_min', 'budget')
    budget_min = config.get('budget_min')
    if budget_min is not None:
        if budget is None:
            needs_approval = True
            reasons.append('No budget information was provided, so the submission needs owner approval.')
        elif budget < budget_min:
            needs_approval = True
            reasons.append(f'Budget {budget} is below the minimum {budget_min}, so the submission needs owner approval.')
    currencies = config.get('currencies') or []
    currency = _ctx_value(ctx, 'currency')
    if currencies and currency not in currencies:
        needs_approval = True
        reasons.append(f"Currency {currency!r} is not in the allowed currencies, so the submission needs owner approval.")
    locations = config.get('allowed_locations') or []
    location = _ctx_value(ctx, 'location')
    if locations and location not in locations:
        needs_approval = True
        reasons.append(f"Location {location!r} is not in the allowed locations, so the submission needs owner approval.")
    daily = _count_submissions(conn, 1)
    daily_limit = config.get('daily_submission_limit', 3)
    if daily_limit is not None and daily >= daily_limit:
        needs_approval = True
        reasons.append(f"Daily submission limit reached ({daily} submitted in the last day), so the submission needs owner approval.")
    weekly = _count_submissions(conn, 7)
    weekly_limit = config.get('weekly_submission_limit', 10)
    if weekly_limit is not None and weekly >= weekly_limit:
        needs_approval = True
        reasons.append(f"Weekly submission limit reached ({weekly} submitted in the last 7 days), so the submission needs owner approval.")
    if _ctx_value(ctx, 'legally_binding'):
        needs_approval = True
        reasons.append('The submission is legally binding, so it needs owner approval.')
    if needs_approval:
        return {'decision': 'needs_approval', 'reasons': reasons}
    return {'decision': 'allow', 'reasons': ['All autonomy checks passed: platform approved, score above minimum, budget and category allowed, quotas not exceeded, and not legally binding.']}
