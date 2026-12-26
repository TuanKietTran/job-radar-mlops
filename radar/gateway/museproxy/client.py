'''Ported from muse-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Synchronous Radar adapter for the Muse session and recovery machinery.
'''
from __future__ import annotations

import time
import os
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
import uuid
from dataclasses import replace
from typing import Any

import httpx

from radar.gateway.base import GatewayError
from .attachments import inline_attachments
from .client_http import MuseHttpError, _is_cancelled, request_stream
from .config import MuseConfig, load_config
from .protocol import ToolDef
from .recovery import LadderOptions, RecoveryError, run_ladder
from .session_text import DEFAULT_LIMITS, text_of
from .session_tracker import SessionTracker
from .stream import sleep as sleep_ms


class MuseProxyClient:
    def __init__(self, config: MuseConfig | None = None, *, http: Any = None,
                 tracker: Any = None, sleep: Any = None):
        self.config = config if config is not None else load_config()
        timeout = getattr(self.config, 'timeout_seconds', None) or getattr(self.config, 'timeout', None) or 120
        self.http = http if http is not None else httpx.Client(timeout=timeout)
        self.tracker = tracker if tracker is not None else SessionTracker()
        self._sleep = sleep if sleep is not None else sleep_ms
        self._last_request_at: float | None = None

    def ask(self, session_id: str, content: str, cancel: Any = None, *, model: str = 'muse', timeout: float | None = None) -> list[str]:
        if _is_cancelled(cancel):
            raise GatewayError('muse-proxy: aborted')
        if self._last_request_at is not None:
            wait = self.config.min_gap_ms - (time.monotonic() - self._last_request_at) * 1000
            if wait > 0:
                self._sleep(wait)
        if _is_cancelled(cancel):
            raise GatewayError('muse-proxy: aborted')
        self._last_request_at = time.monotonic()
        attempts = int(os.environ.get('MUSE_RETRY_ATTEMPTS', '3'))
        if attempts < 1:
            raise GatewayError('MUSE_RETRY_ATTEMPTS must be positive')
        for attempt in range(attempts):
            replies = []
            try:
                for chunk in request_stream(self.http, self.config, model=model, timeout=timeout,
                                            session_id=session_id, message=content, cancel=cancel):
                    if chunk.get('error'):
                        raise GatewayError('muse-proxy: ' + str(chunk['error']))
                    if chunk.get('kind') in ('reply', 'other'):
                        text = (chunk.get('text') or '').strip()
                        if text:
                            replies.append(text)
                if _is_cancelled(cancel):
                    raise GatewayError('muse-proxy: aborted')
                return replies
            except (MuseHttpError, httpx.TransportError) as exc:
                status = getattr(exc, 'status', None)
                if status is not None and status not in {429, 500, 502, 503, 504}:
                    raise GatewayError(str(exc)) from exc
                if attempt + 1 >= attempts:
                    raise GatewayError(str(exc)) from exc
                delay = float(os.environ.get('MUSE_RETRY_BASE_SECONDS', '0.5')) * (2 ** attempt)
                retry_after = getattr(exc, 'retry_after', None)
                if retry_after:
                    try:
                        delay = float(retry_after)
                    except ValueError:
                        try:
                            delay = (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds()
                        except (TypeError, ValueError, OverflowError):
                            pass
                # Do not hold a caller beyond its declared request timeout.
                if timeout is not None and delay >= timeout:
                    raise GatewayError('muse retry exceeds configured timeout') from exc
                self._sleep(max(0.0, delay) * 1000)
                if _is_cancelled(cancel):
                    raise GatewayError('muse-proxy: aborted')
        raise GatewayError('muse retry budget exhausted')

    def chat(self, messages: list[dict], tools: list | None = None,
             conversation_id: str | None = None, cancel: Any = None, *, model: str = 'muse', timeout: float | None = None) -> dict:
        tool_defs = []
        for tool in tools or []:
            if isinstance(tool, ToolDef):
                tool_defs.append(tool)
            elif isinstance(tool, dict):
                spec = tool.get('function') if isinstance(tool.get('function'), dict) else tool
                tool_defs.append(ToolDef(name=spec.get('name', ''), description=spec.get('description'),
                                         parameters=spec.get('parameters')))
            else:
                tool_defs.append(ToolDef(name=tool.name, description=getattr(tool, 'description', None),
                                         parameters=getattr(tool, 'parameters', None)))
        transcript = inline_attachments(messages)
        system_prompt = '\n\n'.join(text_of(m.get('content')) for m in transcript if m.get('role') == 'system')
        limits = replace(DEFAULT_LIMITS, max_chars=self.config.max_chars, rotate_turns=self.config.rotate_turns)
        args = (transcript, system_prompt, conversation_id or '', limits, tool_defs)
        plan = self.tracker.plan(*args)
        live_plan = plan
        notes = []

        def rearm(current):
            nonlocal live_plan
            live_plan = self.tracker.rearm(current, *args)
            return live_plan

        try:
            result = run_ladder(LadderOptions(
                plan=plan, tool_defs=tool_defs, transcript=transcript,
                ask=lambda session_id, content: self.ask(session_id, content, cancel, model=model, timeout=timeout),
                rearm=rearm, note=notes.append, sleep=self._sleep,
                is_aborted=lambda: _is_cancelled(cancel),
                max_recoveries=self.config.max_recoveries,
                # Recovery off (pool failover sets this on non-last
                # endpoints) also skips ladder transient retries, so a
                # dead endpoint fails over immediately.
                max_transient_retries=0 if self.config.max_recoveries == 0 else None,
            ))
        except RecoveryError as exc:
            self.tracker.discard(exc.plan)
            raise GatewayError(str(exc)) from exc
        except Exception:
            self.tracker.discard(live_plan)
            raise
        self.tracker.commit(result.plan)
        calls = [{'id': 'muse_' + str(uuid.uuid4()), 'name': call.name,
                  'arguments': call.arguments} for call in result.parsed.calls]
        return {'text': result.parsed.text if calls else result.text,
                'tool_calls': calls, 'session_id': result.plan.session_id,
                'recoveries': notes}
