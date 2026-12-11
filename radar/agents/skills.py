'''Built-in agent skills for the radar runtime.'''
from __future__ import annotations
import json
from typing import Any, Callable

SkillFn = Callable[[Any, dict], dict]
_SKILLS: dict[str, SkillFn] = {}


def skill(name: str):
    def decorator(fn: SkillFn) -> SkillFn:
        _SKILLS[name] = fn
        return fn
    return decorator


def get_skill(name: str) -> SkillFn:
    try:
        return _SKILLS[name]
    except KeyError:
        raise KeyError('unknown skill: ' + name) from None


def list_skills() -> list[str]:
    return sorted(_SKILLS)


@skill('echo')
def echo(ctx, input: dict) -> dict:
    return {'echo': dict(input or {})}


@skill('llm_task')
def llm_task(ctx, input: dict) -> dict:
    data = input or {}
    prompt = data.get('prompt', '')
    messages = data.get('messages')
    if messages is None:
        messages = [{'role': 'user', 'content': str(prompt)}]
    completion = ctx.llm(messages)
    return {'text': completion.text}


_PLAN_SCHEMA = {
    'type': 'object',
    'properties': {
        'answer': {'type': 'string'},
        'specialists': {'type': 'array', 'items': {
            'type': 'object',
            'properties': {'role': {'type': 'string'}, 'objective': {'type': 'string'}},
            'required': ['role', 'objective'],
        }},
    },
}


@skill('plan_and_delegate')
def plan_and_delegate(ctx, input: dict) -> dict:
    data = input or {}
    subtasks = data.get('subtasks') or []
    objective = data.get('objective')
    state = ctx.state or {}
    child_ids = state.get('child_ids')
    if child_ids:
        results = ctx.results(child_ids)
        if any(result is None for result in results):
            return ctx.defer(child_ids)
        if objective:
            completion = ctx.llm([
                {'role': 'system', 'content': 'Review the specialist findings. Resolve conflicts using '
                 'the supplied evidence and identify any uncertainty.'},
                {'role': 'user', 'content': json.dumps({'objective': objective, 'findings': results})},
            ], prompt_id='agent.synthesis', prompt_version='1')
            return {'results': results, 'summary': completion.text}
        return {'results': list(results)}
    if objective and not subtasks:
        plan = ctx.llm([
            {'role': 'system', 'content': 'Analyze the objective. If you can answer it directly, '
             'return an answer. Otherwise assign smaller independent objectives to specialists. '
             'Every objective must be narrower than the one you received.'},
            {'role': 'user', 'content': str(objective)},
        ], json_schema=_PLAN_SCHEMA, prompt_id='agent.plan', prompt_version='1').data
        if not isinstance(plan, dict):
            raise ValueError('planner must return a structured plan')
        specialists = plan.get('specialists', [])
        if not isinstance(specialists, list):
            raise ValueError('planner must return a list of specialists')
        if not specialists:
            answer = plan.get('answer')
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError('planner returned neither an answer nor specialist objectives')
            return {'answer': answer}
        for item in specialists:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) and item[key].strip() for key in ('role', 'objective')
            ):
                raise ValueError('each specialist needs a role and objective')
            if item['objective'].strip() == str(objective).strip():
                raise ValueError('specialist objective repeats the parent objective')
        subtasks = [{'title': item['objective'], 'role': item['role'], 'skill': 'plan_and_delegate',
                     'input': {'objective': item['objective']}} for item in specialists]
    if not subtasks:
        return {'results': []}
    child_ids = []
    with ctx.delegation_batch():
        for index, subtask in enumerate(subtasks):
            title = subtask.get('title') or ('subtask-' + str(index))
            skill_name = subtask.get('skill') or 'echo'
            sub_input = subtask.get('input') or {}
            role = subtask.get('role') or skill_name
            agent = ctx.spawn(role, [skill_name])
            child_id = ctx.delegate(title, skill_name, sub_input, agent_id=agent['id'])
            child_ids.append(child_id)
        ctx.checkpoint({'child_ids': child_ids})
    return ctx.defer(child_ids)
