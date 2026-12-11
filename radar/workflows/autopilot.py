'''Autopilot workflow for Project Radar.

Decides what to work on and moves it forward: drafting through the
agent runtime, submission requests through the submission service,
and execution of approved submissions. Policy gates every stage.
'''
from __future__ import annotations

import sqlite3
from typing import Any
from urllib.parse import urlparse

__all__ = ['choose_adapter', 'adapter_kwargs', 'run_autopilot']

_IN_FLIGHT = ('approved', 'running', 'awaiting_approval', 'challenge')
_TERMINAL_TASKS = ('done', 'failed', 'cancelled')


def _host(url):
    try:
        return (urlparse(url or '').netloc or '').lower()
    except Exception:
        return ''


def _is_itviec_url(opp):
    host = _host(opp.get('canonical_url') or opp.get('apply_url') or opp.get('url') or '')
    return host == 'itviec.com' or host.endswith('.itviec.com')


def _count(conn, statuses):
    try:
        placeholders = ', '.join(['?'] * len(statuses))
        row = conn.execute('SELECT COUNT(*) FROM submissions WHERE status IN (' + placeholders + ')', tuple(statuses)).fetchone()
        return int(row[0])
    except Exception:
        return 0


def _has_submission(conn, opp_id):
    try:
        row = conn.execute('SELECT 1 FROM submissions WHERE opportunity_id = ? LIMIT 1', (opp_id,)).fetchone()
        return row is not None
    except Exception:
        return False


def _load_opp(conn, opp_id):
    try:
        from radar.opportunities.store import get as get_opp
        opp = get_opp(conn, opp_id)
        if opp:
            return opp
    except Exception:
        pass
    try:
        cur = conn.execute('SELECT * FROM opportunities WHERE id = ?', (opp_id,))
        row = cur.fetchone()
        if row is None:
            return None
        if hasattr(row, 'keys'):
            return dict(row)
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))
    except Exception:
        return None


def _proposal_opp_ids(conn):
    try:
        from radar.proposals.store import list_proposals
        return {p.get('opportunity_id') for p in list_proposals(conn, limit=10000) or [] if p.get('opportunity_id')}
    except Exception:
        pass
    try:
        rows = conn.execute('SELECT opportunity_id FROM proposals').fetchall()
        out = set()
        for row in rows:
            if hasattr(row, 'keys'):
                out.add(dict(row).get('opportunity_id'))
            else:
                out.add(row[0])
        return {x for x in out if x}
    except Exception:
        return set()


def _open_fanout_ids(conn):
    ids = set()
    try:
        from radar.db import loads
    except Exception:
        loads = None
    try:
        cur = conn.execute('SELECT input, status FROM tasks WHERE skill = ?', ('acquire.fanout',))
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description] if cur.description else []
        for row in rows:
            if hasattr(row, 'keys'):
                data = dict(row)
            else:
                data = dict(zip(cols, row))
            status = str(data.get('status') or '').lower()
            if status in _TERMINAL_TASKS:
                continue
            raw = data.get('input')
            parsed = None
            if isinstance(raw, dict):
                parsed = raw
            elif isinstance(raw, str) and loads is not None:
                try:
                    parsed = loads(raw)
                except Exception:
                    parsed = None
            if isinstance(parsed, dict):
                for item in parsed.get('opportunity_ids') or []:
                    ids.add(item)
                single = parsed.get('opportunity_id')
                if single:
                    ids.add(single)
    except Exception:
        return set()
    return ids


def _link_for(links, needle):
    for link in links or []:
        if isinstance(link, str) and needle in link.lower():
            return link
        if isinstance(link, dict):
            for value in link.values():
                if isinstance(value, str) and needle in value.lower():
                    return value
    return None


def _applicant(variant):
    full = str(variant.get('full_name') or variant.get('name') or '')
    if ' ' in full:
        first, last = full.rsplit(' ', 1)
    else:
        first, last = full, ''
    links = variant.get('links') or []
    if isinstance(links, str):
        links = [links]
    website = None
    for link in links:
        text = link if isinstance(link, str) else None
        if text and 'linkedin' not in text.lower() and 'github' not in text.lower():
            website = text
            break
    return {'full_name': full, 'first_name': first, 'last_name': last, 'email': variant.get('email'), 'phone': variant.get('phone'), 'location': variant.get('location'), 'linkedin': _link_for(links, 'linkedin'), 'github': _link_for(links, 'github'), 'website': website}


def _smtp_cred(conn):
    try:
        from radar.credentials.store import find_for_platform
        cred = find_for_platform(conn, 'gmail', 'smtp')
        if cred is not None:
            return cred
        return find_for_platform(conn, 'smtp', 'smtp')
    except Exception:
        return None


def _audit(conn, summary):
    try:
        from radar.audit import record
        record(conn, 'system', 'autopilot.run', 'autopilot', summary)
    except Exception:
        pass


def choose_adapter(conn, opp: dict) -> tuple[str | None, str]:
    opp = opp or {}
    try:
        import importlib
        importlib.import_module('radar.submissions.itviec_adapter')
    except Exception:
        pass
    if _is_itviec_url(opp):
        try:
            from radar.submissions.adapters import names
            from radar.credentials.store import find_for_platform
            if 'itviec' in (names() or []) and find_for_platform(conn, 'itviec') is not None:
                return ('itviec', 'ITviec with the owner session')
        except Exception:
            pass
    try:
        from radar.submissions.ats_adapter import find_apply_url
        if find_apply_url(opp):
            return ('ats_form', 'company application form')
    except Exception:
        pass
    try:
        from radar.submissions.email_adapter import find_apply_email
        if find_apply_email(opp) and _smtp_cred(conn) is not None:
            return ('email', 'email to the address in the post')
    except Exception:
        pass
    return (None, 'no automated application route')


def adapter_kwargs(conn, opp: dict, adapter: str) -> dict:
    try:
        from radar.profile.cv_import import best_variant_for
        variant = best_variant_for(conn, opp or {})
    except Exception:
        return {}
    if not variant:
        return {}
    base = {'cv_file': variant.get('cv_file'), 'applicant': _applicant(variant), 'variant_id': variant.get('id')}
    if adapter == 'email':
        try:
            from radar.credentials.store import load_secret
            cred = _smtp_cred(conn)
            if cred is not None:
                base['smtp'] = load_secret(conn, cred.get('id'), purpose='submit')
        except Exception:
            pass
    if adapter == 'itviec':
        base['platform'] = 'itviec'
    return base


def run_autopilot(conn, *, now: str | None = None, max_new: int | None = None) -> dict:
    summary: dict[str, Any] = {'mode': None, 'target': None, 'submitted_total': 0, 'drafting': {}, 'requests': {}, 'executed': {}, 'skipped': []}
    try:
        from radar.policy.engine import get_policy, is_paused
        policy = get_policy(conn)
    except Exception as exc:
        summary['skipped'].append('policy: ' + str(exc))
        return summary
    mode = policy.get('mode')
    config = policy.get('config') or {}
    summary['mode'] = mode
    try:
        paused = is_paused(conn, 'all')
    except Exception:
        paused = False
    if paused:
        summary['skipped'].append('paused')
        _audit(conn, summary)
        return summary
    if mode == 'DISCOVER_ONLY':
        summary['skipped'].append('DISCOVER_ONLY mode: drafting and submission denied by policy')
        _audit(conn, summary)
        return summary
    target = config.get('submission_target_total')
    summary['target'] = target
    submitted_total = _count(conn, ('submitted',))
    summary['submitted_total'] = submitted_total
    in_flight = _count(conn, _IN_FLIGHT)
    target_int = None
    if target is not None:
        try:
            target_int = int(target)
        except Exception:
            target_int = None
    if target_int is not None and submitted_total >= target_int:
        summary['skipped'].append('target reached')
        _audit(conn, summary)
        return summary
    if target_int is not None:
        capacity = target_int - submitted_total - in_flight
    else:
        capacity = config.get('autopilot_batch', 5)
    try:
        capacity = int(capacity)
    except Exception:
        capacity = 5
    if capacity < 0:
        capacity = 0
    try:
        batch = int(config.get('autopilot_batch', 5))
    except Exception:
        batch = 5
    if max_new is not None:
        try:
            take = min(capacity, int(max_new))
        except Exception:
            take = min(capacity, batch)
    else:
        take = min(capacity, batch)
    matches: list[dict[str, Any]] = []
    try:
        from radar.matching.store import list_matches
        matches = list_matches(conn, min_score=config.get('min_match_score', 70), limit=300) or []
    except Exception as exc:
        summary['skipped'].append('drafting: ' + str(exc))
        matches = []
    try:
        if matches and take > 0:
            existing = _proposal_opp_ids(conn)
            fanout = _open_fanout_ids(conn)
            excluded = set(config.get('excluded_categories') or [])
            try:
                from radar.matching.eligibility import eligible as _eligible
            except Exception:
                _eligible = None
            ineligible: dict[str, int] = {}
            ids: list[str] = []
            for match in matches:
                opp_id = match.get('opportunity_id')
                if not opp_id or opp_id in ids:
                    continue
                if opp_id in existing or opp_id in fanout:
                    continue
                opp = _load_opp(conn, opp_id) or {'id': opp_id}
                category = opp.get('category') or match.get('category')
                if category in excluded:
                    continue
                if _eligible is not None:
                    try:
                        ok, reason = _eligible(opp)
                    except Exception:
                        ok = True
                        reason = ''
                    if not ok:
                        reason = reason or 'ineligible'
                        ineligible[reason] = ineligible.get(reason, 0) + 1
                        continue
                adapter, _why = choose_adapter(conn, opp)
                if adapter is None:
                    continue
                ids.append(opp_id)
                if len(ids) >= take:
                    break
            for reason, count in sorted(ineligible.items()):
                summary['skipped'].append('ineligible: ' + reason + ' x' + str(count))
            summary['drafting'] = {'opportunity_ids': ids, 'count': len(ids)}
            if ids:
                from radar.agents.runtime import Runtime
                Runtime(conn=conn).submit(conn, 'Acquire ' + str(len(ids)) + ' jobs', 'acquire.fanout', {'opportunity_ids': ids}, role='coordinator')
        else:
            summary['drafting'] = {'opportunity_ids': [], 'count': 0}
    except Exception as exc:
        summary['skipped'].append('drafting: ' + str(exc))
        summary['drafting'] = {'opportunity_ids': [], 'count': 0}
    requested: list[str] = []
    by_status: dict[str, int] = {}
    try:
        from radar.proposals.store import get_current_version, list_proposals
        from radar.submissions.service import request_submission
        proposals = list_proposals(conn, limit=10000) or []
        scores = {m.get('opportunity_id'): m.get('score', 0) for m in matches}
        ordered = sorted(proposals, key=lambda p: scores.get(p.get('opportunity_id'), 0), reverse=True)
        for prop in ordered:
            if len(requested) >= capacity:
                break
            prop_id = prop.get('id')
            opp_id = prop.get('opportunity_id')
            if not prop_id or not opp_id:
                continue
            try:
                if get_current_version(conn, prop_id) is None:
                    continue
            except Exception:
                continue
            if _has_submission(conn, opp_id):
                continue
            opp = _load_opp(conn, opp_id) or {'id': opp_id}
            adapter, why = choose_adapter(conn, opp)
            if adapter is None:
                summary['skipped'].append('no route for ' + str(opp_id) + ': ' + why)
                continue
            sub = request_submission(conn, opp_id, prop_id, adapter)
            requested.append(opp_id)
            status = (sub or {}).get('status') or 'unknown'
            by_status[status] = by_status.get(status, 0) + 1
        summary['requests'] = {'opportunity_ids': requested, 'count': len(requested), 'by_status': by_status}
    except Exception as exc:
        summary['skipped'].append('requests: ' + str(exc))
        summary['requests'] = {'opportunity_ids': requested, 'count': len(requested), 'by_status': by_status}
    executed_ids: list[str] = []
    exec_by_status: dict[str, int] = {}
    try:
        from radar.submissions import store as sub_store
        from radar.submissions.service import execute
        subs = sub_store.list_submissions(conn, status='approved', limit=batch) or []
        for sub in subs:
            sub_id = sub.get('id')
            if not sub_id:
                continue
            result = execute(conn, sub_id)
            executed_ids.append(sub_id)
            status = (result or {}).get('status') or 'unknown'
            exec_by_status[status] = exec_by_status.get(status, 0) + 1
        summary['executed'] = {'submission_ids': executed_ids, 'count': len(executed_ids), 'by_status': exec_by_status}
    except Exception as exc:
        summary['skipped'].append('execute: ' + str(exc))
        summary['executed'] = {'submission_ids': executed_ids, 'count': len(executed_ids), 'by_status': exec_by_status}
    _audit(conn, summary)
    return summary
