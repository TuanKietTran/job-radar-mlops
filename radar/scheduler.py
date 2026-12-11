'''Durable scheduler for persistent workflows (radar/scheduler.py).

Rules (migration 0024):
- due_at NULL means immediate: pending workflows with no due_at run first.
- due_at set means run only once due_at <= now.
- Never run paused or waiting_human workflows.
- Recovery never auto-resumes a human wait: a stale running workflow
  with any step in waiting_human is held, never moved to pending.
- Never run a workflow with an ambiguous real submission.
- Honour the global pause before any network action (engine.run).
- Recovery is local DB only and runs even when paused.

Ambiguity is fail-closed: requires_reconciliation=1 blocks whatever
the status (including failed); a real adapter in challenge,
awaiting_approval, running or failed blocks; an adapter whose
real-ness cannot be resolved blocks as real. Only the known
non-real adapter mock is exempt, and only on status.

Cross-workflow: a submission with requires_reconciliation=1 for the
same opportunity blocks a workflow even when it belongs to a
different workflow (or to no workflow). The opportunity is derived
from the persisted workflow state (selected_opportunity_id, then
opportunity_id, then proposal/submission/top_match, then the
workflow's own submissions). If no opportunity can be derived, the
workflow is blocked whenever any other submission requires
reconciliation; it runs only when no such submission exists.

Recovery is atomic: the UPDATE re-checks the current lease at
update time (status running AND lease_until <= now), so a heartbeat
renewal between the SELECT and the UPDATE fences the stale worker
(rowcount 0, no recovery log). The UPDATE clears lease_until and
any lease-holder column so the stale worker cannot keep running.
The recovery log is written with UPSERT and DB errors propagate.

Pause lookup errors fail closed: no execution, skipped records why.

Timestamps are normalized to UTC ISO format with a Z suffix on entry
(db.now format), and due_at / lease_until comparisons use datetime()
so stored +00:00 and Z values compare consistently.

DEFAULT_BATCH_LIMIT is a batch and resource policy for one tick,
not an architecture cap: callers may pass a larger limit or None.

Return contract for prh1-packaging, run_due():
  {'ran': [{'workflow_id': str, 'kind': str, 'status': str}],
   'recovered': [workflow_id, ...],
   'skipped': [str, ...],
   'errors': [{'workflow_id': str, 'error': str}],
   'due': int, 'limit': int | None, 'truncated': bool}
Engine leases: engine.run owns the lease and claim, so this module
does no locking of its own beyond the atomic recovery UPDATE.
A concurrent worker racing the same due workflow loses inside
engine.run. Workflows own engine.start / create due_at persistence;
this module only reads the stored due_at.
'''

from __future__ import annotations

import json

from datetime import datetime, timezone

DEFAULT_BATCH_LIMIT = 50

_AMBIGUOUS = ('challenge', 'awaiting_approval', 'running', 'failed')


def _now(now=None):
    if now is None:
        return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    if isinstance(now, datetime):
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        return now.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    if isinstance(now, str):
        text = now.strip()
        try:
            parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
        except ValueError:
            raise ValueError('invalid timestamp: ' + text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    raise ValueError('invalid timestamp: ' + str(now))


def _columns(conn, table):
    rows = conn.execute('PRAGMA table_info(' + table + ')').fetchall()
    return {r[1] for r in rows}


def _has_table(conn, table):
    cur = conn.execute('SELECT COUNT(*) FROM sqlite_master WHERE type = ? AND name = ?', ('table', table))
    return cur.fetchone()[0] > 0


def _rows_to_dicts(cur):
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def list_due(conn, now=None, limit=DEFAULT_BATCH_LIMIT):
    ts = _now(now)
    params = ['pending']
    if 'due_at' not in _columns(conn, 'workflows'):
        sql = 'SELECT * FROM workflows WHERE status = ? ORDER BY created_at ASC'
    else:
        sql = 'SELECT * FROM workflows WHERE status = ? AND (due_at IS NULL OR datetime(due_at) <= datetime(?)) ORDER BY (due_at IS NULL) DESC, datetime(due_at) ASC, created_at ASC'
        params.append(ts)
    if limit is not None:
        sql += ' LIMIT ?'
        params.append(limit)
    cur = conn.execute(sql, params)
    return _rows_to_dicts(cur)


def _parse_state_json(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except Exception:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _opp_from_match(match):
    if not isinstance(match, dict):
        return None
    for key in ('opportunity_id', 'id'):
        if match.get(key):
            return str(match[key])
    opp = match.get('opportunity')
    if isinstance(opp, dict) and opp.get('id'):
        return str(opp['id'])
    return None


def _workflow_opportunity_ids(conn, workflow_id):
    found = set()
    try:
        cols = _columns(conn, 'workflows')
    except Exception:
        return found
    states = []
    try:
        fields = []
        if 'state' in cols:
            fields.append('state')
        if 'input' in cols:
            fields.append('input')
        if fields:
            row = conn.execute('SELECT ' + ', '.join(fields) + ' FROM workflows WHERE id = ?', (workflow_id,)).fetchone()
            if row is not None:
                for value in row:
                    states.append(_parse_state_json(value))
    except Exception:
        states = []
    proposal_ids = set()
    submission_ids = set()
    for state in states:
        for key in ('selected_opportunity_id', 'opportunity_id'):
            if state.get(key):
                found.add(str(state[key]))
        proposal = state.get('proposal')
        if isinstance(proposal, dict) and proposal.get('opportunity_id'):
            found.add(str(proposal['opportunity_id']))
        submission = state.get('submission')
        if isinstance(submission, dict) and submission.get('opportunity_id'):
            found.add(str(submission['opportunity_id']))
        opp = _opp_from_match(state.get('top_match'))
        if opp:
            found.add(opp)
        matches = state.get('matches')
        if isinstance(matches, list) and matches:
            opp = _opp_from_match(matches[0])
            if opp:
                found.add(opp)
        if state.get('proposal_id'):
            proposal_ids.add(str(state['proposal_id']))
        if state.get('submission_id'):
            submission_ids.add(str(state['submission_id']))
    try:
        if proposal_ids and _has_table(conn, 'proposals') and 'opportunity_id' in _columns(conn, 'proposals'):
            for pid in proposal_ids:
                prow = conn.execute('SELECT opportunity_id FROM proposals WHERE id = ?', (pid,)).fetchone()
                if prow and prow[0]:
                    found.add(str(prow[0]))
    except Exception:
        pass
    try:
        if submission_ids and 'opportunity_id' in _columns(conn, 'submissions'):
            for sid in submission_ids:
                srow = conn.execute('SELECT opportunity_id FROM submissions WHERE id = ?', (sid,)).fetchone()
                if srow and srow[0]:
                    found.add(str(srow[0]))
    except Exception:
        pass
    try:
        if 'opportunity_id' in _columns(conn, 'submissions') and 'workflow_id' in _columns(conn, 'submissions'):
            for srow in conn.execute('SELECT DISTINCT opportunity_id FROM submissions WHERE workflow_id = ?', (workflow_id,)).fetchall():
                if srow and srow[0]:
                    found.add(str(srow[0]))
    except Exception:
        pass
    return found


def _cross_workflow_reconciliation(conn, workflow_id):
    try:
        cols = _columns(conn, 'submissions')
    except Exception:
        return False
    if 'requires_reconciliation' not in cols:
        return False
    opps = _workflow_opportunity_ids(conn, workflow_id)
    if not opps or 'opportunity_id' not in cols:
        try:
            if 'workflow_id' in cols:
                cur = conn.execute('SELECT COUNT(*) FROM submissions WHERE requires_reconciliation = 1 AND (workflow_id IS NULL OR workflow_id != ?)', (workflow_id,))
            else:
                cur = conn.execute('SELECT COUNT(*) FROM submissions WHERE requires_reconciliation = 1')
            return cur.fetchone()[0] > 0
        except Exception:
            return True
    for opp in opps:
        try:
            cur = conn.execute('SELECT 1 FROM submissions WHERE opportunity_id = ? AND requires_reconciliation = 1 AND (workflow_id IS NULL OR workflow_id != ?) LIMIT 1', (opp, workflow_id))
            if cur.fetchone() is not None:
                return True
        except Exception:
            return True
    return False


def _ambiguous(conn, workflow_id):
    cols = _columns(conn, 'submissions')
    if 'workflow_id' not in cols:
        return False
    if 'adapter' not in cols or 'status' not in cols:
        cur = conn.execute('SELECT COUNT(*) FROM submissions WHERE workflow_id = ?', (workflow_id,))
        return cur.fetchone()[0] > 0
    fields = 'adapter, status'
    if 'requires_reconciliation' in cols:
        fields += ', requires_reconciliation'
    cur = conn.execute('SELECT ' + fields + ' FROM submissions WHERE workflow_id = ?', (workflow_id,))
    for row in cur.fetchall():
        adapter = row[0]
        status = row[1]
        recon = row[2] if len(row) > 2 else 0
        if recon:
            return True
        if adapter in (None, ''):
            real = True
        elif adapter == 'mock':
            real = False
        else:
            try:
                from radar.submissions.adapters import cls_for
                cls = cls_for(adapter)
                real = cls is None or bool(getattr(cls, 'real', False))
            except Exception:
                real = True
        if real and status in _AMBIGUOUS:
            return True
    if _cross_workflow_reconciliation(conn, workflow_id):
        return True
    return False


def _has_waiting_human_step(conn, workflow_id):
    if not _has_table(conn, 'workflow_steps'):
        return None
    cols = _columns(conn, 'workflow_steps')
    if 'status' not in cols or 'workflow_id' not in cols:
        return None
    cur = conn.execute('SELECT COUNT(*) FROM workflow_steps WHERE workflow_id = ? AND status = ?', (workflow_id, 'waiting_human'))
    return cur.fetchone()[0] > 0


def recover_stale(conn, now=None):
    ts = _now(now)
    cols = _columns(conn, 'workflows')
    if 'lease_until' not in cols:
        return {'recovered': [], 'count': 0, 'skipped': ['no lease_until column']}
    if not _has_table(conn, 'scheduler_recovery'):
        raise RuntimeError('scheduler_recovery table missing: apply migration 0024')
    cur = conn.execute('SELECT id FROM workflows WHERE status = ? AND lease_until IS NOT NULL AND datetime(lease_until) <= datetime(?)', ('running', ts))
    ids = [r[0] for r in cur.fetchall()]
    recovered = []
    skipped = []
    set_parts = ['status = ?', 'updated_at = ?', 'lease_until = NULL']
    for col in ('worker_id', 'leased_by', 'lease_owner', 'lease_holder'):
        if col in cols:
            set_parts.append(col + ' = NULL')
    set_sql = ', '.join(set_parts)
    for wid in ids:
        human = _has_waiting_human_step(conn, wid)
        if human is None:
            skipped.append(wid + ': waiting_human check unavailable; recovery held')
            continue
        target = 'waiting_human' if human else 'pending'
        reason = 'lease expired; human wait preserved' if human else 'lease expired'
        cur2 = conn.execute('UPDATE workflows SET ' + set_sql + ' WHERE id = ? AND status = ? AND lease_until IS NOT NULL AND datetime(lease_until) <= datetime(?)', (target, ts, wid, 'running', ts))
        if cur2.rowcount:
            if human:
                skipped.append(wid + ': waiting_human step; held for explicit resume')
            else:
                recovered.append(wid)
            conn.execute('INSERT INTO scheduler_recovery (workflow_id, recovered_at, from_status, reason) VALUES (?, ?, ?, ?) ON CONFLICT(workflow_id) DO UPDATE SET recovered_at = excluded.recovered_at, from_status = excluded.from_status, reason = excluded.reason', (wid, ts, 'running', reason))
    conn.commit()
    return {'recovered': recovered, 'count': len(recovered), 'skipped': skipped}


def run_due(conn, now=None, limit=DEFAULT_BATCH_LIMIT):
    ts = _now(now)
    recovery = recover_stale(conn, now=ts)
    summary = {'ran': [], 'recovered': recovery['recovered'], 'skipped': [], 'errors': [], 'due': 0, 'limit': limit, 'truncated': False}
    if recovery.get('skipped'):
        summary['skipped'].extend(recovery['skipped'])
    try:
        from radar.policy.engine import is_paused
        paused = is_paused(conn, 'all')
    except Exception as exc:
        summary['skipped'].append('pause lookup failed: ' + str(exc))
        return summary
    if paused:
        summary['skipped'].append('paused')
        return summary
    due = list_due(conn, now=ts, limit=limit)
    summary['due'] = len(due)
    summary['truncated'] = limit is not None and len(due) >= limit
    try:
        from radar.workflows import engine
    except Exception as exc:
        summary['errors'].append({'workflow_id': '', 'error': 'engine import: ' + str(exc)})
        return summary
    for wf in due:
        wid = wf.get('id')
        kind = wf.get('kind')
        if _ambiguous(conn, wid):
            summary['skipped'].append(wid + ': ambiguous real submission')
            continue
        try:
            result = engine.run(conn, wid)
            status = 'ran'
            if isinstance(result, dict):
                status = str(result.get('status') or result.get('state') or 'ran')
            summary['ran'].append({'workflow_id': wid, 'kind': kind, 'status': status})
        except Exception as exc:
            summary['errors'].append({'workflow_id': wid, 'error': str(exc)})
    return summary


__all__ = ['DEFAULT_BATCH_LIMIT', 'list_due', 'recover_stale', 'run_due']
