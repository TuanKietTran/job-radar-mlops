'''Versioned prompt registry.

Templates are a plain string (one user message) or a list of
``{'role': ..., 'content': ...}`` dicts. ``{name}`` placeholders are
filled from ``render`` kwargs with ``str.format``.
'''
from __future__ import annotations

from typing import Any

_REGISTRY: dict[str, dict[str, Any]] = {}


def register_prompt(prompt_id: str, version: str, template: str | list) -> None:
    '''Register ``template`` as ``version`` of ``prompt_id``.'''
    if not prompt_id or not version:
        raise ValueError('prompt_id and version are required')
    if not isinstance(template, (str, list)):
        raise ValueError('template must be a string or a list of messages')
    _REGISTRY.setdefault(prompt_id, {})[version] = template


def list_prompts() -> list[dict]:
    return [{'id': pid, 'versions': sorted(versions)} for pid, versions in sorted(_REGISTRY.items())]


def _format(content: str, variables: dict) -> str:
    try:
        return content.format(**variables)
    except KeyError as exc:
        raise ValueError(f'missing prompt variable: {exc.args[0]}') from exc


def render(prompt_id: str, version: str | None = None, **variables: Any) -> tuple[list, str]:
    '''Render a prompt to (messages, version); latest version by default.'''
    versions = _REGISTRY.get(prompt_id)
    if not versions:
        raise ValueError(f'unknown prompt: {prompt_id}')
    chosen = version or sorted(versions)[-1]
    template = versions.get(chosen)
    if template is None:
        raise ValueError(f'unknown version {chosen} for prompt {prompt_id}')
    if isinstance(template, str):
        return [{'role': 'user', 'content': _format(template, variables)}], chosen
    messages = []
    for item in template:
        if not isinstance(item, dict) or 'content' not in item:
            raise ValueError('prompt message must be a dict with content')
        messages.append({'role': item.get('role', 'user'), 'content': _format(str(item['content']), variables)})
    return messages, chosen
