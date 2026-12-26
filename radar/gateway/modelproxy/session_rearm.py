'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Rearm digest for session.ts: after a Model chat breaks down, build the first
message of a fresh chat carrying the original task, latest message, a compact
digest of tool steps and the newest OUTPUT, so work continues, never restarts.
'''
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .protocol import ToolDef
from .session_text import NO_TOOLS_NOTE, ModelMessage, PlanLimits, clip, compact_system_prompt, text_of, tool_preamble
def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if not isinstance(obj, dict) and hasattr(obj, name):
            return getattr(obj, name)
    return default


@dataclass
class Step:
    name: str
    args: Any
    ok: bool = True
    result: str = ''
    answered: bool = False


def extract_steps(messages: list[Any]) -> list[Step]:
    steps: list[Step] = []
    by_id: dict[str, Step] = {}
    for message in messages:
        role = _get(message, 'role')
        content = _get(message, 'content')
        if role == 'assistant' and not isinstance(content, str):
            for block in content or []:
                if _get(block, 'type') != 'toolCall' or not _get(block, 'name'):
                    continue
                step = Step(name=_get(block, 'name'), args=_get(block, 'arguments') or {}, ok=True, result='', answered=False)
                steps.append(step)
                block_id = _get(block, 'id')
                if block_id:
                    by_id[block_id] = step
        elif role == 'toolResult':
            call_id = _get(message, 'tool_call_id', 'toolCallId')
            step = by_id.get(call_id) if call_id else None
            if step is None:
                step = next((s for s in steps if not s.answered), None)
            if step is None:
                continue
            step.ok = not _get(message, 'is_error', 'isError')
            step.result = text_of(content).strip()
            step.answered = True
    return steps


def trailing_results(messages: list[Any]) -> list[Any]:
    start = len(messages)
    while start > 0 and _get(messages[start - 1], 'role') == 'toolResult':
        start -= 1
    return messages[start:]


REARM_RESULT_CHARS = 300
REARM_ARGS_CHARS = 160
REARM_LATEST_OUTPUT_CHARS = 1200
REARM_MAX_STEPS = 8
REARM_INTRO = 'My last chat with you broke down partway through this task, so I opened this fresh one. Here is where we stand; carry on from it.'
REARM_TAIL = 'Continue from here with the next step: reply with one @@RUN line for the tool you need next, or answer in plain text if the work is already done. Do not start over or repeat the steps above.'
REARM_TAIL_PLAIN = 'Continue from here with the next step, in plain text.'


def _one_line(text: str, max_chars: int) -> str:
    flat = re.sub(r'\s+', ' ', text).strip()
    return flat if len(flat) <= max_chars else flat[:max(0, max_chars - 1)].rstrip() + '…'


_PATH_KEYS = ['path', 'file_path', 'filePath', 'file', 'filename', 'target', 'directory', 'dir', 'cwd']
_CHANGING_TOOL = re.compile(r'write|edit|patch|create|append|replace|delete|remove|move|rename|mkdir', re.I)


def _touched_files(steps: list[Step]) -> dict[str, list[str]]:
    looked: dict[str, bool] = {}
    changed: dict[str, bool] = {}
    for step in steps:
        if not step.answered or not isinstance(step.args, dict):
            continue
        for key in _PATH_KEYS:
            value = step.args.get(key)
            if not isinstance(value, str) or not value.strip():
                continue
            target = changed if _CHANGING_TOOL.search(step.name) and step.ok else looked
            target.pop(value, None)
            target[value] = True
    for name in changed:
        looked.pop(name, None)
    return {'looked': list(looked)[-6:], 'changed': list(changed)[-6:]}


def _step_line(step: Step, index: int) -> str:
    args = _one_line(json.dumps(step.args or {}), REARM_ARGS_CHARS)
    verdict = 'no result' if not step.answered else ('OK' if step.ok else 'ERR')
    detail = f": {_one_line(step.result, REARM_RESULT_CHARS)}" if step.answered and step.result else ''
    return f'{index}. {step.name} {args} -> {verdict}{detail}'


def _progress_section(steps: list[Step], cwd: str | None, budget: int, max_steps: int) -> str:
    files = _touched_files(steps)
    state = [
        f'Working directory: {cwd}' if cwd else '',
        f"Files changed: {', '.join(files['changed'])}" if files['changed'] else '',
        f"Files looked at: {', '.join(files['looked'])}" if files['looked'] else '',
        'Remaining: whatever part of my request is not covered by these steps yet.',
    ]
    state = [s for s in state if s]
    shown = steps[-max_steps:]
    first = len(steps) - len(shown) + 1
    lines = [_step_line(step, first + i) for i, step in enumerate(shown)]
    def build(from_: int) -> str:
        hidden = len(steps) - (len(lines) - from_)
        header = 'Progress so far: nothing has been run yet.' if not steps else f"Progress so far ({len(steps)} step{'s' if len(steps) != 1 else ''} done{', ' + str(hidden) + ' older not shown' if hidden > 0 else ''}), oldest first:"
        return '\n'.join([header, *lines[from_:], *state])
    from_ = 0
    while from_ < len(lines) and len(build(from_)) > budget:
        from_ += 1
    return clip(build(from_), budget)


@dataclass
class RearmOptions:
    messages: list[Any]
    limits: Any
    tools: list[Any] = field(default_factory=list)
    system_prompt: str | None = None
    cwd: str | None = None
    max_steps: int | None = None


def build_rearm_content(options: RearmOptions) -> str:
    limits = options.limits
    tools = options.tools or []
    sep = '\n\n'
    max_chars = _get(limits, 'max_chars', 'maxChars')
    convo = [m for m in options.messages if _get(m, 'role') != 'system']
    users = [text_of(_get(m, 'content')).strip() for m in convo if _get(m, 'role') == 'user']
    users = [u for u in users if u]
    original = users[0] if users else ''
    latest = users[-1] if len(users) > 1 else ''
    steps = extract_steps(convo)
    outputs = trailing_results(convo)
    head = tool_preamble(tools) if tools else NO_TOOLS_NOTE
    tail = REARM_TAIL if tools else REARM_TAIL_PLAIN
    room = max_chars - (len(head) + len(REARM_INTRO) + len(tail)) - len(sep) * 7
    if room < 200:
        return f"{clip(head, max(0, max_chars - len(tail) - len(sep)))}{sep}{tail}"
    task_budget = min(len(original) + len(latest) + 80, int(room * 0.35))
    task = ''
    if original:
        if latest:
            latest_share = min(len(latest), task_budget // 3)
            original_share = max(0, task_budget - 60 - latest_share)
            task = f'My original request:\n{clip(original, original_share)}{sep}My latest message:\n{clip(latest, latest_share)}'
        else:
            task = f'My request:\n{clip(original, max(0, task_budget - 20))}'
    background = ''
    if options.system_prompt and options.system_prompt.strip():
        budget = min(_get(limits, 'system_chars', 'systemChars'), int(room * 0.2))
        background = f'Background on how I like the work done:\n{clip(compact_system_prompt(options.system_prompt.strip()), budget)}'
    latest_output = ''
    if outputs:
        names = ', '.join(_get(m, 'tool_name', 'toolName') or 'tool' for m in outputs)
        failed = any(_get(m, 'is_error', 'isError') for m in outputs)
        budget = min(REARM_LATEST_OUTPUT_CHARS, int(room * 0.3))
        joined = '\n---\n'.join(text_of(_get(m, 'content')).strip() for m in outputs)
        latest_output = f"Latest OUTPUT ({names}, {'error' if failed else 'ok'}), the result you have not acted on yet:\n{clip(joined, budget)}"
    progress_budget = max(80, room - len(task) - len(background) - len(latest_output))
    progress = _progress_section(steps, options.cwd, progress_budget, options.max_steps or REARM_MAX_STEPS)
    body = sep.join(p for p in [head, REARM_INTRO, background, task, progress, latest_output] if p)
    return f'{body}{sep}{tail}' if len(body) + len(sep) + len(tail) <= max_chars else f"{clip(body, max_chars - len(tail) - len(sep))}{sep}{tail}"
