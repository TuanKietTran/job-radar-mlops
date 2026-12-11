'''Tests for radar.matching: text, scorer, store, api.'''
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar.db import dumps
from radar.matching.api import get_conn as matches_get_conn
from radar.matching.api import router as matches_router
from radar.matching.scorer import score
from radar.matching import store as match_store
from radar.matching.text import cosine, hash_vector, similarity, tokenize
from radar.profile.store import upsert_profile

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)


def _profile(**overrides):
    profile = {
        'headline': 'Python FastAPI backend developer',
        'summary': 'Python FastAPI backend developer building APIs',
        'skills': [
            {'name': 'python', 'level': 5, 'years': 6},
            {'name': 'fastapi', 'level': 4, 'years': 3},
        ],
        'experience': [{'title': 'Backend developer', 'summary': 'Python APIs', 'years': 6}],
        'rate_min': 50,
        'availability_hours_per_week': 40,
        'locations': ['Ho Chi Minh City'],
        'excluded_categories': [],
    }
    profile.update(overrides)
    return profile


def _opp(**overrides):
    opp = {
        'title': 'Python FastAPI backend gig',
        'description': 'Build Python FastAPI backend API',
        'category': 'backend',
        'skills': ['python', 'fastapi'],
        'requirements': ['Build API', 'Write tests'],
        'deliverables': ['API service'],
        'budget_min': 60,
        'budget_max': 100,
        'deadline': '2027-06-01T00:00:00+00:00',
        'location': 'Ho Chi Minh City',
        'remote': False,
        'status': 'new',
        'organization': 'Acme',
    }
    opp.update(overrides)
    return opp


def _seed_profile(conn, **overrides):
    return upsert_profile(conn, _profile(**overrides))


def _seed_opp(conn, opp_id, **overrides):
    opp = _opp(**overrides)
    conn.execute(
        'INSERT INTO opportunities (id, source, external_id, title, description, organization, budget_min, budget_max, requirements, deliverables, skills, deadline, location, remote, category, discovered_at, fingerprint, duplicate_of, status, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (
            opp_id, 'test', opp_id, opp['title'], opp['description'], opp['organization'],
            opp.get('budget_min'), opp.get('budget_max'), dumps(opp.get('requirements') or []),
            dumps(opp.get('deliverables') or []), dumps(opp.get('skills') or []),
            opp.get('deadline'), opp.get('location'), 1 if opp.get('remote') else 0,
            opp.get('category'), '2026-12-07T00:00:00+00:00', 'fp-' + opp_id,
            opp.get('duplicate_of'), opp.get('status', 'new'), '2026-12-07T00:00:00+00:00',
        ),
    )
    conn.commit()
    return opp


def _client(conn):
    app = FastAPI()
    app.include_router(matches_router)
    app.dependency_overrides[matches_get_conn] = lambda: conn
    return TestClient(app)


def test_tokenize_removes_stopwords():
    tokens = tokenize('Python and the FastAPI backend')
    assert 'python' in tokens
    assert 'fastapi' in tokens
    assert 'and' not in tokens
    assert 'the' not in tokens


def test_similarity_identical_is_one():
    assert similarity('python fastapi backend', 'python fastapi backend') == pytest.approx(1.0)


def test_similarity_empty_is_zero():
    assert similarity('', 'python fastapi') == 0.0
    assert similarity('python fastapi', '') == 0.0


def test_similarity_unrelated_is_low():
    assert similarity('python fastapi backend', 'cooking recipes baking') < 0.3


def test_hash_vector_cosine_self_is_one():
    vec = hash_vector('python fastapi backend')
    assert len(vec) == 256
    assert cosine(vec, vec) == pytest.approx(1.0)


def test_score_perfect_match_is_high():
    result = score(_opp(), _profile(), now=NOW)
    assert result['score'] > 70
    assert result['components']['skills'] == pytest.approx(0.9)
    assert result['components']['budget'] == 1.0
    assert result['components']['deadline'] == 1.0
    assert result['hard_fail'] == []


def test_score_no_required_skills_is_neutral():
    result = score(_opp(skills=[]), _profile(), now=NOW)
    assert result['components']['skills'] == 0.5


def test_hard_fail_excluded_category():
    result = score(_opp(category='gambling'), _profile(excluded_categories=['gambling']), now=NOW)
    assert result['score'] == 0.0
    assert result['hard_fail']
    assert result['explanation'][0].startswith('Hard fail:')


def test_hard_fail_location_not_allowed():
    result = score(_opp(location='Hanoi'), _profile(), now=NOW)
    assert result['score'] == 0.0
    assert result['hard_fail']


def test_remote_opp_bypasses_location_check():
    result = score(_opp(location='Hanoi', remote=True), _profile(), now=NOW)
    assert result['score'] > 0
    assert result['hard_fail'] == []


def test_hard_fail_deadline_passed():
    result = score(_opp(deadline='2026-01-01T00:00:00+00:00'), _profile(), now=NOW)
    assert result['score'] == 0.0
    assert result['hard_fail']


def test_unknown_budget_is_neutral_and_lowers_confidence():
    known = score(_opp(), _profile(), history=[], now=NOW)
    unknown = score(_opp(budget_min=None, budget_max=None), _profile(), history=[], now=NOW)
    assert unknown['components']['budget'] == 0.5
    assert unknown['confidence'] < known['confidence']


def test_deadline_soon_is_low():
    result = score(_opp(deadline='2026-12-08T00:00:00+00:00'), _profile(), now=NOW)
    assert result['components']['deadline'] == 0.2


def test_history_win_rate():
    history = [
        {'category': 'backend', 'status': 'won'},
        {'category': 'backend', 'status': 'won'},
        {'category': 'backend', 'status': 'lost'},
    ]
    result = score(_opp(), _profile(), history=history, now=NOW)
    assert result['components']['history'] == pytest.approx(2 / 3, abs=0.001)


def test_weights_override_skills_only():
    weights = {'skills': 1.0, 'semantic': 0.0, 'experience': 0.0, 'budget': 0.0, 'deadline': 0.0, 'complexity': 0.0, 'history': 0.0}
    result = score(_opp(), _profile(), weights=weights, now=NOW)
    assert result['score'] == pytest.approx(result['components']['skills'] * 100)


def test_explanation_covers_each_component():
    result = score(_opp(), _profile(), now=NOW)
    text = ' '.join(result['explanation'])
    assert len(result['explanation']) >= 7
    assert 'Skills:' in text
    assert 'Semantic:' in text
    assert 'Budget:' in text
    assert 'Deadline:' in text
    assert 'Complexity:' in text
    assert 'History:' in text


def test_save_and_get_match_roundtrip(conn):
    result = score(_opp(), _profile(), now=NOW)
    saved = match_store.save_match(conn, 'opp1', result)
    assert saved['opportunity_id'] == 'opp1'
    assert saved['score'] == result['score']
    assert match_store.get_match(conn, 'opp1')['score'] == result['score']
    assert match_store.get_match(conn, 'missing') is None


def test_list_matches_min_score_and_limit(conn):
    match_store.save_match(conn, 'opp1', {'score': 80.0})
    match_store.save_match(conn, 'opp2', {'score': 40.0})
    assert [m['opportunity_id'] for m in match_store.list_matches(conn, min_score=50)] == ['opp1']
    assert len(match_store.list_matches(conn, limit=1)) == 1
    assert [m['opportunity_id'] for m in match_store.list_matches(conn, limit=1, offset=1)] == ['opp2']
    assert match_store.list_matches(conn, offset=2) == []


def test_rank_excludes_ignored_and_duplicates(conn):
    _seed_profile(conn)
    _seed_opp(conn, 'opp_good')
    _seed_opp(conn, 'opp_weak', skills=['cobol'], title='Cobol mainframe gig', description='Cobol mainframe work')
    _seed_opp(conn, 'opp_ignored', status='ignored')
    _seed_opp(conn, 'opp_dup', duplicate_of='opp_good')
    ranked = match_store.rank(conn)
    ids = [item['opportunity_id'] for item in ranked]
    assert 'opp_good' in ids
    assert 'opp_ignored' not in ids
    assert 'opp_dup' not in ids
    assert ranked[0]['opportunity_id'] == 'opp_good'
    scores = [item['score'] for item in ranked]
    assert scores == sorted(scores, reverse=True)


def test_rank_persists_matches(conn):
    _seed_profile(conn)
    _seed_opp(conn, 'opp_good')
    match_store.rank(conn)
    assert match_store.get_match(conn, 'opp_good') is not None


def test_api_list_get_and_404(conn):
    _seed_profile(conn)
    _seed_opp(conn, 'opp1')
    match_store.save_match(conn, 'opp1', score(_opp(), _profile(), now=NOW))
    client = _client(conn)
    resp = client.get('/api/matches')
    assert resp.status_code == 200
    assert [m['opportunity_id'] for m in resp.json()] == ['opp1']
    assert client.get('/api/matches/opp1').status_code == 200
    assert client.get('/api/matches/nope').status_code == 404


def test_api_rank(conn):
    _seed_profile(conn)
    _seed_opp(conn, 'opp1')
    client = _client(conn)
    resp = client.post('/api/matches/rank')
    assert resp.status_code == 200
    assert [m['opportunity_id'] for m in resp.json()] == ['opp1']
