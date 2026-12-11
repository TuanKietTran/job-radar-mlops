'''Deterministic skill extraction from job titles and descriptions.

No network, no model: a fixed vocabulary maps each canonical skill to
one regex. Most patterns are word-boundary, case-insensitive matches.
Ambiguous words are stricter: go only as golang, capital Go in a list
or before a role word; react only as React.js, React Native, capital
React in a list or before a role word; spring only as Spring Boot and
friends, or capital Spring in a list; swift only as SwiftUI, capital
Swift in a list or before a role word. That keeps lets go, trust,
Spring 2026 internship and react quickly from matching.

Accepted traps: spark as a verb, java as coffee, ml as an abbreviation
and torch on its own can still match. Lowercase react, spring, go and
swift in ordinary prose are intentionally not matched.
'''

from __future__ import annotations

import re

__all__ = ['extract_skills']

_B = chr(92) + 'b'
_S = chr(92) + 's'
_W = chr(92) + 'w'
_DOT = chr(92) + '.'
_PLUS = chr(92) + '+'


def _w(text):
    return _B + text + _B


def _phrase(*words):
    return _B + (_S + '+').join(words) + _B


_GO = ('(?i:' + _w('golang') + ')' + '|' + '(?-i:' + _B + 'Go' + _S + '+(?i:developer|engineer|backend|programmer|software|dev)' + _B + ')' + '|' + '(?-i:' + _B + 'Go(?=' + _S + '*[,|/]))' + '|' + '(?-i:(?:[,|/]' + _S + '*)Go' + _B + ')')
_REACT = ('(?i:' + _B + 'react' + _DOT + 'js' + _B + '|' + _B + 'react' + _S + '+native' + _B + ')' + '|' + '(?-i:' + _B + 'React' + _S + '+(?i:developer|engineer|frontend|front-end|native|js)' + _B + ')' + '|' + '(?-i:' + _B + 'React(?=' + _S + '*[,|/]))' + '|' + '(?-i:(?:[,|/]' + _S + '*)React' + _B + ')')
_SPRING = ('(?-i:' + _B + 'Spring' + _S + '+(?i:boot|framework|mvc|cloud|data|security|batch)' + _B + ')' + '|' + '(?-i:' + _B + 'Spring(?=' + _S + '*[,|/]))' + '|' + '(?-i:(?:[,|/]' + _S + '*)Spring' + _B + ')')
_SWIFT = ('(?-i:' + _B + 'SwiftUI' + _B + ')' + '|' + '(?-i:' + _B + 'Swift' + _S + '+(?i:developer|engineer|ios|programmer)' + _B + ')' + '|' + '(?-i:' + _B + 'Swift(?=' + _S + '*[,|/]))' + '|' + '(?-i:(?:[,|/]' + _S + '*)Swift' + _B + ')')

_VOCAB = {
    'python': _w('python') + '|' + _w('python3'),
    'go': _GO,
    'rust': _w('rust'),
    'typescript': _w('typescript'),
    'javascript': _w('javascript'),
    'java': _w('java'),
    'kotlin': _w('kotlin'),
    'swift': _SWIFT,
    'c++': _B + 'c' + _PLUS + _PLUS + '(?!' + _W + ')',
    'c#': _B + 'c#' + '(?!' + _W + ')',
    'ruby': _w('ruby'),
    'php': _w('php'),
    'scala': _w('scala'),
    'elixir': _w('elixir'),
    'sql': _w('sql'),
    'react': _REACT,
    'vue': _w('vue'),
    'nuxt': _w('nuxt'),
    'next.js': _B + 'next' + _DOT + '?js' + _B + '|' + _w('nextjs'),
    'svelte': _w('svelte'),
    'angular': _w('angular'),
    'node.js': _B + 'node' + _DOT + '?js' + _B + '|' + _w('nodejs'),
    'django': _w('django'),
    'fastapi': _w('fastapi'),
    'flask': _w('flask'),
    'rails': _w('rails') + '|' + _phrase('ruby', 'on', 'rails'),
    'spring': _SPRING,
    'graphql': _w('graphql'),
    'postgres': _B + 'postgres(?:ql)?' + _B,
    'mysql': _w('mysql'),
    'sqlite': _w('sqlite'),
    'redis': _w('redis'),
    'kafka': _w('kafka'),
    'spark': _w('spark'),
    'airflow': _w('airflow'),
    'dbt': _w('dbt'),
    'pytorch': _w('pytorch') + '|' + _w('torch'),
    'tensorflow': _w('tensorflow'),
    'llm': _w('llm') + '|' + _w('llms') + '|' + _phrase('large', 'language', 'model') + '|' + _phrase('large', 'language', 'models'),
    'mlops': _w('mlops'),
    'kubernetes': _w('kubernetes') + '|' + _w('k8s'),
    'docker': _w('docker'),
    'terraform': _w('terraform'),
    'aws': _w('aws') + '|' + _phrase('amazon', 'web', 'services'),
    'gcp': _w('gcp') + '|' + _phrase('google', 'cloud', 'platform'),
    'azure': _w('azure'),
    'cloudflare': _w('cloudflare'),
    'linux': _w('linux'),
    'ios': _w('ios'),
    'android': _w('android'),
    'data engineering': _phrase('data', 'engineering') + '|' + _B + 'data' + _S + '+engineers?' + _B,
    'machine learning': _phrase('machine', 'learning') + '|' + _w('ml'),
}

_COMPILED = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in _VOCAB.items()}


def extract_skills(title: str, description: str, limit: int = 15) -> list[str]:
    text = ' '.join([title or '', description or ''])
    if limit is None or limit <= 0:
        return []
    hits = []
    for index, (name, pattern) in enumerate(_COMPILED.items()):
        match = pattern.search(text)
        if match is not None:
            hits.append((match.start(), index, name))
    hits.sort()
    return [name for _, _, name in hits[:limit]]
