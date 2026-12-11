'''Tests for radar.workflows: engine resume/wait/cancel/pause, pipeline, API.'''
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.db import get_conn
from radar.workflows import engine, pipeline
from radar.workflows.api import router


def _three_step_kind(name, calls):
    def s1(conn, state):
        calls['s1'] = calls.get('s1', 0) + 1
        return {'a': 1}

    def s2(conn, state):
        calls['s2'] = calls.get('s2', 0) + 1
        return {'b': state.get('a', 0) + 1}

    def s3(conn, state):
        calls['s3'] = calls.get('s3', 0) + 1
        return {'c': state.get('b', 0) + 1}

    engine.define(name, [('one', s1), ('two', s2), ('three', s3)])


def test_engine_run_get_list_and_unknown_kind(conn):
    calls: dict = {}
    _three_step_kind('t_run', calls)
    wid = engine.start(conn, 't_run', {'seed': 7})
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'done'
    assert result['state'] == {'seed': 7, 'a': 1, 'b': 2, 'c': 3}
    assert [s['status'] for s in result['steps']] == ['done', 'done', 'done']
    assert calls == {'s1': 1, 's2': 1, 's3': 1}
    calls2: dict = {}
    _three_step_kind('t_list', calls2)
    w1 = engine.start(conn, 't_list', {'n': 1})
    w2 = engine.start(conn, 't_list', {'n': 2})
    got = engine.get(conn, w1)
    assert got is not None and got['input'] == {'n': 1} and len(got['steps']) == 3
    assert engine.get(conn, 'wf_missing') is None
    listed = engine.list_workflows(conn, kind='t_list')
    assert {w['id'] for w in listed} == {w1, w2}
    assert engine.list_workflows(conn, status='cancelled') == []
    with pytest.raises(ValueError, match='unknown workflow kind'):
        engine.start(conn, 'no_such_kind')


def test_resume_after_crash_and_retry_backoff(conn):
    calls: dict = {}
    failing = [True]

    def s1(conn, state):
        calls['s1'] = calls.get('s1', 0) + 1
        return {'a': 1}

    def s2(conn, state):
        calls['s2'] = calls.get('s2', 0) + 1
        if failing[0]:
            raise RuntimeError('boom')
        return {'b': 2}

    def s3(conn, state):
        calls['s3'] = calls.get('s3', 0) + 1
        return {'c': 3}

    engine.define('t_crash', [('one', s1), ('two', s2), ('three', s3)])
    wid = engine.start(conn, 't_crash')
    result = engine.run(conn, wid, retries=0, sleep_fn=lambda d: None)
    assert result['status'] == 'failed'
    assert result['error'] == 'boom'
    assert result['steps'][1]['status'] == 'failed'
    failing[0] = False
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'done'
    assert result['state'] == {'a': 1, 'b': 2, 'c': 3}
    assert calls['s1'] == 1
    assert calls['s2'] == 2
    attempts = [0]
    delays: list = []

    def flaky(conn, state):
        attempts[0] += 1
        if attempts[0] < 3:
            raise RuntimeError('transient')
        return {'ok': True}

    engine.define('t_retry', [('flaky', flaky)])
    wid = engine.start(conn, 't_retry')
    result = engine.run(conn, wid, retries=2, sleep_fn=delays.append)
    assert result['status'] == 'done'
    assert attempts[0] == 3
    assert delays == [0.5, 1.0]
    assert result['steps'][0]['attempts'] == 3


def test_human_wait_pause_and_cancel(conn):
    def s1(conn, state):
        return {'a': 1}

    def s2(conn, state):
        if state.get('approved') is True:
            return {'approved': True}
        return {'__wait__': 'human'}

    def s3(conn, state):
        return {'c': 3}

    engine.define('t_wait', [('one', s1), ('two', s2), ('three', s3)])
    wid = engine.start(conn, 't_wait')
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'waiting_human'
    assert result['steps'][2]['status'] == 'pending'
    resumed = engine.resume(conn, wid, state_update={'approved': True})
    assert resumed is not None and resumed['status'] == 'pending'
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'done'
    assert result['state']['c'] == 3
    calls: dict = {}
    _three_step_kind('t_pause', calls)
    wid = engine.start(conn, 't_pause')
    result = engine.pause(conn, wid)
    assert result is not None and result['status'] == 'paused'
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'paused'
    assert calls == {}
    engine.resume(conn, wid)
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'done'
    calls = {}
    _three_step_kind('t_cancel', calls)
    wid = engine.start(conn, 't_cancel')
    result = engine.cancel(conn, wid)
    assert result is not None and result['status'] == 'cancelled'
    assert all(s['status'] == 'cancelled' for s in result['steps'])
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'cancelled'
    assert calls == {}


def test_acquire_pipeline_with_monkeypatched_steps(conn, monkeypatch):
    assert 'acquire' in engine.kinds()
    monkeypatch.setattr(pipeline, 'discover_step', lambda c, s: {'discovered': {'seen': 2, 'created': 1, 'duplicates': 1, 'errors': []}})
    monkeypatch.setattr(pipeline, 'match_step', lambda c, s: {'matches': [{'opportunity_id': 'opp_1', 'score': 90}], 'top_match': {'opportunity_id': 'opp_1', 'score': 90}})
    monkeypatch.setattr(pipeline, 'select_step', lambda c, s: {'selected_opportunity_id': 'opp_1', 'selected_score': 90})
    monkeypatch.setattr(pipeline, 'decide_step', lambda c, s: {'policy_decision': {'decision': 'allow', 'reasons': []}})
    monkeypatch.setattr(pipeline, 'draft_step', lambda c, s: {'proposal_id': 'prop_1', 'proposal': {'id': 'prop_1'}})
    monkeypatch.setattr(pipeline, 'request_submission_step', lambda c, s: {'submission_id': 'sub_1', 'submission': {'id': 'sub_1', 'status': 'awaiting_approval'}})
    monkeypatch.setattr(pipeline, 'wait_for_approval_step', lambda c, s: {'approved': True})
    monkeypatch.setattr(pipeline, 'execute_step', lambda c, s: {'execution': {'status': 'submitted'}})
    wid = engine.start(conn, 'acquire', {'adapter': 'mock'})
    result = engine.run(conn, wid, sleep_fn=lambda d: None)
    assert result['status'] == 'done'
    assert result['state']['proposal_id'] == 'prop_1'
    assert result['state']['submission_id'] == 'sub_1'
    assert result['state']['tracked'] is True


def _api_client(conn):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_conn] = lambda: conn
    return TestClient(app)


def test_api_workflows(conn):
    calls: dict = {}
    _three_step_kind('t_api', calls)
    client = _api_client(conn)
    resp = client.post('/api/workflows', json={'kind': 't_api', 'input': {'seed': 1}})
    assert resp.status_code == 201
    wid = resp.json()['id']
    resp = client.post(f'/api/workflows/{wid}/run')
    assert resp.status_code == 200
    assert resp.json()['status'] == 'done'
    assert resp.json()['state'] == {'seed': 1, 'a': 1, 'b': 2, 'c': 3}
    resp = client.get(f'/api/workflows/{wid}')
    assert resp.status_code == 200 and resp.json()['id'] == wid
    resp = client.get('/api/workflows', params={'kind': 't_api'})
    assert resp.status_code == 200 and len(resp.json()) == 1
    resp = client.post('/api/workflows', json={'kind': 'nope'})
    assert resp.status_code == 400
    resp = client.get('/api/workflows/wf_missing')
    assert resp.status_code == 404
    calls = {}
    _three_step_kind('t_api2', calls)
    wid = client.post('/api/workflows', json={'kind': 't_api2'}).json()['id']
    assert client.post(f'/api/workflows/{wid}/pause').json()['status'] == 'paused'
    resp = client.post(f'/api/workflows/{wid}/resume', json={'state_update': {'extra': 5}})
    assert resp.json()['status'] == 'pending' and resp.json()['state']['extra'] == 5
    assert client.post(f'/api/workflows/{wid}/cancel').json()['status'] == 'cancelled'
    assert client.post('/api/workflows/wf_missing/cancel').status_code == 404
