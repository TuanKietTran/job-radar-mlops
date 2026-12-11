'''Resolve a board or aggregator apply link to the real ATS form URL.'''
from __future__ import annotations
import re
import httpx
USER_AGENT = 'ProjectRadar/0.1 (+owner job search)'
_CACHE: dict[str, str | None] = {}
_STOP = frozenset([chr(32), chr(9), chr(10), chr(13), chr(34), chr(39), chr(60), chr(62)])
_HREF_RE = re.compile('href[ ]*=[ ]*[^ >]+', re.IGNORECASE)


def _ats_link(html_text: str, detect_ats) -> str | None:
    for match in _HREF_RE.finditer(html_text or ''):
        token = match.group(0)
        start = token.find('http')
        if start < 0:
            continue
        end = start
        while end < len(token) and token[end] not in _STOP:
            end += 1
        candidate = token[start:end].rstrip('.,;:!?)]}')
        if candidate and detect_ats(candidate):
            return candidate
    return None


def resolve_apply_url(url: str, timeout: float = 15.0) -> str | None:
    cleaned = (url or '').strip().rstrip('.,;:!?)]}')
    if not cleaned:
        return None
    if cleaned in _CACHE:
        return _CACHE[cleaned]
    from .ats_adapter import detect_ats
    result: str | None = None
    try:
        client = httpx.Client(headers={'User-Agent': USER_AGENT}, timeout=timeout, follow_redirects=True, max_redirects=5)
        with client:
            resp = client.get(cleaned)
        if resp.status_code == 200:
            final = str(resp.url)
            if detect_ats(final):
                result = final
            else:
                result = _ats_link(resp.text, detect_ats)
    except Exception:
        result = None
    _CACHE[cleaned] = result
    return result
