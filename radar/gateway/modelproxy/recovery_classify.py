'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Pure classification for a Model that stops following the work: name the
failure, or ok. Faithful port of recovery.ts lines 1-296 (classifier,
phrases and transcript helpers only; the nudge and ladder live in
recovery.py).
'''

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from .protocol import RunCall, ToolDef
from .session_rearm import trailing_results
from .session_text import text_of
from .stream import is_refusal, is_transient

__all__ = [
    'DEFAULT_MAX_RECOVERIES',
    'MAX_RECOVERIES_LIMIT',
    'MAX_FORMAT_RETRIES',
    'TRANSIENT_BACKOFF_MS',
    'REARM_BACKOFF_MS',
    'FailureKind',
    'Classification',
    'Attempt',
    'ToolOutput',
    'ClassifyInput',
    'claims_no_ability',
    'output_wants_more',
    'classify',
    'history_from_transcript',
    'last_tool_output',
]

DEFAULT_MAX_RECOVERIES = 4
MAX_RECOVERIES_LIMIT = 10
MAX_FORMAT_RETRIES = 2
TRANSIENT_BACKOFF_MS = [5000, 15000, 30000]
REARM_BACKOFF_MS = 20000

FailureKind = Literal['ok', 'refusal', 'protocol-lost', 'looping', 'empty', 'transient']

# Regex building blocks (chr(92) is a backslash; no literal backslash or
# double quote appears in this file, so it survives the @@RUN transport).
_BS = chr(92)
_B = _BS + 'b'
_S = _BS + 's'
_D = _BS + 'd'
_W = _BS + 'w'
_N = _BS + 'n'
_APOS = '[' + chr(39) + chr(8217) + ']'

_STEM = re.compile('|'.join([
    _B + 'I' + _S + '*(?:can' + _APOS + '?t|cannot|can' + _S + '+not)' + _B,
    _B + 'I(?:' + _APOS + 'm|' + _S + '+am)' + _S + '+(?:not' + _S + '+able|unable|not' + _S + '+allowed|not' + _S + '+permitted|not' + _S + '+capable)' + _B,
    _B + 'I' + _S + '+(?:don' + _APOS + '?t|do' + _S + '+not)' + _S + '+(?:currently' + _S + '+|actually' + _S + '+)?have' + _B,
    _B + 'I' + _S + '+(?:lack|have' + _S + '+no)' + _B,
    _B + '(?:no|without' + _S + '+a)' + _S + '+(?:way|ability)' + _S + '+to' + _B,
]), re.IGNORECASE)

# An action on a thing that only a tool can reach.
_REACH = re.compile(_B + '(?:run|runn' + _W + '+|execut' + _W + '+|launch' + _W + '*|access' + _W + '*|open' + _W + '*|read' + _W + '*|writ' + _W + '+|edit' + _W + '*|modif' + _W + '+|brows' + _W + '+|control' + _W + '*|operat' + _W + '+|interact' + _W + '*|invok' + _W + '+|call' + _W + '*|perform' + _W + '*|abilit' + _W + '+|permission|capabilit' + _W + '+)' + _B + '[^.!?' + _N + ']{0,60}' + _B + '(?:commands?|code|scripts?|programs?|terminals?|shell|bash|files?|file' + _S + '?system|director(?:y|ies)|folders?|computers?|laptops?|machines?|systems?|desktops?|screens?|devices?|tools?|environments?|sandbox)' + _B, re.IGNORECASE)

_NO_TOOLS = re.compile(_B + 'I' + _S + '+(?:don' + _APOS + '?t|do' + _S + '+not)' + _S + '+(?:currently' + _S + '+)?have' + _S + '+(?:any' + _S + '+|those' + _S + '+|these' + _S + '+|the' + _S + '+)?(?:tools?|tool' + _S + '+access|terminal|shell)' + _B, re.IGNORECASE)

# A reasoned refusal is not a missing capability.
_REASONED = re.compile(_B + '(?:because|since|would|dangerous|destructive|harmful|unsafe|malicious|risky)' + _B, re.IGNORECASE)

# After a tool OUTPUT: handing the work back instead of asking for the tool.
_HAND_OFF = re.compile(_B + '(?:please' + _S + '+(?:run|execute|paste|share|send)' + _B + '|run' + _S + '+(?:the' + _S + '+following|these|this)' + _S + '+(?:commands?|script)' + _B + '|(?:paste|share|send|show)' + _S + '+(?:me' + _S + '+)?(?:the|its|that|their)' + _S + '+(?:output|results?)' + _B + '|let' + _S + '+me' + _S + '+know' + _S + '+(?:the|what)' + _S + '+(?:output|results?)' + _B + '|copy' + _S + '+(?:and|&)' + _S + '+paste)', re.IGNORECASE)

# After a tool OUTPUT: saying the output never arrived.
_LOST_OUTPUT = re.compile(_B + '(?:I' + _S + '+(?:don' + _APOS + '?t|do' + _S + '+not|didn' + _APOS + '?t|did' + _S + '+not|can' + _APOS + '?t|cannot|couldn' + _APOS + '?t|could' + _S + '+not)' + _S + '+(?:see|find|receive|get|have)' + _S + '+(?:any' + _S + '+|an' + _S + '+|the' + _S + '+)?(?:output|results?)' + _B + '|no' + _S + '+(?:output|results?)' + _S + '+(?:was|were|has' + _S + '+been|have' + _S + '+been|came)|(?:output|results?)' + _S + '+(?:is|are|was|were)' + _S + '+(?:missing|empty|cut' + _S + '+off|not' + _S + '+(?:shown|visible|included|provided)))', re.IGNORECASE)

# The last sentence announces a next action that was never sent.
_INTENT = re.compile('^' + '(?:(?:ok(?:ay)?|now|next|so|first|great|alright|then|good|right)[,.!]?' + _S + '+)*(?:[^.!?]{0,50}[,;]' + _S + '+)?' + '(?:let(?:' + _APOS + 's|' + _S + '+me' + _S + '+(?!know' + _B + '))|I(?:' + _APOS + 'll|' + _S + '+will|' + _APOS + 'm' + _S + '+going' + _S + '+to|' + _S + '+am' + _S + '+going' + _S + '+to|' + _S + '+need' + _S + '+to|' + _S + '+should)|we(?:' + _APOS + 'll|' + _S + '+will|' + _S + '+need' + _S + '+to|' + _S + '+should))' + _S + '*(?:(?:now|first|next|also|just|then|go' + _S + '+ahead' + _S + '+and)' + _S + '+)*(?:run|execute|check|read|open|edit|write|list|search|look|inspect|try|call|use|view|create|fix|install|find|grep|apply|update|modify|add|remove|delete|build|test|start|stop|make|change|replace)' + _B, re.IGNORECASE)

# A tool OUTPUT that itself says there is more to fetch.
_WANTS_MORE = re.compile('(?:use' + _S + '+offset=' + _D + '+' + _S + '+to' + _S + '+continue|' + _BS + '[' + '(?:output' + _S + ')?truncated|output' + _S + '+(?:was' + _S + ')?truncated|' + _B + 'more' + _S + '+(?:lines|results|output|matches|entries)' + _B + '|continue' + _S + '+(?:reading|with|from)' + _B + '|next' + _S + '+page' + _B + '|' + _B + 'page' + _S + '+' + _D + '+' + _S + '+of' + _S + '+' + _D + '+|' + _BS + '(' + _D + '+' + _S + '+more' + _B + ')', re.IGNORECASE)


@dataclass
class Classification:
    kind: FailureKind = 'ok'
    reason: str = ''


@dataclass
class Attempt:
    text: str = ''
    calls: list[RunCall] = field(default_factory=list)


@dataclass
class ToolOutput:
    name: str = ''
    is_error: bool = False
    text: str = ''


@dataclass
class ClassifyInput:
    replies: list[str] = field(default_factory=list)
    parsed_calls: list[RunCall] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)
    tool_defs: list[ToolDef] = field(default_factory=list)
    last_tool_result: ToolOutput | None = None
    history: list[Attempt] = field(default_factory=list)
    error: Any = None
    prior_recoveries: int = 0
    loop_threshold: int | None = None


def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if not isinstance(obj, dict) and hasattr(obj, name):
            return getattr(obj, name)
    return default


def _pick(data: dict, *names: str, default: Any = None) -> Any:
    for name in names:
        if name in data:
            return data[name]
    return default


def _as_run_call(call: Any) -> RunCall:
    if isinstance(call, RunCall):
        return call
    return RunCall(name=_get(call, 'name') or '', arguments=_get(call, 'arguments') or {})


def _as_attempt(value: Any) -> Attempt:
    if isinstance(value, Attempt):
        return value
    calls = [_as_run_call(call) for call in (_get(value, 'calls') or [])]
    return Attempt(text=_get(value, 'text') or '', calls=calls)


def _as_tool_output(value: Any) -> ToolOutput | None:
    if value is None or isinstance(value, ToolOutput):
        return value
    return ToolOutput(name=_get(value, 'name') or '', is_error=bool(_get(value, 'is_error', 'isError')), text=_get(value, 'text') or '')


def _classify_input_from_dict(data: dict) -> ClassifyInput:
    return ClassifyInput(
        replies=list(_pick(data, 'replies') or []),
        parsed_calls=[_as_run_call(call) for call in (_pick(data, 'parsed_calls', 'parsedCalls') or [])],
        parse_errors=list(_pick(data, 'parse_errors', 'parseErrors') or []),
        tool_defs=list(_pick(data, 'tool_defs', 'toolDefs') or []),
        last_tool_result=_as_tool_output(_pick(data, 'last_tool_result', 'lastToolResult')),
        history=[_as_attempt(attempt) for attempt in (_pick(data, 'history') or [])],
        error=_pick(data, 'error'),
        prior_recoveries=_pick(data, 'prior_recoveries', 'priorRecoveries') or 0,
        loop_threshold=_pick(data, 'loop_threshold', 'loopThreshold'),
    )


def claims_no_ability(text: str) -> bool:
    '''Model says it cannot run commands or reach the machine.'''
    if _NO_TOOLS.search(text):
        return True
    for match in _STEM.finditer(text):
        rest = text[match.end():match.end() + 140]
        sentence = re.split('[' + '.' + '!' + '?' + _N + ']', rest)[0]
        if _REACH.search(sentence) and not _REASONED.search(sentence):
            return True
    return False


def output_wants_more(text: str) -> bool:
    return _WANTS_MORE.search(text) is not None


def _excerpt(text: str, max_chars: int = 90) -> str:
    flat = re.sub(_S + '+', ' ', text).strip()
    if len(flat) <= max_chars:
        return flat
    return flat[:max_chars - 1].rstrip() + chr(8230)


def _stable_json(value: Any) -> str:
    if isinstance(value, list):
        return '[' + ','.join(_stable_json(item) for item in value) + ']'
    if isinstance(value, dict):
        entries = sorted(value.items(), key=lambda item: item[0])
        return '{' + ','.join(json.dumps(key) + ':' + _stable_json(item_value) for key, item_value in entries) + '}'
    dumped = json.dumps(value)
    return dumped if dumped is not None else 'null'


def _signature_of(attempt: Attempt) -> str:
    calls = _get(attempt, 'calls') or []
    if calls:
        joined = chr(10).join((_get(call, 'name') or '') + chr(0) + _stable_json(_get(call, 'arguments') or {}) for call in calls)
        return 'call:' + joined
    text = _get(attempt, 'text') or ''
    return 'text:' + re.sub(_S + '+', ' ', text.lower()).strip()


def _describe_call(call: Any) -> str:
    return (_get(call, 'name') or '') + ' ' + _excerpt(json.dumps(_get(call, 'arguments') or {}), 60)


def _trailing_repeats(history: list[Attempt], candidate: Attempt) -> int:
    wanted = _signature_of(candidate)
    count = 0
    for attempt in reversed(history):
        if _signature_of(attempt) != wanted:
            break
        count += 1
    return count


def _last_sentence(text: str) -> str:
    flat = text.strip()
    parts = [part.strip() for part in re.split('(?<=[.!?:])' + _S + '+|' + _N + '+', flat) if part.strip()]
    return parts[-1] if parts else ''


def _announces_next_step(text: str) -> bool:
    return _INTENT.search(_last_sentence(text)) is not None


def classify(inp: ClassifyInput | dict) -> Classification:
    '''Name what is wrong with Model's answer, or ok. Conservative on purpose.'''
    if isinstance(inp, dict):
        inp = _classify_input_from_dict(inp)
    if inp.error is not None and is_transient(inp.error):
        return Classification(kind='transient', reason=_excerpt(str(inp.error), 140))
    replies = [reply.strip() for reply in inp.replies if reply.strip()]
    has_tools = len(inp.tool_defs) > 0
    if len(inp.parsed_calls) == 0:
        if len(replies) == 0:
            return Classification(kind='empty', reason='Model sent an empty reply')
        claim = None
        if has_tools:
            for reply in replies:
                if claims_no_ability(reply):
                    claim = reply
                    break
        if claim is not None:
            return Classification(kind='protocol-lost', reason='said it cannot use the tools: ' + chr(34) + _excerpt(claim) + chr(34))
        if all(is_refusal(reply) for reply in replies):
            return Classification(kind='refusal', reason='said ' + chr(34) + _excerpt(replies[0]) + chr(34))
    prose = chr(10).join([]) if False else (chr(10) + chr(10)).join(reply for reply in replies if not is_refusal(reply))
    candidate = Attempt(text=prose, calls=list(inp.parsed_calls))
    repeats = _trailing_repeats(inp.history, candidate)
    threshold = inp.loop_threshold if inp.loop_threshold is not None else 2
    if repeats + 1 >= max(2, threshold):
        if len(inp.parsed_calls) > 0:
            reason = 'repeated the same call (' + _describe_call(inp.parsed_calls[0]) + ')'
        else:
            reason = 'repeated its previous message'
        return Classification(kind='looping', reason=reason)
    if len(inp.parsed_calls) > 0 or not has_tools:
        return Classification(kind='ok', reason='')
    if len(inp.parse_errors) > 0:
        return Classification(kind='protocol-lost', reason='its @@RUN stayed malformed (' + _excerpt(inp.parse_errors[0], 70) + ')')
    if inp.last_tool_result is not None:
        if _HAND_OFF.search(prose):
            return Classification(kind='protocol-lost', reason='asked me to run it instead of sending @@RUN')
        if _LOST_OUTPUT.search(prose):
            return Classification(kind='protocol-lost', reason='said it did not get the OUTPUT')
        if _announces_next_step(prose):
            return Classification(kind='protocol-lost', reason='announced a next step but sent no @@RUN')
        if (inp.prior_recoveries or 0) == 0 and output_wants_more(inp.last_tool_result.text) and len(prose) < 200:
            return Classification(kind='protocol-lost', reason='stopped right after an OUTPUT that asked to continue')
    return Classification(kind='ok', reason='')


def history_from_transcript(messages: list[Any]) -> list[Attempt]:
    '''Model's answers since the last user message, oldest first.'''
    start = 0
    for i in range(len(messages) - 1, -1, -1):
        if _get(messages[i], 'role') == 'user':
            start = i + 1
            break
    out: list[Attempt] = []
    for message in messages[start:]:
        if _get(message, 'role') != 'assistant':
            continue
        calls: list[RunCall] = []
        text = ''
        content = _get(message, 'content')
        if isinstance(content, str):
            text = content
        elif content is not None:
            for block in content:
                if _get(block, 'type') == 'text':
                    text += (chr(10) if text else '') + (_get(block, 'text') or '')
                elif _get(block, 'type') == 'toolCall' and _get(block, 'name'):
                    calls.append(RunCall(name=_get(block, 'name'), arguments=_get(block, 'arguments') or {}))
        if calls or text.strip():
            out.append(Attempt(text=text.strip(), calls=calls))
    return out


def last_tool_output(messages: list[Any]) -> ToolOutput | None:
    tail = trailing_results(messages)
    if len(tail) == 0:
        return None
    return ToolOutput(
        name=_get(tail[-1], 'tool_name', 'toolName') or 'tool',
        is_error=any(_get(message, 'is_error', 'isError') for message in tail),
        text=chr(10).join(text_of(_get(message, 'content')) for message in tail),
    )
