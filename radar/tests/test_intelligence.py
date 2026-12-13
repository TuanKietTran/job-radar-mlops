'''Tests for radar intelligence: profile folded from test_profile.py. Matching folded later when model-match is free.'''
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.db import get_conn
from radar.profile.api import router
from radar.profile.store import (
    add_portfolio_item,
    facts,
    get_profile,
    import_profile,
    list_portfolio,
    set_portfolio_verified,
    upsert_profile,
)

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / 'demo' / 'profile.example.json'

SAMPLE = {
    'name': 'Test Person',
    'skills': [{'name': 'Python', 'level': 4, 'years': 5}],
    'experience': [{'title': 'Developer', 'org': 'Acme', 'start': '2020', 'end': '2023'}],
    'links': ['https://example.com/test'],
    'availability_hours_per_week': 20,
    'rate_min': 50,
    'rate_currency': 'USD',
}


@pytest.fixture
def api_client(conn):
    app = FastAPI()
    app.include_router(router)

    def _override():
        yield conn

    app.dependency_overrides[get_conn] = _override
    return TestClient(app, raise_server_exceptions=False)


def test_profile_upsert_get_and_validation(conn):
    assert get_profile(conn) is None
    assert facts(conn) == []
    profile = upsert_profile(conn, SAMPLE)
    assert profile['id'] == 'me'
    assert profile['name'] == 'Test Person'
    assert profile['skills'][0]['name'] == 'Python'
    assert profile['updated_at']
    assert get_profile(conn) == profile
    upsert_profile(conn, {**SAMPLE, 'favourite_colour': 'blue'})
    assert get_profile(conn)['favourite_colour'] == 'blue'
    assert all('blue' not in fact['text'] for fact in facts(conn))
    with pytest.raises(ValueError):
        upsert_profile(conn, {'skills': [{'name': 'Python', 'level': 6}]})
    with pytest.raises(ValueError):
        upsert_profile(conn, {'skills': [{'name': 'Python', 'level': 0}]})
    with pytest.raises(ValueError):
        upsert_profile(conn, {'skills': [{'name': 'Python', 'level': 3, 'years': -1}]})
    with pytest.raises(ValueError):
        upsert_profile(conn, {'availability_hours_per_week': -5})


def test_profile_facts_and_verified_portfolio(conn):
    upsert_profile(conn, SAMPLE)
    by_id = {fact['id']: fact for fact in facts(conn)}
    assert by_id['skill:python']['kind'] == 'skill'
    assert 'level 4' in by_id['skill:python']['text'] and '5 years' in by_id['skill:python']['text']
    assert by_id['exp:0']['kind'] == 'experience'
    assert 'Developer at Acme' in by_id['exp:0']['text']
    assert by_id['link:0']['kind'] == 'link'
    assert by_id['availability']['text'] == 'Availability: 20 hours per week; rate from 50 USD'
    item = add_portfolio_item(conn, {'title': 'Dash', 'summary': 'A dashboard', 'technologies': ['Python'], 'verified': True})
    assert item['title'] == 'Dash' and item['verified'] is True
    assert item['technologies'] == ['Python']
    assert [row['id'] for row in list_portfolio(conn)] == [item['id']]
    with pytest.raises(ValueError):
        add_portfolio_item(conn, {'summary': 'no title'})
    assert set_portfolio_verified(conn, 'portfolio_missing', True) is None
    verified = add_portfolio_item(conn, {'title': 'Real', 'verified': True})
    add_portfolio_item(conn, {'title': 'Unproven', 'verified': False})
    by_id = {fact['id']: fact for fact in facts(conn)}
    assert ('portfolio:' + verified['id']) in by_id
    assert by_id['portfolio:' + verified['id']]['kind'] == 'portfolio'
    assert all('Unproven' not in fact['text'] for fact in facts(conn))
    later = add_portfolio_item(conn, {'title': 'Later', 'verified': False})
    assert not any(fact['id'] == 'portfolio:' + later['id'] for fact in facts(conn))
    set_portfolio_verified(conn, later['id'], True)
    assert any(fact['id'] == 'portfolio:' + later['id'] for fact in facts(conn))


def test_profile_api_and_import(conn, api_client):
    assert EXAMPLE_PATH.exists()
    result = import_profile(conn, EXAMPLE_PATH)
    assert result['profile']['name'] == 'Example Engineer'
    assert result['profile']['example'] is True
    assert len(result['portfolio']) == 2
    texts = [fact['text'] for fact in facts(conn)]
    assert any('Example Dashboard' in text for text in texts)
    assert all('Unverified Example Project' not in text for text in texts)
    assert api_client.get('/api/profile').status_code == 200
    response = api_client.put('/api/profile', json=SAMPLE)
    assert response.status_code == 200
    assert response.json()['name'] == 'Test Person'
    assert api_client.get('/api/profile').json()['id'] == 'me'
    assert api_client.put('/api/profile', json={'skills': [{'name': 'Python', 'level': 9}]}).status_code == 400
    created = api_client.post('/api/profile/portfolio', json={'title': 'Zeta', 'verified': False})
    assert created.status_code == 201
    item_id = created.json()['id']
    before = api_client.get('/api/profile/facts').json()['facts']
    assert all('Zeta' not in fact['text'] for fact in before)
    patched = api_client.patch('/api/profile/portfolio/' + item_id, json={'verified': True})
    assert patched.status_code == 200 and patched.json()['verified'] is True
    assert any('Zeta' in fact['text'] for fact in api_client.get('/api/profile/facts').json()['facts'])
    assert api_client.patch('/api/profile/portfolio/portfolio_missing', json={'verified': True}).status_code == 404
    body = json.loads(EXAMPLE_PATH.read_text(encoding='utf-8'))
    response = api_client.post('/api/profile/import', json=body)
    assert response.status_code == 200
    assert response.json()['profile']['name'] == 'Example Engineer'
    assert len(response.json()['portfolio']) == 2
