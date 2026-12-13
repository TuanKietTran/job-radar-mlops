'''CV profile variants: import a PDF, extract its text, parse fields, store as a variant.'''
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from radar.audit import record
from radar.config import load_settings
from radar.db import dumps, new_id, now, row_to_dict
from radar.matching.text import similarity, tokenize

TECH_TERMS = ['python', 'go', 'java', 'javascript', 'typescript', 'react', 'vue', 'angular', 'node', 'nodejs', 'express', 'next.js', 'fastapi', 'django', 'flask', 'spring', 'spring boot', '.net', 'dotnet', 'c#', 'c++', 'rust', 'ruby', 'php', 'laravel', 'swift', 'kotlin', 'scala', 'docker', 'kubernetes', 'helm', 'terraform', 'ansible', 'jenkins', 'gitlab', 'github actions', 'ci/cd', 'aws', 'gcp', 'azure', 'linux', 'bash', 'shell', 'postgresql', 'postgres', 'mysql', 'mariadb', 'sqlite', 'mongodb', 'redis', 'kafka', 'rabbitmq', 'elasticsearch', 'prometheus', 'grafana', 'nginx', 'git', 'github', 'jira', 'selenium', 'playwright', 'pytest', 'jest', 'cypress', 'airflow', 'spark', 'pandas', 'numpy', 'tensorflow', 'pytorch', 'scikit-learn', 'langchain', 'ollama', 'microservices', 'rest', 'graphql', 'grpc', 'oauth', 'jwt', 'sql', 'nosql', 'etl', 'argocd', 'vault', 'istio', 'envoy', 'consul', 'nomad', 'haproxy']

_NAME_EXCLUDE_WORDS = frozenset(['engineer', 'developer', 'devops', 'manager', 'designer', 'analyst', 'consultant', 'architect', 'lead', 'senior', 'junior', 'intern', 'curriculum', 'vitae', 'resume', 'cv', 'profile', 'software'])
_LOCATION_WORDS = ('vietnam', 'ho chi minh', 'hanoi', 'da nang', 'ha noi')


def _slug(value: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', value.strip().lower()).strip('-')
    return slug or 'unnamed'


def _row(row: sqlite3.Row) -> dict[str, Any]:
    data = row_to_dict(row, ('links', 'skills'))
    if data.get('links') is None:
        data['links'] = []
    if data.get('skills') is None:
        data['skills'] = []
    return data


def cv_dir() -> Path:
    env = os.environ.get('RADAR_CV_DIR')
    if env:
        path = Path(env)
    else:
        path = Path(load_settings().radar_db).parent / 'cv'
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ocr_langs() -> list[str]:
    try:
        proc = subprocess.run(['tesseract', '--list-langs'], capture_output=True, text=True, timeout=30)
    except Exception:
        return ['eng']
    langs = [line.strip().lower() for line in (proc.stdout + chr(10) + proc.stderr).splitlines()]
    return [lang for lang in langs if lang]


def extract_text(pdf_path: str | Path) -> tuple[str, str]:
    path = Path(pdf_path)
    text = ''
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or '')
        text = chr(10).join(parts)
    except Exception:
        text = ''
    if len(''.join(text.split())) >= 200:
        return (text, 'pdf-text')
    if not shutil.which('pdftoppm') or not shutil.which('tesseract'):
        raise ValueError('PDF has no text layer and OCR tools are not installed')
    langs = _ocr_langs()
    lang = 'eng+vie' if 'vie' in langs else 'eng'
    with tempfile.TemporaryDirectory() as tmp:
        prefix = str(Path(tmp) / 'page')
        subprocess.run(['pdftoppm', '-r', '200', '-png', str(path), prefix], check=True, timeout=120)
        images = sorted(Path(tmp).glob('page-*.png'))
        parts = []
        for image in images:
            proc = subprocess.run(['tesseract', str(image), 'stdout', '-l', lang], capture_output=True, text=True, timeout=120)
            parts.append(proc.stdout)
        return (chr(10).join(parts), 'ocr')

def _looks_like_name(line: str) -> bool:
    words = line.split()
    if len(words) < 2 or len(words) > 5:
        return False
    if any(not word.replace('-', '').replace('.', '').isalpha() for word in words):
        return False
    if any(ch.isdigit() for ch in line):
        return False
    if '@' in line or 'http' in line:
        return False
    lower = line.lower()
    if any(role in lower for role in _NAME_EXCLUDE_WORDS):
        return False
    titled = all(word[0].isupper() for word in words) or line.isupper()
    return titled


def _find_email(text: str) -> str | None:
    for token in text.replace(',', ' ').replace(';', ' ').split():
        token = token.strip('()<>[]{}')
        if '@' not in token:
            continue
        local, _, domain = token.rpartition('@')
        if local and '.' in domain and len(domain.rsplit('.', 1)[-1]) >= 2:
            return token.strip('.,')
    return None


def _find_phone(text: str) -> str | None:
    for raw in text.splitlines():
        parts = [raw]
        for sep in (' - ', ' | ', ', '):
            expanded: list[str] = []
            for part in parts:
                expanded.extend(part.split(sep))
            parts = expanded
        for part in parts:
            line = part.strip()
            if not line or len(line) > 30:
                continue
            digits = ''.join(ch for ch in line if ch.isdigit())
            if 9 <= len(digits) <= 15:
                if ':' in line:
                    line = line.split(':', 1)[1].strip()
                return line
    return None


def _find_links(text: str) -> list[str]:
    links: list[str] = []
    for token in text.split():
        if token.startswith('http://') or token.startswith('https://'):
            clean = token.strip('.,);]}')
            if clean not in links:
                links.append(clean)
    return links


def _term_in(term: str, hay: str) -> bool:
    if term in ('c#', 'c++', '.net', 'next.js'):
        return term in hay
    cleaned = ''.join(ch if ch.isalnum() or ch == '/' else ' ' for ch in hay)
    padded = ' ' + cleaned + ' '
    return (' ' + term + ' ') in padded


def parse_cv(text: str) -> dict[str, Any]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    full_name = None
    name_idx = -1
    for i, line in enumerate(lines[:6]):
        if _looks_like_name(line):
            full_name = line
            name_idx = i
            break
    email = _find_email(text)
    phone = _find_phone(text)
    links = _find_links(text)
    location = None
    for line in lines:
        low = line.lower()
        if any(loc in low for loc in _LOCATION_WORDS):
            for segment in line.replace(' | ', ' - ').split(' - '):
                if any(loc in segment.lower() for loc in _LOCATION_WORDS):
                    location = segment.strip().strip(',')
                    break
            if location is None:
                location = line
            break
    section_start = None
    for i, line in enumerate(lines):
        low = line.lower().strip(': ')
        if low in ('skills', 'technical skills', 'technologies', 'tech stack', 'core skills', 'technical expertise'):
            section_start = i
            break
    if section_start is not None:
        section_lines: list[str] = []
        for line in lines[section_start + 1:]:
            if line.isupper() and len(line) < 40 and line.replace(' ', '').isalpha():
                break
            section_lines.append(line)
        hay = ' '.join(section_lines).lower()
        if not hay.strip():
            hay = text.lower()
    else:
        hay = text.lower()
    skills = [term for term in TECH_TERMS if _term_in(term, hay)]
    headline = None
    start = name_idx + 1 if name_idx >= 0 else 0
    for line in lines[start:]:
        if '@' in line or 'http' in line:
            continue
        low = line.lower()
        if 'linkedin' in low or 'github' in low or '.com' in low:
            continue
        if '/' in line and ' ' not in line:
            continue
        if phone and phone in line:
            continue
        if len(line) < 3:
            continue
        headline = line
        break
    summary = ''
    for line in lines[start + 1:]:
        if len(line) >= 60 and not line.isupper():
            summary = line
            break
    return {'full_name': full_name, 'email': email, 'phone': phone, 'location': location, 'links': links, 'skills': skills, 'headline': headline, 'summary': summary}

def import_cv(conn: sqlite3.Connection, name: str, *, text: str | None = None, pdf_path: str | Path | None = None, source: str | None = None, make_default: bool = False) -> dict[str, Any]:
    if not name or not str(name).strip():
        raise ValueError('name is required')
    if text is None and pdf_path is None:
        raise ValueError('text or pdf_path is required')
    name = str(name).strip()
    cv_file = None
    if pdf_path is not None:
        dest = cv_dir() / (_slug(name) + '.pdf')
        shutil.copyfile(str(pdf_path), str(dest))
        cv_file = str(dest)
        text, method = extract_text(pdf_path)
    else:
        method = 'provided'
    if text is None:
        text = ''
    parsed = parse_cv(text)
    ts = now()
    existing = conn.execute('SELECT id, created_at, is_default FROM profile_variants WHERE name = ?', (name,)).fetchone()
    if existing:
        variant_id = existing['id']
        created = existing['created_at']
        keep_default = int(existing['is_default'] or 0)
    else:
        variant_id = new_id('cv')
        created = ts
        keep_default = 0
    is_default = 1 if make_default else keep_default
    if make_default:
        conn.execute('UPDATE profile_variants SET is_default = 0')
    conn.execute('INSERT INTO profile_variants (id, name, headline, summary, full_name, email, phone, location, links, skills, cv_file, cv_text, text_method, source, is_default, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET headline=excluded.headline, summary=excluded.summary, full_name=excluded.full_name, email=excluded.email, phone=excluded.phone, location=excluded.location, links=excluded.links, skills=excluded.skills, cv_file=COALESCE(excluded.cv_file, profile_variants.cv_file), cv_text=excluded.cv_text, text_method=excluded.text_method, source=excluded.source, is_default=excluded.is_default, updated_at=excluded.updated_at', (variant_id, name, parsed['headline'], parsed['summary'], parsed['full_name'], parsed['email'], parsed['phone'], parsed['location'], dumps(parsed['links']), dumps(parsed['skills']), cv_file, text, method, source, is_default, created, ts))
    record(conn, 'owner', 'profile.variant.import', variant_id, {'name': name, 'text_method': method, 'text_chars': len(text)})
    conn.commit()
    result = get_variant(conn, variant_id)
    assert result is not None
    return result


def list_variants(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute('SELECT id, name, headline, summary, full_name, email, phone, location, links, skills, cv_file, text_method, source, is_default, created_at, updated_at, length(cv_text) AS text_chars FROM profile_variants ORDER BY name').fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        data = row_to_dict(row, ('links', 'skills'))
        data['text_chars'] = int(data.get('text_chars') or 0)
        out.append(data)
    return out


def get_variant(conn: sqlite3.Connection, variant_id_or_name: str) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM profile_variants WHERE id = ? OR name = ?', (variant_id_or_name, variant_id_or_name)).fetchone()
    if row is None:
        return None
    return _row(row)


def delete_variant(conn: sqlite3.Connection, variant_id: str) -> bool:
    cur = conn.execute('DELETE FROM profile_variants WHERE id = ?', (variant_id,))
    conn.commit()
    return cur.rowcount > 0


def variant_facts(conn: sqlite3.Connection, variant_id: str) -> list[dict[str, Any]]:
    variant = get_variant(conn, variant_id)
    if variant is None:
        return []
    facts: list[dict[str, Any]] = []
    n = 0
    for raw in (variant.get('cv_text') or '').splitlines():
        line = raw.strip()
        if len(line) < 25:
            continue
        if '@' in line or 'http' in line:
            continue
        facts.append({'id': 'cv:' + variant_id + ':' + str(n), 'kind': 'cv', 'text': line, 'source': 'cv:' + str(variant.get('name') or '')})
        n += 1
    return facts


_ROLE_WORDS = frozenset(['devops', 'backend', 'frontend', 'data', 'ml', 'sre', 'cloud', 'fullstack', 'platform', 'mobile', 'security', 'qa', 'ai'])


def _norm_token(token: str) -> str:
    return token.replace('-', '').replace('_', '').replace('.', '')


def _tokens(text: str) -> list[str]:
    return [_norm_token(t) for t in tokenize(text or '')]


def _skill_key(skill: str) -> str:
    key = skill.lower().replace('-', '').replace('_', '').replace('.', '').replace(' ', '')
    if key in ('net', 'dotnet'):
        return 'dotnet'
    if key in ('node', 'nodejs'):
        return 'node'
    return key


def _skill_present(skill: str, variant_skills: set[str], variant_hay: str, variant_token_keys: set[str]) -> bool:
    if skill in variant_skills:
        return True
    if _term_in(skill, variant_hay):
        return True
    return _skill_key(skill) in variant_token_keys


def best_variant_for(conn: sqlite3.Connection, opp: dict) -> dict[str, Any] | None:
    variants = list_variants(conn)
    if not variants:
        return None
    opp = opp or {}
    title = str(opp.get('title') or '')
    description = str(opp.get('description') or '')
    opp_text = ' '.join([title, description])
    opp_skills = []
    for raw in (opp.get('skills') or []):
        skill = str(raw).strip().lower()
        if skill and skill not in opp_skills:
            opp_skills.append(skill)
    job_text = opp_text.lower()
    job_skills = list(opp_skills)
    for term in TECH_TERMS:
        if term not in job_skills and _term_in(term, job_text):
            job_skills.append(term)
    title_tokens = []
    for token in _tokens(title):
        if token not in title_tokens:
            title_tokens.append(token)
    best = None
    best_key = None
    for summary_variant in variants:
        variant = get_variant(conn, summary_variant['id'])
        if variant is None:
            continue
        cv_text = variant.get('cv_text') or ''
        headline = str(variant.get('headline') or '')
        name = str(variant.get('name') or '')
        variant_tokens = set(_tokens(' '.join([headline, name, cv_text[:300]])))
        matched_roles = []
        matched_other = []
        for token in title_tokens:
            if token not in variant_tokens:
                continue
            if token in _ROLE_WORDS:
                matched_roles.append(token)
            else:
                matched_other.append(token)
        weighted_total = 0
        for token in title_tokens:
            weighted_total += 2 if token in _ROLE_WORDS else 1
        weighted_matched = len(matched_other)
        for token in matched_roles:
            weighted_matched += 2
        title_score = 40.0 * weighted_matched / weighted_total if weighted_total else 0.0
        variant_skills = set()
        for raw in (variant.get('skills') or []):
            variant_skills.add(str(raw).lower())
        variant_hay = ' '.join([str(s) for s in (variant.get('skills') or [])] + [cv_text]).lower()
        variant_token_keys = set()
        for token in _tokens(variant_hay):
            variant_token_keys.add(_skill_key(token))
        matched_skills = []
        for skill in job_skills:
            if _skill_present(skill, variant_skills, variant_hay, variant_token_keys):
                matched_skills.append(skill)
        skills_score = 40.0 * len(matched_skills) / len(job_skills) if job_skills else 0.0
        sim = similarity(cv_text, opp_text)
        text_score = 20.0 * sim
        fit = int(round(title_score + skills_score + text_score))
        fit = max(0, min(100, fit))
        key = (fit, 1 if variant.get('is_default') else 0)
        if best_key is None or key > best_key:
            best_key = key
            reasons = []
            for word in matched_roles:
                reasons.append('matches role word: ' + word)
            for skill in matched_skills:
                reasons.append('matches skill: ' + skill)
            reasons.append('title ' + str(int(round(title_score))) + '/40, skills ' + str(int(round(skills_score))) + '/40, text ' + str(int(round(text_score))) + '/20')
            if not matched_roles and not matched_skills:
                reasons.append('no matched role words or skills')
            best = dict(variant)
            best['fit_score'] = fit
            best['fit_reasons'] = reasons
    return best

