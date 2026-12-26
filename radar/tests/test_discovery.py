'''Discovery suite: opportunities model, normalize, store, api.
Folded from test_opportunities.py (model-opps, FREE in round 1).
Pending sources: test_connectors.py, test_sources.py (authors live).
'''

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.db import connect, get_conn, migrate
from radar.opportunities.api import router
from radar.opportunities.model import CANONICAL_FIELDS, STATUSES, fingerprint
from radar.opportunities.normalize import canonical_url, normalize, parse_budget, parse_date
from radar.opportunities.store import count, expire_stale, get, list_opportunities, set_status, upsert


@pytest.fixture()
def conn():
    connection = connect(':memory:')
    migrate(connection)
    yield connection
    connection.close()


@pytest.fixture()
def api_client(conn):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_conn] = lambda: conn
    return TestClient(app)


def _raw(**overrides):
    raw = {
        'external_id': 'ext-1',
        'title': 'Senior Python Developer',
        'organization': 'Acme Corp',
        'description': 'Build things with Python and SQL.',
        'canonical_url': 'https://Example.com/jobs/1/?utm_source=linkedin&ref=abc',
        'skills': ['Python', 'SQL', 'python'],
        'location': 'Remote',
        'remote': True,
        'budget': '$5k-$10k',
        'deadline': '2026-12-31',
    }
    raw.update(overrides)
    return raw


def test_fingerprint_and_model():
    assert fingerprint('The Senior Python Developer!', 'Acme Corp') == fingerprint('senior python developer', 'acme corp')
    first = fingerprint('Python Developer', 'Acme')
    second = fingerprint('Python Developer', 'Beta')
    assert len(first) == 16
    assert first != second
    assert all(ch in '0123456789abcdef' for ch in first)
    assert set(STATUSES) == {'new', 'shortlisted', 'ignored', 'applied', 'won', 'lost', 'expired'}
    assert len(CANONICAL_FIELDS) == 26
    for field in ('id', 'source', 'fingerprint', 'duplicate_of', 'status', 'raw_evidence'):
        assert field in CANONICAL_FIELDS


def test_canonical_url_budget_and_date_parsing():
    assert canonical_url('https://Example.com/jobs/1/?utm_source=x&fbclid=y&keep=1#top') == 'https://example.com/jobs/1?keep=1'
    assert canonical_url('HTTPS://EXAMPLE.COM/jobs/2/') == 'https://example.com/jobs/2'
    assert canonical_url('') is None
    assert canonical_url(None) is None
    assert parse_budget('$5k-$10k') == (5000.0, 10000.0, 'USD')
    assert parse_budget('5,000 USD') == (5000.0, 5000.0, 'USD')
    assert parse_budget('up to 2000') == (None, 2000.0, None)
    assert parse_budget('from $3000') == (3000.0, None, 'USD')
    assert parse_budget(1500) == (1500.0, 1500.0, None)
    assert parse_budget(None) == (None, None, None)
    assert parse_date('2026-12-01') == '2026-12-01T00:00:00Z'
    assert parse_date('Dec 1, 2026') == '2026-12-01T00:00:00Z'
    assert parse_date('2026-12-01T10:00:00Z') == '2026-12-01T10:00:00Z'
    assert parse_date('not a date') is None
    assert parse_date(None) is None


def test_normalize_happy_path():
    opp = normalize(_raw(description='<p>Build <b>things</b></p>   with Python.'), 'manual')
    assert opp['description'] == 'Build things with Python.'
    assert opp['skills'] == ['python', 'sql']
    assert opp['canonical_url'] == 'https://example.com/jobs/1'
    assert opp['budget_min'] == 5000.0
    assert opp['budget_max'] == 10000.0
    assert opp['currency'] == 'USD'
    assert opp['remote'] is True
    assert opp['status'] == 'new'
    assert opp['id'].startswith('opp_')
    assert opp['fingerprint'] == fingerprint('Senior Python Developer', 'Acme Corp')
    assert opp['raw_evidence']['external_id'] == 'ext-1'
    assert 0 < opp['extraction_confidence'] <= 1


def test_normalize_sparse_and_rejects():
    opp = normalize({'external_id': 'x', 'title': 'Gig'}, 'manual')
    assert opp['organization'] == ''
    assert opp['extraction_confidence'] < 0.5
    assert opp['external_id'] == 'x'
    assert opp['deadline'] is None
    with pytest.raises(TypeError):
        normalize('nope', 'manual')


def test_upsert_round_trip_reimport_and_status_preserved(conn):
    opp_id, created = upsert(conn, normalize(_raw(), 'manual'))
    assert created is True
    stored = get(conn, opp_id)
    assert stored is not None
    assert stored['title'] == 'Senior Python Developer'
    assert stored['skills'] == ['python', 'sql']
    assert stored['remote'] is True
    assert stored['status'] == 'new'
    assert stored['duplicate_of'] is None
    first = get(conn, opp_id)
    same_id, created_again = upsert(conn, normalize(_raw(title='Senior Python Developer II'), 'manual'))
    assert same_id == opp_id
    assert created_again is False
    assert get(conn, opp_id)['title'] == 'Senior Python Developer II'
    assert get(conn, opp_id)['discovered_at'] == first['discovered_at']
    assert get(conn, opp_id)['updated_at'] >= first['updated_at']
    assert set_status(conn, opp_id, 'shortlisted') is True
    upsert(conn, normalize(_raw(), 'manual'))
    assert get(conn, opp_id)['status'] == 'shortlisted'
    with pytest.raises(ValueError):
        upsert(conn, {'external_id': 'x'})


def test_dedupe_cross_source(conn):
    first_id, _ = upsert(conn, normalize(_raw(), 'board-a'))
    second_id, created = upsert(conn, normalize(_raw(external_id='ext-9'), 'board-b'))
    assert created is True
    assert second_id != first_id
    assert get(conn, second_id)['duplicate_of'] == first_id
    third = normalize(_raw(external_id='ext-10', canonical_url='https://other.example/jobs/9'), 'board-b')
    third_id, created = upsert(conn, third)
    assert created is True
    assert get(conn, third_id)['duplicate_of'] == first_id
    same_id, created = upsert(conn, normalize(_raw(external_id='ext-9'), 'board-a'))
    assert created is False
    assert same_id == first_id
    assert len(list_opportunities(conn)) == 1
    assert len(list_opportunities(conn, include_duplicates=True)) == 3
    assert count(conn) == 1
    assert count(conn, include_duplicates=True) == 3


def test_list_filters_search_status_and_expiry(conn):
    opp_id, _ = upsert(conn, normalize(_raw(), 'manual'))
    upsert(conn, normalize(_raw(external_id='ext-2', title='Go Backend Engineer', organization='Beta', description='Build services in Go.', canonical_url='https://example.com/jobs/2', skills=['Go'], category='backend'), 'manual'))
    assert len(list_opportunities(conn, q='python')) == 1
    assert len(list_opportunities(conn, q='beta')) == 1
    assert len(list_opportunities(conn, q='go')) == 1
    assert len(list_opportunities(conn, category='backend')) == 1
    assert len(list_opportunities(conn, status='shortlisted')) == 0
    assert len(list_opportunities(conn, limit=1, offset=1)) == 1
    assert set_status(conn, opp_id, 'applied') is True
    assert get(conn, opp_id)['status'] == 'applied'
    assert set_status(conn, 'opp_missing', 'applied') is False
    with pytest.raises(ValueError):
        set_status(conn, opp_id, 'nope')
    assert get(conn, 'opp_missing') is None
    with pytest.raises(ValueError):
        list_opportunities(conn, status='nope')
    past_id, _ = upsert(conn, normalize(_raw(external_id='ext-3', title='Past Job', organization='Gamma', canonical_url='https://example.com/jobs/3', deadline='2020-01-01'), 'manual'))
    future_id, _ = upsert(conn, normalize(_raw(external_id='ext-4', title='Future Job', organization='Delta', canonical_url='https://example.com/jobs/4', deadline='2999-01-01'), 'manual'))
    applied_id, _ = upsert(conn, normalize(_raw(external_id='ext-5', title='Applied Job', organization='Epsilon', canonical_url='https://example.com/jobs/5', deadline='2020-01-01'), 'manual'))
    set_status(conn, applied_id, 'applied')
    assert expire_stale(conn) == 1
    assert get(conn, past_id)['status'] == 'expired'
    assert get(conn, future_id)['status'] == 'new'
    assert get(conn, applied_id)['status'] == 'applied'


def test_api_list_get_filters_status_and_import_idempotent(api_client, conn):
    opp_id, _ = upsert(conn, normalize(_raw(), 'manual'))
    response = api_client.get('/api/opportunities')
    assert response.status_code == 200
    assert response.json()['total'] == 1
    assert response.json()['items'][0]['id'] == opp_id
    assert api_client.get('/api/opportunities/' + opp_id).status_code == 200
    assert api_client.get('/api/opportunities/opp_missing').status_code == 404
    assert api_client.get('/api/opportunities', params={'q': 'python'}).json()['total'] == 1
    assert api_client.get('/api/opportunities', params={'q': 'zzz'}).json()['total'] == 0
    assert api_client.get('/api/opportunities', params={'status': 'nope'}).status_code == 422
    response = api_client.post('/api/opportunities/' + opp_id + '/status', json={'status': 'shortlisted'})
    assert response.status_code == 200
    assert response.json()['status'] == 'shortlisted'
    assert api_client.post('/api/opportunities/' + opp_id + '/status', json={'status': 'nope'}).status_code == 422
    assert api_client.post('/api/opportunities/opp_missing/status', json={'status': 'applied'}).status_code == 404
    payload = _raw(external_id='ext-99', title='Go Backend Engineer', organization='Beta', canonical_url='https://example.com/jobs/99')
    payload['source'] = 'manual'
    first = api_client.post('/api/opportunities/import', json=payload)
    assert first.status_code == 200
    assert first.json()['created'] is True
    second = api_client.post('/api/opportunities/import', json=payload)
    assert second.json()['created'] is False
    assert second.json()['id'] == first.json()['id']
