'''Provider-neutral gateway interface and the Gateway wrapper.

``Gateway.complete`` is the single entry point for model calls: it
resolves the model, calls the configured provider, records a trace
when a connection is supplied, and honours LLM_ALLOW_FALLBACK.
'''
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol

from jsonschema import Draft202012Validator, SchemaError, ValidationError


class GatewayError(Exception):
    '''Raised for any provider failure (transport, auth, bad response).'''


@dataclass
class Completion:
    text: str = ''
    data: Any = None
    tool_calls: list = field(default_factory=list)
    usage: dict = field(default_factory=lambda: {'prompt_tokens': None, 'completion_tokens': None})
    cost: float | None = None
    usage_available: bool = False
    usage_source: str = 'unknown'
    cost_available: bool = False
    model: str = ''
    trace_id: str | None = None
    latency_ms: int = 0


def extract_json(text: str) -> Any | None:
    '''Parse JSON from raw model text, tolerating fences and prose around it.'''
    if not text:
        return None
    candidate = text.strip()
    try:
        return json.loads(candidate)
    except (ValueError, TypeError):
        pass
    fenced = re.search(r'```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```', candidate, re.S)
    if fenced:
        try:
            return json.loads(fenced.group(1))
        except (ValueError, TypeError):
            pass
    brace = re.search(r'(\{.*\}|\[.*\])', candidate, re.S)
    if brace:
        try:
            return json.loads(brace.group(1))
        except (ValueError, TypeError):
            return None
    return None


def validate_data(data: Any, schema: dict) -> None:
    """Validate structured model output locally, including required fields/types.

    The transport may only support a JSON instruction. It cannot guarantee the
    response schema, so validation is owned by the gateway on every provider.
    """
    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(data)
    except SchemaError as exc:
        raise GatewayError('invalid output schema: ' + exc.message) from exc
    except ValidationError as exc:
        path = '.'.join(str(part) for part in exc.absolute_path) or '$'
        # Error messages can contain returned profile data; keep only its path.
        raise GatewayError('model output does not match schema at ' + path) from exc


def word_count(text: str) -> int:
    return len(text.split()) if text else 0


def setting(settings: Any, *names: str, default: Any = None) -> Any:
    '''Read a setting by any of its plausible attribute names.'''
    if settings is None:
        return default
    for name in names:
        value = getattr(settings, name, None)
        if value is not None:
            return value
    if isinstance(settings, dict):
        for name in names:
            if name in settings:
                return settings[name]
    return default


class Provider(Protocol):
    name: str

    def complete(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None) -> Completion:
        ...

    def stream(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None) -> Iterator[str]:
        ...


def _valid_model(value: Any) -> str | None:
    '''Return a usable model name, or None for a malformed value.

    Only a non-empty string counts. Numbers, lists, dicts, booleans and
    whitespace-only strings are malformed route values, never coerced
    with str() into a bogus model name.
    '''
    if isinstance(value, str):
        candidate = value.strip()
        if candidate:
            return candidate
    return None


def route(role: str, conn: Any = None, settings: Any = None) -> str:
    '''Model for a role, from settings_kv key ``gateway.routes`` JSON.

    Falls back to MODEL_NAME (default ``model``) when no route is stored
    or no connection is available. A malformed route value (non-string,
    empty or whitespace-only) is ignored, never coerced to a model name;
    the next fallback in the chain is used instead.
    '''
    default = _valid_model(setting(settings, 'model_name', 'MODEL_NAME', default='model')) or 'model'
    if conn is None:
        return default
    try:
        row = conn.execute("SELECT value FROM settings_kv WHERE key = 'gateway.routes'").fetchone()
    except Exception:
        return default
    if row is None:
        return default
    try:
        routes = json.loads(row[0])
    except (ValueError, TypeError, IndexError):
        return default
    if not isinstance(routes, dict):
        return default
    if isinstance(role, str) and role:
        candidate = _valid_model(routes.get(role))
        if candidate is not None:
            return candidate
    candidate = _valid_model(routes.get('default'))
    if candidate is not None:
        return candidate
    return default


class Gateway:
    """Provider-neutral inference, validation, routing, tracing and fallback."""

    def __init__(self, provider: Any, settings: Any = None) -> None:
        self.provider = provider
        self.settings = settings
        self.default_model = setting(settings, 'model_name', 'MODEL_NAME', default='model')
        fallback = setting(settings, 'llm_allow_fallback', 'LLM_ALLOW_FALLBACK', default=False)
        self.allow_fallback = fallback is True or str(fallback).lower() in ('1', 'true', 'yes')

    @property
    def provider_name(self) -> str:
        return getattr(self.provider, 'name', 'unknown')

    def _trace(self, conn, completion, *, started, status, error, messages,
               model, prompt_id, prompt_version, agent_id, task_id):
        if conn is None:
            return
        from .traces import cost_for_model, record_trace, redact_secrets
        usage = completion.usage if completion is not None else {}
        resolved = completion.model if completion is not None else model
        cost = cost_for_model(conn, resolved, usage)
        usage_available = usage.get('prompt_tokens') is not None and usage.get('completion_tokens') is not None
        usage_source = 'mock' if status == 'fallback' or self.provider_name == 'mock' else ('provider' if usage_available else 'unknown')
        trace_id = record_trace(
            conn, provider='mock' if status == 'fallback' else self.provider_name,
            model=resolved, prompt_id=prompt_id, prompt_version=prompt_version,
            agent_id=agent_id, task_id=task_id, request=messages,
            response=completion.text if completion is not None else '',
            tokens_in=usage.get('prompt_tokens') or 0, tokens_out=usage.get('completion_tokens') or 0,
            cost=cost if cost is not None else 0.0, usage_available=usage_available, usage_source=usage_source,
            cost_available=cost is not None, latency_ms=int((time.monotonic() - started) * 1000), status=status,
            error=redact_secrets(error, [setting(self.settings, 'model_api_key', 'MODEL_API_KEY')]) if error else None,
        )
        if completion is not None:
            completion.cost, completion.trace_id = cost, trace_id
            completion.usage_available = usage_available
            completion.usage_source = usage_source
            completion.cost_available = cost is not None

    def complete(self, messages: list, *, model: str | None = None, role: str | None = None,
                 conn: Any = None, agent_id: str | None = None, task_id: str | None = None,
                 prompt_id: str | None = None, prompt_version: str | None = None,
                 json_schema: dict | None = None, tools: list | None = None,
                 timeout: float | None = None) -> Completion:
        resolved = model or route(role or 'default', conn, self.settings)
        started = time.monotonic()
        completion = None
        status, error = 'error', None
        try:
            try:
                options = {'conversation_id': ':'.join((agent_id or '', task_id or '', resolved))} if getattr(self.provider, 'supports_sessions', False) else {}
                completion = self.provider.complete(messages, model=resolved, json_schema=json_schema,
                                                     tools=tools, timeout=timeout, prompt_id=prompt_id, **options)
                if json_schema is not None and not completion.tool_calls:
                    if completion.data is None:
                        completion.data = extract_json(completion.text)
                    validate_data(completion.data, json_schema)
                status = 'ok'
            except GatewayError as exc:
                error = str(exc)
                if not self.allow_fallback or self.provider_name == 'mock':
                    raise
                from .mock import MockProvider
                completion = MockProvider().complete(messages, model='mock', json_schema=json_schema,
                                                     tools=tools, timeout=timeout, prompt_id=prompt_id)
                if json_schema is not None and not completion.tool_calls:
                    validate_data(completion.data, json_schema)
                status = 'fallback'
            completion.model = completion.model or resolved
            completion.latency_ms = int((time.monotonic() - started) * 1000)
            return completion
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            self._trace(conn, completion, started=started, status=status, error=error, messages=messages,
                        model=resolved, prompt_id=prompt_id, prompt_version=prompt_version,
                        agent_id=agent_id, task_id=task_id)

    def stream(self, messages: list, *, model: str | None = None, role: str | None = None,
               conn: Any = None, agent_id: str | None = None, task_id: str | None = None,
               prompt_id: str | None = None, prompt_version: str | None = None,
               json_schema: dict | None = None, tools: list | None = None,
               timeout: float | None = None) -> Iterator[str]:
        resolved = model or route(role or 'default', conn, self.settings)
        started = time.monotonic()
        chunks = []
        status, error = 'error', None
        provider = self.provider
        try:
            try:
                options = {'conversation_id': ':'.join((agent_id or '', task_id or '', resolved))} if getattr(provider, 'supports_sessions', False) else {}
                for chunk in provider.stream(messages, model=resolved, json_schema=json_schema,
                                             tools=tools, timeout=timeout, prompt_id=prompt_id, **options):
                    chunks.append(chunk)
                    yield chunk
                status = 'ok'
            except GatewayError as exc:
                error = str(exc)
                # Once output was sent, appending another model's response would
                # silently corrupt it. The caller must explicitly retry instead.
                if chunks or not self.allow_fallback or self.provider_name == 'mock':
                    raise
                from .mock import MockProvider
                provider = MockProvider()
                for chunk in provider.stream(messages, model='mock', json_schema=json_schema,
                                             tools=tools, timeout=timeout, prompt_id=prompt_id):
                    chunks.append(chunk)
                    yield chunk
                status = 'fallback'
            if json_schema is not None:
                validate_data(extract_json(''.join(chunks)), json_schema)
        except GeneratorExit:
            status, error = 'cancelled', 'stream closed before completion'
            raise
        except Exception as exc:
            status, error = 'error', str(exc)
            raise
        finally:
            # Model's session protocol does not report token usage. Unknown usage
            # is None, never a guessed word count or a measured zero.
            usage_fn = getattr(provider, 'stream_usage', None)
            usage = usage_fn() if callable(usage_fn) else {'prompt_tokens': None, 'completion_tokens': None}
            completion = Completion(text=''.join(chunks), usage=usage,
                                    model='mock' if status == 'fallback' else resolved)
            self._trace(conn, completion, started=started, status=status, error=error, messages=messages,
                        model=resolved, prompt_id=prompt_id, prompt_version=prompt_version,
                        agent_id=agent_id, task_id=task_id)


def get_gateway(settings: Any = None) -> Gateway:
    '''Build the Gateway for LLM_PROVIDER (``model`` or ``mock``).'''
    if settings is None:
        from radar.config import load_settings
        settings = load_settings()
    provider_name = str(setting(settings, 'llm_provider', 'LLM_PROVIDER', default='model')).lower()
    if provider_name == 'mock':
        from .mock import MockProvider
        return Gateway(MockProvider(), settings=settings)
    if provider_name == 'model':
        from .model import ModelProvider
        return Gateway(ModelProvider(settings=settings), settings=settings)
    raise GatewayError(f'unknown LLM_PROVIDER: {provider_name}')
