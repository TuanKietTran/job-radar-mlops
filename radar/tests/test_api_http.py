'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).
Seeded offline HTTP smoke tests: static pages plus their read APIs.
No network, no browser, no real submissions.
'''
from __future__ import annotations

import sqlite3


def _seed(db_path, rows):
    conn = sqlite3.connect(str(db_path))
    try:
        for row in rows:
            conn.execute(
                'INSERT INTO opportunities (id, source, external_id, title, category, status, fingerprint, discovered_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                row,
            )
        conn.commit()
    finally:
        conn.close()


_TS = '2026-12-07T00:00:00Z'


def _opp(opp_id, title, category='backend', status='new'):
    return (opp_id, 'rss', 'ext-' + opp_id, title, category, status, 'fp-' + opp_id, _TS, _TS)


def test_pages_serve_html(client):
    for path in ('/', '/opportunities.html', '/sources.html', '/settings.html'):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert 'text/html' in resp.headers['content-type']
        assert len(resp.text) > 0


def test_seeded_opportunity_list_and_detail(client, db_path):
    _seed(db_path, [_opp('opp_1', 'Alpha Opp'), _opp('opp_2', 'Beta Opp', 'frontend')])
    resp = client.get('/api/opportunities')
    assert resp.status_code == 200
    body = resp.json()
    assert body['total'] == 2
    assert {item['title'] for item in body['items']} == {'Alpha Opp', 'Beta Opp'}
    detail = client.get('/api/opportunities/opp_1')
    assert detail.status_code == 200
    assert detail.json()['title'] == 'Alpha Opp'
    assert client.get('/api/opportunities/nope').status_code == 404


def test_opportunity_list_filters_by_status_and_category(client, db_path):
    _seed(db_path, [_opp('opp_1', 'Alpha Opp'), _opp('opp_2', 'Beta Opp', 'frontend', 'ignored')])
    by_status = client.get('/api/opportunities', params={'status': 'ignored'})
    assert by_status.json()['total'] == 1
    assert by_status.json()['items'][0]['id'] == 'opp_2'
    by_category = client.get('/api/opportunities', params={'category': 'frontend'})
    assert by_category.json()['total'] == 1
    assert by_category.json()['items'][0]['id'] == 'opp_2'


def test_overview_reflects_seeded_opportunity(client, db_path):
    _seed(db_path, [_opp('opp_1', 'Seeded Opp')])
    resp = client.get('/api/overview')
    assert resp.status_code == 200
    body = resp.json()
    assert body['counts']['opportunities'] == 1
    assert body['opportunities'][0]['title'] == 'Seeded Opp'


def test_health_and_metrics_reflect_seeded_count(client, db_path):
    _seed(db_path, [_opp('opp_1', 'Seeded Opp')])
    health = client.get('/api/health')
    assert health.status_code == 200
    assert health.json()['status'] == 'ok'
    assert 'opportunities' in health.json()['routers_loaded']
    metrics = client.get('/api/metrics')
    assert metrics.status_code == 200
    assert 'radar_opportunities_total 1' in metrics.text


def test_system_read_endpoints_empty_and_unknown_api_404(client):
    assert client.get('/api/notifications').json() == []
    assert client.get('/api/audit').json() == []
    assert client.get('/api/nope').status_code == 404
