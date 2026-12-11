'''Deterministic offline provider for tests and fixture mode.

Responses are registered by prompt_id. With a json_schema and no
registration, a minimal valid object is built from the schema.
Usage is word counts; nothing here is a real model call.
'''
from __future__ import annotations

import json
from typing import Any, Iterator

from .base import Completion, extract_json, word_count

_REGISTRY: dict[str, Any] = {}


def _build_from_schema(schema: dict) -> Any:
    '''Build a minimal valid value for a JSON schema (recursive).'''
    if not isinstance(schema, dict):
        return None
    if 'enum' in schema and schema['enum']:
        return schema['enum'][0]
    if 'const' in schema:
        return schema['const']
    kind = schema.get('type', 'string')
    if kind == 'object':
        props = schema.get('properties') or {}
        required = schema.get('required') or list(props)
        return {name: _build_from_schema(props[name]) for name in required if name in props}
    if kind == 'array':
        return []
    if kind == 'integer':
        return 0
    if kind == 'number':
        return 0
    if kind == 'boolean':
        return False
    if kind == 'string':
        return 'mock'
    return None


class MockProvider:
    '''Offline provider: deterministic, no network, no real model.'''

    name = 'mock'

    @classmethod
    def register(cls, prompt_id: str, response: str | dict) -> None:
        _REGISTRY[prompt_id] = response

    @classmethod
    def clear(cls) -> None:
        _REGISTRY.clear()

    @classmethod
    def registered(cls) -> dict[str, Any]:
        return dict(_REGISTRY)

    def _coerce(self, response: Any, json_schema: dict | None) -> tuple[str, Any]:
        if isinstance(response, dict):
            return json.dumps(response), response
        text = str(response)
        return text, extract_json(text)

    def complete(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None, prompt_id: str | None = None, **_kwargs: Any) -> Completion:
        prompt_text = ' '.join(str(m.get('content', '')) for m in messages if isinstance(m, dict))
        if prompt_id is not None and prompt_id in _REGISTRY:
            text, data = self._coerce(_REGISTRY[prompt_id], json_schema)
        elif json_schema is not None:
            data = _build_from_schema(json_schema)
            text = json.dumps(data)
        else:
            last = ''
            for m in reversed(messages):
                if isinstance(m, dict) and m.get('content'):
                    last = str(m['content'])
                    break
            text = 'mock: ' + last[:500]
            data = None
        usage = {'prompt_tokens': word_count(prompt_text), 'completion_tokens': word_count(text)}
        return Completion(text=text, data=data, tool_calls=[], usage=usage, cost=0.0, model=model or 'mock', usage_available=True, usage_source='mock', cost_available=True)

    def stream(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None, prompt_id: str | None = None, **_kwargs: Any) -> Iterator[str]:
        text = self.complete(messages, model=model, json_schema=json_schema, tools=tools, timeout=timeout, prompt_id=prompt_id).text
        for start in range(0, len(text), 64):
            yield text[start:start + 64]
