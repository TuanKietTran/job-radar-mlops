'''Offline tests for the radar-agent service (fake gateway, no network).'''

from types import SimpleNamespace

from radar.db import connect, migrate
from radar.gateway import agent_service


class FakeGateway:
    def __init__(self):
        self.calls = []

    def complete(self, messages, *, conn=None, agent_id=None, prompt_id=None,
                 prompt_version=None, tools=None):
        self.calls.append({
            'messages': messages, 'agent_id': agent_id,
            'prompt_id': prompt_id, 'tools': tools,
        })
        if len(self.calls) == 1:
            return SimpleNamespace(text='', tool_calls=[{
                'id': 'call-1',
                'function': {'name': 'status', 'arguments': '{}'},
            }])
        return SimpleNamespace(text='0 opportunities ranked.', tool_calls=[])


def _conn(tmp_path):
    conn = connect(str(tmp_path / 'agent.db'))
    migrate(conn)
    return conn


def test_migration_creates_agent_tables(tmp_path):
    conn = _conn(tmp_path)
    names = {row[0] for row in conn.execute(
        'SELECT name FROM sqlite_master WHERE type = ?', ('table',))}
    assert 'agent_sessions' in names
    assert 'agent_session_messages' in names


def test_session_tool_loop_persists_messages(tmp_path):
    conn = _conn(tmp_path)
    gateway = FakeGateway()
    session = agent_service.create_session(conn)
    result = agent_service.post_message(
        conn, session['id'], 'How many opportunities are ranked? Use your tools.',
        gateway=gateway)
    assert result['message']['content'] == '0 opportunities ranked.'
    assert [call['name'] for call in result['tool_calls']] == ['status']
    assert result['tool_calls'][0]['result']['real_submissions'] is False
    assert gateway.calls[0]['agent_id'] == 'radar-agent'
    assert gateway.calls[0]['prompt_id'] == 'radar.agent'
    tool_names = [tool['function']['name'] for tool in gateway.calls[0]['tools']]
    assert tool_names == [
        'list_opportunities', 'rank_opportunities', 'get_opportunity',
        'research_opportunity', 'draft_proposal', 'status',
    ]
    assert gateway.calls[1]['messages'][-1]['role'] == 'tool'
    stored = agent_service.get_session(conn, session['id'])
    assert [m['role'] for m in stored['messages']] == ['user', 'tool', 'assistant']


def test_draft_proposal_policy_denial_returned_as_text(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    monkeypatch.setattr(agent_service, 'get_opportunity_record',
                        lambda conn, opp_id: {'id': opp_id})
    import radar.policy.engine as policy_engine
    monkeypatch.setattr(policy_engine, 'decide', lambda conn, action, extra: {
        'decision': 'deny', 'reasons': ['discover only']})
    result = agent_service.execute_tool(conn, 'draft_proposal', {'opportunity_id': 'opp-1'})
    assert result['queued'] is False
    assert 'policy denied draft_proposal: discover only' in result['error']


def test_research_opportunity_enqueues_task(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    monkeypatch.setattr(agent_service, 'get_opportunity_record',
                        lambda conn, opp_id: {'id': opp_id})
    result = agent_service.execute_tool(
        conn, 'research_opportunity', {'opportunity_id': 'opp-1'})
    assert result['queued'] is True
    assert result['task_id']
    row = conn.execute('SELECT skill, status FROM tasks WHERE id = ?',
                       (result['task_id'],)).fetchone()
    assert row[0] == 'opportunity.research'
    assert row[1] == 'pending'


def test_agent_api_routes(client):
    created = client.post('/api/agent/sessions', json={})
    assert created.status_code == 200
    session_id = created.json()['id']
    fetched = client.get('/api/agent/sessions/' + session_id)
    assert fetched.status_code == 200
    assert fetched.json()['messages'] == []
    posted = client.post(
        '/api/agent/sessions/' + session_id + '/messages',
        json={'content': 'How many opportunities are ranked? Use your tools.'})
    assert posted.status_code == 200
    body = posted.json()
    assert body['text']
    assert isinstance(body['tool_calls'], list)
    assert [m['role'] for m in body['session']['messages']][-1] == 'assistant'
    assert client.get('/api/agent/sessions/nope').status_code == 404
    assert client.post('/api/agent/sessions/nope/messages',
                       json={'content': 'hi'}).status_code == 404
