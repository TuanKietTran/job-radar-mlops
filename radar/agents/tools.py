"""Owned, extensible engineering tools with explicit capabilities and journaling.

Every model-selected tool passes through ``execute``. Commands are disabled
without an owner command-prefix configuration AND an agent capability grant.
Commands are trusted code running as the worker user, not a security sandbox.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from radar import audit
from radar.agents import store
from radar.agents.execution_policy import ExecutionPolicy
from radar.db import dumps, loads, now


class ToolUncertain(RuntimeError):
    """A command may have run before a worker died; owner reconciliation needed."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    capability: str
    parameters: dict
    handler: Callable
    replay_safe: bool = True
    transactional: bool = False


_TOOLS: dict[str, Tool] = {}


def register(tool: Tool):
    if tool.name in _TOOLS:
        raise ValueError('tool already registered: ' + tool.name)
    _TOOLS[tool.name] = tool
    return tool


def capabilities(agent):
    """An omitted grant means read/coordination; writes and commands are opt-in."""
    meta = (agent or {}).get('meta') or {}
    granted = meta.get('tool_capabilities', ['coordination', 'workspace.read'])
    if not isinstance(granted, list) or any(not isinstance(c, str) for c in granted):
        raise ValueError('tool_capabilities must be a list of capability names')
    return set(granted)


def descriptions(agent=None):
    grants = capabilities(agent)
    return [{'name': t.name, 'description': t.description, 'parameters': t.parameters}
            for t in _TOOLS.values() if t.capability in grants]


def _finish(ctx, call_id, status, result):
    ctx.conn.execute(
        'UPDATE agent_tool_calls SET status=?,result=?,error=?,finished_at=? WHERE task_id=? AND call_id=?',
        (status, dumps(result), result.get('error'), now(), ctx.task_id, call_id))
    ctx.conn.commit()


def execute(ctx, name: str, arguments: dict, *, call_id: str):
    ctx.ensure_active()
    if not isinstance(arguments, dict) or not isinstance(call_id, str) or not call_id:
        raise ValueError('tool call requires an id and object arguments')
    tool = _TOOLS.get(name)
    if tool is None:
        audit.record(ctx.conn, ctx.agent_id or 'runtime', 'tool.denied', ctx.task_id, {'tool': str(name), 'reason': 'unknown tool'})
        raise ValueError('unknown tool: ' + str(name))
    if tool.capability not in capabilities(ctx.agent):
        audit.record(ctx.conn, ctx.agent_id or 'runtime', 'tool.denied', ctx.task_id,
                     {'tool': name, 'reason': 'missing capability', 'capability': tool.capability})
        raise PermissionError('agent lacks capability: ' + tool.capability)
    encoded = json.dumps(arguments, sort_keys=True)
    prior = ctx.conn.execute('SELECT * FROM agent_tool_calls WHERE task_id=? AND call_id=?',
                             (ctx.task_id, call_id)).fetchone()
    if prior:
        if prior['tool'] != name or prior['arguments'] != encoded:
            raise ValueError('tool call id reused with different arguments')
        if prior['status'] in ('done', 'failed'):
            return loads(prior['result'])
        if not tool.replay_safe and not tool.transactional:
            raise ToolUncertain('previous command outcome is uncertain; reconcile call ' + call_id)
    else:
        ctx.conn.execute(
            'INSERT INTO agent_tool_calls(task_id,call_id,tool,arguments,status,started_at) VALUES(?,?,?,?,?,?)',
            (ctx.task_id, call_id, name, encoded, 'running', now()))
        ctx.conn.commit()
    audit.record(ctx.conn, ctx.agent_id or 'runtime', 'tool.started', ctx.task_id,
                 {'call_id': call_id, 'tool': name, 'capability': tool.capability})
    started = time.monotonic()
    try:
        if tool.transactional:
            # Specialist creation and the recorded result commit together. A
            # restart cannot create duplicate children with the same call id.
            with ctx.delegation_batch():
                result = tool.handler(ctx, arguments)
                _finish(ctx, call_id, 'done', result)
        else:
            result = tool.handler(ctx, arguments)
            _finish(ctx, call_id, 'done', result)
    except Exception as exc:
        # A command interrupted by a lost lease is deliberately left running:
        # the next owner must reconcile it instead of executing it twice.
        if not tool.replay_safe and not tool.transactional:
            raise ToolUncertain('command did not report a durable outcome; reconcile call ' + call_id) from exc
        result = {'error': type(exc).__name__ + ': ' + str(exc)}
        _finish(ctx, call_id, 'failed', result)
    finally:
        duration = int((time.monotonic() - started) * 1000)
        store.record_usage(ctx.conn, ctx.agent_id or 'runtime', ctx.task_id, 0, 0,
                           duration_ms=duration, tool=name)
    audit.record(ctx.conn, ctx.agent_id or 'runtime', 'tool.finished', ctx.task_id,
                 {'call_id': call_id, 'tool': name, 'ok': 'error' not in result})
    return result


def _path(args, key='path'):
    policy = ExecutionPolicy.from_env()
    if policy.workspace is None:
        raise PermissionError('set RADAR_AGENT_WORKSPACE to enable repository tools')
    if not policy.workspace.is_dir():
        raise ValueError('configured workspace does not exist')
    supplied = args.get(key, '.')
    if not isinstance(supplied, str):
        raise ValueError(key + ' must be a string')
    candidate = (policy.workspace / supplied).resolve()
    if not candidate.is_relative_to(policy.workspace):
        raise PermissionError('path escapes the configured workspace')
    # Git internals and credential files need ordinary Git/credential tooling,
    # never model-generated writes or reads through the file tools.
    parts = candidate.relative_to(policy.workspace).parts
    if any(p == '.git' or p == '.ssh' or p == '.aws' or p.startswith('.env') for p in parts):
        raise PermissionError('credential and Git-internal paths are protected')
    return policy, candidate


def _list(ctx, args):
    policy, path = _path(args)
    if not path.is_dir():
        raise ValueError('path must be a directory')
    return {'entries': [{'path': str(p.relative_to(policy.workspace)),
                          'kind': 'symlink' if p.is_symlink() else ('directory' if p.is_dir() else 'file')}
                         for p in sorted(path.iterdir())]}


def _read(ctx, args):
    policy, path = _path(args)
    data = path.read_bytes()
    if len(data) > policy.output_bytes:
        raise ValueError('file exceeds RADAR_AGENT_OUTPUT_BYTES; request a smaller file')
    return {'path': str(path.relative_to(policy.workspace)), 'text': data.decode('utf-8'),
            'sha256': hashlib.sha256(data).hexdigest()}


def _write(ctx, args):
    policy, path = _path(args)
    text = args.get('text')
    if not isinstance(text, str):
        raise ValueError('text must be a string')
    if path == policy.workspace:
        raise ValueError('cannot write the workspace directory')
    content = text.encode('utf-8')
    digest = hashlib.sha256(content).hexdigest()
    prior = path.read_bytes() if path.exists() else None
    expected = args.get('expected_sha256')
    if prior is not None and hashlib.sha256(prior).hexdigest() != expected and prior != content:
        raise ValueError('file changed; read it and supply expected_sha256 before overwriting')
    if prior is None and expected is not None:
        raise ValueError('file no longer exists')
    ctx.ensure_active()
    if not ctx.claim_path(str(path)):
        raise PermissionError('artifact path is owned by another agent')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.radar-write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        ctx.ensure_active()
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    artifact = ctx.artifact('workspace.file', {'sha256': digest}, path=str(path))
    return {'path': str(path.relative_to(policy.workspace)), 'sha256': digest, 'artifact_id': artifact['id']}


def _release(ctx, args):
    _, path = _path(args)
    return {'released': ctx.release_path(str(path))}


def _command(ctx, args):
    policy, cwd = _path(args, 'cwd')
    argv = args.get('argv')
    if not isinstance(argv, list) or not argv or any(not isinstance(s, str) or '\x00' in s for s in argv):
        raise ValueError('argv must be a nonempty list of strings')
    if not any(argv[:len(prefix)] == prefix for prefix in policy.command_prefixes):
        raise PermissionError('command does not match RADAR_AGENT_COMMAND_PREFIXES')
    # Owner-selected prefixes run trusted code. Never invoke an implicit shell,
    # forward model-supplied environment, or expose worker credential variables.
    env = {k: v for k, v in os.environ.items() if k in ('PATH', 'LANG', 'LC_ALL', 'TZ')}
    with tempfile.TemporaryFile() as out:
        process = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                   stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + policy.command_timeout_seconds
        try:
            while process.poll() is None:
                ctx.ensure_active()
                if time.monotonic() >= deadline:
                    raise TimeoutError('command reached RADAR_AGENT_COMMAND_TIMEOUT_SECONDS')
                time.sleep(0.05)
        except BaseException:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise
        out.seek(0)
        raw = out.read(policy.output_bytes + 1)
    return {'returncode': process.returncode, 'output': raw[:policy.output_bytes].decode('utf-8', errors='replace'),
            'truncated': len(raw) > policy.output_bytes}


def _delegate(ctx, args):
    objective = args.get('objective')
    role = args.get('role') or 'specialist'
    if not isinstance(objective, str) or not objective.strip() or not isinstance(role, str):
        raise ValueError('delegation requires an objective and role')
    skill = args.get('skill') or 'engineering.execute'
    from radar.agents.skills import get_skill
    get_skill(skill)
    child = ctx.spawn(role, [skill])
    task_id = ctx.delegate(objective, skill, args.get('input') or {'objective': objective},
                           agent_id=child['id'], depends_on=args.get('depends_on') or [])
    return {'agent_id': child['id'], 'task_id': task_id}


def _send(ctx, args):
    if not store.get_agent(ctx.conn, args.get('to_agent')) or not isinstance(args.get('body'), str):
        raise ValueError('message requires an existing to_agent and string body')
    return ctx.send(args['to_agent'], args['body'])


def _remember(ctx, args):
    key = args.get('key')
    if not isinstance(key, str) or not key:
        raise ValueError('memory requires a nonempty key')
    ctx.conn.execute('INSERT INTO agent_memory(agent_id,key,value,updated_at) VALUES(?,?,?,?) '
                     'ON CONFLICT(agent_id,key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at',
                     (ctx.agent_id, key, dumps(args.get('value')), now()))
    ctx.conn.commit()
    return {'key': key, 'stored': True}


def _recall(ctx, args):
    row = ctx.conn.execute('SELECT value FROM agent_memory WHERE agent_id=? AND key=?',
                            (ctx.agent_id, args.get('key'))).fetchone()
    return {'key': args.get('key'), 'value': loads(row['value']) if row else None}


def _schema(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


_STR = {'type': 'string'}
register(Tool('workspace_list', 'List a directory inside the configured repository.', 'workspace.read',
              _schema({'path': _STR}), _list))
register(Tool('workspace_read', 'Read a UTF-8 file and its content hash.', 'workspace.read',
              _schema({'path': _STR}, ['path']), _read))
register(Tool('workspace_write', 'Atomically write a file; existing files require their expected hash. Claims ownership.', 'workspace.write',
              _schema({'path': _STR, 'text': _STR, 'expected_sha256': _STR}, ['path', 'text']), _write))
register(Tool('workspace_release', 'Release this agent\'s file ownership after integration.', 'workspace.write',
              _schema({'path': _STR}, ['path']), _release))
register(Tool('workspace_command', 'Run an owner-permitted argv for Git, tests, builds, or analysis. No shell.', 'workspace.command',
              _schema({'cwd': _STR, 'argv': {'type': 'array', 'items': _STR}}, ['argv']), _command, replay_safe=False))
register(Tool('agent_delegate', 'Create a specialist with inherited capabilities and assign an objective or registered skill.', 'coordination',
              _schema({'role': _STR, 'objective': _STR, 'skill': _STR, 'input': {'type': 'object'},
                       'depends_on': {'type': 'array', 'items': _STR}}, ['objective']), _delegate, transactional=True))
register(Tool('agent_message', 'Send a message to an existing peer agent.', 'coordination',
              _schema({'to_agent': _STR, 'body': _STR}, ['to_agent', 'body']), _send, transactional=True))
register(Tool('agent_inbox', 'Read messages sent to this agent.', 'coordination', _schema({}), lambda ctx, args: {'messages': ctx.inbox()}))
register(Tool('memory_remember', 'Persist a fact or finding for this reusable agent.', 'coordination',
              _schema({'key': _STR, 'value': {}}, ['key', 'value']), _remember, transactional=True))
register(Tool('memory_recall', 'Retrieve a fact from this agent\'s persistent memory.', 'coordination',
              _schema({'key': _STR}, ['key']), _recall))
