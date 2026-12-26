"""Recorded transport tests for gateway correctness, never live inference."""
from __future__ import annotations

import json

import httpx
import pytest

from radar.config import Settings
from radar.db import dumps
from radar.gateway import Completion, Gateway, GatewayError, ModelProvider
from radar.gateway.modelproxy.client import ModelProxyClient
from radar.gateway.modelproxy.config import ModelConfig
from radar.gateway.traces import get_trace, list_traces

SCHEMA = {'type': 'object', 'properties': {'count': {'type': 'integer'}},
          'required': ['count'], 'additionalProperties': False}


def test_failed_inference_is_traced_without_credentials(conn):
    class Down:
        name = 'recorded'
        def complete(self, *args, **kwargs):
            raise GatewayError('token=fixture-private Bearer abc123')
    gateway = Gateway(Down(), {'model_api_key': 'fixture-private'})
    with pytest.raises(GatewayError):
        gateway.complete([{'role': 'user', 'content': 'hi'}], conn=conn)
    trace = list_traces(conn)[0]
    assert trace['status'] == 'error'
    assert 'fixture-private' not in trace['error']
    assert 'abc123' not in trace['error']


def test_schema_is_validated_locally_for_every_provider(conn):
    class Wrong:
        name = 'recorded'
        def complete(self, *args, **kwargs):
            return Completion(text='{"count":"not-an-integer"}')
    with pytest.raises(GatewayError, match='does not match schema'):
        Gateway(Wrong()).complete([{'role': 'user', 'content': 'hi'}], json_schema=SCHEMA, conn=conn)
    assert list_traces(conn)[0]['status'] == 'error'


def test_role_routes_are_applied_at_single_gateway_entry(conn):
    class Record:
        name = 'recorded'
        def complete(self, *args, model=None, **kwargs):
            return Completion(text='ok', model=model)
    conn.execute('INSERT INTO settings_kv (key, value) VALUES (?,?)',
                 ('gateway.routes', dumps({'researcher': 'research-model'})))
    conn.commit()
    completion = Gateway(Record()).complete([], role='researcher', conn=conn)
    assert completion.model == 'research-model'


def test_stream_failure_after_output_never_appends_fallback(conn):
    class Partial:
        name = 'recorded'
        def stream(self, *args, **kwargs):
            yield 'partial answer'
            raise GatewayError('connection lost')
    stream = Gateway(Partial(), {'llm_allow_fallback': True}).stream([], conn=conn)
    assert next(stream) == 'partial answer'
    with pytest.raises(GatewayError):
        next(stream)
    trace = list_traces(conn)[0]
    assert trace['status'] == 'error' and trace['response'] == 'partial answer'


def test_cancelled_stream_records_partial_response(conn):
    class Streaming:
        name = 'recorded'
        def stream(self, *args, **kwargs):
            yield 'first'
            yield 'second'
    stream = Gateway(Streaming()).stream([], conn=conn)
    assert next(stream) == 'first'
    stream.close()
    assert list_traces(conn)[0]['status'] == 'cancelled'


def test_explicit_fallback_has_trace_and_mock_model(conn):
    class Down:
        name = 'recorded'
        def stream(self, *args, **kwargs):
            raise GatewayError('down')
            yield
    text = ''.join(Gateway(Down(), {'llm_allow_fallback': True}).stream(
        [{'role': 'user', 'content': 'hello'}], conn=conn))
    assert text.startswith('mock:')
    assert list_traces(conn)[0]['status'] == 'fallback'
    assert list_traces(conn)[0]['provider'] == 'mock'


def test_openai_path_and_tool_metadata_are_preserved():
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={'model': 'recorded', 'choices': [
            {'message': {'content': 'ok'}}]})
    client = httpx.Client(base_url='https://models.example/v1/', transport=httpx.MockTransport(handler))
    provider = ModelProvider(client=client)
    messages = [
        {'role': 'user', 'content': 'inspect'},
        {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'call-1',
         'type': 'function', 'function': {'name': 'read', 'arguments': '{"path":"README.md"}'}}]},
        {'role': 'tool', 'tool_call_id': 'call-1', 'content': 'read output'},
    ]
    provider.complete(messages)
    assert seen[0].url.path == '/v1/chat/completions'
    actual = json.loads(seen[0].content)['messages']
    assert actual[1]['tool_calls'] == messages[1]['tool_calls']
    assert actual[2]['tool_call_id'] == 'call-1'
    client.close()


def test_session_tool_results_are_translated_to_model_output():
    class RecordedProxy:
        def chat(self, messages, **kwargs):
            self.messages = messages
            return {'text': 'ok'}
    proxy = RecordedProxy()
    provider = ModelProvider(proxy_client=proxy)
    provider.complete([
        {'role': 'user', 'content': 'inspect'},
        {'role': 'assistant', 'tool_calls': [{'id': 'call-1', 'function':
         {'name': 'read', 'arguments': '{"path":"README.md"}'}}]},
        {'role': 'tool', 'tool_call_id': 'call-1', 'content': 'read output'},
    ])
    assert proxy.messages[1]['content'][0]['type'] == 'toolCall'
    assert proxy.messages[2]['role'] == 'toolResult'
    assert proxy.messages[2]['tool_name'] == 'read'


def test_reported_sse_usage_reaches_trace(conn):
    def handler(request):
        chunks = [{'choices': [{'delta': {'content': 'hello'}}]},
                  {'choices': [], 'usage': {'prompt_tokens': 21, 'completion_tokens': 8}}]
        body = ''.join('data: ' + json.dumps(c) + '\n\n' for c in chunks) + 'data: [DONE]\n\n'
        return httpx.Response(200, text=body)
    with httpx.Client(base_url='https://models.example/v1/', transport=httpx.MockTransport(handler)) as client:
        text = ''.join(Gateway(ModelProvider(client=client)).stream([], conn=conn))
    assert text == 'hello'
    trace = list_traces(conn)[0]
    assert (trace['tokens_in'], trace['tokens_out']) == (21, 8)


def test_session_transport_retries_rate_limit_and_respects_retry_after():
    calls, sleeps = [], []
    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(429, text='rate limited', headers={'Retry-After': '2'})
        return httpx.Response(200, text='data: ' + json.dumps({
            'model_proxy': {'kind': 'reply'}, 'choices': [{'delta': {'content': 'ok'}}]}) + '\n\n')
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = ModelProxyClient(ModelConfig('https://model.example/v1', 'test-key', min_gap_ms=0),
                                 http=http, sleep=sleeps.append)
        assert client.ask('radar-recorded', 'hello', timeout=5) == ['ok']
    assert len(calls) == 2 and sleeps == [2000.0]
    assert calls[0]['session_id'] == calls[1]['session_id']
    assert 'tools' not in calls[0] and 'response_format' not in calls[0]
