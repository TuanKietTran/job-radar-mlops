'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Pure helpers for the model-proxy provider: Model keeps the conversation
server-side per session_id and the proxy forwards only the last user
message, so each turn sends just the messages Model has not seen yet.
Faithful port of session.ts lines 1-142.
'''
from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
from dataclasses import dataclass
from typing import Any

from .protocol import ToolDef, render_tools

__all__ = [
    'ModelBlock',
    'ModelMessage',
    'PlanLimits',
    'DEFAULT_LIMITS',
    'NO_TOOLS_NOTE',
    'CONTINUE_NOTE',
    'tool_preamble',
    'toolPreamble',
    'text_of',
    'textOf',
    'compact_system_prompt',
    'compactSystemPrompt',
    'clip',
    'format_message',
    'formatMessage',
    'conversation_key',
    'conversationKey',
    'new_session_id',
    'newSessionId',
]

# Accept both dataclass instances and plain dicts (and camelCase keys).
def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if not isinstance(obj, dict) and hasattr(obj, name):
            return getattr(obj, name)
    return default

@dataclass
class ModelBlock:
    # One content block; id pairs a toolCall with its result.
    type: str
    text: str | None = None
    name: str | None = None
    arguments: Any = None
    id: str | None = None

@dataclass
class ModelMessage:
    role: str
    content: Any
    tool_name: str | None = None
    is_error: bool = False
    tool_call_id: str | None = None

@dataclass
class PlanLimits:
    # Start a fresh Model chat after this many requests or characters sent.
    max_chars: int
    system_chars: int = 3600
    rotate_turns: int | None = None
    rotate_chars: int | None = None

DEFAULT_LIMITS = PlanLimits(max_chars=15000, system_chars=3600, rotate_turns=14, rotate_chars=45000)

NO_TOOLS_NOTE = 'Note: this chat is connected to a coding harness that cannot run host tools through this connection. Answer in plain text; do not emit tool calls.'

CONTINUE_NOTE = 'Continue the task. Request more tools with @@RUN lines, or give the final answer in plain text.'

def _as_tool_def(tool: Any) -> ToolDef:
    if isinstance(tool, ToolDef):
        return tool
    if isinstance(tool, dict):
        return ToolDef(name=tool.get('name') or '', description=tool.get('description'), parameters=tool.get('parameters'))
    return ToolDef(name=_get(tool, 'name') or '', description=_get(tool, 'description'), parameters=_get(tool, 'parameters'))

def tool_preamble(tools: list[Any]) -> str:
    return '\n'.join([
        "I'm working on my own laptop and I want you to be the brain while I act as your hands. I can run these tools on my laptop:",
        render_tools([_as_tool_def(tool) for tool in tools]),
        'Whenever you need me to run one, reply with a line in exactly this format, then stop and wait (several lines run several tools, in order):',
        '@@RUN {"name":"<tool>","arguments":{...}}',
        'Use the exact tool and argument names listed above, with the JSON on one line. I will run it and paste the result back starting with "OUTPUT". When you have enough information, answer normally in plain text. Thinking out loud before a request is fine.',
    ])

def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if content is None:
        return ''
    parts: list[str] = []
    for block in content:
        kind = _get(block, 'type')
        if kind == 'text':
            parts.append(_get(block, 'text') or '')
        elif kind == 'image':
            parts.append('[image]')
    return '\n'.join(part for part in parts if part)

SKILL_DESC_CHARS = 200

_SKILL_RE = re.compile(r'<skill>\s*<name>(.*?)</name>\s*<description>(.*?)</description>\s*<location>(.*?)</location>\s*</skill>', re.DOTALL)
_AVAILABLE_RE = re.compile(r'<available_skills>(.*?)</available_skills>', re.DOTALL)
_DOCS_RE = re.compile(r'<docs>(.*?)</docs>', re.DOTALL)
_MAIN_DOC_RE = re.compile(r'^- Main documentation: (.+)$', re.M)

def _unescape(text: str) -> str:
    return text.replace('&quot;', chr(34)).replace('&apos;', chr(39)).replace('&#39;', chr(39)).replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')

def compact_system_prompt(text: str) -> str:
    # Shrink harness's system prompt so it fits the small system budget: every
    # skill stays visible as one line (name, short description, path).
    def _skills(match: re.Match) -> str:
        lines: list[str] = []
        for found in _SKILL_RE.finditer(match.group(1)):
            flat = re.sub(r'\s+', ' ', _unescape(found.group(2))).strip()
            short = flat[:SKILL_DESC_CHARS - 1].rstrip() + '…' if len(flat) > SKILL_DESC_CHARS else flat
            lines.append(f'- {found.group(1).strip()}: {short} [{found.group(3).strip()}]')
        if not lines:
            return match.group(0)
        return '<available_skills>\n' + '\n'.join(lines) + '\n</available_skills>'
    out = _AVAILABLE_RE.sub(_skills, text)
    out = out.replace("Use the read tool to load a skill's file when the task matches its description.", "If the task matches a skill below, your FIRST tool call must be `read` on that skill's file, before running any other command. Do not guess commands the skill covers.")
    def _docs(match: re.Match) -> str:
        main = _MAIN_DOC_RE.search(match.group(1))
        if main is None:
            return match.group(0)
        return '<docs>Harness docs, only if asked about the harness itself: ' + main.group(1).strip() + '</docs>'
    return _DOCS_RE.sub(_docs, out)

def clip(text: str, max_chars: int) -> str:
    # Keep the head and tail of an oversized text so both ends survive.
    if max_chars <= 0:
        return ''
    if len(text) <= max_chars:
        return text
    marker = '\n[… clipped …]\n'
    if max_chars <= len(marker) + 8:
        return text[:max_chars]
    keep = max_chars - len(marker)
    head = math.ceil(keep * 0.6)
    return text[:head] + marker + text[len(text) - (keep - head):]

def format_message(message: Any, include_assistant: bool) -> str | None:
    # One line-block per message Model should see; assistant turns are Model's own.
    role = _get(message, 'role')
    content = _get(message, 'content')
    if role == 'assistant':
        if not include_assistant:
            return None
        lines: list[str] = []
        text = text_of(content).strip()
        if text:
            lines.append(text)
        if not isinstance(content, str) and content is not None:
            for block in content:
                if _get(block, 'type') == 'toolCall' and _get(block, 'name'):
                    args = _get(block, 'arguments')
                    lines.append('@@RUN ' + json.dumps({'name': _get(block, 'name'), 'arguments': args if args is not None else {}}, separators=(',', ':')))
        return 'Assistant: ' + '\n'.join(lines) if lines else None
    if role == 'toolResult':
        text = text_of(content).strip()
        tool_name = _get(message, 'tool_name', 'toolName') or 'tool'
        status = 'error' if _get(message, 'is_error', 'isError') else 'ok'
        return f'OUTPUT ({tool_name}, {status}):\n{text}'
    if role == 'system':
        return None
    text = text_of(content).strip()
    return text or None

def conversation_key(messages: list[Any], salt: str = '') -> str:
    first = next((item for item in messages if _get(item, 'role') == 'user'), None)
    text = text_of(_get(first, 'content'))[:2000] if first is not None else ''
    return hashlib.sha1((salt + chr(0) + text).encode('utf-8')).hexdigest()

def new_session_id() -> str:
    # The proxy accepts 1-64 ASCII letters, digits or hyphens.
    return 'sess-' + secrets.token_hex(6)

toolPreamble = tool_preamble
textOf = text_of
compactSystemPrompt = compact_system_prompt
formatMessage = format_message
conversationKey = conversation_key
newSessionId = new_session_id
