'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Request and SSE reading portions of index.ts (askModel). POSTs
config.base_url/chat/completions with only model, stream,
session_id and messages as JSON, Bearer authorization, and yields
parsed SSE chunk dicts via stream.SseParser. Never sends tools
or response_format. Never logs the API key: this module logs nothing.
'''
from __future__ import annotations

from typing import Any, Iterable, Iterator

try:
    import httpx
except ImportError:
    httpx = None  # type: ignore[assignment]

from .config import error_message_from_body
from .stream import SseParser

__all__ = ['ModelHttpError', 'request_stream']
REQUEST_TIMEOUT_SECONDS = 200.0
_HTTPError = getattr(httpx, 'HTTPError', Exception) if httpx is not None else Exception


class ModelHttpError(Exception):
    '''HTTP or transport failure talking to the model-proxy.'''

    def __init__(self, message, *, status=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after



def _is_cancelled(cancel: Any) -> bool:
    if cancel is None:
        return False
    check = getattr(cancel, 'is_set', None)
    if callable(check):
        try:
            return bool(check())
        except Exception:
            return False
    if callable(cancel):
        try:
            return bool(cancel())
        except Exception:
            return False
    return bool(cancel)


def _as_dict(chunk: Any) -> dict[str, Any]:
    if isinstance(chunk, dict):
        result: dict[str, Any] = {'kind': chunk.get('kind') or 'other', 'text': chunk.get('text') or ''}
        if chunk.get('error'):
            result['error'] = str(chunk.get('error'))
        return result
    result = {'kind': getattr(chunk, 'kind', 'other') or 'other', 'text': getattr(chunk, 'text', '') or ''}
    if getattr(chunk, 'error', None):
        result['error'] = str(chunk.error)
    return result


def _read_response(response: Any, cancel: Any) -> Iterator[dict[str, Any]]:
    status = getattr(response, 'status_code', 200) or 200
    if status >= 400:
        read = getattr(response, 'read', None)
        if callable(read):
            try:
                read()
            except Exception:
                pass
        body = getattr(response, 'text', '') or ''
        if not body and isinstance(getattr(response, 'content', b''), bytes):
            body = response.content.decode('utf-8', 'replace')
        try:
            message = error_message_from_body(status, body)
        except Exception:
            message = 'model-proxy ' + str(status) + ': ' + (body[:300] or 'empty response')
        raise ModelHttpError(message, status=status, retry_after=(getattr(response, 'headers', {}) or {}).get('Retry-After'))
    parser = SseParser()
    iter_text = getattr(response, 'iter_text', None)
    if callable(iter_text):
        pieces = iter_text()
    elif callable(getattr(response, 'iter_bytes', None)):
        pieces = (p.decode('utf-8', 'replace') for p in response.iter_bytes())
    else:
        pieces = [getattr(response, 'text', '') or '']
    try:
        for piece in pieces:
            if _is_cancelled(cancel):
                return
            for chunk in parser.push(piece):
                if _is_cancelled(cancel):
                    return
                yield _as_dict(chunk)
    except _HTTPError as exc:
        raise ModelHttpError('model-proxy: ' + str(exc)) from exc


def request_stream(http: Any, config: Any, *, model: str, session_id: str, message: str, cancel: Any = None, timeout: float | None = None) -> Iterable[dict[str, Any]]:
    '''Stream parsed SSE chunk dicts from the model-proxy.

    http is an injectable httpx.Client (stream method used when present,
    else post). Each dict has kind (progress, reply, cancel or other),
    text, and error when the proxy sent one. Raises ModelHttpError on a
    non-2xx status, with the message from the response body, and on
    transport failure. No tools or response_format are ever sent.
    '''
    if http is None:
        raise ModelHttpError('model-proxy: no HTTP client')
    if not getattr(config, 'base_url', None):
        raise ModelHttpError('model-proxy: no base URL')
    if not getattr(config, 'api_key', None):
        raise ModelHttpError('model-proxy: no API key')
    if not model:
        raise ValueError('model-proxy: model is required')
    if not session_id:
        raise ValueError('model-proxy: session_id is required')
    if message is None:
        raise ValueError('model-proxy: message is required')

    def _generate() -> Iterator[dict[str, Any]]:
        if _is_cancelled(cancel):
            return
        url = str(config.base_url).rstrip('/') + '/chat/completions'
        headers = {'authorization': 'Bearer ' + str(config.api_key), 'content-type': 'application/json'}
        payload = {'model': model, 'stream': True, 'session_id': session_id, 'messages': [{'role': 'user', 'content': message}]}
        try:
            request_timeout = float(timeout or getattr(config, 'timeout_seconds', None) or getattr(config, 'timeout', None) or REQUEST_TIMEOUT_SECONDS)
        except (TypeError, ValueError):
            request_timeout = REQUEST_TIMEOUT_SECONDS
        stream_fn = getattr(http, 'stream', None)
        if stream_fn is not None:
            try:
                context = stream_fn('POST', url, headers=headers, json=payload, timeout=request_timeout)
            except TypeError:
                context = stream_fn('POST', url, headers=headers, json=payload)
            if hasattr(context, '__enter__'):
                with context as response:
                    yield from _read_response(response, cancel)
            else:
                yield from _read_response(context, cancel)
            return
        post_fn = getattr(http, 'post', None)
        if post_fn is None:
            raise ModelHttpError('model-proxy: HTTP client has no stream or post method')
        try:
            response = post_fn(url, headers=headers, json=payload, timeout=request_timeout)
        except TypeError:
            response = post_fn(url, headers=headers, json=payload)
        yield from _read_response(response, cancel)

    return _generate()
