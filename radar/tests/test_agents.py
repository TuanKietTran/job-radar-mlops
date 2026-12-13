'''Tests for radar.agents: store and api, folded from test_agent_store.py.'''
from __future__ import annotations
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from radar.agents import store
from radar.agents.api import router, tasks_router
from radar.db import get_conn
def _agent(conn, role='worker', parent_id=None):
    return store.create_agent(conn, role, skills=['python'], model='model', parent_id=parent_id, meta={'team': 'a'})
def _task(conn, title='t', **kw):
    return store.create_task(conn, title, skill='code', input={'x': 1}, **kw)
def _api_client(conn):
    app = FastAPI()
    app.include_router(router)
    app.include_router(tasks_router)
    def _override():
        yield conn
    app.dependency_overrides[get_conn] = _override
    return TestClient(app)
def test_agents_create_list_and_tree(conn):
    root = _agent(conn, role='root')
    assert root['role'] == 'root'
    assert root['skills'] == ['python']
    assert root['status'] == 'idle'
    assert root['meta'] == {'team': 'a'}
    assert store.get_agent(conn, root['id'])['id'] == root['id']
    assert store.get_agent(conn, 'missing') is None
    child = _agent(conn, role='child', parent_id=root['id'])
    grand = _agent(conn, role='grand', parent_id=child['id'])
    store.set_agent_status(conn, child['id'], 'paused')
    assert len(store.list_agents(conn, status='paused')) == 1
    assert len(store.list_agents(conn, parent_id=None)) == 1
    assert len(store.list_agents(conn, parent_id=root['id'])) == 1
    assert store.set_agent_status(conn, root['id'], 'running')['status'] == 'running'
    _task(conn, 'root-task', agent_id=root['id'])
    _task(conn, 'grand-task', agent_id=grand['id'])
    roots = store.tree(conn)
    assert len(roots) == 1
    assert roots[0]['id'] == root['id']
    assert len(roots[0]['tasks']) == 1
    assert len(roots[0]['children']) == 1
    mid = roots[0]['children'][0]
    assert mid['id'] == child['id']
    assert len(mid['children']) == 1
    assert mid['children'][0]['id'] == grand['id']
    assert len(mid['children'][0]['tasks']) == 1
def test_tasks_deps_ready_and_priority(conn):
    low = _task(conn, 'low', priority=1)
    high = _task(conn, 'high', priority=5)
    ready = store.ready_tasks(conn)
    assert [x['id'] for x in ready] == [high['id'], low['id']]
    assert [x['id'] for x in store.ready_tasks(conn, limit=1)] == [high['id']]
    t = _task(conn)
    assert t['status'] == 'pending'
    assert t['input'] == {'x': 1}
    assert t['priority'] == 0
    assert store.get_task(conn, t['id'])['title'] == 't'
    a = _task(conn, 'a')
    b = _task(conn, 'b', depends_on=[a['id']])
    assert b['status'] == 'blocked'
    ids = [x['id'] for x in store.ready_tasks(conn)]
    assert a['id'] in ids
    assert b['id'] not in ids
    store.complete_task(conn, a['id'], {})
    assert store.get_task(conn, b['id'])['status'] == 'pending'
    c = _task(conn, 'c')
    d = _task(conn, 'd')
    assert d['status'] == 'pending'
    store.add_dependency(conn, d['id'], c['id'])
    assert store.get_task(conn, d['id'])['status'] == 'blocked'
    assert d['id'] not in [x['id'] for x in store.ready_tasks(conn)]
    store.complete_task(conn, c['id'], {})
    assert store.get_task(conn, d['id'])['status'] == 'pending'
def test_task_claim_complete_and_fail(conn):
    t = _task(conn)
    assert store.claim_task(conn, t['id'], 'w1') is True
    assert store.claim_task(conn, t['id'], 'w2') is False
    claimed = store.get_task(conn, t['id'])
    assert claimed['status'] == 'running'
    assert claimed['worker_id'] == 'w1'
    assert claimed['attempts'] == 1
    assert claimed['lease_until'] is not None
    a = _task(conn, 'a')
    b = _task(conn, 'b', depends_on=[a['id']])
    store.claim_task(conn, a['id'], 'w1')
    done = store.complete_task(conn, a['id'], {'ok': True})
    assert done['status'] == 'done'
    assert done['output'] == {'ok': True}
    assert store.get_task(conn, b['id'])['status'] == 'pending'
    assert b['id'] in [x['id'] for x in store.ready_tasks(conn)]
    c = _task(conn, 'c')
    d = _task(conn, 'd', depends_on=[c['id']])
    failed = store.fail_task(conn, c['id'], 'boom')
    assert failed['status'] == 'failed'
    assert failed['error'] == 'boom'
    assert store.get_task(conn, d['id'])['status'] == 'pending'
def test_lease_expiry_and_cancel_cascade(conn):
    t = _task(conn)
    assert store.claim_task(conn, t['id'], 'w1', lease_seconds=300) is True
    conn.execute('UPDATE tasks SET lease_until = ? WHERE id = ?', ('2000-01-01T00:00:00Z', t['id']))
    conn.commit()
    assert store.requeue_expired(conn) == 1
    again = store.get_task(conn, t['id'])
    assert again['status'] == 'pending'
    assert again['worker_id'] is None
    assert again['lease_until'] is None
    assert store.claim_task(conn, t['id'], 'w2') is True
    u = _task(conn, 'fresh')
    store.claim_task(conn, u['id'], 'w1', lease_seconds=3600)
    assert store.requeue_expired(conn) == 0
    parent = _task(conn, 'parent')
    child = _task(conn, 'child', parent_task_id=parent['id'])
    grand = _task(conn, 'grand', parent_task_id=child['id'])
    other = _task(conn, 'other')
    assert store.cancel_task(conn, parent['id']) == 3
    assert store.get_task(conn, parent['id'])['status'] == 'cancelled'
    assert store.get_task(conn, child['id'])['status'] == 'cancelled'
    assert store.get_task(conn, grand['id'])['status'] == 'cancelled'
    assert store.get_task(conn, other['id'])['status'] == 'pending'
    assert store.cancel_task(conn, parent['id']) == 0
def test_human_block_checkpoint_and_status(conn):
    t = _task(conn)
    blocked = store.block_task(conn, t['id'], waiting_on=['human'])
    assert blocked['status'] == 'blocked'
    assert store.load_checkpoint(conn, t['id']) == {'waiting_on': ['human']}
    assert store.unblock_ready(conn) == 1
    assert store.get_task(conn, t['id'])['status'] == 'pending'
    u = _task(conn, 'ckpt')
    assert store.load_checkpoint(conn, u['id']) is None
    store.save_checkpoint(conn, u['id'], {'step': 2})
    assert store.load_checkpoint(conn, u['id']) == {'step': 2}
    store.save_checkpoint(conn, u['id'], {'step': 3})
    assert store.load_checkpoint(conn, u['id']) == {'step': 3}
    v = _task(conn, 'status')
    assert store.set_task_status(conn, v['id'], 'paused')['status'] == 'paused'
    assert store.set_task_status(conn, v['id'], 'done')['status'] == 'done'
    assert store.get_task(conn, v['id'])['finished_at'] is not None
def test_messages_artifacts_usage_and_path_claims(conn):
    a = _agent(conn, role='a')
    b = _agent(conn, role='b')
    msg = store.send_message(conn, a['id'], b['id'], 'hello', task_id=None)
    assert msg['body'] == 'hello'
    inbox = store.inbox(conn, b['id'])
    assert len(inbox) == 1
    assert inbox[0]['from_agent'] == a['id']
    assert store.inbox(conn, a['id']) == []
    t = _task(conn)
    art = store.add_artifact(conn, t['id'], a['id'], 'report', 'content', path='out.txt')
    assert art['path'] == 'out.txt'
    assert len(store.list_artifacts(conn, task_id=t['id'])) == 1
    assert len(store.list_artifacts(conn)) == 1
    store.record_usage(conn, a['id'], t['id'], 10, 20, cost=0.5, duration_ms=100, tool='llm')
    store.record_usage(conn, a['id'], t['id'], 5, 5, cost=0.25, duration_ms=50)
    summary = store.usage_summary(conn, agent_id=a['id'])
    assert summary['tokens_in'] == 15
    assert summary['tokens_out'] == 25
    assert summary['cost'] == pytest.approx(0.75)
    assert summary['calls'] == 2
    assert store.usage_summary(conn)['calls'] == 2
    assert store.claim_path(conn, 'radar/agents/store.py', a['id']) is True
    assert store.claim_path(conn, 'radar/agents/store.py', b['id']) is False
    assert store.release_path(conn, 'radar/agents/store.py', b['id']) is False
    assert store.release_path(conn, 'radar/agents/store.py', a['id']) is True
    assert store.claim_path(conn, 'radar/agents/store.py', b['id']) is True
def test_api_agents_and_tasks(conn):
    client = _api_client(conn)
    r = client.post('/api/agents', json={'role': 'lead', 'skills': ['python']})
    assert r.status_code == 201
    agent_id = r.json()['id']
    assert client.get('/api/agents').status_code == 200
    assert client.get('/api/agents/' + agent_id).json()['role'] == 'lead'
    assert client.get('/api/agents/missing').status_code == 404
    assert client.get('/api/agents/tree').json()[0]['id'] == agent_id
    r = client.post('/api/tasks', json={'title': 'work', 'skill': 'code', 'input': {'x': 1}, 'agent_id': agent_id})
    assert r.status_code == 201
    task_id = r.json()['id']
    detail = client.get('/api/tasks/' + task_id).json()
    assert detail['depends_on'] == []
    assert detail['checkpoint'] is None
    assert detail['artifacts'] == []
    assert client.post('/api/agents/' + agent_id + '/pause').json()['status'] == 'paused'
    assert client.post('/api/agents/' + agent_id + '/resume').json()['status'] == 'idle'
    assert client.post('/api/tasks/' + task_id + '/cancel').json() == {'id': task_id, 'cancelled': 1}
    assert client.get('/api/agents/usage').json()['calls'] == 0
    assert client.get('/api/agents/' + agent_id + '/messages').json() == []
