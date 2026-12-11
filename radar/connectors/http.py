'''HTTP clients for connectors: fixture data and live fetching.

FixtureHttp serves recorded files from a directory, keyed by an
index.json mapping of URL to relative file. LiveHttp fetches real
URLs with robots.txt honoured, per-host throttling, and a host
blocked for the run after a 403 or 429. LiveHttp is never used
in tests except with an injected or monkeypatched client.
'''

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

DEFAULT_USER_AGENT = 'ProjectRadar/0.1 (+self-hosted)'


class Http(Protocol):
    '''Minimal HTTP client used by connectors.'''

    def get(self, url: str, headers: dict | None = None) -> tuple[int, str]:
        '''Return (status_code, body_text) for url.'''
        ...

    def post(self, url: str, json: dict, headers: dict | None = None) -> tuple[int, str]:
        '''Return (status_code, body_text) for a JSON POST to url.'''
        ...


class FixtureHttp:
    '''Serve recorded responses from a fixture directory.'''

    def __init__(self, root):
        self.root = Path(root)
        self.index: dict[str, str] = {}
        index_path = self.root / 'index.json'
        if index_path.is_file():
            try:
                data = json.loads(index_path.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    self.index = {str(k): str(v) for k, v in data.items()}
            except Exception:
                self.index = {}

    def get(self, url: str, headers: dict | None = None) -> tuple[int, str]:
        rel = self.index.get(url)
        if not rel:
            return (404, '')
        path = self.root / rel
        try:
            if not path.is_file():
                return (404, '')
            return (200, path.read_text(encoding='utf-8', errors='replace'))
        except OSError:
            return (404, '')

    def post(self, url: str, json: dict, headers: dict | None = None) -> tuple[int, str]:
        rel = self.index.get(url)
        if not rel:
            return (404, '')
        path = self.root / rel
        try:
            if not path.is_file():
                return (404, '')
            return (200, path.read_text(encoding='utf-8', errors='replace'))
        except OSError:
            return (404, '')


class LiveHttp:
    '''Live HTTP client with robots.txt, throttling, and blocking.'''

    def __init__(self, user_agent: str = DEFAULT_USER_AGENT, min_interval: float = 2.0, timeout: float = 20.0, client=None):
        self.user_agent = user_agent
        self.min_interval = float(min_interval)
        self.timeout = float(timeout)
        self._client = client
        self.robots_status = 'unknown'
        self._blocked: set[str] = set()
        self._last: dict[str, float] = {}
        self._parsers: dict[str, Any] = {}
        self._robots_reason: dict[str, str] = {}

    def _robots_parser(self, host: str, scheme: str):
        if host in self._parsers:
            if self._parsers[host] is None:
                self.robots_status = self._robots_reason.get(host, 'unknown')
            return self._parsers[host]
        robots_url = scheme + '://' + host + '/robots.txt'
        parser = RobotFileParser()
        parser.set_url(robots_url)
        try:
            if self._client is not None:
                resp = self._client.get(robots_url, headers={'User-Agent': self.user_agent}, timeout=self.timeout)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    resp = client.get(robots_url, headers={'User-Agent': self.user_agent})
        except Exception:
            self.robots_status = 'unknown'
            self._parsers[host] = None
            self._robots_reason[host] = 'unknown'
            return None
        if resp.status_code == 200:
            lines = resp.text.splitlines()
        elif resp.status_code == 404:
            lines = []
        elif resp.status_code in (403, 429):
            self.robots_status = 'blocked'
            self._parsers[host] = None
            self._robots_reason[host] = 'blocked'
            return None
        else:
            self.robots_status = 'unknown'
            self._parsers[host] = None
            self._robots_reason[host] = 'unknown'
            return None
        try:
            parser.parse(lines)
        except Exception:
            self.robots_status = 'unknown'
            self._parsers[host] = None
            self._robots_reason[host] = 'unknown'
            return None
        self._parsers[host] = parser
        return parser

    def _can_fetch(self, url: str) -> bool:
        parsed = urlparse(url)
        host = parsed.hostname or ''
        if not host:
            return True
        try:
            parser = self._robots_parser(host, parsed.scheme or 'https')
            if parser is None:
                self.robots_status = self._robots_reason.get(host, 'unknown')
                return False
            allowed = bool(parser.can_fetch(self.user_agent, url))
            self.robots_status = 'allowed' if allowed else 'blocked'
            return allowed
        except Exception:
            self.robots_status = 'unknown'
            return False

    def _request(self, method: str, url: str, payload: dict | None = None, headers: dict | None = None) -> tuple[int, str]:
        parsed = urlparse(url)
        host = parsed.hostname or ''
        if host and host in self._blocked:
            return (403, '')
        if not self._can_fetch(url):
            return (403, '')
        if host and self.min_interval > 0:
            last = self._last.get(host)
            if last is not None:
                wait = self.min_interval - (time.monotonic() - last)
                if wait > 0:
                    time.sleep(wait)
        if host:
            self._last[host] = time.monotonic()
        merged: dict[str, str] = {'User-Agent': self.user_agent}
        if headers:
            merged.update(headers)
        try:
            if self._client is not None:
                if method == 'POST':
                    resp = self._client.post(url, json=payload, headers=merged, timeout=self.timeout)
                else:
                    resp = self._client.get(url, headers=merged, timeout=self.timeout)
            else:
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    if method == 'POST':
                        resp = client.post(url, json=payload, headers=merged)
                    else:
                        resp = client.get(url, headers=merged)
        except Exception:
            return (0, '')
        status = int(resp.status_code)
        if host and status in (403, 429):
            self._blocked.add(host)
        try:
            body = resp.text
        except Exception:
            body = ''
        return (status, body)

    def get(self, url: str, headers: dict | None = None) -> tuple[int, str]:
        return self._request('GET', url, headers=headers)

    def post(self, url: str, json: dict, headers: dict | None = None) -> tuple[int, str]:
        return self._request('POST', url, payload=json, headers=headers)
