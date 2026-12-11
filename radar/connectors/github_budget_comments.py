'''Optional bounded helper: bounty amounts in GitHub issue comments.

Algora bounties may be stated in an issue comment rather than the
issue body. This helper fetches at most one comments page for one
issue, using the caller-supplied LiveHttp, and parses clearly
attributed monetary bounty text with
``github_bounties._parse_body_budget``.

Caller requirements (this helper does not enforce them): impose a
rate limit and a per-run request cap before calling, e.g. only call
for a small number of issues per run. No retry is done here: any
transport error, non-200 status (including 403/429), invalid JSON,
or missing amount returns ``(None, None, None)``. No secrets are
hardcoded; pass auth headers explicitly if the caller already holds
them. Only the first page of comments is read; no pagination.

Not wired into any connector: no integration in this file.
'''
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

from radar.connectors.adapters.github_bounties import _parse_body_budget

_ISSUE_URL = re.compile(r'https://github\.com/([^/]+)/([^/]+)/issues/(\d+)')
_REPO_URL = re.compile(r'https://api\.github\.com/repos/([^/]+)/([^/]+)')
_COMMENTS_PATH = re.compile(r'/repos/([^/]+)/([^/]+)/issues/(\d+)/comments\Z')
_SEGMENT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\Z')


def _safe_segment(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    if value in ('.', '..') or not _SEGMENT.fullmatch(value):
        return None
    return value


def _owner_repo_number(issue: dict) -> tuple[str, str, int] | None:
    owner = repo = None
    number = None
    html_url = issue.get('html_url') or ''
    match = _ISSUE_URL.match(str(html_url)) if isinstance(html_url, str) else None
    if match:
        owner, repo = match.group(1), match.group(2)
        number = int(match.group(3))
    if owner is None or repo is None:
        repo_url = issue.get('repository_url') or ''
        match = _REPO_URL.match(str(repo_url)) if isinstance(repo_url, str) else None
        if match:
            owner, repo = match.group(1), match.group(2)
    if owner is None:
        owner = issue.get('owner')
    if repo is None:
        repo = issue.get('repo')
    if number is None:
        raw_number = issue.get('number')
        if isinstance(raw_number, bool):
            return None
        try:
            number = int(raw_number)
        except (TypeError, ValueError):
            return None
    owner = _safe_segment(owner)
    repo = _safe_segment(repo)
    if owner is None or repo is None or not isinstance(number, int) or number <= 0:
        return None
    return (owner, repo, number)


def _is_safe_comments_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != 'https' or parsed.hostname != 'api.github.com':
        return False
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return False
    return _COMMENTS_PATH.fullmatch(parsed.path) is not None


def fetch_bounty_comment(http, issue: dict, headers: dict | None = None) -> tuple[float | None, float | None, str | None]:
    '''Return the first bounty amount found in an issue's comments.

    Makes no request when the issue has no comments, when owner/repo/
    number cannot be derived safely, or when the built URL fails
    validation. Returns ``(None, None, None)`` on any error, refusal
    (403/429), or absent amount; never retries.
    '''
    if not isinstance(issue, dict):
        return (None, None, None)
    count = issue.get('comments')
    if isinstance(count, bool):
        return (None, None, None)
    try:
        count = int(count)
    except (TypeError, ValueError):
        return (None, None, None)
    if count <= 0:
        return (None, None, None)
    parsed = _owner_repo_number(issue)
    if parsed is None:
        return (None, None, None)
    owner, repo, number = parsed
    url = 'https://api.github.com/repos/' + owner + '/' + repo + '/issues/' + str(number) + '/comments'
    if not _is_safe_comments_url(url):
        return (None, None, None)
    try:
        status, body = http.get(url, headers=headers)
    except Exception:
        return (None, None, None)
    if status != 200 or not body:
        return (None, None, None)
    try:
        comments = json.loads(body)
    except ValueError:
        return (None, None, None)
    if not isinstance(comments, list):
        return (None, None, None)
    for comment in comments:
        if not isinstance(comment, dict):
            continue
        text = comment.get('body')
        if not isinstance(text, str) or not text.strip():
            continue
        lo, hi, currency = _parse_body_budget(text)
        if lo is not None or hi is not None:
            return (lo, hi, currency)
    return (None, None, None)
