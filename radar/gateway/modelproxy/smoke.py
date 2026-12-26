'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Opt-in live smoke for ModelProxyClient. Never run in pytest.

Usage (opt-in, live only):
  MODEL_PROXY_CONFIG=$HOME/.config/model-proxy/model-proxy.json .venv/bin/python -m radar.gateway.modelproxy.smoke

Sends ONE short prompt, runs the ONE @@RUN tool call Model asks for
(allow-listed below, nothing else is executed), sends the OUTPUT back
as a second turn, and prints a JSON report of the actual response or
the actual error. Never prints the API key or any credential.
'''

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from typing import Any

from .client import ModelProxyClient
from .config import ModelConfigError, load_config
from .protocol import ToolDef, parse_runs

PROMPT = (
    'You are Model, I am your hands on my laptop. '
    'Reply with exactly one line and nothing else: '
    '@@RUN {"name": "bash", "arguments": {"command": "echo smoke-ok"}}'
)
ALLOWED_TOOL = 'bash'
ALLOWED_COMMAND = 'echo smoke-ok'
PREVIEW_CHARS = 500
TOOL_TIMEOUT_S = 10.0

BASH_TOOL = ToolDef(
    name='bash',
    description='Execute a bash command in the current working directory.',
    parameters={
        'type': 'object',
        'properties': {'command': {'type': 'string'}},
        'required': ['command'],
    },
)


def _preview(text: str | None) -> str:
    text = text or ''
    if len(text) > PREVIEW_CHARS:
        return text[:PREVIEW_CHARS] + '...'
    return text


def _redact(text: str, secret: str | None) -> str:
    if text and secret:
        return text.replace(secret, '[redacted]')
    return text


def _redact_value(value: Any, secret: str | None) -> Any:
    if not secret:
        return value
    if isinstance(value, str):
        return value.replace(secret, '[redacted]')
    if isinstance(value, dict):
        return {_redact_value(k, secret): _redact_value(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_value(v, secret) for v in value]
    if isinstance(value, set):
        return {_redact_value(v, secret) for v in value}
    return value


def _reply_text(reply: Any) -> str:
    if reply is None:
        return ''
    if isinstance(reply, str):
        return reply
    if isinstance(reply, dict):
        return str(reply.get('text') or '')
    return str(getattr(reply, 'text', '') or '')


def _tool_calls(reply: Any, text: str) -> list[dict[str, Any]]:
    raw = (reply.get('tool_calls') if isinstance(reply, dict) else getattr(reply, 'tool_calls', None)) or []
    calls: list[dict[str, Any]] = []
    for call in raw:
        if isinstance(call, dict):
            name = call.get('name')
            args = call.get('arguments') or {}
        else:
            name = getattr(call, 'name', None)
            args = getattr(call, 'arguments', None) or {}
        if isinstance(name, str) and isinstance(args, dict):
            calls.append({'name': name, 'arguments': args})
    if not calls and text:
        parsed = parse_runs(text, [BASH_TOOL])
        calls = [{'name': c.name, 'arguments': c.arguments} for c in parsed.calls]
    return calls


def run_smoke(prompt: str | None = None, conversation_id: str | None = None) -> dict[str, Any]:
    conv = conversation_id or 'smoke-' + uuid.uuid4().hex[:12]
    report: dict[str, Any] = {'ok': False, 'conversation_id': conv}
    secret: str | None = None
    try:
        config = load_config()
    except ModelConfigError as exc:
        report['error'] = _redact(str(exc), None)
        return report
    secret = config.api_key
    client = None
    try:
        client = ModelProxyClient(config)
        reply = client.chat(
            [{'role': 'user', 'content': prompt or PROMPT}],
            tools=[BASH_TOOL],
            conversation_id=conv,
        )
    except NotImplementedError as exc:
        report['error'] = 'ModelProxyClient not implemented yet: ' + _redact(str(exc), secret)
        return report
    except Exception as exc:
        report['error'] = _redact(str(exc), secret)
        return report
    text = _reply_text(reply)
    report['session_id'] = _redact_value(reply.get('session_id') if isinstance(reply, dict) else getattr(reply, 'session_id', None), secret)
    report['recoveries'] = _redact_value(list((reply.get('recoveries') if isinstance(reply, dict) else getattr(reply, 'recoveries', [])) or []), secret)
    report['reply'] = _redact(_preview(text), secret)
    calls = _tool_calls(reply, text)
    if not calls:
        report['error'] = 'no @@RUN tool call in reply'
        return report
    call = calls[0]
    report['tool_call'] = _redact_value(call, secret)
    if len(calls) > 1:
        report['error'] = 'more than one @@RUN tool call in reply; only one is run'
        return report
    command = call['arguments'].get('command')
    if call['name'] != ALLOWED_TOOL or command != ALLOWED_COMMAND:
        report['error'] = _redact('refused tool call outside smoke allow-list: ' + call['name'], secret)
        return report
    try:
        done = subprocess.run(
            ['bash', '-c', ALLOWED_COMMAND],
            capture_output=True, text=True, timeout=TOOL_TIMEOUT_S,
        )
        output = (done.stdout or '').strip()
        report['tool_output'] = _redact(_preview(output), secret)
        if done.returncode != 0 or output != 'smoke-ok':
            report['error'] = 'tool call failed: exit ' + str(done.returncode)
            return report
    except Exception as exc:
        report['error'] = 'tool call failed: ' + _redact(str(exc), secret)
        return report
    try:
        final = client.chat(
            [{'role': 'user', 'content': 'OUTPUT (bash, ok):\n' + output}],
            tools=[BASH_TOOL],
            conversation_id=conv,
        )
    except Exception as exc:
        report['error'] = 'second turn failed: ' + _redact(str(exc), secret)
        return report
    finally:
        retire = getattr(client, 'retire', None)
        if callable(retire):
            try:
                retire(conv)
            except Exception:
                pass
    final_text = _reply_text(final)
    report['final_reply'] = _redact(_preview(final_text), secret)
    if not final_text.strip():
        report['error'] = 'empty final reply after tool round trip'
        return report
    report['ok'] = True
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='radar.gateway.modelproxy.smoke')
    parser.add_argument('--prompt', default=None, help='override the short smoke prompt')
    parser.add_argument('--conversation-id', default=None)
    args = parser.parse_args(argv)
    report = run_smoke(prompt=args.prompt, conversation_id=args.conversation_id)
    print(json.dumps(report, indent=2, default=str))
    if report.get('ok'):
        return 0
    error = str(report.get('error') or '')
    if 'not implemented' in error or 'model-proxy: cannot' in error or 'ModelConfigError' in error:
        return 2
    return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
