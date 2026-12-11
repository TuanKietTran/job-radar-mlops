'''Tests for the autonomy policy engine (radar/policy).'''
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from radar.db import connect, new_id, now
from radar.policy import engine


def _ts(days_ago: int = 0) -> str:
    moment = datetime.fromisoformat(now().replace('Z', '+00:00')) - timedelta(days=days_ago)
    return moment.isoformat().replace('+00:00', 'Z')


def _autonomous(conn, **config):
    engine.set_mode(conn, 'AUTONOMOUS', owner_confirmed=True)
    if config:
        engine.update_policy(conn, **config)
    return engine.get_policy(conn)


def _good_ctx(**overrides):
    ctx = {
        'score': 85,
        'platform': 'upwork',
        'category': 'web',
        'budget_min': 500,
        'currency': 'USD',
        'location': 'Remote',
    }
    ctx.update(overrides)
    return ctx


def _good_config(**overrides):
    config = {
        'approved_platforms': ['upwork'],
        'categories': ['web'],
        'currencies': ['USD'],
        'allowed_locations': ['Remote'],
        'budget_min': 100,
        'require_approval_for': [],
    }
    config.update(overrides)
    return config


def _add_submission(conn, days_ago: int = 0, status: str = 'submitted'):
    stamp = _ts(days_ago)
    conn.execute(
        'INSERT INTO submissions'
        ' (id, opportunity_id, adapter, idempotency_key, status, created_at, updated_at)'
        ' VALUES (?, ?, ?, ?, ?, ?, ?)',
        (new_id('sub'), 'opp_test', 'mock', new_id('key'), status, stamp, stamp),
    )
    conn.commit()


@pytest.fixture
def api_client(conn):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from radar.db import get_conn
    from radar.policy.api import router

    app = FastAPI()
    app.include_router(router)

    def _override():
        yield conn

    app.dependency_overrides[get_conn] = _override
    return TestClient(app)


def test_default_policy_is_discover_only(conn):
    policy = engine.get_policy(conn)
    assert policy['mode'] == 'DISCOVER_ONLY'
    assert policy['owner_confirmed'] is False
    assert policy['config']['min_match_score'] == 70
    assert policy['config']['daily_submission_limit'] == 3
    assert policy['config']['weekly_submission_limit'] == 10
    assert policy['config']['require_approval_for'] == ['submit']


def test_set_mode_assisted(conn):
    policy = engine.set_mode(conn, 'ASSISTED')
    assert policy['mode'] == 'ASSISTED'


def test_autonomous_requires_owner_confirmation(conn):
    with pytest.raises(ValueError, match='owner_confirmed'):
        engine.set_mode(conn, 'AUTONOMOUS')
    with pytest.raises(ValueError, match='owner_confirmed'):
        engine.set_mode(conn, 'AUTONOMOUS', owner_confirmed=False)
    assert engine.get_policy(conn)['mode'] == 'DISCOVER_ONLY'


def test_autonomous_with_confirmation(conn):
    policy = engine.set_mode(conn, 'AUTONOMOUS', owner_confirmed=True)
    assert policy['mode'] == 'AUTONOMOUS'
    assert policy['owner_confirmed'] is True


def test_invalid_mode_raises(conn):
    with pytest.raises(ValueError, match='Unknown policy mode'):
        engine.set_mode(conn, 'GOD_MODE')


def test_update_policy_merges_config(conn):
    policy = engine.update_policy(conn, min_match_score=80, approved_platforms=['upwork'])
    assert policy['config']['min_match_score'] == 80
    assert policy['config']['approved_platforms'] == ['upwork']
    assert policy['config']['daily_submission_limit'] == 3
    policy = engine.update_policy(conn, config={'currencies': ['USD', 'EUR']})
    assert policy['config']['currencies'] == ['USD', 'EUR']
    assert policy['config']['min_match_score'] == 80


def test_update_policy_unknown_field_raises(conn):
    with pytest.raises(ValueError, match='Unknown policy field'):
        engine.update_policy(conn, not_a_real_key=1)
    with pytest.raises(ValueError, match='min_match_score'):
        engine.update_policy(conn, min_match_score=101)


def test_pause_all_denies_and_resume_allows(conn):
    assert engine.decide(conn, 'discover')['decision'] == 'allow'
    engine.pause(conn, 'all', reason='maintenance')
    assert engine.is_paused(conn, 'all') is True
    result = engine.decide(conn, 'discover')
    assert result['decision'] == 'deny'
    assert 'paused' in result['reasons'][0].lower()
    engine.resume(conn, 'all')
    assert engine.is_paused(conn, 'all') is False
    assert engine.decide(conn, 'discover')['decision'] == 'allow'


def test_pause_specific_workflow_only(conn):
    _autonomous(conn)
    engine.pause(conn, 'wf_1')
    assert engine.is_paused(conn, 'wf_1') is True
    assert engine.is_paused(conn, 'wf_2') is False
    assert engine.decide(conn, 'discover', {'workflow_id': 'wf_1'})['decision'] == 'deny'
    assert engine.decide(conn, 'discover', {'workflow_id': 'wf_2'})['decision'] == 'allow'
    assert engine.decide(conn, 'discover')['decision'] == 'allow'


def test_discover_only_decisions(conn):
    assert engine.decide(conn, 'discover')['decision'] == 'allow'
    assert engine.decide(conn, 'draft_proposal')['decision'] == 'deny'
    assert engine.decide(conn, 'submit', _good_ctx())['decision'] == 'deny'
    assert engine.decide(conn, 'external_message')['decision'] == 'deny'


def test_assisted_decisions(conn):
    engine.set_mode(conn, 'ASSISTED')
    assert engine.decide(conn, 'discover')['decision'] == 'allow'
    assert engine.decide(conn, 'draft_proposal')['decision'] == 'allow'
    result = engine.decide(conn, 'submit', _good_ctx())
    assert result['decision'] == 'needs_approval'


def test_autonomous_submit_allowed_when_all_checks_pass(conn):
    _autonomous(conn, **_good_config(require_approval_for=[]))
    result = engine.decide(conn, 'submit', _good_ctx())
    assert result['decision'] == 'allow'
    assert result['reasons']


def test_autonomous_submit_needs_approval_by_default(conn):
    _autonomous(conn, **_good_config(require_approval_for=['submit']))
    result = engine.decide(conn, 'submit', _good_ctx())
    assert result['decision'] == 'needs_approval'
    assert 'require_approval_for' in result['reasons'][0]


def test_autonomous_submit_denies_low_score(conn):
    _autonomous(conn, **_good_config())
    result = engine.decide(conn, 'submit', _good_ctx(score=69))
    assert result['decision'] == 'deny'
    assert '69' in result['reasons'][0]


def test_autonomous_submit_needs_approval_without_score(conn):
    _autonomous(conn, **_good_config())
    ctx = _good_ctx()
    del ctx['score']
    assert engine.decide(conn, 'submit', ctx)['decision'] == 'needs_approval'


def test_autonomous_submit_needs_approval_unapproved_platform(conn):
    _autonomous(conn, **_good_config())
    result = engine.decide(conn, 'submit', _good_ctx(platform='fiverr'))
    assert result['decision'] == 'needs_approval'
    assert 'fiverr' in result['reasons'][0]


def test_autonomous_submit_needs_approval_excluded_category(conn):
    _autonomous(conn, **_good_config(excluded_categories=['crypto']))
    result = engine.decide(conn, 'submit', _good_ctx(category='crypto'))
    assert result['decision'] == 'needs_approval'


def test_autonomous_submit_needs_approval_budget_below_min(conn):
    _autonomous(conn, **_good_config())
    result = engine.decide(conn, 'submit', _good_ctx(budget_min=50))
    assert result['decision'] == 'needs_approval'
    assert '50' in result['reasons'][0]


def test_autonomous_submit_needs_approval_daily_quota(conn):
    _autonomous(conn, **_good_config())
    for _ in range(3):
        _add_submission(conn)
    result = engine.decide(conn, 'submit', _good_ctx())
    assert result['decision'] == 'needs_approval'
    assert 'Daily' in result['reasons'][0]


def test_autonomous_submit_needs_approval_weekly_quota(conn):
    _autonomous(conn, **_good_config(daily_submission_limit=100))
    for day in range(1, 7):
        _add_submission(conn, days_ago=day)
        _add_submission(conn, days_ago=day)
    assert engine.decide(conn, 'submit', _good_ctx())['decision'] == 'needs_approval'


def test_autonomous_submit_needs_approval_legally_binding(conn):
    _autonomous(conn, **_good_config())
    result = engine.decide(conn, 'submit', _good_ctx(legally_binding=True))
    assert result['decision'] == 'needs_approval'
    assert 'legally binding' in result['reasons'][0].lower()


def test_decide_tolerates_missing_submissions_table():
    raw = connect(':memory:')
    sql = Path(__file__).resolve().parents[1] / 'migrations' / '0010_policy.sql'
    raw.executescript(sql.read_text(encoding='utf-8'))
    _autonomous(raw, **_good_config())
    assert engine.decide(raw, 'submit', _good_ctx())['decision'] == 'allow'
    raw.close()


def test_unknown_action_denied(conn):
    result = engine.decide(conn, 'launch_missiles')
    assert result['decision'] == 'deny'


def test_api_get_put_mode_pause_resume_decide(api_client):
    response = api_client.get('/api/policy')
    assert response.status_code == 200
    assert response.json()['mode'] == 'DISCOVER_ONLY'
    response = api_client.put('/api/policy', json={'min_match_score': 60})
    assert response.status_code == 200
    assert response.json()['config']['min_match_score'] == 60
    response = api_client.post('/api/policy/mode', json={'mode': 'AUTONOMOUS'})
    assert response.status_code == 400
    response = api_client.post('/api/policy/mode', json={'mode': 'AUTONOMOUS', 'owner_confirmed': True})
    assert response.status_code == 200
    assert response.json()['mode'] == 'AUTONOMOUS'
    response = api_client.post('/api/policy/pause', json={'scope': 'all', 'reason': 'test'})
    assert response.status_code == 200
    assert response.json()['paused'] is True
    response = api_client.post('/api/policy/decide', json={'action': 'discover'})
    assert response.json()['decision'] == 'deny'
    response = api_client.post('/api/policy/resume', json={'scope': 'all'})
    assert response.json()['paused'] is False
    response = api_client.post('/api/policy/decide', json={'action': 'discover'})
    assert response.json()['decision'] == 'allow'


def test_api_decide_missing_action_400(api_client):
    response = api_client.post('/api/policy/decide', json={})
    assert response.status_code == 400
