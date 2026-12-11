'''Deterministic research notes for an opportunity. No model call by default.'''
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any

from radar.gateway.base import GatewayError

def _as_list(value: Any) -> list:
    return list(value) if isinstance(value, list) else []

def _parse_deadline(value: Any):
    if not value:
        return None
    try:
        text = str(value).strip()
        if text.endswith('Z'):
            text = text[:-1] + '+00:00'
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None

def research(conn, opp: dict[str, Any], gateway=None, agent_id: str | None = None, task_id: str | None = None) -> dict[str, Any]:
    reqs = _as_list(opp.get('requirements'))
    delivs = _as_list(opp.get('deliverables'))
    desc = str(opp.get('description') or '')
    risks: list[str] = []
    if opp.get('budget_min') is None and opp.get('budget_max') is None:
        risks.append('no budget stated')
    if len(desc) < 80 or (not reqs and not delivs):
        risks.append('vague scope')
    deadline = _parse_deadline(opp.get('deadline'))
    if deadline is not None:
        days = (deadline - datetime.now(timezone.utc)).days
        if days < 0:
            risks.append('deadline passed')
        elif days <= 7:
            risks.append('short deadline')
    eligibility = str(opp.get('eligibility') or '')
    elig_lower = eligibility.lower()
    for keyword in ('us only', 'citizen', 'on-site only', 'onsite only', 'must be based in', 'visa'):
        if keyword in elig_lower:
            risks.append('unusual eligibility: ' + eligibility[:120])
            break
    total = len(reqs) + len(delivs)
    hours_min = max(8, total * 5)
    hours_max = hours_min * 2
    questions: list[str] = []
    if opp.get('budget_min') is None and opp.get('budget_max') is None:
        questions.append('What is the budget range and payment basis?')
    if not opp.get('deadline'):
        questions.append('What is the deadline?')
    if 'vague scope' in risks:
        questions.append('Can you clarify the scope and expected deliverables?')
    if eligibility:
        questions.append('Can you confirm the eligibility requirements?')
    questions.append('Who is the point of contact and how is progress reviewed?')
    result: dict[str, Any] = {'requirements': reqs, 'risks': risks, 'effort': {'hours_min': hours_min, 'hours_max': hours_max, 'basis': '5 hours per requirement or deliverable, minimum 8 hours'}, 'questions': questions, 'summary': None}
    if gateway is not None:
        try:
            completion = gateway.complete([{'role': 'user', 'content': 'Summarize this opportunity in two sentences: ' + desc[:500]}], conn=conn, agent_id=agent_id, task_id=task_id, prompt_id='proposal.research', prompt_version='1')
            result['summary'] = completion.text or None
        except GatewayError:
            raise
        except Exception as exc:
            raise GatewayError('provider failed') from exc
    return result
