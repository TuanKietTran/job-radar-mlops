'''Sticky Muse endpoint pool with failover, ported from pi pool.ts.

Health is GET <base_url>/models answering 200 or 401 (alive, auth
required). Failover triggers on connection errors, timeouts and HTTP
5xx; a failed endpoint is skipped for a cooldown, then becomes
eligible again. Sessions stay bound to one endpoint: moving a live
session raises, mirroring pi guardSession, so recovery re-arms a fresh
session on the new endpoint instead of silently continuing a
conversation the new gadget never saw.
'''
from __future__ import annotations

import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace
from typing import Any, Callable

from radar.gateway.base import GatewayError

from .client import MuseProxyClient
from .config import MuseConfig, PoolEndpoint
from .session_tracker import SessionTracker

COOLDOWN_SECONDS = 30.0
PROBE_TTL_SECONDS = 10.0
PROBE_TIMEOUT_SECONDS = 2.0

_STATUS_RE = re.compile(r'muse-proxy (5[0-9][0-9]):')
_TRANSPORT_MARKERS = (
    'connection refused', 'connection reset', 'connection aborted',
    'connecterror', 'connecttimeout', 'timed out', 'timeout',
    'unreachable', 'communication failed', 'name or service not known',
    'temporary failure in name resolution',
)


def is_failover_status(status: int | None) -> bool:
    return status is not None and 500 <= status <= 599


def _is_failover_error(exc: BaseException) -> bool:
    status = getattr(exc, 'status', None)
    if status is not None:
        return is_failover_status(status)
    message = str(exc)
    if _STATUS_RE.search(message):
        return True
    lowered = message.lower()
    return any(marker in lowered for marker in _TRANSPORT_MARKERS)


class EndpointHealth:
    '''Per-endpoint down-until timestamps, in seconds.'''

    def __init__(self, now_fn: Callable[[], float] = time.monotonic,
                 cooldown: float = COOLDOWN_SECONDS) -> None:
        self._now_fn = now_fn
        self._cooldown = cooldown
        self._down_until: dict[str, float] = {}

    def mark_down(self, name: str, now: float | None = None) -> None:
        self._down_until[name] = (self._now_fn() if now is None else now) + self._cooldown

    def is_down(self, name: str, now: float | None = None) -> bool:
        until = self._down_until.get(name)
        if until is None:
            return False
        if (self._now_fn() if now is None else now) < until:
            return True
        del self._down_until[name]
        return False

    def pick_next(self, pool: tuple[PoolEndpoint, ...], current_name: str,
                  now: float | None = None) -> PoolEndpoint | None:
        if not pool:
            return None
        start = next((i for i, e in enumerate(pool) if e.name == current_name), -1)
        for step in range(1, len(pool) + 1):
            candidate = pool[(start + step) % len(pool)]
            if not self.is_down(candidate.name, now):
                return candidate
        return None


def probe_endpoint(endpoint: PoolEndpoint, http: Any = None,
                   timeout: float = PROBE_TIMEOUT_SECONDS) -> bool:
    '''Alive when GET <base_url>/models answers 200 or 401.'''
    url = endpoint.base_url.rstrip('/') + '/models'
    if http is not None:
        try:
            try:
                response = http.get(url, timeout=timeout)
            except TypeError:
                response = http.get(url)
        except Exception:
            return False
        return getattr(response, 'status_code', None) in (200, 401)
    request = urllib.request.Request(url, method='GET')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status in (200, 401)
    except urllib.error.HTTPError as exc:
        return exc.code in (200, 401)
    except Exception:
        return False


class PoolRouter:
    '''Sticky endpoint selection with probe-backed failover.'''

    def __init__(self, endpoints: tuple[PoolEndpoint, ...],
                 start_name: str | None = None,
                 health: EndpointHealth | None = None,
                 probe: Callable[[PoolEndpoint], bool] | None = None,
                 now: Callable[[], float] = time.monotonic,
                 probe_ttl: float = PROBE_TTL_SECONDS) -> None:
        if not endpoints:
            raise ValueError('muse-proxy: empty endpoint pool')
        self.endpoints = tuple(endpoints)
        self._now = now
        self._health = health if health is not None else EndpointHealth(now)
        self._probe = probe if probe is not None else probe_endpoint
        self._probe_ttl = probe_ttl
        self._probe_ok_at: dict[str, float] = {}
        self._bound: dict[str, str] = {}
        self._lock = threading.RLock()
        self._current = next((e for e in self.endpoints if e.name == start_name),
                             self.endpoints[0])

    @property
    def current(self) -> PoolEndpoint:
        return self._current

    def resolve(self) -> PoolEndpoint:
        with self._lock:
            if not self._health.is_down(self._current.name, self._now()):
                cached = self._probe_ok_at.get(self._current.name)
                if cached is not None and self._now() - cached < self._probe_ttl:
                    return self._current
                if self._probe(self._current):
                    self._probe_ok_at[self._current.name] = self._now()
                    return self._current
                self._probe_ok_at.pop(self._current.name, None)
                self._health.mark_down(self._current.name, self._now())
            start = next(i for i, e in enumerate(self.endpoints)
                         if e.name == self._current.name)
            for step in range(1, len(self.endpoints)):
                candidate = self.endpoints[(start + step) % len(self.endpoints)]
                if self._health.is_down(candidate.name, self._now()):
                    continue
                if self._probe(candidate):
                    self._current = candidate
                    self._probe_ok_at[candidate.name] = self._now()
                    return self._current
                self._probe_ok_at.pop(candidate.name, None)
                self._health.mark_down(candidate.name, self._now())
            return self._current

    def fail(self, name: str) -> None:
        with self._lock:
            self._health.mark_down(name, self._now())
            self._probe_ok_at.pop(name, None)
            if name != self._current.name:
                return
            nxt = self._health.pick_next(self.endpoints, name, self._now())
            if nxt is not None:
                self._current = nxt

    def guard_session(self, session_id: str, endpoint_name: str | None = None) -> None:
        name = endpoint_name or self._current.name
        with self._lock:
            old = self._bound.get(session_id)
            if old is None:
                self._bound[session_id] = name
                return
            if old != name:
                raise GatewayError(
                    f'muse-proxy: {old} unreachable, connection moved to {name}')


class PooledMuseProxyClient:
    '''MuseProxyClient facade failing over across config.endpoints.

    Without endpoints it behaves as a single MuseProxyClient. chat()
    retries the whole turn on the next endpoint after a failover-class
    failure (connection, timeout, HTTP 5xx); tool calls are only parsed
    by chat(), never executed, so a retry has no tool side effects.
    ask() never moves a bound session.
    '''

    def __init__(self, config: MuseConfig, *, http: Any = None,
                 sleep: Any = None, tracker: Any = None,
                 probe: Callable[[PoolEndpoint], bool] | None = None,
                 now: Callable[[], float] = time.monotonic) -> None:
        self.config = config
        endpoints = config.endpoints or (
            PoolEndpoint(config.endpoint, config.base_url, config.api_key),)
        self.router = PoolRouter(
            endpoints,
            start_name=config.endpoint if config.endpoints else None,
            probe=probe, now=now)
        self._http = http
        self._sleep = sleep
        self.tracker = tracker if tracker is not None else SessionTracker()
        self._clients: dict[tuple[str, int], MuseProxyClient] = {}

    def _client_for(self, endpoint: PoolEndpoint,
                    max_recoveries: int | None = None) -> MuseProxyClient:
        recoveries = (self.config.max_recoveries if max_recoveries is None
                      else max_recoveries)
        key = (endpoint.name, recoveries)
        client = self._clients.get(key)
        if client is None:
            config = replace(self.config, base_url=endpoint.base_url,
                             api_key=endpoint.api_key, endpoint=endpoint.name,
                             endpoints=(), max_recoveries=recoveries)
            client = MuseProxyClient(config, http=self._http,
                                     tracker=self.tracker, sleep=self._sleep)
            self._clients[key] = client
        return client

    def ask(self, session_id: str, content: str, cancel: Any = None, *,
            model: str = 'muse', timeout: float | None = None) -> list[str]:
        endpoint = self.router.resolve()
        self.router.guard_session(session_id, endpoint.name)
        try:
            return self._client_for(endpoint).ask(
                session_id, content, cancel, model=model, timeout=timeout)
        except GatewayError as exc:
            if _is_failover_error(exc):
                self.router.fail(endpoint.name)
            raise

    def chat(self, messages: list[dict], tools: list | None = None,
             conversation_id: str | None = None, cancel: Any = None, *,
             model: str = 'muse', timeout: float | None = None) -> dict:
        tried: set[str] = set()
        last_error: GatewayError | None = None
        while len(tried) < len(self.router.endpoints):
            endpoint = self.router.resolve()
            if endpoint.name in tried:
                break
            tried.add(endpoint.name)
            # The recovery ladder would re-ask a dead endpoint several
            # times; only the last untried endpoint gets recoveries, so
            # failover-class failures move on immediately.
            recoveries = (self.config.max_recoveries
                          if len(tried) >= len(self.router.endpoints) else 0)
            try:
                result = self._client_for(endpoint, recoveries).chat(
                    messages, tools=tools, conversation_id=conversation_id,
                    cancel=cancel, model=model, timeout=timeout)
            except GatewayError as exc:
                last_error = exc
                if not _is_failover_error(exc):
                    raise
                self.router.fail(endpoint.name)
                continue
            result = dict(result)
            result['endpoint'] = endpoint.name
            return result
        if last_error is not None:
            raise last_error
        raise GatewayError('muse-proxy: empty endpoint pool')


__all__ = ['COOLDOWN_SECONDS', 'PROBE_TTL_SECONDS', 'EndpointHealth',
           'PoolRouter', 'PooledMuseProxyClient', 'is_failover_status',
           'probe_endpoint']
