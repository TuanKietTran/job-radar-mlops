'''Ported from muse-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran). Recovery ladder: example_call, nudge_message, RecoveryError and run_ladder, re-exporting recovery_classify symbols. Synchronous: ask, rearm, note and sleep are plain callables, sleep taking milliseconds.'''
from __future__ import annotations
import json, math, time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal
from .protocol import ParsedRuns, RunCall, ToolDef, correction_message, parse_runs
from .stream import is_refusal, is_transient
_DQ = chr(34)
_NL = chr(10)
try:
    from .recovery_classify import DEFAULT_MAX_RECOVERIES, MAX_RECOVERIES_LIMIT, MAX_FORMAT_RETRIES, TRANSIENT_BACKOFF_MS, REARM_BACKOFF_MS, FailureKind, Classification, Attempt, ToolOutput, ClassifyInput, classify, history_from_transcript, last_tool_output, claims_no_ability, output_wants_more
except ImportError:
    DEFAULT_MAX_RECOVERIES = 4; MAX_RECOVERIES_LIMIT = 10; MAX_FORMAT_RETRIES = 2; TRANSIENT_BACKOFF_MS = [5000, 15000, 30000]; REARM_BACKOFF_MS = 20000
    FailureKind = Literal['ok', 'refusal', 'protocol-lost', 'looping', 'empty', 'transient']
    @dataclass
    class Classification:
        kind: str = 'ok'; reason: str = ''
    @dataclass
    class Attempt:
        text: str = ''; calls: list = field(default_factory=list)
    @dataclass
    class ToolOutput:
        name: str = ''; is_error: bool = False; text: str = ''
    @dataclass
    class ClassifyInput:
        replies: list = field(default_factory=list); parsed_calls: list = field(default_factory=list); parse_errors: list = field(default_factory=list); tool_defs: list = field(default_factory=list); last_tool_result: Any = None; history: list = field(default_factory=list); error: Any = None; prior_recoveries: int = 0; loop_threshold: int | None = None
    def _not_landed(*args, **kwargs):
        raise RuntimeError('recovery_classify has not landed yet')
    classify = history_from_transcript = last_tool_output = claims_no_ability = output_wants_more = _not_landed
__all__ = ['DEFAULT_MAX_RECOVERIES', 'MAX_RECOVERIES_LIMIT', 'MAX_FORMAT_RETRIES', 'TRANSIENT_BACKOFF_MS', 'REARM_BACKOFF_MS', 'FailureKind', 'Classification', 'Attempt', 'ToolOutput', 'ClassifyInput', 'classify', 'history_from_transcript', 'last_tool_output', 'example_call', 'nudge_message', 'claims_no_ability', 'output_wants_more', 'RecoveryError', 'LadderOptions', 'LadderResult', 'clamp_recoveries', 'run_ladder']
_LEAD = {'ok': '', 'refusal': 'Muse refused', 'protocol-lost': 'Muse lost the protocol', 'looping': 'Muse is repeating itself', 'empty': 'Muse sent nothing', 'transient': 'Muse connection failed'}
_GIVE_UP = {'ok': '', 'refusal': 'Muse keeps refusing this conversation', 'protocol-lost': 'Muse kept dropping the tool protocol', 'looping': 'Muse kept repeating itself', 'empty': 'Muse kept sending empty replies', 'transient': 'Muse is not reachable'}
class RecoveryError(Exception):
    def __init__(self, message, plan, failure, tried):
        super().__init__(message)
        self.plan = plan; self.failure = failure; self.tried = list(tried)
@dataclass
class LadderOptions:
    plan: Any
    tool_defs: list = field(default_factory=list)
    transcript: list = field(default_factory=list)
    ask: Callable | None = None
    rearm: Callable | None = None
    note: Callable | None = None
    sleep: Callable | None = None
    is_aborted: Callable | None = None
    max_recoveries: Any = None
    max_format_retries: Any = None
    max_transient_retries: Any = None
@dataclass
class LadderResult:
    plan: Any
    text: str
    parsed: Any
    recoveries: int
    tried: list
def clamp_recoveries(value):
    if value is None: return DEFAULT_MAX_RECOVERIES
    try: number = float(value)
    except (TypeError, ValueError): return DEFAULT_MAX_RECOVERIES
    if not math.isfinite(number): return DEFAULT_MAX_RECOVERIES
    return min(MAX_RECOVERIES_LIMIT, max(0, math.floor(number)))
def _get(obj, *names, default=None):
    for name in names:
        if isinstance(obj, dict):
            if name in obj: return obj[name]
        elif hasattr(obj, name): return getattr(obj, name)
    return default
def _excerpt(text, max_chars=90):
    flat = ' '.join(str(text).split())
    return flat[:max_chars - 1].rstrip() + '…' if len(flat) > max_chars else flat
def _describe_call(call):
    return str(_get(call, 'name')) + ' ' + _excerpt(json.dumps(_get(call, 'arguments') or {}, separators=(',', ':')), 60)
def _sample_value(schema):
    if isinstance(schema, dict):
        enum = schema.get('enum')
        if enum: return enum[0]
        typ = schema.get('type')
        if isinstance(typ, list): typ = typ[0] if typ else None
        return {'number': 1, 'integer': 1, 'boolean': True, 'array': [], 'object': {}}.get(typ, '...')
    return '...'
_PREFERRED_EXAMPLES = {'bash': {'command': 'ls -la'}, 'read': {'path': 'README.md'}, 'ls': {'path': '.'}, 'grep': {'pattern': 'TODO', 'path': '.'}, 'find': {'pattern': '*.md', 'path': '.'}}
_EXAMPLE_ORDER = ['bash', 'read', 'ls', 'grep', 'find']
def example_call(tools):
    if not tools: return None
    tool = None
    for want in _EXAMPLE_ORDER:
        for candidate in tools:
            if _get(candidate, 'name') == want: tool = candidate; break
        if tool is not None: break
    if tool is None: tool = tools[0]
    schema = _get(tool, 'parameters') or {}
    known = _PREFERRED_EXAMPLES.get(_get(tool, 'name'), {})
    args = {}
    required = _get(schema, 'required') or []
    props = _get(schema, 'properties') or {}
    for key in required:
        args[key] = known[key] if key in known else _sample_value(_get(props, key))
    if not args and not required:
        for key, value in known.items():
            if key in props: args[key] = value
    return '@@RUN ' + json.dumps({'name': _get(tool, 'name'), 'arguments': args}, separators=(',', ':'))
def nudge_message(kind, tools, repeated=None):
    example = example_call(tools)
    if not example: return 'Your last reply did not come through properly. Please answer again, in plain text.'
    way = 'reply with one line like' + _NL + example + _NL + 'and I will run it and paste the result back starting with ' + _DQ + 'OUTPUT' + _DQ + '. If no tool is needed, answer in plain text.'
    if kind == 'looping':
        if repeated: return 'You just asked for the same call again (' + _describe_call(repeated) + '); I already ran it and the result is in the OUTPUT above. Do not repeat it. Use that result to take the next, different step: ' + way
        return 'You just sent the same message again. Do not repeat it. Take the next step: ' + way
    if kind == 'empty': return 'Your last reply came through empty. Please try again: ' + way
    return 'I can run tools on my laptop for you, so there is no need to say you cannot. When you need something done, ' + way + ' Please continue the task.'
def _give_up_message(failure, tried, cap):
    kind = _get(failure, 'kind', default='protocol-lost'); reason = _get(failure, 'reason', default='')
    steps = 'Tried: ' + '; '.join(str(i + 1) + ') ' + str(step) for i, step in enumerate(tried)) + '.' if tried else 'Tried: nothing (recovery is off, PI_MUSE_PROXY_MAX_RECOVERIES=0).'
    return 'muse-proxy: ' + _GIVE_UP.get(kind, 'Muse kept failing') + ' (' + str(reason) + '). ' + steps + ' Recovery stops after ' + str(cap) + ' per turn (PI_MUSE_PROXY_MAX_RECOVERIES); send ' + _DQ + 'continue' + _DQ + ' to try again.'
def run_ladder(options):
    if isinstance(options, dict):
        options = LadderOptions(plan=_get(options, 'plan'), tool_defs=_get(options, 'tool_defs', 'toolDefs', default=[]), transcript=_get(options, 'transcript', default=[]), ask=_get(options, 'ask'), rearm=_get(options, 'rearm'), note=_get(options, 'note'), sleep=_get(options, 'sleep'), is_aborted=_get(options, 'is_aborted', 'isAborted'), max_recoveries=_get(options, 'max_recoveries', 'maxRecoveries'), max_format_retries=_get(options, 'max_format_retries', 'maxFormatRetries'), max_transient_retries=_get(options, 'max_transient_retries', 'maxTransientRetries'))
    plan = _get(options, 'plan'); tool_defs = _get(options, 'tool_defs', 'toolDefs', default=[]) or []; transcript = _get(options, 'transcript', default=[]) or []
    ask_fn = _get(options, 'ask'); rearm_fn = _get(options, 'rearm')
    note_fn = _get(options, 'note') or (lambda text: None); sleep_fn = _get(options, 'sleep') or (lambda ms: time.sleep(ms / 1000.0)); is_aborted_fn = _get(options, 'is_aborted', 'isAborted')
    if ask_fn is None or rearm_fn is None: raise TypeError('run_ladder needs ask and rearm callables')
    cap = clamp_recoveries(_get(options, 'max_recoveries', 'maxRecoveries')); format_max = _get(options, 'max_format_retries', 'maxFormatRetries')
    if format_max is None: format_max = MAX_FORMAT_RETRIES
    transient_max = _get(options, 'max_transient_retries', 'maxTransientRetries')
    transient_cap = len(TRANSIENT_BACKOFF_MS) if transient_max is None else max(0, min(len(TRANSIENT_BACKOFF_MS), int(transient_max)))
    last_tool_result = last_tool_output(transcript); history = history_from_transcript(transcript)
    tried = []; content = _get(plan, 'content', default=''); recoveries = 0; rearms = 0; format_retries = 0; transient_retries = 0; nudged = False; transient_rearmed = False
    def give_up(failure): return RecoveryError(_give_up_message(failure, tried, cap), plan, failure, list(tried))
    def rearm(failure, backoff):
        nonlocal plan, content, recoveries, rearms, format_retries
        recoveries += 1
        if backoff and rearms > 0:
            note_fn('waiting ' + str(REARM_BACKOFF_MS // 1000) + 's before opening another Muse chat ...'); sleep_fn(REARM_BACKOFF_MS)
        rearms += 1
        kind = _get(failure, 'kind', default=''); reason = _get(failure, 'reason', default=''); lead = _LEAD.get(kind, ''); suffix = ' (' + str(reason) + ')' if reason else ''
        note_fn(lead + suffix + ', re-arming chat ' + str(recoveries) + '/' + str(cap) + ' ...'); tried.append('re-armed a new chat (' + lead + ')'); plan = rearm_fn(plan); content = _get(plan, 'content', default=''); format_retries = 0
    while True:
        try: result = ask_fn(_get(plan, 'session_id', 'sessionId', default=''), content)
        except Exception as error:
            if not is_transient(error) or (callable(is_aborted_fn) and is_aborted_fn()): raise
            failure = classify(ClassifyInput(replies=[], parsed_calls=[], parse_errors=[], tool_defs=tool_defs, history=history, error=error))
            if transient_retries < transient_cap:
                ms = TRANSIENT_BACKOFF_MS[transient_retries]; transient_retries += 1; note_fn(_LEAD.get('transient', '') + ', retrying in ' + str(ms / 1000) + 's (' + str(transient_retries) + '/' + str(len(TRANSIENT_BACKOFF_MS)) + ') ...'); sleep_fn(ms); continue
            if not transient_rearmed and transient_cap: tried.append('retried the connection ' + str(transient_cap) + ' times (' + '/'.join(str(m // 1000) + 's' for m in TRANSIENT_BACKOFF_MS[:transient_cap]) + ' back-off)')
            if transient_rearmed or recoveries >= cap: raise give_up(failure)
            transient_rearmed = True; rearm(failure, False); continue
        replies = _get(result, 'replies')
        if replies is None:
            if isinstance(result, (list, tuple)): replies = list(result)
            elif isinstance(result, str): replies = [result]
            else: raise TypeError('ask must return replies, a list of replies, or a dict with replies')
        real = [reply.strip() for reply in replies if reply.strip()]; usable = [reply for reply in real if not is_refusal(reply)]; text = (_NL * 2).join(usable)
        parsed = ParsedRuns(text='', calls=[], errors=[])
        if tool_defs and usable:
            parsed = parse_runs(text, tool_defs)
            if not _get(parsed, 'calls') and _get(parsed, 'errors') and format_retries < format_max:
                format_retries += 1; history.append(Attempt(text=text, calls=[])); content = correction_message(_get(parsed, 'errors')); continue
        failure = classify(ClassifyInput(replies=real, parsed_calls=_get(parsed, 'calls') or [], parse_errors=_get(parsed, 'errors') or [], tool_defs=tool_defs, last_tool_result=last_tool_result, history=history, prior_recoveries=recoveries))
        kind = _get(failure, 'kind', default='')
        if kind == 'ok': return LadderResult(plan=plan, text=text, parsed=parsed, recoveries=recoveries, tried=list(tried))
        history.append(Attempt(text=text, calls=list(_get(parsed, 'calls') or [])))
        if recoveries >= cap: raise give_up(failure)
        if kind != 'refusal' and not nudged and rearms == 0:
            nudged = True; recoveries += 1; reason = _get(failure, 'reason', default=''); note_fn(_LEAD.get(kind, '') + ' (' + str(reason) + '), nudging the chat ' + str(recoveries) + '/' + str(cap) + ' ...'); tried.append('re-prompted the same chat (' + _LEAD.get(kind, '') + ')'); content = nudge_message(kind, tool_defs, (_get(parsed, 'calls') or [None])[0]); continue
        rearm(failure, True)
