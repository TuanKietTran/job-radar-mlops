'''Pure-stdlib text similarity for radar matching.

Transparent heuristic only: no external models, no claimed ML accuracy.
'''
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter

_STOPWORDS = frozenset('a an the and or of to in on for with by at from as is are was were be been it its this that these those we you they he she i do does did have has had not no yes if then than so such into over under between through during before after'.split())
_TOKEN_RE = re.compile(r'[a-z0-9]+(?:[._-][a-z0-9]+)*')


def tokenize(text):
    if not text:
        return []
    found = _TOKEN_RE.findall(str(text).lower())
    return [t for t in found if t not in _STOPWORDS and len(t) > 1]


def _tf(tokens):
    counts = Counter(tokens)
    n = len(tokens)
    return {t: v / n for t, v in counts.items()}


def _idf(term, docs):
    df = sum(1 for d in docs if term in d)
    return math.log(3.0 / (1.0 + df)) + 1.0


def similarity(a, b):
    ta = tokenize(a)
    tb = tokenize(b)
    if not ta or not tb:
        return 0.0
    fa = _tf(ta)
    fb = _tf(tb)
    va = {}
    vb = {}
    for t in set(fa) | set(fb):
        w = _idf(t, (fa, fb))
        if t in fa:
            va[t] = fa[t] * w
        if t in fb:
            vb[t] = fb[t] * w
    dot = sum(va[t] * vb[t] for t in va.keys() & vb.keys())
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def hash_vector(text, dim=256):
    vec = [0.0] * dim
    for token, weight in _tf(tokenize(text)).items():
        idx = int(hashlib.md5(token.encode('utf-8')).hexdigest(), 16) % dim
        vec[idx] += weight
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return vec
    return [v / norm for v in vec]


def cosine(a, b):
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))
