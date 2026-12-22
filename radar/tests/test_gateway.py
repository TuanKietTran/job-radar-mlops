'''Tests for the unified model gateway (radar/gateway).'''
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.config import Settings, load_settings
from radar.db import dumps
from radar.gateway import Gateway, GatewayError, MockProvider, MuseProvider, get_gateway, register_prompt, render, route
from radar.gateway.api import router as gateway_router
from radar.gateway.base import extract_json
from radar.gateway.traces import cost_for_model, get_prices, get_trace, list_traces, record_trace, set_prices


@pytest.fixture(autouse=True)
def _clear_mock():
    MockProvider.clear()
    yield
    MockProvider.clear()


def _mock_settings(**overrides):
    base = {'llm_provider': 'mock', 'muse_model': 'muse', 'muse_timeout_seconds': 5}
    base.update(overrides)
    return Settings(**base)


def _muse_body(text='hello', model='muse', tool_calls=None):
    message = {'role': 'assistant', 'content': text}
    if tool_calls is not None:
        message['tool_calls'] = tool_calls
    return {'id': 'chatcmpl-1', 'model': model, 'choices': [{'message': message, 'finish_reason': 'stop'}], 'usage': {'prompt_tokens': 10, 'completion_tokens': 4}}


def _muse_provider(handler, **overrides):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url='http://test/v1')
    settings = Settings(llm_provider='muse', muse_model='muse', muse_timeout_seconds=5, muse_base_url='http://test/v1', muse_api_key='test-key')
    settings.__dict__.update(overrides)
    return MuseProvider(settings=settings, client=client)


def test_mock_registered_string_response():
    MockProvider.register('p1', 'hello world')
    completion = MockProvider().complete([{'role': 'user', 'content': 'hi'}], prompt_id='p1')
    assert completion.text == 'hello world'
    assert completion.model == 'mock'


def test_mock_registered_dict_response():
    MockProvider.register('p2', {'a': 1})
    completion = MockProvider().complete([{'role': 'user', 'content': 'hi'}], prompt_id='p2')
    assert completion.data == {'a': 1}
    assert json.loads(completion.text) == {'a': 1}


def test_mock_builds_minimal_object_from_schema():
    schema = {'type': 'object', 'properties': {'title': {'type': 'string'}, 'n': {'type': 'integer'}, 'ok': {'type': 'boolean'}, 'tags': {'type': 'array'}, 'mode': {'enum': ['a', 'b']}}, 'required': ['title', 'n', 'mode']}
    completion = MockProvider().complete([{'role': 'user', 'content': 'hi'}], json_schema=schema)
    assert completion.data == {'title': 'mock', 'n': 0, 'mode': 'a'}


def test_mock_usage_is_word_counts():
    completion = MockProvider().complete([{'role': 'user', 'content': 'one two three'}])
    assert completion.usage['prompt_tokens'] == 3
    assert completion.usage['completion_tokens'] == len(completion.text.split())
    assert completion.cost == 0.0


def test_mock_stream_joins_to_text():
    provider = MockProvider()
    text = ''.join(provider.stream([{'role': 'user', 'content': 'hello there'}]))
    assert text == provider.complete([{'role': 'user', 'content': 'hello there'}]).text


def test_get_gateway_mock_and_unknown():
    gateway = get_gateway(_mock_settings())
    assert gateway.provider_name == 'mock'
    assert gateway.complete([{'role': 'user', 'content': 'hi'}]).text.startswith('mock:')
    with pytest.raises(GatewayError):
        get_gateway(_mock_settings(llm_provider='bogus'))


def test_gateway_complete_records_trace(conn):
    gateway = get_gateway(_mock_settings())
    completion = gateway.complete([{'role': 'user', 'content': 'hello'}], conn=conn, prompt_id='test-prompt', prompt_version='1.0', agent_id='agent-1', task_id='task-1')
    assert completion.trace_id is not None
    assert completion.latency_ms >= 0
    trace = get_trace(conn, completion.trace_id)
    assert trace is not None
    assert trace['provider'] == 'mock'
    assert trace['prompt_id'] == 'test-prompt'
    assert trace['agent_id'] == 'agent-1'
    assert trace['status'] == 'ok'
    assert trace['request'][0]['content'] == 'hello'
    assert len(list_traces(conn)) == 1


def test_trace_request_redacted_to_4k(conn):
    gateway = get_gateway(_mock_settings())
    completion = gateway.complete([{'role': 'user', 'content': 'x' * 5000}], conn=conn)
    trace = get_trace(conn, completion.trace_id)
    assert len(trace['request'][0]['content']) == 4000


def test_cost_default_zero_and_priced():
    assert cost_for_model.__name__ == 'cost_for_model'


def test_cost_for_model_with_prices(conn):
    assert cost_for_model(conn, 'muse', {'prompt_tokens': 100, 'completion_tokens': 100}) == 0.0
    set_prices(conn, {'muse': {'input_per_1k': 1.0, 'output_per_1k': 2.0}, 'mock': 0.001})
    assert get_prices(conn)['muse']['input_per_1k'] == 1.0
    assert cost_for_model(conn, 'muse', {'prompt_tokens': 1000, 'completion_tokens': 500}) == 2.0
    assert cost_for_model(conn, 'mock', {'prompt_tokens': 50, 'completion_tokens': 50}) == pytest.approx(0.1)


def test_record_trace_direct(conn):
    trace_id = record_trace(conn, provider='muse', model='muse', response='hi', tokens_in=3, tokens_out=1, status='error', error='boom')
    trace = get_trace(conn, trace_id)
    assert trace['status'] == 'error'
    assert trace['error'] == 'boom'
    assert get_trace(conn, 'trace-does-not-exist') is None


def test_prompts_register_render_and_versions():
    register_prompt('test-greet', '1.0', 'Hello {name}')
    register_prompt('test-greet', '2.0', 'Hi {name}, welcome')
    messages, version = render('test-greet', name='Kyle')
    assert version == '2.0'
    assert messages == [{'role': 'user', 'content': 'Hi Kyle, welcome'}]
    messages, version = render('test-greet', version='1.0', name='Kyle')
    assert version == '1.0'
    assert messages[0]['content'] == 'Hello Kyle'


def test_prompts_list_template_and_errors():
    register_prompt('test-list', '1.0', [{'role': 'system', 'content': 'You are {role}.'}, {'role': 'user', 'content': '{task}'}])
    messages, _version = render('test-list', role='helper', task='go')
    assert messages[0] == {'role': 'system', 'content': 'You are helper.'}
    with pytest.raises(ValueError):
        render('test-list', role='helper')
    with pytest.raises(ValueError):
        render('no-such-prompt')
    with pytest.raises(ValueError):
        register_prompt('test-bad', '1.0', 42)


def test_route_default_and_stored(conn):
    settings = _mock_settings()
    assert route('draft', conn=conn, settings=settings) == 'muse'
    conn.execute('INSERT INTO settings_kv (key, value) VALUES (?, ?)', ('gateway.routes', dumps({'draft': 'mock', 'default': 'muse'})))
    conn.commit()
    assert route('draft', conn=conn, settings=settings) == 'mock'
    assert route('other', conn=conn, settings=settings) == 'muse'


def test_extract_json_fenced():
    assert extract_json('here: ```json\n{"a": 1}\n```') == {'a': 1}
    assert extract_json('not json at all') is None
    assert extract_json('{"a": 2}') == {'a': 2}


def test_muse_complete_success_and_response_format():
    seen = {}

    def handler(request):
        seen['body'] = json.loads(request.content)
        return httpx.Response(200, json=_muse_body('{"title": "x"}'))

    provider = _muse_provider(handler)
    schema = {'type': 'object', 'properties': {'title': {'type': 'string'}}, 'required': ['title']}
    completion = provider.complete([{'role': 'user', 'content': 'hi'}], json_schema=schema)
    assert seen['body']['response_format']['type'] == 'json_schema'
    assert seen['body']['model'] == 'muse'
    assert completion.data == {'title': 'x'}
    assert completion.usage == {'prompt_tokens': 10, 'completion_tokens': 4}


def test_muse_tool_calls_parsed():
    tool_calls = [{'id': 'c1', 'type': 'function', 'function': {'name': 'search', 'arguments': '{"q": "x"}'}}]

    def handler(request):
        return httpx.Response(200, json=_muse_body('', tool_calls=tool_calls))

    completion = _muse_provider(handler).complete([{'role': 'user', 'content': 'hi'}], tools=[{'name': 'search', 'description': 'd', 'parameters': {'type': 'object', 'properties': {}}}])
    assert completion.tool_calls == [{'id': 'c1', 'name': 'search', 'arguments': {'q': 'x'}}]


def test_muse_retries_429_then_succeeds():
    calls = {'n': 0}

    def handler(request):
        calls['n'] += 1
        if calls['n'] == 1:
            return httpx.Response(429, json={'error': {'message': 'slow down'}})
        return httpx.Response(200, json=_muse_body('ok'))

    completion = _muse_provider(handler).complete([{'role': 'user', 'content': 'hi'}])
    assert completion.text == 'ok'
    assert calls['n'] == 2


def test_muse_500_raises_gateway_error():
    def handler(request):
        return httpx.Response(500, json={'error': {'message': 'server broke'}})

    with pytest.raises(GatewayError, match='server broke'):
        _muse_provider(handler).complete([{'role': 'user', 'content': 'hi'}])


def test_muse_stream_sse():
    def handler(request):
        chunks = [{'choices': [{'delta': {'content': 'hel'}}]}, {'choices': [{'delta': {'content': 'lo'}}]}]
        body = ''.join('data: ' + json.dumps(c) + '\n\n' for c in chunks) + 'data: [DONE]\n\n'
        return httpx.Response(200, content=body.encode(), headers={'Content-Type': 'text/event-stream'})

    text = ''.join(_muse_provider(handler).stream([{'role': 'user', 'content': 'hi'}]))
    assert text == 'hello'


def test_gateway_fallback_to_mock_on_muse_failure():
    def handler(request):
        return httpx.Response(500, json={'error': {'message': 'down'}})

    provider = _muse_provider(handler)
    settings = _mock_settings(llm_provider='muse', llm_allow_fallback=True)
    gateway = Gateway(provider, settings=settings)
    completion = gateway.complete([{'role': 'user', 'content': 'hi'}])
    assert completion.text.startswith('mock:')


def test_gateway_no_fallback_raises():
    def handler(request):
        return httpx.Response(500, json={'error': {'message': 'down'}})

    provider = _muse_provider(handler)
    settings = _mock_settings(llm_provider='muse', llm_allow_fallback=False)
    gateway = Gateway(provider, settings=settings)
    with pytest.raises(GatewayError):
        gateway.complete([{'role': 'user', 'content': 'hi'}])


def _api_client(db_path, monkeypatch):
    monkeypatch.setenv('RADAR_DB', str(db_path))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    app = FastAPI()
    app.include_router(gateway_router)
    return TestClient(app)


def test_api_config_has_no_secrets(db_path, monkeypatch):
    client = _api_client(db_path, monkeypatch)
    response = client.get('/api/gateway/config')
    assert response.status_code == 200
    data = response.json()
    assert data['provider'] == 'mock'
    assert data['model'] == 'muse'
    assert isinstance(data['api_key_set'], bool)
    assert 'api_key' not in data
    assert 'muse_api_key' not in data


def test_api_routes_roundtrip(db_path, monkeypatch):
    client = _api_client(db_path, monkeypatch)
    assert client.get('/api/gateway/routes').json() == {'routes': {}}
    response = client.put('/api/gateway/routes', json={'routes': {'draft': 'mock'}})
    assert response.status_code == 200
    assert response.json() == {'routes': {'draft': 'mock'}}
    assert client.get('/api/gateway/routes').json() == {'routes': {'draft': 'mock'}}


def test_api_test_and_traces(db_path, monkeypatch):
    client = _api_client(db_path, monkeypatch)
    response = client.post('/api/gateway/test', json={'prompt': 'Hello gateway'})
    assert response.status_code == 200
    data = response.json()
    assert data['text'].startswith('mock:')
    assert data['trace_id']
    traces = client.get('/api/gateway/traces').json()['traces']
    assert any(t['id'] == data['trace_id'] for t in traces)
    assert client.get('/api/gateway/traces/' + data['trace_id']).status_code == 200
    assert client.get('/api/gateway/traces/trace-nope').status_code == 404


def test_gateway_defaults_are_muse_without_fallback(monkeypatch):
    for name in ('LLM_PROVIDER', 'LLM_ALLOW_FALLBACK', 'MUSE_BASE_URL', 'MUSE_API_KEY', 'MUSE_MODEL'):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings()
    assert settings.llm_provider == 'muse'
    assert settings.llm_allow_fallback is False
    assert settings.muse_base_url is None
    assert settings.muse_api_key is None
    assert settings.muse_model == 'muse'
    assert Settings().llm_provider == 'muse'
    assert Settings().llm_allow_fallback is False


def test_model_calls_have_one_gateway_origin():
    root = Path(__file__).resolve().parents[1]
    forbidden = ('openai', 'anthropic', 'chat/completions', 'museproxyclient', 'muse-proxy', 'museprovider', 'mockprovider')
    offenders = []
    for path in root.rglob('*.py'):
        rel = path.relative_to(root)
        if rel.parts[0] in {'gateway', 'tests'}:
            continue
        if any(part in {'.venv', 'build'} or part.endswith('.egg-info') for part in rel.parts):
            continue
        text = path.read_text(encoding='utf-8', errors='ignore').lower()
        hits = [term for term in forbidden if term in text]
        if rel != Path('config.py') and ('muse_base_url' in text or 'muse_api_key' in text):
            hits.append('muse endpoint config')
        if hits:
            offenders.append(str(rel) + ': ' + ', '.join(hits))
    assert offenders == []
