'''Tests for model-api: app assembly, health/metrics, overview, analytics, mlops.'''
from __future__ import annotations

import sqlite3


def _seed(db_path, statements):
    conn = sqlite3.connect(str(db_path))
    try:
        for sql, params in statements:
            conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


_OPP = 'INSERT INTO opportunities (id, source, external_id, title, category, status, fingerprint, discovered_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)'


def test_health_and_metrics(client):
    health = client.get('/api/health')
    assert health.status_code == 200
    body = health.json()
    assert body['status'] == 'ok'
    assert body['version'] == '0.1.0'
    assert 'system' in body['routers_loaded']
    assert isinstance(body['routers_missing'], list)
    metrics = client.get('/api/metrics')
    assert metrics.status_code == 200
    assert 'radar_opportunities_total 0' in metrics.text
    assert 'radar_model_traces_total 0' in metrics.text


def test_overview_and_analytics_empty(client):
    overview = client.get('/api/overview')
    assert overview.status_code == 200
    body = overview.json()
    assert body['counts']['opportunities'] == 0
    assert body['opportunities'] == []
    assert body['running_agents'] == []
    assert body['policy_mode'] == 'DISCOVER_ONLY'
    analytics = client.get('/api/analytics')
    assert analytics.status_code == 200
    data = analytics.json()
    assert data['win_rate'] is None
    assert data['opportunities_by_source'] == {}
    assert all(v == 0 for v in data['match_score_histogram'].values())
    mlops = client.get('/api/mlops')
    assert mlops.status_code == 200
    assert mlops.json()['synthetic'] is True
    assert 'not proof of real-world performance' in mlops.json()['note']


def test_overview_with_seeded_data(client, db_path):
    _seed(db_path, [
        (_OPP, ('opp_1', 'rss', 'ext-1', 'Test Opp', 'backend', 'new', 'fp1', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')),
        ('INSERT INTO agents (id, role, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?)', ('agent_1', 'scout', 'running', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')),
        ('INSERT INTO approvals (id, subject_type, subject_id, status, requested_at) VALUES (?, ?, ?, ?, ?)', ('appr_1', 'submission', 'sub_1', 'pending', '2026-12-07T00:00:00Z')),
        ('INSERT INTO challenges (id, submission_id, kind, status, created_at) VALUES (?, ?, ?, ?, ?)', ('ch_1', 'sub_1', 'captcha', 'open', '2026-12-07T00:00:00Z')),
    ])
    body = client.get('/api/overview').json()
    assert body['counts']['opportunities'] == 1
    assert body['opportunities'][0]['title'] == 'Test Opp'
    assert len(body['running_agents']) == 1
    assert len(body['pending_approvals']) == 1
    assert len(body['open_challenges']) == 1
    assert body['policy_mode'] == 'DISCOVER_ONLY'
    assert 'radar_opportunities_total 1' in client.get('/api/metrics').text


def test_notifications_roundtrip(client):
    created = client.post('/api/notifications', json={'kind': 'info', 'title': 'Hello', 'body': 'World'})
    assert created.status_code == 201
    notif_id = created.json()['id']
    assert created.json()['read'] == 0
    listed = client.get('/api/notifications').json()
    assert any(n['id'] == notif_id for n in listed)
    assert client.get('/api/notifications', params={'unread_only': True}).json()
    read = client.post('/api/notifications/' + notif_id + '/read')
    assert read.status_code == 200
    assert read.json()['read'] == 1
    assert client.get('/api/notifications', params={'unread_only': True}).json() == []
    assert client.post('/api/notifications/nope/read').status_code == 404


def test_analytics_with_seeded_data(client, db_path):
    _seed(db_path, [
        (_OPP, ('opp_1', 'rss', 'ext-1', 'Won Opp', 'backend', 'won', 'fp1', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')),
        (_OPP, ('opp_2', 'rss', 'ext-2', 'Lost Opp', 'backend', 'lost', 'fp2', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z')),
        (_OPP, ('opp_3', 'manual', 'ext-3', 'New Opp', 'frontend', 'new', 'fp3', '2026-12-06T00:00:00Z', '2026-12-06T00:00:00Z')),
        ('INSERT INTO matches (opportunity_id, score, result, scored_at) VALUES (?, ?, ?, ?)', ('opp_1', 90, '{}', '2026-12-07T00:00:00Z')),
        ('INSERT INTO matches (opportunity_id, score, result, scored_at) VALUES (?, ?, ?, ?)', ('opp_2', 30, '{}', '2026-12-07T00:00:00Z')),
        ('INSERT INTO model_traces (id, at, provider, model, tokens_in, tokens_out, cost) VALUES (?, ?, ?, ?, ?, ?, ?)', ('tr_1', '2026-12-07T10:00:00Z', 'model', 'model', 10, 4, 0.01)),
    ])
    data = client.get('/api/analytics').json()
    assert data['opportunities_by_source'] == {'rss': 2, 'manual': 1}
    assert data['opportunities_by_category'] == {'backend': 2, 'frontend': 1}
    assert data['opportunities_by_day'] == {'2026-12-06': 1, '2026-12-07': 2}
    assert data['win_rate'] == 0.5
    assert data['wins'] == 1 and data['losses'] == 1
    assert data['match_score_histogram']['80-100'] == 1
    assert data['match_score_histogram']['20-40'] == 1
    assert data['tokens_by_day']['2026-12-07']['tokens'] == 14
    assert data['tokens_by_day']['2026-12-07']['cost'] == 0.01


def test_static_index_served(client):
    resp = client.get('/')
    assert resp.status_code == 200
    assert 'Project Radar' in resp.text or 'radar' in resp.text.lower()
    assert client.get('/api/nope').status_code == 404
