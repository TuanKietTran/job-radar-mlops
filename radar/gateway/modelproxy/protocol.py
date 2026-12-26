'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Text tool protocol for Model: calls travel as @@RUN lines, with a
run block form also accepted. Faithful port of protocol.ts.
'''

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

DQ = chr(34)
BS = chr(92)
NL = chr(10)
TAB = chr(9)

@dataclass(frozen=True)
class ToolDef:
    name: str
    description: str | None = None
    parameters: Any = None

@dataclass(frozen=True)
class RunCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

@dataclass(frozen=True)
class ParsedRuns:
    text: str
    calls: list[RunCall] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

def _type_label(schema: Any) -> str:
    if not isinstance(schema, dict):
        return 'any'
    enum = schema.get('enum')
    if isinstance(enum, list) and 0 < len(enum) <= 8:
        return '|'.join(json.dumps(value) for value in enum)
    union = schema.get('anyOf') or schema.get('oneOf')
    if isinstance(union, list) and union:
        return '|'.join(dict.fromkeys(_type_label(item) for item in union))
    typ = schema.get('type')
    if isinstance(typ, list):
        typ = '|'.join(str(item) for item in typ)
    if typ == 'array':
        return _type_label(schema.get('items')) + '[]'
    return typ if isinstance(typ, str) and typ else 'any'

def signature(tool: ToolDef) -> str:
    schema = tool.parameters if isinstance(tool.parameters, dict) else {}
    required = set(schema.get('required') or [])
    props = schema.get('properties') or {}
    args = [key + ('' if key in required else '?') + ': ' + _type_label(v) for key, v in props.items()]
    return tool.name + '(' + ', '.join(args) + ')'

def _first_sentence(text: str, max_chars: int) -> str:
    flat = ' '.join(text.split())
    cut = next((i for i in range(1, len(flat)) if flat[i] in (' ', TAB, NL, chr(13)) and flat[i - 1] in '.!?'), -1)
    sentence = flat[:cut] if cut > 0 else flat
    if len(sentence) > max_chars:
        sentence = sentence[: max_chars - 1] + '…'
    return sentence

def render_tools(tools: list[ToolDef], desc_chars: int = 140) -> str:
    lines = []
    for tool in tools:
        desc = _first_sentence(tool.description or '', desc_chars)
        sig = signature(tool)
        lines.append('- ' + sig + (' - ' + desc if desc else ''))
    return NL.join(lines)

def _end_of_json_object(text: str, start: int) -> int:
    depth = 0
    in_string = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == BS:
                i += 2
                continue
            if ch == DQ:
                in_string = False
            i += 1
            continue
        if ch == DQ:
            in_string = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1

def _validate(raw: str, tools_by_name: dict[str, ToolDef]) -> RunCall | str:
    try:
        parsed = json.loads(raw)
    except ValueError:
        return 'not valid JSON: ' + raw[:80]
    if not isinstance(parsed, dict) or not isinstance(parsed.get('name'), str):
        return 'missing ' + DQ + 'name' + DQ
    name = parsed['name']
    tool = tools_by_name.get(name)
    if tool is None:
        return 'unknown tool ' + DQ + name + DQ + ' (available: ' + ', '.join(tools_by_name) + ')'
    args = parsed.get('arguments')
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return DQ + 'arguments' + DQ + ' for ' + name + ' must be an object'
    schema = tool.parameters if isinstance(tool.parameters, dict) else {}
    required = schema.get('required') or []
    missing = [key for key in required if key not in args]
    if missing:
        return name + ' is missing required argument(s): ' + ', '.join(missing)
    return RunCall(name=name, arguments=args)

def parse_runs(text: str, tools: list[ToolDef]) -> ParsedRuns:
    by_name = {tool.name: tool for tool in tools}
    calls: list[RunCall] = []
    errors: list[str] = []
    seen: set[str] = set()

    def accept(raw: str) -> None:
        result = _validate(raw, by_name)
        if isinstance(result, str):
            errors.append(result)
            return
        key = result.name + chr(0) + json.dumps(result.arguments)
        if key in seen:
            return
        seen.add(key)
        calls.append(result)

    parts: list[str] = []
    cursor = 0
    pos = 0
    while True:
        idx = text.find('@@RUN', pos)
        if idx < 0:
            break
        after = idx + 5
        if after < len(text) and (text[after].isalnum() or text[after] == '_'):
            pos = after
            continue
        parts.append(text[cursor:idx])
        start = after
        while start < len(text) and text[start] in (' ', TAB):
            start += 1
        if start >= len(text) or text[start] != '{':
            errors.append('@@RUN must be followed by a JSON object')
            cursor = start
            pos = start
            continue
        end = _end_of_json_object(text, start)
        if end < 0:
            errors.append('unterminated JSON after @@RUN')
            cursor = len(text)
            break
        accept(text[start:end])
        cursor = end
        pos = end
    parts.append(text[cursor:])
    remaining = ''.join(parts)
    while True:
        open_idx = remaining.find('<run>')
        if open_idx < 0:
            break
        close_idx = remaining.find('</run>', open_idx + 5)
        if close_idx < 0:
            break
        accept(remaining[open_idx + 5 : close_idx].strip())
        remaining = remaining[:open_idx] + remaining[close_idx + 6 :]
    while NL * 3 in remaining:
        remaining = remaining.replace(NL * 3, NL * 2)
    return ParsedRuns(text=remaining.strip(), calls=calls, errors=errors)

FORMAT_REMINDER = ('Reply again using exactly one line per call: @@RUN {' + DQ + 'name' + DQ + ':' + DQ + '<tool>' + DQ + ',' + DQ + 'arguments' + DQ + ':{...}} (JSON on one line, exact tool and argument names), or answer in plain text if no tool is needed.')

def correction_message(errors: list[str]) -> str:
    return 'I could not run your request: ' + '; '.join(errors) + '.' + NL + FORMAT_REMINDER

renderTools = render_tools
parseRuns = parse_runs

__all__ = ['ToolDef', 'RunCall', 'ParsedRuns', 'signature', 'render_tools', 'renderTools', 'parse_runs', 'parseRuns', 'FORMAT_REMINDER', 'correction_message']
