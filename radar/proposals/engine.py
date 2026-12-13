'''Proposal drafting engine: model output grounded in verified facts only.'''
from __future__ import annotations

from typing import Any

from radar import audit
from radar.gateway.base import extract_json, get_gateway
from radar.matching import store as matching_store
from radar.opportunities import store as opp_store
from radar.profile import store as profile_store
from radar.proposals import application
from radar.proposals import store as proposal_store
from radar.proposals.research import research

PROMPT_ID = 'proposal.draft'
PROMPT_VERSION = '1'

SCHEMA: dict[str, Any] = {
    'type': 'object',
    'properties': {
        'intro': {'type': 'string'},
        'approach': {'type': 'string'},
        'deliverables': {'type': 'array', 'items': {'type': 'string'}},
        'timeline': {'type': 'string'},
        'pricing': {
            'type': ['object', 'null'],
            'properties': {
                'amount': {'type': 'number'},
                'currency': {'type': 'string'},
                'basis': {'type': 'string'},
            },
        },
        'risks': {'type': 'array', 'items': {'type': 'string'}},
        'questions': {'type': 'array', 'items': {'type': 'string'}},
        'claims': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'text': {'type': 'string'},
                    'fact_id': {'type': 'string'},
                },
            },
        },
    },
    'required': ['intro', 'approach', 'deliverables', 'timeline', 'pricing', 'risks', 'questions', 'claims'],
}

SYSTEM_PROMPT = '''Write a work proposal using only the verified facts given.
Cite a fact_id for every claim about the applicant.
Never invent experience, skills, portfolio items, or credentials.
Return JSON only, with keys intro, approach, deliverables, timeline, pricing, risks, questions, claims.
pricing is an object with amount, currency and basis, or null.
claims is a list of objects with text and fact_id.'''


_JOB_SOURCES = {'itviec', 'vietnamworks', 'topdev', 'jobsgo', 'remoteok', 'hn_freelance'}

_JOB_INSTRUCTION = (
    'This is a job application. Write a concise cover letter (<= 220 words) in the sections, '
    'first person, no salary figure (say compensation is negotiable only if asked). '
    'Mention availability, location, or relocation only when supported by the listed facts. '
    'Keep the JSON output shape the engine already parses.'
)


def _is_job(opp: dict) -> bool:
    '''True when the opportunity is a job application, by category or source.'''
    if not isinstance(opp, dict):
        return False
    if str(opp.get('category') or '').lower() == 'job':
        return True
    return str(opp.get('source') or '').lower() in _JOB_SOURCES


def _pick_variant(conn: Any, opp: dict) -> dict | None:
    '''Best-fitting CV profile for the opportunity, or None on any error.'''
    try:
        from radar.profile import cv_import
    except Exception:
        return None
    try:
        variant = cv_import.best_variant_for(conn, opp)
    except Exception:
        return None
    return variant if isinstance(variant, dict) else None


def _variant_facts(conn: Any, variant: dict | None) -> list[dict]:
    '''Verified fact lines from the chosen CV variant, or [] on any error.'''
    if not variant:
        return []
    try:
        from radar.profile import cv_import
        facts = cv_import.variant_facts(conn, variant.get('id'))
    except Exception:
        return []
    return facts if isinstance(facts, list) else []


def _cv_profile_entry(variant: dict | None) -> dict | None:
    '''Stored _cv_profile entry: id, name and fit_score only.'''
    if not variant:
        return None
    return {'id': variant.get('id'), 'name': variant.get('name'), 'fit_score': variant.get('fit_score')}


def check_claims(claims: list, facts: list[dict]) -> tuple[list, list]:
    '''Split claims into (supported, unsupported) by verified fact id.'''
    fact_text = {f['id']: f['text'] for f in facts if isinstance(f, dict) and f.get('id') and f.get('text')}
    supported: list = []
    unsupported: list = []
    for claim in claims or []:
        if isinstance(claim, dict) and isinstance(claim.get('fact_id'), str) and claim['fact_id'] in fact_text:
            supported.append({'fact_id': claim['fact_id'], 'text': fact_text[claim['fact_id']]})
        else:
            unsupported.append(claim)
    return supported, unsupported


verify_claims = check_claims


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if value:
        return [str(value)]
    return []


def _bullets(items: Any) -> str:
    values = _as_str_list(items)
    if not values:
        return 'None.'
    return chr(10).join('- ' + item for item in values)


def _pricing_text(pricing: Any) -> str:
    if not isinstance(pricing, dict):
        return 'Not specified.'
    bits: list[str] = []
    if pricing.get('amount') is not None:
        bits.append(str(pricing.get('amount')))
    if pricing.get('currency'):
        bits.append(str(pricing.get('currency')))
    text = ' '.join(bits)
    if pricing.get('basis'):
        text = (text + ' (' + str(pricing.get('basis')) + ')') if text else str(pricing.get('basis'))
    return text or 'Not specified.'


def _grounded_claim_lines(supported: list, facts: list | None) -> list[str]:
    '''Render supported claims from stored fact text, never model claim text.'''
    fact_by_id = {f.get('id'): f for f in facts or [] if isinstance(f, dict) and f.get('id')}
    lines: list[str] = []
    seen: set = set()
    for claim in supported or []:
        if not isinstance(claim, dict):
            continue
        fact_id = claim.get('fact_id')
        if fact_id in seen:
            continue
        seen.add(fact_id)
        fact = fact_by_id.get(fact_id)
        if fact is None:
            continue
        line = str(fact.get('text') or '')
        if not line:
            continue
        source = fact.get('source')
        if isinstance(source, str) and source.startswith('http'):
            line += ' - ' + source
        lines.append(line + ' (' + str(fact_id) + ')')
    return lines


def _grounded_sections(sections: dict, supported: list, facts: list | None) -> dict:
    '''Replace model intro/approach with grounded text; other sections unchanged.'''
    grounded = {k: v for k, v in (sections or {}).items() if not str(k).startswith('_')}
    lines = _grounded_claim_lines(supported, facts)
    grounded['intro'] = chr(10).join('- ' + line for line in lines) if lines else 'No verified profile claims cited.'
    grounded['approach'] = 'Work through the deliverables listed below.' if _as_str_list(grounded.get('deliverables')) else 'Not specified.'
    for key, value in (sections or {}).items():
        if str(key).startswith('_'):
            grounded[key] = value
    return grounded


def _render_body(sections: dict, pricing: Any, supported: list, facts: list | None = None, unsupported: list | None = None) -> str:
    '''Render sections as markdown. Only Introduction holds verified profile claims, as stored fact text; Deliverables, Timeline, Pricing, Risks and Questions are the proposed plan, not verified facts. Unsupported claims are omitted and counted in Verification.'''
    sections = {k: v for k, v in (sections or {}).items() if not str(k).startswith('_')}
    nl = chr(10)
    grounded = _grounded_sections(sections, supported, facts)
    verified_count = len(_grounded_claim_lines(supported, facts))
    unsupported_count = len(unsupported or [])
    verification_lines = [
        'Verified profile claims: ' + str(verified_count) + ' (listed in Introduction, cited by fact_id).',
        'Unsupported claims omitted: ' + str(unsupported_count) + ' (not backed by a verified fact_id; removed, not presented as verified).',
        'Deliverables, Timeline, Pricing, Risks and Questions are the proposed plan for this opportunity, not verified profile facts.',
    ]
    parts = [
        '## Introduction' + nl + nl + grounded.get('intro'),
        '## Approach' + nl + nl + grounded.get('approach'),
        '## Deliverables' + nl + nl + _bullets(sections.get('deliverables')),
        '## Timeline' + nl + nl + (sections.get('timeline') or 'Not specified.'),
        '## Pricing' + nl + nl + _pricing_text(pricing),
        '## Risks' + nl + nl + _bullets(sections.get('risks')),
        '## Questions' + nl + nl + _bullets(sections.get('questions')),
        '## Verification' + nl + nl + nl.join(verification_lines),
    ]
    return (nl + nl).join(parts)


render_body = _render_body


def _sections_from(data: dict) -> tuple[dict, Any]:
    '''Normalize model output into sections and pricing.'''
    pricing = data.get('pricing')
    if isinstance(pricing, dict):
        pricing = {key: pricing.get(key) for key in ('amount', 'currency', 'basis')}
        if pricing.get('amount') in (None, 0, 0.0) and not pricing.get('currency'):
            pricing = None
    else:
        pricing = None
    sections = {
        'intro': str(data.get('intro') or ''),
        'approach': str(data.get('approach') or ''),
        'deliverables': _as_str_list(data.get('deliverables')),
        'timeline': str(data.get('timeline') or ''),
        'pricing': pricing,
        'risks': _as_str_list(data.get('risks')),
        'questions': _as_str_list(data.get('questions')),
    }
    return sections, pricing


def _complete(messages: list, gateway: Any, conn: Any, agent_id: str | None = None, task_id: str | None = None,
              prompt_id: str = PROMPT_ID, prompt_version: str = PROMPT_VERSION, schema: dict | None = None) -> tuple[dict, str | None]:
    '''Run one model call; fall back from data to parsed text to raw intro.'''
    completion = gateway.complete(
        messages, conn=conn, agent_id=agent_id, task_id=task_id, prompt_id=prompt_id, prompt_version=prompt_version,
        json_schema=schema if schema is not None else SCHEMA,
    )
    data = completion.data
    if not isinstance(data, dict):
        data = extract_json(completion.text or '') or {}
    if not isinstance(data, dict) or not data:
        data = {'intro': str(completion.text or '')}
    return data, completion.trace_id


def _opportunity(conn: Any, opportunity_id: str) -> dict:
    opp = opp_store.get(conn, opportunity_id)
    if opp is None:
        raise ValueError('opportunity not found: ' + str(opportunity_id))
    return opp


def _fact_lines(facts: list[dict]) -> str:
    return chr(10).join(
        str(f.get('id', '')) + ': ' + str(f.get('text', '')) for f in facts if isinstance(f, dict)
    )


def _describe_opportunity(opp: dict) -> str:
    lines: list[str] = []
    for key in ('title', 'organization', 'description', 'location', 'deadline', 'currency'):
        if opp.get(key):
            lines.append(key + ': ' + str(opp.get(key)))
    for key in ('requirements', 'deliverables', 'skills'):
        items = _as_str_list(opp.get(key))
        if items:
            lines.append(key + ': ' + ', '.join(items))
    if opp.get('budget_min') is not None or opp.get('budget_max') is not None:
        lines.append('budget: ' + str(opp.get('budget_min')) + ' - ' + str(opp.get('budget_max')))
    return chr(10).join(lines)


def _describe_research(notes: dict) -> str:
    lines: list[str] = []
    if notes.get('summary'):
        lines.append('Summary: ' + str(notes.get('summary')))
    if notes.get('risks'):
        lines.append('Risks: ' + '; '.join(str(item) for item in notes.get('risks')))
    if notes.get('questions'):
        lines.append('Questions: ' + '; '.join(str(item) for item in notes.get('questions')))
    return chr(10).join(lines) or 'No research notes.'


def _describe_match(match: Any) -> str:
    if not match:
        return 'No match scored yet.'
    result = match.get('result') or {}
    explanation = ''
    if isinstance(result, dict):
        explanation = str(result.get('explanation') or result.get('summary') or '')
    else:
        explanation = str(result)
    return 'Match score: ' + str(match.get('score')) + '. ' + explanation


def _draft_user_text(opp: dict, notes: dict, match: Any, facts: list[dict], job: bool = False) -> str:
    nl = chr(10)
    parts = [
        'Opportunity:' + nl + _describe_opportunity(opp),
        'Research:' + nl + _describe_research(notes),
        'Match:' + nl + _describe_match(match),
        'Verified facts (fact_id: text):' + nl + _fact_lines(facts),
    ]
    if job:
        parts.append(_JOB_INSTRUCTION)
    parts.append('Draft the proposal now.')
    return (nl + nl).join(parts)


def _revise_user_text(opp: dict, current: dict, instructions: str, facts: list[dict], job: bool = False) -> str:
    nl = chr(10)
    parts = [
        'Opportunity:' + nl + _describe_opportunity(opp),
        'Current proposal:' + nl + str(current.get('body_md') or ''),
        'Revision instructions: ' + str(instructions),
        'Verified facts (fact_id: text):' + nl + _fact_lines(facts),
    ]
    if job:
        parts.append(_JOB_INSTRUCTION)
    parts.append('Revise the proposal following the instructions. Keep only claims backed by a verified fact_id.')
    return (nl + nl).join(parts)


def _applicant_name(conn: Any, variant: dict | None) -> str | None:
    if variant and variant.get('full_name'):
        return str(variant['full_name'])
    try:
        profile = profile_store.get_profile(conn) or {}
    except Exception:
        profile = {}
    name = profile.get('name') or profile.get('full_name')
    return str(name) if name else None


def _application_version(conn, opp: dict, facts: list[dict], variant: dict | None, gw, *, proposal_id: str | None,
                         research_text: str, match_text: str, current_body: str | None = None, instructions: str | None = None,
                         created_by: str = 'agent', agent_id: str | None = None, task_id: str | None = None) -> tuple[dict, dict, str | None]:
    '''Draft or revise a job application; returns (proposal, version, trace_id).'''
    messages = [
        {'role': 'system', 'content': application.SYSTEM_PROMPT},
        {'role': 'user', 'content': application.user_text(
            opp, _describe_opportunity(opp), research_text, match_text, _fact_lines(facts),
            variant=variant, current_body=current_body, instructions=instructions)},
    ]
    data, trace_id = _complete(messages, gw, conn, agent_id=agent_id, task_id=task_id,
                               prompt_id=application.PROMPT_ID, prompt_version=application.PROMPT_VERSION, schema=application.SCHEMA)
    if 'cover_letter' not in data and data.get('intro'):
        data = {'cover_letter': [], 'owner_questions': ['The model returned no structured cover letter; draft it again.']}
    grounded = application.ground(data, facts)
    body_md = application.render_letter(grounded, opp.get('organization'), _applicant_name(conn, variant))
    sections = application.sections(grounded, _cv_profile_entry(variant))
    if proposal_id is None:
        existing = proposal_store.list_proposals(conn, opportunity_id=opp['id'])
        proposal = existing[0] if existing else proposal_store.create_proposal(conn, opp['id'])
        proposal_id = proposal['id']
    version = proposal_store.add_version(
        conn, proposal_id, body_md, sections, None,
        claims=grounded['claims'], unsupported=grounded['dropped'], trace_id=trace_id, created_by=created_by,
    )
    return {'id': proposal_id}, version, trace_id


def _with_current_version(conn: Any, proposal_id: str) -> dict:
    result = proposal_store.get_proposal(conn, proposal_id)
    if result is None:
        raise ValueError('proposal not found: ' + str(proposal_id))
    result['current_version'] = result.get('version')
    return result


def draft(conn, opportunity_id: str, gateway=None, created_by: str = 'agent', agent_id: str | None = None, task_id: str | None = None) -> dict:
    '''Draft a proposal for an opportunity from verified facts only.'''
    opp = _opportunity(conn, opportunity_id)
    facts = profile_store.facts(conn)
    variant = _pick_variant(conn, opp)
    if variant:
        facts = list(facts) + _variant_facts(conn, variant)
    try:
        match = matching_store.get_match(conn, opportunity_id)
    except Exception:
        match = None
    gw = gateway or get_gateway()
    notes = research(conn, opp, gw, agent_id=agent_id, task_id=task_id)
    if _is_job(opp):
        proposal, version, trace_id = _application_version(
            conn, opp, facts, variant, gw, proposal_id=None, research_text=_describe_research(notes),
            match_text=_describe_match(match), created_by=created_by, agent_id=agent_id, task_id=task_id)
        audit.record(conn, created_by, 'proposal.drafted', proposal['id'], {
            'opportunity_id': opportunity_id, 'version': version.get('n'), 'trace_id': trace_id,
            'cv_profile': variant.get('name') if variant else None, 'kind': 'application',
        })
        return _with_current_version(conn, proposal['id'])
    messages = [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': _draft_user_text(opp, notes, match, facts, job=_is_job(opp))},
    ]
    data, trace_id = _complete(messages, gw, conn, agent_id=agent_id, task_id=task_id)
    sections, pricing = _sections_from(data)
    supported, unsupported = check_claims(data.get('claims') or [], facts)
    sections = _grounded_sections(sections, supported, facts)
    entry = _cv_profile_entry(variant)
    if entry:
        sections['_cv_profile'] = entry
    body_md = _render_body(sections, pricing, supported, facts, unsupported)
    existing = proposal_store.list_proposals(conn, opportunity_id=opportunity_id)
    proposal = existing[0] if existing else proposal_store.create_proposal(conn, opportunity_id)
    version = proposal_store.add_version(
        conn, proposal['id'], body_md, sections, pricing,
        claims=supported, unsupported=unsupported, trace_id=trace_id, created_by=created_by,
    )
    audit.record(conn, created_by, 'proposal.drafted', proposal['id'], {
        'opportunity_id': opportunity_id, 'version': version.get('n'), 'trace_id': trace_id,
        'cv_profile': variant.get('name') if variant else None,
    })
    return _with_current_version(conn, proposal['id'])


def revise(conn, proposal_id: str, instructions: str, gateway=None, created_by: str = 'agent', agent_id: str | None = None, task_id: str | None = None) -> dict:
    '''Add a new version of a proposal following the given instructions.'''
    proposal = proposal_store.get_proposal(conn, proposal_id)
    if proposal is None:
        raise ValueError('proposal not found: ' + str(proposal_id))
    current = proposal.get('version') or {}
    opp = _opportunity(conn, proposal['opportunity_id'])
    facts = profile_store.facts(conn)
    variant = _pick_variant(conn, opp)
    if variant:
        facts = list(facts) + _variant_facts(conn, variant)
    gw = gateway or get_gateway()
    if _is_job(opp):
        try:
            match = matching_store.get_match(conn, proposal['opportunity_id'])
        except Exception:
            match = None
        _, version, trace_id = _application_version(
            conn, opp, facts, variant, gw, proposal_id=proposal_id, research_text='No new research for a revision.',
            match_text=_describe_match(match), current_body=current.get('body_md'), instructions=instructions,
            created_by=created_by, agent_id=agent_id, task_id=task_id)
        audit.record(conn, created_by, 'proposal.revised', proposal_id, {
            'opportunity_id': proposal['opportunity_id'], 'version': version.get('n'), 'trace_id': trace_id,
            'cv_profile': variant.get('name') if variant else None, 'kind': 'application',
        })
        return _with_current_version(conn, proposal_id)
    messages = [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': _revise_user_text(opp, current, instructions, facts, job=_is_job(opp))},
    ]
    data, trace_id = _complete(messages, gw, conn, agent_id=agent_id, task_id=task_id)
    sections, pricing = _sections_from(data)
    supported, unsupported = check_claims(data.get('claims') or [], facts)
    sections = _grounded_sections(sections, supported, facts)
    entry = _cv_profile_entry(variant)
    if entry:
        sections['_cv_profile'] = entry
    body_md = _render_body(sections, pricing, supported, facts, unsupported)
    version = proposal_store.add_version(
        conn, proposal_id, body_md, sections, pricing,
        claims=supported, unsupported=unsupported, trace_id=trace_id, created_by=created_by,
    )
    audit.record(conn, created_by, 'proposal.revised', proposal_id, {
        'opportunity_id': proposal['opportunity_id'], 'version': version.get('n'), 'trace_id': trace_id,
        'cv_profile': variant.get('name') if variant else None,
    })
    return _with_current_version(conn, proposal_id)
