'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

SSE handling for model-proxy and detection of Model canned refusal.

With stream true the proxy tags every chunk with model_proxy.kind:
progress (status text), reply (one completed Model message) or cancel.
Reading replies separately keeps a canned refusal from hiding a real reply.

Port notes: TS names are snake_cased (is_refusal, is_transient). sleep is
synchronous, matching the sync httpx gateway in radar/gateway/model.py;
cancellation takes a threading.Event instead of an AbortSignal.
'''

from __future__ import annotations

import codecs
import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Literal

__all__ = ['ModelChunk', 'SseParser', 'is_refusal', 'sleep', 'is_transient']

ChunkKind = Literal['progress', 'reply', 'cancel', 'other']


@dataclass
class ModelChunk:
    kind: ChunkKind
    text: str = ''
    error: str | None = None


class SseParser:
    '''Incremental data: line parser that tolerates chunk boundaries anywhere.'''

    def __init__(self) -> None:
        self._buffer = ''
        self._decoder = codecs.getincrementaldecoder('utf-8')('replace')

    def push(self, chunk: str | bytes) -> list[ModelChunk]:
        if isinstance(chunk, bytes):
            text = self._decoder.decode(chunk)
        else:
            text = chunk
        self._buffer += text
        out: list[ModelChunk] = []
        newline = chr(10)
        while True:
            index = self._buffer.find(newline)
            if index < 0:
                break
            line = self._buffer[:index]
            self._buffer = self._buffer[index + 1:]
            if line.endswith(chr(13)):
                line = line[:-1]
            if not line.startswith('data:'):
                continue
            data = line[5:].strip()
            if not data or data == '[DONE]':
                continue
            try:
                payload = json.loads(data)
            except (ValueError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            error = payload.get('error')
            if error is not None:
                if isinstance(error, dict):
                    message = error.get('message')
                    if message is None:
                        message = error
                else:
                    message = error
                out.append(ModelChunk(kind='other', error=str(message)))
                continue
            proxy = payload.get('model_proxy')
            kind = proxy.get('kind') if isinstance(proxy, dict) else None
            choices = payload.get('choices') or []
            content = ''
            if choices and isinstance(choices[0], dict):
                delta = choices[0].get('delta') or {}
                if isinstance(delta, dict):
                    content = delta.get('content') or ''
            if kind in ('progress', 'reply', 'cancel'):
                out.append(ModelChunk(kind=kind, text=content))
            elif content:
                out.append(ModelChunk(kind='other', text=content))
        return out


_APOLOGY = re.compile(
    'sorry|lo siento|désolé|desole|entschuldig|scusa|xin lỗi|申し訳|ごめん|抱歉|对不起|죄송',
    re.IGNORECASE,
)
_CANNOT = re.compile(
    'can[' + chr(39) + chr(8217) + ']?t|cannot|unable|no puedo|impossible|'
    'ne peux|kann nicht|non posso|không thể|できません|无法|할 수 없',
    re.IGNORECASE,
)


def is_refusal(text: str) -> bool:
    '''Model canned refusal in any language: short, apologetic, unable.'''
    flat = text.strip()
    return (
        0 < len(flat) <= 250
        and _APOLOGY.search(flat) is not None
        and _CANNOT.search(flat) is not None
    )


def sleep(ms: float, cancelled: threading.Event | None = None) -> None:
    '''Sleep ms milliseconds; raise RuntimeError('aborted') if cancelled.'''
    if cancelled is not None and cancelled.is_set():
        raise RuntimeError('aborted')
    if ms <= 0:
        return
    if cancelled is None:
        time.sleep(ms / 1000.0)
    elif cancelled.wait(ms / 1000.0):
        raise RuntimeError('aborted')


_TRANSIENT = re.compile(
    'disconnected|connection|model_connection|fetch failed|ECONNRESET|socket|'
    '(?:^|[^0-9])50[234](?:[^0-9]|$)|timed? ?out|temporar',
    re.IGNORECASE,
)
_ABORTED = re.compile('aborted', re.IGNORECASE)


def is_transient(error: object) -> bool:
    '''Connection-level failures worth retrying (proxy reports 502 on drop).'''
    message = str(error)
    return _TRANSIENT.search(message) is not None and _ABORTED.search(message) is None
