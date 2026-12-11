'''Explainable matching scorer.

Transparent heuristic only: no external models, no claimed ML accuracy.
Each component is 0..1; the total is a weighted sum scaled to 0..100.
'''
from __future__ import annotations

import re
from datetime import datetime, timezone

from .text import similarity

DEFAULT_WEIGHTS = {
    'skills': 0.30,
    'semantic': 0.20,
    'experience': 0.15,
    'budget': 0.10,
    'deadline': 0.10,
    'complexity': 0.05,
    'history': 0.10,
}

_SENIORITY = [
    ('principal', 8.0),
    ('lead', 7.0),
    ('staff', 6.0),
    ('senior', 5.0),
    ('mid', 3.0),
    ('junior', 1.0),
    ('entry', 0.0),
    ('intern', 0.0),
]


def _norm(value):
    return re.sub('[^a-z0-9]+', ' ', str(value or '').lower()).strip()


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _skill_map(profile):
    result = {}
    for skill in _as_list((profile or {}).get('skills')):
        if not isinstance(skill, dict) or not skill.get('name'):
            continue
        level = skill.get('level') or 0
        years = skill.get('years') or 0
        result[_norm(skill['name'])] = {'level': level, 'years': years}
    for item in _as_list((profile or {}).get('portfolio')):
        if not isinstance(item, dict):
            continue
        for tech in _as_list(item.get('technologies')):
            name = _norm(tech)
            if name and name not in result:
                result[name] = {'level': 3, 'years': 0}
    return result


def _match_skill(required, skills):
    req = _norm(required)
    if not req:
        return None
    if req in skills:
        return skills[req]
    req_tokens = set(req.split())
    for name, info in skills.items():
        tokens = set(name.split())
        if req_tokens and tokens and (req_tokens <= tokens or tokens <= req_tokens):
            return info
        if req_tokens and tokens and len(req_tokens & tokens) / len(req_tokens) >= 0.5:
            return info
    return None


def _implied_years(text):
    lowered = _norm(text)
    years = 0.0
    for keyword, needed in _SENIORITY:
        if keyword in lowered:
            years = max(years, needed)
    tokens = lowered.split()
    for i, token in enumerate(tokens):
        if token.isdigit() and i + 1 < len(tokens) and tokens[i + 1].startswith('year'):
            years = max(years, float(token))
    return years


def _parse_date(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _opp_text(opp):
    parts = [opp.get('title') or '', opp.get('description') or '']
    parts.extend(str(x) for x in _as_list(opp.get('requirements')))
    parts.extend(str(x) for x in _as_list(opp.get('deliverables')))
    parts.extend(str(x) for x in _as_list(opp.get('skills')))
    return ' '.join(p for p in parts if p)


def _profile_text(profile):
    parts = [profile.get('headline') or '', profile.get('summary') or '']
    for entry in _as_list(profile.get('experience')):
        if isinstance(entry, dict):
            parts.append(str(entry.get('title') or ''))
            parts.append(str(entry.get('summary') or ''))
    for item in _as_list(profile.get('portfolio')):
        if isinstance(item, dict):
            parts.append(str(item.get('title') or ''))
            parts.append(str(item.get('summary') or ''))
            parts.extend(str(x) for x in _as_list(item.get('technologies')))
    return ' '.join(p for p in parts if p)


def score(opp, profile, history=None, weights=None, now=None):
    opp = dict(opp or {})
    profile = dict(profile or {})
    history = list(history or [])
    current = now or datetime.now(timezone.utc)
    if isinstance(current, str):
        current = _parse_date(current) or datetime.now(timezone.utc)
    hard_fail = []
    category = str(opp.get('category') or '').strip()
    excluded = {_norm(c) for c in _as_list(profile.get('excluded_categories'))}
    if category and _norm(category) in excluded:
        hard_fail.append('category ' + category + ' is excluded by the profile')
    locations = [str(x) for x in _as_list(profile.get('locations')) if str(x).strip()]
    location = str(opp.get('location') or '').strip()
    if locations and location and not opp.get('remote'):
        loc_norm = _norm(location)
        allowed = {_norm(x) for x in locations}
        if loc_norm not in allowed and not any(a in loc_norm or loc_norm in a for a in allowed):
            hard_fail.append('location ' + location + ' is not in allowed locations ' + ', '.join(locations))
    deadline = _parse_date(opp.get('deadline'))
    if deadline is not None and deadline < current:
        hard_fail.append('deadline ' + str(opp.get('deadline')) + ' has passed')
    skills = _skill_map(profile)
    required = [str(s) for s in _as_list(opp.get('skills')) if str(s).strip()]
    if required:
        covered = 0
        weighted = 0.0
        matched_years = []
        for req in required:
            info = _match_skill(req, skills)
            if info is None:
                continue
            covered += 1
            weighted += max(0.0, min(1.0, float(info['level']) / 5.0))
            if float(info['years']) > 0:
                matched_years.append(float(info['years']))
        skills_score = weighted / len(required)
    else:
        covered = 0
        matched_years = []
        skills_score = 0.5
    semantic_score = similarity(_opp_text(opp), _profile_text(profile))
    implied = _implied_years(_opp_text(opp))
    if matched_years:
        avg_years = sum(matched_years) / len(matched_years)
        experience_score = min(1.0, avg_years / implied) if implied > 0 else min(1.0, avg_years / 5.0)
    elif implied > 0:
        avg_years = 0.0
        experience_score = 0.25
    else:
        avg_years = 0.0
        experience_score = 0.5
    rate = profile.get('rate_min')
    budget_min = opp.get('budget_min')
    budget_max = opp.get('budget_max')
    budget_known = budget_min is not None or budget_max is not None
    if not budget_known:
        budget_score = 0.5
    elif rate is None:
        budget_score = 0.7
    elif budget_max is not None:
        if budget_max >= rate:
            budget_score = 1.0
        elif budget_min is not None and budget_min >= rate:
            budget_score = 0.8
        else:
            budget_score = 0.2 + 0.8 * max(0.0, min(1.0, float(budget_max) / float(rate)))
    elif budget_min is not None:
        budget_score = 1.0 if budget_min >= rate else 0.2 + 0.8 * max(0.0, min(1.0, float(budget_min) / float(rate)))
    else:
        budget_score = 0.5
    if deadline is None:
        deadline_score = 0.7
        days_left = None
    else:
        days_left = (deadline - current).total_seconds() / 86400.0
        if days_left < 3:
            deadline_score = 0.2
        elif days_left < 7:
            deadline_score = 0.5
        elif days_left < 14:
            deadline_score = 0.75
        else:
            deadline_score = 1.0
    item_count = len(_as_list(opp.get('requirements'))) + len(_as_list(opp.get('deliverables')))
    hours = profile.get('availability_hours_per_week')
    if item_count <= 6:
        complexity_score = 1.0
    elif item_count <= 10:
        complexity_score = 0.8
    elif item_count <= 15:
        complexity_score = 0.6
    else:
        complexity_score = 0.4
    if hours is not None and float(hours) < 20 and item_count > 8:
        complexity_score = max(0.1, complexity_score - 0.2)
    if history:
        same_category = [h for h in history if category and _norm(h.get('category')) == _norm(category)]
        pool = same_category if same_category else history
        wins = sum(1 for h in pool if str(h.get('status') or '').lower() == 'won')
        total_hist = len(pool)
        history_score = wins / total_hist if total_hist else 0.5
    else:
        total_hist = 0
        wins = 0
        history_score = 0.5
    components = {
        'skills': round(float(skills_score), 4),
        'semantic': round(float(semantic_score), 4),
        'experience': round(float(experience_score), 4),
        'budget': round(float(budget_score), 4),
        'deadline': round(float(deadline_score), 4),
        'complexity': round(float(complexity_score), 4),
        'history': round(float(history_score), 4),
    }
    merged = dict(DEFAULT_WEIGHTS)
    if weights:
        merged.update({k: float(v) for k, v in weights.items() if k in merged})
    total_weight = sum(merged.values())
    if total_weight > 0:
        merged = {k: v / total_weight for k, v in merged.items()}
    total = sum(merged[k] * components[k] for k in components)
    final_score = 0.0 if hard_fail else round(total * 100.0, 2)
    confidence = 0.9
    if not budget_known:
        confidence -= 0.15
    if not required:
        confidence -= 0.10
    if not history:
        confidence -= 0.10
    if deadline is None:
        confidence -= 0.05
    confidence = max(0.3, min(0.95, confidence))
    if hard_fail:
        confidence = 0.9
    explanation = []
    for reason in hard_fail:
        explanation.append('Hard fail: ' + reason + '.')
    explanation.append('Skills: ' + str(covered) + ' of ' + str(len(required)) + ' required skills covered (score ' + str(components['skills']) + ').')
    explanation.append('Semantic: opportunity text matches profile text with similarity ' + str(components['semantic']) + '.')
    explanation.append('Experience: average ' + str(round(avg_years, 1)) + ' years on matched skills vs ' + str(round(implied, 1)) + ' implied years (score ' + str(components['experience']) + ').')
    if budget_known:
        explanation.append('Budget: budget_min ' + str(budget_min) + ', budget_max ' + str(budget_max) + ' vs rate_min ' + str(rate) + ' (score ' + str(components['budget']) + ').')
    else:
        explanation.append('Budget: no budget given, scored neutrally at 0.5 and confidence lowered.')
    if days_left is None:
        explanation.append('Deadline: no deadline given (score 0.7).')
    else:
        explanation.append('Deadline: ' + str(round(days_left, 1)) + ' days left (score ' + str(components['deadline']) + ').')
    explanation.append('Complexity: ' + str(item_count) + ' requirements plus deliverables vs ' + str(hours) + ' available hours per week (score ' + str(components['complexity']) + ').')
    explanation.append('History: ' + str(wins) + ' won of ' + str(total_hist) + ' past opportunities in this category (score ' + str(components['history']) + ').')
    return {
        'score': final_score,
        'components': components,
        'weights': {k: round(v, 4) for k, v in merged.items()},
        'explanation': explanation,
        'confidence': round(float(confidence), 4),
        'hard_fail': hard_fail,
    }
