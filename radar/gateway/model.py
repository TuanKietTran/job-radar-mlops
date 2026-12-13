'''Model session transport and OpenAI-compatible chat completions.'''
from __future__ import annotations

import json
import os
import time
import threading
from typing import Any, Iterator

import httpx

from .base import Completion, GatewayError, extract_json, setting, validate_data

MAX_ATTEMPTS = 3
RETRY_STATUSES = {429, 500, 502, 503, 504}


def _error_message(status: int, body: str) -> str:
    try:
        parsed = json.loads(body)
        detail = None
        if isinstance(parsed, dict):
            err = parsed.get('error')
            if isinstance(err, dict):
                detail = err.get('message')
            detail = detail or parsed.get('message') or parsed.get('detail')
        if isinstance(detail, str) and detail:
            return f'model-proxy {status}: {detail}'
    except (ValueError, TypeError):
        pass
    return f'model-proxy {status}: {body[:300] or "empty response"}'


def _normalize_messages(messages: list, *, session: bool = False) -> list:
    """Preserve tool call IDs/results, translating only for Model's text protocol."""
    normalized = []
    names = {}
    for item in messages:
        if not isinstance(item, dict):
            normalized.append({'role': 'user', 'content': str(item)})
            continue
        message = dict(item)
        message.setdefault('role', 'user')
        message.setdefault('content', '')
        for call in message.get('tool_calls') or []:
            fn = call.get('function') or call
            names[call.get('id')] = fn.get('name', 'tool')
        if session and message['role'] == 'tool':
            message['role'] = 'toolResult'
            message['tool_name'] = message.get('name') or names.get(message.get('tool_call_id'), 'tool')
        if session and message['role'] == 'assistant' and message.get('tool_calls'):
            content = message.get('content')
            blocks = list(content) if isinstance(content, list) else ([{'type': 'text', 'text': content}] if content else [])
            for call in message['tool_calls']:
                fn = call.get('function') or call
                arguments = fn.get('arguments', {})
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except ValueError:
                        pass
                blocks.append({'type': 'toolCall', 'id': call.get('id'),
                               'name': fn.get('name'), 'arguments': arguments})
            message['content'] = blocks
        normalized.append(message)
    return normalized


class ModelProvider:
    '''Model via the OpenAI-compatible model-proxy ``/chat/completions``.'''

    name = 'model'
    supports_sessions = True

    def __init__(self, settings: Any = None, client: httpx.Client | None = None, transport: Any = None, proxy_client: Any = None) -> None:
        self.settings = settings
        self.proxy_client = proxy_client
        self.session_id: str | None = None
        self.last_recoveries: list = []
        self._stream_local = threading.local()
        self.transport_kind = os.environ.get('MODEL_TRANSPORT', 'session').strip().lower()
        if self.transport_kind not in {'session', 'openai'}:
            raise GatewayError('MODEL_TRANSPORT must be session or openai')
        self.timeout = float(setting(settings, 'model_timeout_seconds', 'MODEL_TIMEOUT_SECONDS', default=120))
        self.default_model = setting(settings, 'model_name', 'MODEL_NAME', default='model')
        self.base_url = setting(settings, 'model_base_url', 'MODEL_BASE_URL') or os.getenv('MODEL_BASE_URL')
        self.api_key = setting(settings, 'model_api_key', 'MODEL_API_KEY') or os.getenv('MODEL_API_KEY')
        self._client = client
        if client is None and proxy_client is None:
            if self.transport_kind == 'session' and (os.getenv('MODEL_PROXY_CONFIG') or (self.base_url and self.api_key)):
                from .modelproxy.client import ModelProxyClient
                from .modelproxy.config import load_config, ModelConfigError

                env = dict(os.environ)
                if self.base_url:
                    env['MODEL_BASE_URL'] = self.base_url
                if self.api_key:
                    env['MODEL_API_KEY'] = self.api_key
                try:
                    config = load_config(env)
                except ModelConfigError as exc:
                    raise GatewayError(str(exc)) from exc
                self.proxy_client = ModelProxyClient(config, http=httpx.Client(timeout=self.timeout, transport=transport))
            elif self.base_url:
                if not self.api_key:
                    raise GatewayError('MODEL_API_KEY is required with MODEL_BASE_URL')
                self._client = httpx.Client(base_url=self.base_url.rstrip('/') + '/', timeout=self.timeout, transport=transport, headers={'Authorization': 'Bearer ' + str(self.api_key)} if self.api_key else {})

    def _proxy_client(self):
        if self.proxy_client is None and self._client is None:
            raise GatewayError('Set MODEL_BASE_URL and MODEL_API_KEY or MODEL_PROXY_CONFIG to configure Model.')
        return self.proxy_client

    @staticmethod
    def _field(result: Any, name: str, default: Any = None) -> Any:
        if isinstance(result, dict):
            return result.get(name, default)
        return getattr(result, name, default)

    @staticmethod
    def _tool_args(args: Any) -> Any:
        if isinstance(args, str):
            try:
                return json.loads(args)
            except ValueError:
                return args
        return args

    @classmethod
    def _proxy_tool_calls(cls, raw: Any) -> list:
        calls = []
        for call in raw or []:
            if isinstance(call, dict) and isinstance(call.get('function'), dict):
                fn = call['function']
                calls.append({'id': call.get('id'), 'name': fn.get('name'), 'arguments': cls._tool_args(fn.get('arguments', ''))})
            elif isinstance(call, dict):
                calls.append({'id': call.get('id'), 'name': call.get('name'), 'arguments': cls._tool_args(call.get('arguments', ''))})
            else:
                calls.append({'id': getattr(call, 'id', None), 'name': getattr(call, 'name', None), 'arguments': cls._tool_args(getattr(call, 'arguments', ''))})
        return calls

    def _complete_via_proxy(self, messages: list, *, model: str | None, json_schema: dict | None, tools: list | None, conversation_id: str | None, timeout: float | None) -> Completion | None:
        '''One turn through ModelProxyClient.chat, or None to fall back.'''
        proxy = self._proxy_client()
        if proxy is None:
            return None
        chat_messages = _normalize_messages(messages, session=True)
        if json_schema is not None:
            chat_messages = chat_messages + [{'role': 'system', 'content': 'Return JSON matching this schema: ' + json.dumps(json_schema)}]
        try:
            result = proxy.chat(chat_messages, tools=tools, conversation_id=conversation_id, model=model or self.default_model, timeout=timeout or self.timeout)
        except GatewayError:
            raise
        except Exception as exc:
            raise GatewayError(f'model-proxy chat failed: {exc}') from exc
        text = self._field(result, 'text') or ''
        session_id = self._field(result, 'session_id')
        if session_id:
            self.session_id = str(session_id)
        recoveries = self._field(result, 'recoveries') or []
        self.last_recoveries = list(recoveries) if isinstance(recoveries, list) else [recoveries]
        tool_calls = self._proxy_tool_calls(self._field(result, 'tool_calls'))
        data = extract_json(text) if json_schema is not None else None
        if json_schema is not None and not tool_calls:
            validate_data(data, json_schema)
        return Completion(text=text, data=data, tool_calls=tool_calls, usage={'prompt_tokens': None, 'completion_tokens': None}, cost=None, model=model or self.default_model, usage_available=False, usage_source='unknown', cost_available=False)

    def _payload(self, messages: list, *, model: str | None, json_schema: dict | None, tools: list | None, stream: bool) -> dict:
        payload: dict = {'model': model or self.default_model, 'messages': _normalize_messages(messages), 'stream': stream}
        if json_schema is not None:
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'response', 'schema': json_schema, 'strict': True}}
        if tools:
            openai_tools = []
            for tool in tools:
                if isinstance(tool, dict) and tool.get('type') == 'function':
                    openai_tools.append(tool)
                elif isinstance(tool, dict):
                    openai_tools.append({'type': 'function', 'function': tool})
            payload['tools'] = openai_tools
        return payload

    def _post(self, payload: dict, timeout: float | None) -> dict:
        '''POST /chat/completions with retries on 429/5xx/timeouts.'''
        last_error: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                response = self._client.post('chat/completions', json=payload, timeout=timeout or self.timeout)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(0.5 * (2 ** attempt))
                    continue
                raise GatewayError(f'model request failed: {exc}') from exc
            if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS - 1:
                retry_after = response.headers.get('Retry-After')
                try:
                    delay = float(retry_after) if retry_after else 0.5 * (2 ** attempt)
                except ValueError:
                    delay = 0.5 * (2 ** attempt)
                time.sleep(max(0.0, delay))
                continue
            if response.status_code >= 400:
                raise GatewayError(_error_message(response.status_code, response.text))
            try:
                return response.json()
            except ValueError as exc:
                raise GatewayError('model returned a non-JSON response') from exc
        raise GatewayError(f'model request failed: {last_error}')

    @staticmethod
    def _parse_response(body: dict) -> tuple[str, list, dict]:
        choices = body.get('choices') or []
        message = choices[0].get('message', {}) if choices else {}
        text = message.get('content') or ''
        tool_calls = []
        for call in message.get('tool_calls') or []:
            fn = call.get('function', {}) if isinstance(call, dict) else {}
            args = fn.get('arguments', '')
            parsed_args: Any = args
            if isinstance(args, str):
                try:
                    parsed_args = json.loads(args)
                except ValueError:
                    parsed_args = args
            tool_calls.append({'id': call.get('id'), 'name': fn.get('name'), 'arguments': parsed_args})
        usage_raw = body.get('usage') or {}
        prompt_tokens = usage_raw.get('prompt_tokens')
        completion_tokens = usage_raw.get('completion_tokens')
        usage = {'prompt_tokens': int(prompt_tokens) if prompt_tokens is not None else None, 'completion_tokens': int(completion_tokens) if completion_tokens is not None else None}
        return text, tool_calls, usage

    def complete(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None, prompt_id: str | None = None, conversation_id: str | None = None, **_kwargs: Any) -> Completion:
        via_proxy = self._complete_via_proxy(messages, model=model, json_schema=json_schema, tools=tools, conversation_id=conversation_id, timeout=timeout)
        if via_proxy is not None:
            return via_proxy
        payload = self._payload(messages, model=model, json_schema=json_schema, tools=tools, stream=False)
        try:
            body = self._post(payload, timeout)
        except GatewayError as exc:
            if json_schema is not None and 'response_format' in payload and '400' in str(exc):
                payload = dict(payload)
                del payload['response_format']
                payload['messages'] = payload['messages'] + [{'role': 'system', 'content': 'Return JSON matching this schema: ' + json.dumps(json_schema)}]
                body = self._post(payload, timeout)
            else:
                raise
        text, tool_calls, usage = self._parse_response(body)
        data = extract_json(text) if json_schema is not None else None
        if json_schema is not None and not tool_calls:
            validate_data(data, json_schema)
        return Completion(text=text, data=data, tool_calls=tool_calls, usage=usage, cost=None, model=body.get('model') or model or self.default_model)

    def stream(self, messages: list, *, model: str | None = None, json_schema: dict | None = None, tools: list | None = None, timeout: float | None = None, prompt_id: str | None = None, conversation_id: str | None = None, **_kwargs: Any) -> Iterator[str]:
        self._stream_local.usage = {'prompt_tokens': None, 'completion_tokens': None}
        if self._proxy_client() is not None:
            completion = self.complete(messages, model=model, json_schema=json_schema, tools=tools, timeout=timeout, prompt_id=prompt_id, conversation_id=conversation_id)
            if completion.text:
                yield completion.text
            return
        payload = self._payload(messages, model=model, json_schema=json_schema, tools=tools, stream=True)
        payload['stream_options'] = {'include_usage': True}
        self._stream_local.usage = {'prompt_tokens': None, 'completion_tokens': None}
        try:
            with self._client.stream('POST', 'chat/completions', json=payload, timeout=timeout or self.timeout) as response:
                if response.status_code >= 400:
                    raise GatewayError(_error_message(response.status_code, response.read().decode('utf-8', 'replace')))
                for line in response.iter_lines():
                    if not line.startswith('data:'):
                        continue
                    data = line[5:].strip()
                    if not data or data == '[DONE]':
                        continue
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    if chunk.get('usage'):
                        self._stream_local.usage = {key: (int(chunk['usage'][key]) if chunk['usage'].get(key) is not None else None) for key in ('prompt_tokens', 'completion_tokens')}
                    if chunk.get('error'):
                        raise GatewayError('model returned an error during streaming')
                    choices = chunk.get('choices') or []
                    delta = choices[0].get('delta', {}) if choices else {}
                    content = delta.get('content')
                    if content:
                        yield content
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise GatewayError(f'model stream failed: {exc}') from exc

    def stream_usage(self) -> dict:
        """Reported OpenAI SSE usage; zero when the session transport omits it."""
        return dict(getattr(self._stream_local, 'usage', {'prompt_tokens': None, 'completion_tokens': None}))

    def close(self):
        if self._client is not None:
            self._client.close()
        if self.proxy_client is not None:
            close = getattr(getattr(self.proxy_client, 'http', None), 'close', None)
            if close:
                close()
