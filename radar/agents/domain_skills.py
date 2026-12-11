'''Product skills for acquisition work and specialist fan-out.'''

from __future__ import annotations

from typing import Any

from radar.agents.skills import skill
from radar.connectors.runner import run_due, run_source
from radar.matching.store import rank as rank_matches
from radar.opportunities.store import get as get_opportunity



def _counts(results):
    fetched = sum(int(result.get('fetched') or 0) for result in results)
    created = sum(int(result.get('created') or 0) for result in results)
    duplicates = sum(int(result.get('updated') or 0) for result in results)
    return {'fetched': fetched, 'created': created, 'duplicates': duplicates}


def _is_failed(result):
    if not isinstance(result, dict):
        return result is None
    if 'error' in result:
        return True
    return result.get('status') in ('failed', 'cancelled', 'error')


def _gate(ctx, action, extra: dict) -> dict:
    '''Ask policy for action; deny raises, anything else returns the decision.'''
    from radar.policy.engine import decide
    decision = decide(ctx.conn, action, {'opportunity_id': extra.get('opportunity_id'), **extra})
    if decision.get('decision') == 'deny':
        reasons = decision.get('reasons') or []
        raise PermissionError('policy denied ' + action + ': ' + '; '.join(reasons))
    return decision


@skill('discover.run')
def discover_run(ctx, input: dict) -> dict:
    '''Run one source, or every due source, and return counts.'''
    _gate(ctx, 'discover', {})
    data = input or {}
    source_id = data.get('source_id')
    if source_id:
        results = [run_source(ctx.conn, source_id)]
    else:
        results = run_due(ctx.conn)
    return _counts(results)


@skill('match.rank')
def match_rank(ctx, input: dict) -> dict:
    '''Rank opportunities and return id and score pairs.'''
    data = input or {}
    ranked = rank_matches(ctx.conn, min_score=data.get('min_score', 0), limit=data.get('limit', 20))
    matches = [{'opportunity_id': item.get('opportunity_id'), 'score': item.get('score')} for item in ranked]
    return {'matches': matches}


@skill('opportunity.research')
def opportunity_research(ctx, input: dict) -> dict:
    '''Research one opportunity and save the notes as an artifact.'''
    data = input or {}
    opp_id = data.get('opportunity_id')
    opp = get_opportunity(ctx.conn, opp_id) if opp_id else None
    if opp is None:
        raise ValueError('unknown opportunity: ' + str(opp_id))
    from radar.proposals.research import research as research_opportunity
    result = research_opportunity(ctx.conn, opp, ctx.gateway, agent_id=ctx.agent_id, task_id=ctx.task_id)
    source_url = opp.get('canonical_url')
    result['source_url'] = source_url
    result['source_citation_url'] = source_url
    ctx.artifact('research', result)
    return result


@skill('proposal.draft')
def proposal_draft(ctx, input: dict) -> dict:
    '''Draft a proposal for one opportunity.'''
    from radar.proposals.engine import draft as draft_proposal
    data = input or {}
    opp_id = data.get('opportunity_id')
    if not opp_id:
        raise ValueError('opportunity_id is required')
    decision = _gate(ctx, 'draft_proposal', {'opportunity_id': opp_id})
    proposal = draft_proposal(ctx.conn, opp_id, ctx.gateway, created_by='agent', agent_id=ctx.agent_id, task_id=ctx.task_id)
    return {'proposal_id': proposal.get('id'), 'version': proposal.get('current_version'), 'policy': decision}


@skill('acquire.fanout')
def acquire_fanout(ctx, input: dict) -> dict:
    '''Spawn a researcher and writer per opportunity, then collect proposals.'''
    data = input or {}
    state = ctx.state or {}
    children = state.get('children')
    if not children:
        from radar.policy.engine import decide
        decision = decide(ctx.conn, 'draft_proposal', {})
        if decision.get('decision') == 'deny':
            return {'opportunities': 0, 'proposals': [], 'failed': [], 'policy': decision}
        opp_ids = data.get('opportunity_ids')
        if opp_ids:
            selected = list(opp_ids)
        else:
            ranked = rank_matches(ctx.conn, min_score=data.get('min_score', 60), limit=data.get('limit', 5))
            selected = [item.get('opportunity_id') for item in ranked]
        if not selected:
            return {'opportunities': 0, 'proposals': [], 'failed': []}
        children = {}
        all_ids = []
        with ctx.delegation_batch():
            for opp_id in selected:
                opp = get_opportunity(ctx.conn, opp_id)
                title = (opp.get('title') or '').strip() if opp else ''
                label = title[:60] if title else str(opp_id)
                researcher = ctx.spawn('researcher', ['opportunity.research'], meta={'opportunity_id': opp_id, 'title': label})
                writer = ctx.spawn('proposal-writer', ['proposal.draft'], meta={'opportunity_id': opp_id, 'title': label})
                research_id = ctx.delegate('Research: ' + label, 'opportunity.research', {'opportunity_id': opp_id}, agent_id=researcher['id'])
                draft_id = ctx.delegate('Draft proposal: ' + label, 'proposal.draft', {'opportunity_id': opp_id}, agent_id=writer['id'], depends_on=[research_id])
                children[opp_id] = [research_id, draft_id]
                all_ids.extend([research_id, draft_id])
            ctx.checkpoint({'children': children})
        return ctx.defer(all_ids)
    all_ids = [task_id for pair in children.values() for task_id in pair]
    results = ctx.results(all_ids)
    if any(result is None for result in results):
        return ctx.defer(all_ids)
    proposals = []
    failed = []
    index = 0
    for opp_id, pair in children.items():
        research_result = results[index]
        draft_result = results[index + 1]
        index += 2
        if _is_failed(research_result) or _is_failed(draft_result):
            failed.append(opp_id)
        elif isinstance(draft_result, dict) and draft_result.get('proposal_id'):
            proposals.append(draft_result['proposal_id'])
        else:
            failed.append(opp_id)
    return {'opportunities': len(children), 'proposals': proposals, 'failed': failed}
