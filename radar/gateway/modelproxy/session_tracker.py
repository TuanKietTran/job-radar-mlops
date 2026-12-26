'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

SessionTracker and Plan, faithful port of session.ts lines 321-516.
The tracker decides, per conversation, whether to reuse the Model chat
Model already knows or start a fresh one, and builds the message Model
should receive: the full preamble plus clipped transcript for a fresh
chat, only the unseen tail for a continuing one.
'''
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .protocol import ToolDef
from .session_rearm import RearmOptions, build_rearm_content
from .session_text import (
    CONTINUE_NOTE,
    DEFAULT_LIMITS,
    NO_TOOLS_NOTE,
    ModelMessage,
    PlanLimits,
    clip,
    compact_system_prompt,
    conversation_key,
    format_message,
    new_session_id,
    tool_preamble,
)

__all__ = [
    'Plan',
    'SessionTracker',
]


def _get(obj: Any, *names: str, default: Any = None) -> Any:
    for name in names:
        if isinstance(obj, dict) and name in obj:
            return obj[name]
        if not isinstance(obj, dict) and hasattr(obj, name):
            return getattr(obj, name)
    return default


@dataclass
class Plan:
    # True when Model has not seen this conversation (first turn, rewind, restart).
    key: str
    session_id: str
    content: str
    fresh: bool
    # Message count to record once the request succeeds.
    sent_after: int


@dataclass
class _State:
    session_id: str
    sent: int
    turns: int
    chars: int


class SessionTracker:
    def __init__(self, limits: Any = None) -> None:
        self._limits = limits if limits is not None else DEFAULT_LIMITS
        self._states: dict[str, _State] = {}
        # Every Model chat this tracker started and has not retired yet.
        self._owned: set[str] = set()
        # Chats dropped along the way (rewind, wear, refusal), waiting for take_abandoned().
        self._abandoned: list[str] = []

    def plan(
        self,
        messages: list[Any],
        system_prompt: str | None = None,
        salt: str = '',
        limits: Any = None,
        tools: list[Any] | None = None,
    ) -> Plan:
        limits = limits if limits is not None else self._limits
        tools = tools or []
        convo = [m for m in messages if _get(m, 'role') != 'system']
        if not convo:
            raise ValueError('model-proxy received an empty context')
        key = conversation_key(convo, salt)
        state = self._states.get(key)
        rotate_turns = _get(limits, 'rotate_turns', 'rotateTurns')
        rotate_chars = _get(limits, 'rotate_chars', 'rotateChars')
        worn = state is not None and (
            state.turns >= (rotate_turns if rotate_turns is not None else float('inf'))
            or state.chars >= (rotate_chars if rotate_chars is not None else float('inf'))
        )
        fresh = state is None or len(convo) < state.sent or worn
        if fresh and state is not None:
            self._abandon(state.session_id)
        session_id = new_session_id() if fresh else state.session_id
        self._owned.add(session_id)
        content = (
            self._fresh_content(convo, system_prompt, limits, tools)
            if fresh
            else self._delta_content(convo, state.sent, limits, len(tools) > 0)
        )
        return Plan(key=key, session_id=session_id, content=content, fresh=fresh, sent_after=len(convo))

    def commit(self, plan: Plan) -> None:
        previous = self._states.get(plan.key)
        same_chat = not plan.fresh and previous is not None and previous.session_id == plan.session_id
        self._states[plan.key] = _State(
            session_id=plan.session_id,
            sent=plan.sent_after,
            turns=(previous.turns if same_chat else 0) + 1,
            chars=(previous.chars if same_chat else 0) + len(plan.content),
        )

    def reset(self, key: str) -> None:
        # Forget a conversation so the next plan starts a brand-new Model chat.
        state = self._states.get(key)
        if state is not None:
            self._abandon(state.session_id)
        self._states.pop(key, None)

    def rearm(
        self,
        previous: Plan,
        messages: list[Any],
        system_prompt: str | None = None,
        salt: str = '',
        limits: Any = None,
        tools: list[Any] | None = None,
    ) -> Plan:
        # Open a replacement chat for a conversation Model stopped following:
        # the chat behind previous (even one never committed) and the
        # conversation recorded chat are both abandoned, and the new chat
        # starts from a chained-context message (preamble, task, progress
        # digest) instead of the clipped transcript.
        limits = limits if limits is not None else self._limits
        tools = tools or []
        convo = [m for m in messages if _get(m, 'role') != 'system']
        if not convo:
            raise ValueError('model-proxy received an empty context')
        key = conversation_key(convo, salt)
        state = self._states.get(key)
        if state is not None:
            self._abandon(state.session_id)
        self._states.pop(key, None)
        self._abandon(previous.session_id)
        session_id = new_session_id()
        self._owned.add(session_id)
        # index.ts passes the working directory as the salt, so it doubles as the digest Working directory.
        content = build_rearm_content(RearmOptions(
            messages=convo,
            limits=limits,
            tools=tools,
            system_prompt=system_prompt,
            cwd=salt or None,
        ))
        return Plan(key=key, session_id=session_id, content=content, fresh=True, sent_after=len(convo))

    def discard(self, plan: Plan) -> None:
        # Give up on a plan that never got committed (the turn failed); a chat already recorded for the conversation is kept.
        state = self._states.get(plan.key)
        if state is None or state.session_id != plan.session_id:
            self._abandon(plan.session_id)

    def chats(self) -> list[str]:
        # Model chats started here and still in use.
        return list(self._owned)

    def retire(self, keep: Any = ()) -> list[str]:
        # Retire every chat except keep: forget them and any conversation
        # using them, so the next plan opens a new chat. Returns the retired
        # ids. (Model offers no call to delete a side chat, so this only ends our use of it.)
        spare = set(keep)
        gone = [session_id for session_id in self._owned if session_id not in spare]
        gone_set = set(gone)
        for session_id in gone:
            self._owned.discard(session_id)
        for key, state in list(self._states.items()):
            if state.session_id in gone_set:
                del self._states[key]
        return gone

    def take_abandoned(self) -> list[str]:
        # Chats dropped by rewinds, wear and resets since the last call.
        ids = self._abandoned
        self._abandoned = []
        return ids

    takeAbandoned = take_abandoned

    def _abandon(self, session_id: str) -> None:
        if session_id in self._owned:
            self._owned.discard(session_id)
            self._abandoned.append(session_id)

    def _delta_content(self, convo: list[Any], sent: int, limits: Any, with_tools: bool) -> str:
        fresh = [b for b in (format_message(m, False) for m in convo[sent:]) if b]
        # Nothing new apart from assistant turns: resend the latest user text rather than nothing.
        if fresh:
            parts = fresh
        else:
            last = format_message(convo[-1], True)
            parts = [last] if last else []
        has_output = any(_get(m, 'role') == 'toolResult' for m in convo[sent:])
        tail = [CONTINUE_NOTE] if with_tools and has_output else []
        # Every new block matters (parallel tool results), so share the budget
        # evenly instead of dropping older ones.
        sep = '\n\n'
        max_chars = _get(limits, 'max_chars', 'maxChars')
        overhead = len(sep.join(tail)) + len(sep) * (len(parts) + len(tail))
        share = max(500, (max_chars - overhead) // max(len(parts), 1))
        body = [clip(part, share) for part in parts]
        return clip(sep.join(body + tail), max_chars)

    def _fresh_content(
        self,
        convo: list[Any],
        system_prompt: str | None,
        limits: Any,
        tools: list[Any],
    ) -> str:
        head: list[str] = [tool_preamble(tools) if tools else NO_TOOLS_NOTE]
        if system_prompt and system_prompt.strip():
            label = (
                'Background on how I like the work done (my coding assistant' + chr(39) + 's guidelines):'
                if tools
                else 'Background:'
            )
            system_chars = _get(limits, 'system_chars', 'systemChars')
            head.append(label + '\n' + clip(compact_system_prompt(system_prompt.strip()), system_chars))
        blocks = [b for b in (format_message(m, True) for m in convo) if b]
        last = convo[-1]
        tail = [CONTINUE_NOTE] if tools and _get(last, 'role') == 'toolResult' else []
        return self._fit(head, blocks, limits, tail)

    def _fit(self, head: list[str], blocks: list[str], limits: Any, tail: list[str] | None = None) -> str:
        # Newest blocks win; the last block is always kept, clipped if it must be.
        tail = tail or []
        sep = '\n\n'
        max_chars = _get(limits, 'max_chars', 'maxChars')
        head_text = sep.join(head)
        tail_text = sep.join(tail)
        last = blocks[-1] if blocks else ''
        reserve = len(head_text) + (len(sep) if head_text else 0) + len(tail_text) + (len(sep) if tail_text else 0)
        last_budget = max(max_chars - reserve, max_chars // 2)
        kept_last = clip(last, last_budget)
        history: list[str] = []
        used = reserve + len(kept_last)
        dropped = False
        for i in range(len(blocks) - 2, -1, -1):
            cost = len(blocks[i]) + len(sep)
            if used + cost > max_chars:
                dropped = True
                break
            history.insert(0, blocks[i])
            used += cost
        marker = ['[earlier messages omitted]'] if dropped else []
        parts = [p for p in [head_text, *marker, *history, kept_last, tail_text] if p]
        return clip(sep.join(parts), max_chars)
