'''Offline pool tests: fake endpoints and monkeypatched transports only.'''
from __future__ import annotations

import json

import httpx
import pytest

from radar.gateway.base import GatewayError
from radar.gateway.museproxy.config import MuseConfig, MuseConfigError, PoolEndpoint, load_config
from radar.gateway.museproxy.pool import EndpointHealth, PoolRouter, PooledMuseProxyClient, is_failover_status, probe_endpoint

G1 = PoolEndpoint('g1', 'https://g1.example/v1', 'key-one')
G2 = PoolEndpoint('g2', 'https://g2.example/v1', 'key-two')


def _write_config(tmp_path, payload):
    path = tmp_path / 'muse-proxy.json'
    path.write_text(json.dumps(payload), encoding='utf-8')
    return str(path)


def test_load_config_builds_pool_from_enabled_endpoints(tmp_path):
    path = _write_config(tmp_path, {'endpoints': [
        {'name': 'off', 'baseUrl': 'https://off.example/v1', 'apiKey': 'key-off', 'enabled': False},
        {'name': 'g1', 'baseUrl': 'https://g1.example/v1/', 'apiKey': 'key-one', 'enabled': True},
        {'name': 'g2', 'baseUrl': 'https://g2.example/v1', 'apiKey': 'key-two'},
        {'name': 'g2', 'baseUrl': 'https://dup.example/v1', 'apiKey': 'key-dup'},
        {'name': 'broken', 'baseUrl': 'https://broken.example/v1'},
    ]})
    config = load_config({'MUSE_PROXY_CONFIG': path})
    assert [e.name for e in config.endpoints] == ['g1', 'g2']
    assert config.endpoint == 'g1'
    assert config.base_url == 'https://g1.example/v1'
    assert config.api_key == 'key-one'
    assert 'key-one' not in repr(config)
    assert 'key-two' not in repr(config.endpoints)


def test_load_config_endpoint_selection_and_unknown(tmp_path):
    path = _write_config(tmp_path, {'endpoints': [
        {'name': 'g1', 'baseUrl': 'https://g1.example/v1', 'apiKey': 'key-one'},
        {'name': 'g2', 'baseUrl': 'https://g2.example/v1', 'apiKey': 'key-two', 'enabled': False},
    ]})
    with pytest.raises(MuseConfigError, match='unknown endpoint'):
        load_config({'MUSE_PROXY_CONFIG': path, 'MUSE_PROXY_ENDPOINT': 'g2'})
    config = load_config({'MUSE_PROXY_CONFIG': path, 'MUSE_PROXY_ENDPOINT': 'g1'})
    assert config.endpoint == 'g1'
    assert [e.name for e in config.endpoints] == ['g1']


def test_load_config_without_endpoints_unchanged(tmp_path):
    path = _write_config(tmp_path, {'baseUrl': 'https://one.example/v1', 'apiKey': 'key-one'})
    config = load_config({'MUSE_PROXY_CONFIG': path})
    assert config.endpoints == ()
    assert config.endpoint == 'default'
    assert config.base_url == 'https://one.example/v1'
    env_config = load_config({'MUSE_BASE_URL': 'https://env.example/v1', 'MUSE_API_KEY': 'key-env', 'MUSE_PROXY_CONFIG': '/nonexistent/muse-proxy.json'})
    assert env_config.endpoints == ()
    assert env_config.base_url == 'https://env.example/v1'


def test_health_cooldown_and_pick_next():
    clock = {'now': 100.0}
    health = EndpointHealth(now_fn=lambda: clock['now'], cooldown=30.0)
    health.mark_down('g1')
    assert health.is_down('g1')
    assert health.pick_next((G1, G2), 'g1').name == 'g2'
    clock['now'] += 31.0
    assert not health.is_down('g1')
    assert health.pick_next((G1, G2), 'g2').name == 'g1'


def test_probe_endpoint_models_statuses():
    seen = []
    def handler(request):
        seen.append(str(request.url))
        if request.url.host == 'g1.example':
            return httpx.Response(401)
        return httpx.Response(502)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        assert probe_endpoint(G1, http=http) is True
        assert probe_endpoint(G2, http=http) is False
    assert seen == ['https://g1.example/v1/models', 'https://g2.example/v1/models']
    def down(request):
        raise httpx.ConnectError('refused', request=request)
    with httpx.Client(transport=httpx.MockTransport(down)) as http:
        assert probe_endpoint(G1, http=http) is False


def test_router_sticky_then_failover_and_cooldown_retry():
    clock = {'now': 0.0}
    alive = {'g1': True, 'g2': True}
    probes = []
    def probe(endpoint):
        probes.append(endpoint.name)
        return alive[endpoint.name]
    router = PoolRouter((G1, G2), probe=probe, now=lambda: clock['now'])
    assert router.resolve().name == 'g1'
    assert router.resolve().name == 'g1'
    assert probes == ['g1']
    alive['g1'] = False
    clock['now'] += 11.0
    assert router.resolve().name == 'g2'
    assert router.resolve().name == 'g2'
    alive['g2'] = False
    alive['g1'] = True
    clock['now'] += 11.0
    assert router.resolve().name == 'g2'
    clock['now'] += 31.0
    assert router.resolve().name == 'g1'


def test_failover_status_is_5xx_only():
    assert is_failover_status(500) and is_failover_status(502) and is_failover_status(504)
    assert not is_failover_status(401) and not is_failover_status(429) and not is_failover_status(None)


def _sse_reply(text):
    chunk = {'muse_proxy': {'kind': 'reply'}, 'choices': [{'delta': {'content': text}}]}
    return 'data: ' + json.dumps(chunk) + chr(10) + chr(10)


def test_pooled_chat_fails_over_on_5xx(monkeypatch):
    monkeypatch.setenv('MUSE_RETRY_ATTEMPTS', '1')
    calls = []
    def handler(request):
        calls.append(request.url.host)
        if request.url.host == 'g1.example':
            return httpx.Response(502, text='bad gateway')
        return httpx.Response(200, text=_sse_reply('ok from g2'))
    config = MuseConfig(G1.base_url, G1.api_key, min_gap_ms=0, endpoint='g1', endpoints=(G1, G2))
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = PooledMuseProxyClient(config, http=http, sleep=lambda ms: None, probe=lambda endpoint: True)
        result = client.chat([{'role': 'user', 'content': 'hi'}])
    assert result['text'] == 'ok from g2'
    assert result['endpoint'] == 'g2'
    assert calls == ['g1.example', 'g2.example']


def test_pooled_ask_never_moves_bound_session(monkeypatch):
    monkeypatch.setenv('MUSE_RETRY_ATTEMPTS', '1')
    def handler(request):
        return httpx.Response(200, text=_sse_reply('ok'))
    config = MuseConfig(G1.base_url, G1.api_key, min_gap_ms=0, endpoint='g1', endpoints=(G1, G2))
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = PooledMuseProxyClient(config, http=http, sleep=lambda ms: None, probe=lambda endpoint: True)
        assert client.ask('session-1', 'hi') == ['ok']
        client.router.fail('g1')
        with pytest.raises(GatewayError, match='connection moved to g2'):
            client.ask('session-1', 'again')
