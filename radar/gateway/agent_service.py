'''Long-lived Radar agent service.

One internal agent, radar-agent, with SQLite chat sessions and a small
set of server-side Radar tools. Every model call goes through the
gateway so traces and cost are recorded under the agent name. The
agent has no submit tool and real submission stays off.
'''

from __future__ import annotations

import inspect
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from radar.matching.store import rank as rank_matches
from radar.opportunities.store import get as get_opportunity_record

AGENT_NAME = 'radar-agent'
PROMPT_ID = 'radar.agent'
PROMPT_VERSION = '1'
MAX_TOOL_TURNS = 8

SYSTEM_PROMPT = (
    'You are Radar internal intelligence agent. You help the owner '
    'discover, rank, research and draft proposals for opportunities '
    'using your tools. Use tools for counts, rankings and opportunity '
    'details instead of guessing. Research and drafting are enqueued '
    'as background tasks; report the task id when you get one. If a '
    'policy gate denies an action, relay the denial plainly. Real '
    'submission is off: you cannot submit, send or apply for anything, '
    'and you must never claim that you did.'
)


def _tool(name, description, properties, required=None):
    return {
        'type': 'function',
        'function': {
            'name': name,
            'description': description,
            'parameters': {
                'type': 'object',
                'properties': properties,
                'required': required or [],
            },
        },
    }


TOOLS = [
    _tool(
        'list_opportunities',
        'List opportunities, newest first.',
        {
            'limit': {'type': 'integer', 'description': 'Max rows, default 20.'},
            'status': {'type': 'string', 'description': 'Optional status filter.'},
        },
    ),
    _tool(
        'rank_opportunities',
        'Rank opportunities against the profile and return id and score pairs.',
        {
            'min_score': {'type': 'number', 'description': 'Minimum score, default 0.'},
            'limit': {'type': 'integer', 'description': 'Max rows, default 20.'},
        },
    ),
    _tool(
        'get_opportunity',
        'Get one opportunity by id.',
        {'opportunity_id': {'type': 'string'}},
        ['opportunity_id'],
    ),
    _tool(
        'research_opportunity',
        'Enqueue an opportunity.research task for one opportunity.',
        {'opportunity_id': {'type': 'string'}},
        ['opportunity_id'],
    ),
    _tool(
        'draft_proposal',
        'Enqueue a proposal.draft task for one opportunity, subject to policy.',
        {'opportunity_id': {'type': 'string'}},
        ['opportunity_id'],
    ),
    _tool('status', 'Counts of opportunities, ranked matches and agent sessions.', {}),
]

TOOL_NAMES = [tool['function']['name'] for tool in TOOLS]


def _now():
    return datetime.now(timezone.utc).isoformat()


def ensure_tables(conn):
    conn.execute(
        'CREATE TABLE IF NOT EXISTS agent_sessions ('
        'id TEXT PRIMARY KEY, title TEXT, created_at TEXT NOT NULL, '
        'updated_at TEXT NOT NULL)'
    )
    conn.execute(
        'CREATE TABLE IF NOT EXISTS agent_session_messages ('
        'id TEXT PRIMARY KEY, session_id TEXT NOT NULL, role TEXT NOT NULL, '
        'content TEXT, tool_name TEXT, tool_calls TEXT, created_at TEXT NOT NULL)'
    )
    conn.execute(
        'CREATE INDEX IF NOT EXISTS idx_agent_session_messages_session '
        'ON agent_session_messages(session_id, created_at)'
    )
    conn.commit()


def create_session(conn, title=None):
    ensure_tables(conn)
    session_id = uuid.uuid4().hex
    now = _now()
    conn.execute(
        'INSERT INTO agent_sessions (id, title, created_at, updated_at) '
        'VALUES (?, ?, ?, ?)',
        (session_id, title, now, now),
    )
    conn.commit()
    return {'id': session_id, 'title': title, 'created_at': now, 'updated_at': now, 'messages': []}


def _row_dict(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return dict(row)
    try:
        return dict(row)
    except (TypeError, ValueError):
        return {'value': row}


def get_session(conn, session_id):
    ensure_tables(conn)
    cur = conn.execute('SELECT * FROM agent_sessions WHERE id = ?', (session_id,))
    session = _row_dict(cur.fetchone())
    if session is None:
        return None
    cur = conn.execute(
        'SELECT * FROM agent_session_messages WHERE session_id = ? '
        'ORDER BY created_at, rowid',
        (session_id,),
    )
    messages = []
    for row in cur.fetchall():
        message = _row_dict(row)
        raw_calls = message.get('tool_calls')
        if raw_calls:
            try:
                message['tool_calls'] = json.loads(raw_calls)
            except (TypeError, ValueError):
                message['tool_calls'] = []
        else:
            message['tool_calls'] = []
        messages.append(message)
    session['messages'] = messages
    return session


def _save_message(conn, session_id, role, content, tool_name=None, tool_calls=None):
    message = {
        'id': uuid.uuid4().hex,
        'session_id': session_id,
        'role': role,
        'content': content,
        'tool_name': tool_name,
        'tool_calls': tool_calls or [],
        'created_at': _now(),
    }
    conn.execute(
        'INSERT INTO agent_session_messages '
        '(id, session_id, role, content, tool_name, tool_calls, created_at) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (
            message['id'], session_id, role, content, tool_name,
            json.dumps(tool_calls) if tool_calls else None, message['created_at'],
        ),
    )
    conn.execute(
        'UPDATE agent_sessions SET updated_at = ? WHERE id = ?',
        (message['created_at'], session_id),
    )
    conn.commit()
    return message


def _compact(value, depth=0):
    if isinstance(value, str):
        return value if len(value) <= 600 else value[:600] + '...'
    if isinstance(value, dict):
        if depth >= 3:
            return {str(k): _compact(v, depth + 1) for k, v in list(value.items())[:12]}
        return {str(k): _compact(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_compact(item, depth + 1) for item in list(value)[:25]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)


def _opp_summary(opp):
    if not isinstance(opp, dict):
        return _compact(opp)
    keys = (
        'id', 'opportunity_id', 'title', 'company', 'source', 'status',
        'category', 'canonical_url', 'url', 'score', 'created_at', 'deadline',
    )
    summary = {key: _compact(opp[key]) for key in keys if opp.get(key) is not None}
    return summary or _compact(opp)


def _list_opportunities(conn, limit, status):
    try:
        from radar.opportunities.store import list_opportunities
    except ImportError:
        list_opportunities = None
    rows = None
    if list_opportunities is not None:
        for call in (
            lambda: list_opportunities(conn, limit=limit),
            lambda: list_opportunities(conn, limit),
            lambda: list_opportunities(conn),
        ):
            try:
                rows = call()
                break
            except TypeError:
                continue
    if rows is None:
        cur = conn.execute('SELECT * FROM opportunities ORDER BY rowid DESC LIMIT ?', (limit,))
        rows = [_row_dict(row) for row in cur.fetchall()]
    items = [_opp_summary(row) for row in list(rows or [])]
    if status:
        items = [item for item in items if isinstance(item, dict) and item.get('status') == status]
    return items[:limit]


def _count(conn, table):
    try:
        cur = conn.execute('SELECT COUNT(*) FROM ' + table)
        row = cur.fetchone()
        return int(row[0]) if row else 0
    except Exception:
        return 0


def _enqueue(conn, skill, opportunity_id):
    payload = {'opportunity_id': opportunity_id}
    candidates = (
        'radar.agents.store', 'radar.agents.runtime', 'radar.agents.tasks',
        'radar.agents.queue', 'radar.tasks.store', 'radar.tasks',
    )
    names = ('enqueue_task', 'create_task', 'enqueue', 'add_task', 'delegate')
    import importlib
    for module_name in candidates:
        try:
            module = importlib.import_module(module_name)
        except Exception:
            continue
        for name in names:
            fn = getattr(module, name, None)
            if not callable(fn):
                continue
            params = inspect.signature(fn).parameters
            kwargs = {}
            values = {
                'conn': conn, 'skill': skill, 'skill_name': skill, 'name': skill,
                'title': skill + ': ' + str(opportunity_id), 'input': payload,
                'payload': payload, 'data': payload,
            }
            for key, value in values.items():
                if key in params:
                    kwargs[key] = value
            if 'conn' not in kwargs and 'skill' not in kwargs and 'name' not in kwargs:
                continue
            try:
                result = fn(**kwargs)
            except Exception as exc:
                return {'queued': False, 'skill': skill, 'opportunity_id': opportunity_id, 'error': str(exc)}
            task_id = result.get('id') if isinstance(result, dict) else result
            return {
                'queued': True, 'skill': skill, 'opportunity_id': opportunity_id,
                'task_id': str(task_id) if task_id is not None else None,
            }
    return {
        'queued': False, 'skill': skill, 'opportunity_id': opportunity_id,
        'error': 'no task queue entry point found',
    }


def execute_tool(conn, name, args=None):
    args = args or {}
    if name == 'list_opportunities':
        limit = max(1, min(int(args.get('limit') or 20), 100))
        items = _list_opportunities(conn, limit, args.get('status'))
        return {'opportunities': items, 'count': len(items)}
    if name == 'rank_opportunities':
        limit = max(1, min(int(args.get('limit') or 20), 100))
        ranked = rank_matches(conn, min_score=args.get('min_score', 0), limit=limit)
        matches = [
            {
                'opportunity_id': item.get('opportunity_id'),
                'score': item.get('score'),
                'title': item.get('title'),
                'status': item.get('status'),
            }
            for item in ranked
        ]
        return {'matches': matches, 'count': len(matches)}
    if name == 'get_opportunity':
        opp_id = args.get('opportunity_id') or args.get('id')
        opp = get_opportunity_record(conn, opp_id) if opp_id else None
        if opp is None:
            return {'error': 'unknown opportunity: ' + str(opp_id)}
        return {'opportunity': _compact(opp)}
    if name == 'research_opportunity':
        opp_id = args.get('opportunity_id') or args.get('id')
        if not opp_id or get_opportunity_record(conn, opp_id) is None:
            return {'error': 'unknown opportunity: ' + str(opp_id)}
        return _enqueue(conn, 'opportunity.research', opp_id)
    if name == 'draft_proposal':
        opp_id = args.get('opportunity_id') or args.get('id')
        if not opp_id or get_opportunity_record(conn, opp_id) is None:
            return {'error': 'unknown opportunity: ' + str(opp_id)}
        from radar.policy.engine import decide
        decision = decide(conn, 'draft_proposal', {'opportunity_id': opp_id})
        if isinstance(decision, dict) and decision.get('decision') == 'deny':
            reasons = decision.get('reasons') or []
            return {
                'queued': False,
                'error': 'policy denied draft_proposal: ' + '; '.join(str(r) for r in reasons),
                'policy': _compact(decision),
            }
        result = _enqueue(conn, 'proposal.draft', opp_id)
        result['policy'] = _compact(decision)
        return result
    if name == 'status':
        return {
            'agent': AGENT_NAME,
            'opportunities': _count(conn, 'opportunities'),
            'ranked': _count(conn, 'matches'),
            'sessions': _count(conn, 'agent_sessions'),
            'real_submissions': False,
        }
    return {'error': 'unknown tool: ' + str(name)}


def _gateway():
    try:
        from radar.gateway import get_gateway
    except ImportError:
        from radar.gateway.base import get_gateway
    return get_gateway()


def _complete(gateway, conn, messages):
    wanted = {
        'conn': conn, 'agent_id': AGENT_NAME, 'agent_name': AGENT_NAME,
        'prompt_id': PROMPT_ID, 'prompt_version': PROMPT_VERSION, 'tools': TOOLS,
    }
    try:
        params = inspect.signature(gateway.complete).parameters
    except (TypeError, ValueError):
        params = {}
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        kwargs = wanted
    else:
        kwargs = {key: value for key, value in wanted.items() if key in params}
    return gateway.complete(messages, **kwargs)


def _parse_tool_calls(completion):
    raw = getattr(completion, 'tool_calls', None)
    if raw is None and isinstance(completion, dict):
        raw = completion.get('tool_calls')
    calls = []
    for item in raw or []:
        if isinstance(item, dict):
            fn = item.get('function') or {}
            name = item.get('name') or fn.get('name')
            args = item.get('arguments', item.get('input', fn.get('arguments', {})))
            call_id = item.get('id')
        else:
            fn = getattr(item, 'function', None)
            name = getattr(item, 'name', None) or getattr(fn, 'name', None)
            args = getattr(item, 'arguments', None)
            if args is None:
                args = getattr(item, 'input', None)
            if args is None and fn is not None:
                args = getattr(fn, 'arguments', {})
            call_id = getattr(item, 'id', None)
        if isinstance(args, str):
            try:
                args = json.loads(args) if args.strip() else {}
            except ValueError:
                args = {}
        if name:
            calls.append({'id': call_id, 'name': name, 'arguments': args or {}})
    return calls


def _completion_text(completion):
    text = getattr(completion, 'text', None)
    if text is None and isinstance(completion, dict):
        text = completion.get('text') or completion.get('content')
    return text or ''


def post_message(conn, session_id, content, gateway=None):
    session = get_session(conn, session_id)
    if session is None:
        raise ValueError('unknown agent session: ' + str(session_id))
    _save_message(conn, session_id, 'user', content)
    history = [
        {'role': m['role'], 'content': m.get('content') or ''}
        for m in session['messages']
        if m.get('role') in ('user', 'assistant') and m.get('content')
    ]
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}] + history
    messages.append({'role': 'user', 'content': content})
    gw = gateway or _gateway()
    executed = []
    text = ''
    for _turn in range(MAX_TOOL_TURNS):
        completion = _complete(gw, conn, messages)
        calls = _parse_tool_calls(completion)
        text = _completion_text(completion)
        if not calls:
            break
        assistant_calls = [
            {
                'id': call['id'] or uuid.uuid4().hex,
                'type': 'function',
                'function': {
                    'name': call['name'],
                    'arguments': json.dumps(call['arguments']),
                },
            }
            for call in calls
        ]
        messages.append({'role': 'assistant', 'content': text, 'tool_calls': assistant_calls})
        for call, wire in zip(calls, assistant_calls):
            try:
                result = execute_tool(conn, call['name'], call['arguments'])
            except Exception as exc:
                result = {'error': str(exc)}
            record = {'name': call['name'], 'arguments': call['arguments'], 'result': result}
            executed.append(record)
            _save_message(
                conn, session_id, 'tool', json.dumps(result),
                tool_name=call['name'], tool_calls=[record],
            )
            messages.append({
                'role': 'tool', 'tool_call_id': wire['id'],
                'name': call['name'], 'content': json.dumps(result),
            })
    else:
        text = text or 'Stopped after ' + str(MAX_TOOL_TURNS) + ' tool turns.'
    if not text:
        text = 'No answer from the model.'
    message = _save_message(conn, session_id, 'assistant', text, tool_calls=executed)
    return {
        'session_id': session_id, 'message': message,
        'tool_calls': executed, 'session': get_session(conn, session_id),
    }


send_message = post_message
chat = post_message
