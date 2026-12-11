'''ATS application-form adapter for public company forms.'''
from __future__ import annotations
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from .adapters import register
from .base import Field, Result, SubmissionAdapter
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
CAPTCHA_SELECTORS = (
    'iframe[title="reCAPTCHA"]',
    'iframe[src*="recaptcha"]',
    'iframe[src*="hcaptcha"]',
    '[data-testid="captcha"]',
    '.g-recaptcha',
    '#captcha',
)
SUBMIT_SELECTORS = (
    'button[type=submit]',
    'input[type=submit]',
    'button:has-text("Submit Application")',
    'button:has-text("Submit")',
    'button:has-text("Apply")',
)
ATS_PATTERNS = {
    'greenhouse': (r'boards\.greenhouse\.io/', r'job-boards\.greenhouse\.io/', r'greenhouse\.io/.*jobs/'),
    'lever': (r'jobs\.lever\.co/',),
    'ashby': (r'jobs\.ashbyhq\.com/',),
    'workable': (r'apply\.workable\.com/',),
}
DEFAULT_ANSWERS = {
    'salary': 'Negotiable',
    'availability': 'Available immediately, remote from Vietnam. Open to relocation (remote preferred; would relocate with visa sponsorship).',
    'work_authorization': None,
}
_CONFIRM_PHRASES = ('thank you', 'application has been received', 'application received', 'submitted', 'we received your application')
def detect_ats(url: str) -> str | None:
    for name, patterns in ATS_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, url or '', re.IGNORECASE):
                return name
    return None
def _clean_url(url: str) -> str:
    return url.strip().rstrip('.,;:!?)]}')
def _lever_url(url: str) -> str:
    if detect_ats(url) != 'lever':
        return url
    stripped = url.rstrip('/')
    if stripped.lower().endswith('/apply'):
        return stripped
    return stripped + '/apply'
def find_apply_url(opp: dict) -> str | None:
    def _is_uuid(s):
        return len(s) == 36 and s[8] == '-' and s[13] == '-' and s[18] == '-' and s[23] == '-' and all(c in '0123456789abcdefABCDEF-' for c in s)
    def _job_url(raw):
        if not raw or '...' in raw or '…' in raw:
            return None
        cleaned = _clean_url(raw).split('?')[0].split('#')[0].rstrip('/')
        if '...' in cleaned or '…' in cleaned:
            return None
        parts = cleaned.split('/')
        if len(parts) < 4:
            return None
        host = parts[2].lower()
        if host == 'jobs.ashbyhq.com':
            if len(parts) == 5 and _is_uuid(parts[4]):
                return cleaned + '/application'
            if len(parts) == 6 and parts[5] == 'application' and _is_uuid(parts[4]):
                return cleaned
            return None
        if host == 'jobs.lever.co':
            if len(parts) == 5 and _is_uuid(parts[4]):
                return _lever_url(cleaned)
            if len(parts) == 6 and parts[5] == 'apply' and _is_uuid(parts[4]):
                return cleaned
            return None
        if host.endswith('greenhouse.io'):
            if len(parts) >= 6 and parts[4] == 'jobs' and parts[5].isdigit():
                return cleaned
            return None
        if host == 'apply.workable.com':
            if len(parts) >= 6 and parts[4] == 'j' and parts[5]:
                return cleaned
            return None
        return None
    def _pick(items, require_score=False):
        if not items:
            return None
        if len(items) == 1 and not require_score:
            return items[0][0]
        title = str(opp.get('title') or '').lower()
        words = set()
        for w in title.replace('|', ' ').replace('-', ' ').split():
            w = w.strip('.,;:()')
            if len(w) >= 4:
                words.add(w)
        scored = []
        for form_url, ctx in items:
            low = ctx.lower()
            score = sum(1 for w in words if w in low)
            scored.append((score, form_url))
        scored.sort(reverse=True)
        if scored[0][0] == 0:
            return None
        if len(scored) > 1 and scored[0][0] == scored[1][0]:
            return None
        return scored[0][1]
    canonical = opp.get('canonical_url') or ''
    if canonical:
        job = _job_url(canonical)
        if job:
            return job
    text = str(opp.get('description') or '')
    raw = opp.get('raw_evidence') or ''
    if isinstance(raw, dict):
        text += ' ' + ' '.join(str(v) for v in raw.values())
    elif isinstance(raw, list):
        text += ' ' + ' '.join(str(v) for v in raw)
    elif raw:
        text += ' ' + str(raw)
    candidates: list[str] = []
    found: list[tuple] = []
    seen: set = set()
    if isinstance(raw, dict):
        apply_url = str(raw.get('apply_url') or '').strip()
        if apply_url and _clean_url(apply_url) not in candidates:
            candidates.append(_clean_url(apply_url))
    url_matches = list(re.finditer(r'https?://\S+', text))
    for i, match in enumerate(url_matches):
        raw_url = match.group(0)
        job = _job_url(raw_url)
        left = url_matches[i - 1].end() if i > 0 else 0
        ctx = text[max(left, match.start() - 250):match.start()]
        if job:
            base = job
            if base.endswith('/application'):
                base = base[:-len('/application')]
            if base.endswith('/apply'):
                base = base[:-len('/apply')]
            if base not in seen:
                seen.add(base)
                found.append((job, ctx))
            continue
        url = _clean_url(raw_url)
        if detect_ats(url):
            continue
        low = url.lower()
        if url not in candidates and ('apply' in low or 'careers' in low or 'jobs' in low):
            candidates.append(url)
    if found:
        return _pick(found)
    if isinstance(raw, dict):
        job = _job_url(str(raw.get('apply_url') or ''))
        if job:
            return job
    from .apply_resolver import resolve_apply_url
    resolved_found: list[tuple] = []
    resolved_seen: set = set()
    for candidate in candidates[:2]:
        if detect_ats(candidate):
            continue
        resolved = resolve_apply_url(candidate)
        job = _job_url(resolved or '')
        if job and job not in resolved_seen:
            resolved_seen.add(job)
            ctx = ''
            for i, m in enumerate(url_matches):
                if _clean_url(m.group(0)) == candidate:
                    left = url_matches[i - 1].end() if i > 0 else 0
                    ctx = text[max(left, m.start() - 250):m.start()]
                    break
            else:
                idx = text.find(candidate)
                ctx = text[max(0, idx - 250):idx] if idx >= 0 else ''
            resolved_found.append((job, ctx))
    return _pick(resolved_found, True)
def _strip_markdown(text: Any) -> str:
    if not text:
        return ''
    out = str(text)
    out = re.sub(r'```.*?```', '', out, flags=re.DOTALL)
    out = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', out)
    out = re.sub(r'#{1,6}\s*', '', out)
    out = re.sub(r'[*_`>]', '', out)
    out = re.sub(r'<[^>]+>', '', out)
    return out.strip()
def _label_text(page: Any, el: Any) -> str:
    parts: list[str] = []
    el_id = None
    for attr in ('aria-label', 'placeholder', 'name', 'id'):
        try:
            value = el.get_attribute(attr)
        except Exception:
            value = None
        if value:
            parts.append(str(value))
            if attr == 'id':
                el_id = value
    if el_id:
        try:
            label = page.query_selector('label[for=' + el_id + ']')
        except Exception:
            label = None
        if label is not None:
            try:
                parts.append(label.inner_text())
            except Exception:
                pass
    return ' '.join(parts).strip()
def _is_required(page: Any, el: Any, label: str) -> bool:
    try:
        if el.get_attribute('required') is not None:
            return True
        if el.get_attribute('aria-required') == 'true':
            return True
    except Exception:
        pass
    return '*' in label
def _is_empty(el: Any) -> bool:
    try:
        return not str(el.input_value() or '').strip()
    except Exception:
        return True
def _fill_el(el: Any, value: Any) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    if not text:
        return False
    try:
        el.fill(text)
        return True
    except Exception:
        pass
    try:
        options = el.query_selector_all('option')
    except Exception:
        options = []
    candidates = []
    for opt in options:
        try:
            opt_text = (opt.inner_text() or '').strip()
        except Exception:
            try:
                opt_text = (opt.text_content() or '').strip()
            except Exception:
                opt_text = ''
        try:
            opt_value = opt.get_attribute('value')
        except Exception:
            opt_value = None
        if not opt_text and opt_value is None:
            continue
        candidates.append((opt_text, opt_value))
    if candidates:
        wanted = text.lower()
        def _rank(item):
            t = (item[0] or '').lower()
            v = (item[1] or '').lower()
            if t == wanted or v == wanted:
                return 0
            if t.startswith(wanted) or v.startswith(wanted):
                return 1
            if t and wanted.startswith(t):
                return 2
            if wanted in t or wanted in v:
                return 3
            if t and t in wanted:
                return 4
            return 5
        best = sorted(candidates, key=_rank)[0]
        if _rank(best) < 5:
            try:
                if best[1] is not None and str(best[1]) != '':
                    el.select_option(value=str(best[1]))
                else:
                    el.select_option(label=best[0])
                return True
            except Exception:
                pass
    try:
        el.select_option(label=text)
        return True
    except Exception:
        pass
    try:
        el.select_option(value=text)
        return True
    except Exception:
        return False
@register
class AtsFormAdapter(SubmissionAdapter):
    name = 'ats_form'
    real = True
    def __init__(self, cv_file: str | None = None, applicant: dict | None = None, dry_run: bool = False, timeout_ms: int = 45000) -> None:
        self.cv_file = cv_file
        self.applicant = applicant or {}
        self.dry_run = dry_run
        self.timeout_ms = timeout_ms
    def inspect(self, opp: dict[str, Any]) -> list[Field]:
        return [
            Field(name='first_name', label='First name', required=True),
            Field(name='last_name', label='Last name', required=True),
            Field(name='email', label='Email', field_type='email', required=True),
            Field(name='phone', label='Phone', field_type='tel', required=True),
            Field(name='resume', label='Resume', field_type='file', required=True),
            Field(name='cover_letter', label='Cover letter', field_type='textarea'),
            Field(name='linkedin', label='LinkedIn', field_type='url'),
            Field(name='location', label='Location'),
        ]
    def _merged_values(self, values: dict[str, Any], proposal: dict[str, Any] | None) -> dict[str, Any]:
        out = dict(values or {})
        app = self.applicant or {}
        full = str(app.get('full_name') or '').strip()
        parts = full.split()
        if not out.get('first_name'):
            if app.get('first_name'):
                out['first_name'] = app['first_name']
            elif parts:
                out['first_name'] = parts[0]
        if not out.get('last_name'):
            if app.get('last_name'):
                out['last_name'] = app['last_name']
            elif len(parts) > 1:
                out['last_name'] = parts[-1]
        for key in ('email', 'phone', 'location', 'linkedin', 'github', 'website'):
            if not out.get(key) and app.get(key):
                out[key] = app[key]
        if not out.get('full_name') and full:
            out['full_name'] = full
        if not out.get('cover_letter'):
            body = None
            if proposal:
                body = proposal.get('body_md') or proposal.get('cover_letter')
            if body:
                out['cover_letter'] = _strip_markdown(body)
        return out
    def map_fields(self, fields: list[Field], proposal: dict[str, Any] | None, profile: dict[str, Any] | None) -> dict[str, Any]:
        values = super().map_fields(fields, proposal, profile)
        return self._merged_values(values, proposal)
    def _real_allowed(self, opp: dict[str, Any]) -> str | None:
        from radar.config import load_settings
        if not load_settings().radar_allow_real_submissions:
            return 'real submissions are disabled (RADAR_ALLOW_REAL_SUBMISSIONS=false)'
        return None
    def submit(self, opp: dict[str, Any], proposal: dict[str, Any] | None, values: dict[str, Any], checkpoint: dict[str, Any] | None = None) -> Result:
        if not self.dry_run:
            blocked = self._real_allowed(opp)
            if blocked is not None:
                return Result(status='failed', error=blocked)
        url = find_apply_url(opp)
        if not url:
            return Result(status='failed', error='no ATS application form linked')
        ats = detect_ats(url) or 'ats'
        if sync_playwright is None:
            return Result(status='failed', error='playwright is not installed')
        if not self.cv_file:
            return Result(status='failed', error='cv_file is required')
        checkpoint = checkpoint or {}
        merged = dict(values or {})
        if checkpoint.get('values'):
            base = dict(checkpoint['values'])
            base.update(merged)
            merged = base
        merged = self._merged_values(merged, proposal)
        answers = checkpoint.get('answers') or {}
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    context = browser.new_context()
                    page = context.new_page()
                    if self.dry_run:
                        def _route(route: Any) -> None:
                            if route.request.method != 'GET':
                                route.abort()
                            else:
                                route.continue_()
                        page.route('**/*', _route)
                    page.goto(url, timeout=self.timeout_ms)
                    for selector in CAPTCHA_SELECTORS:
                        if page.query_selector(selector) is not None:
                            return Result(status='challenge', challenge_kind='captcha', checkpoint={'url': url, 'values': dict(merged)})
                    filled: list[str] = []
                    def _try(selector: str, value: Any, name: str) -> None:
                        if value is None or not str(value).strip():
                            return
                        el = page.query_selector(selector)
                        if el is None:
                            return
                        if _fill_el(el, value) and name not in filled:
                            filled.append(name)
                    if ats == 'greenhouse':
                        _try('#first_name', merged.get('first_name'), 'first_name')
                        _try('#last_name', merged.get('last_name'), 'last_name')
                        _try('#email', merged.get('email'), 'email')
                        _try('#phone', merged.get('phone'), 'phone')
                        _try('#cover_letter', merged.get('cover_letter'), 'cover_letter')
                    elif ats == 'lever':
                        full = merged.get('full_name') or ((merged.get('first_name') or '') + ' ' + (merged.get('last_name') or '')).strip()
                        _try('input[name=name]', full, 'full_name')
                        _try('input[name=email]', merged.get('email'), 'email')
                        _try('input[name=phone]', merged.get('phone'), 'phone')
                        _try('textarea[name=comments]', merged.get('cover_letter'), 'cover_letter')
                    elif ats == 'ashby':
                        full = merged.get('full_name') or ((merged.get('first_name') or '') + ' ' + (merged.get('last_name') or '')).strip()
                        _try('input[name=name]', full, 'full_name')
                        _try('input[name=full_name]', full, 'full_name')
                        _try('input[name=fullName]', full, 'full_name')
                        _try('input[name=first_name]', merged.get('first_name'), 'first_name')
                        _try('input[name=last_name]', merged.get('last_name'), 'last_name')
                        _try('input[name=email]', merged.get('email'), 'email')
                        _try('input[type=email]', merged.get('email'), 'email')
                        _try('input[name=phone]', merged.get('phone'), 'phone')
                        _try('input[type=tel]', merged.get('phone'), 'phone')
                        _try('input[name=linkedin]', merged.get('linkedin'), 'linkedin')
                        _try('input[name=linkedin_url]', merged.get('linkedin'), 'linkedin')
                        _try('input[name=website]', merged.get('website'), 'website')
                        _try('textarea[name=cover_letter]', merged.get('cover_letter'), 'cover_letter')
                        _try('textarea[name=coverLetter]', merged.get('cover_letter'), 'cover_letter')
                    elif ats == 'workable':
                        _try('#firstname', merged.get('first_name'), 'first_name')
                        _try('input[name=firstname]', merged.get('first_name'), 'first_name')
                        _try('input[name=first_name]', merged.get('first_name'), 'first_name')
                        _try('#lastname', merged.get('last_name'), 'last_name')
                        _try('input[name=lastname]', merged.get('last_name'), 'last_name')
                        _try('input[name=last_name]', merged.get('last_name'), 'last_name')
                        _try('#email', merged.get('email'), 'email')
                        _try('input[name=email]', merged.get('email'), 'email')
                        _try('#phone', merged.get('phone'), 'phone')
                        _try('input[name=phone]', merged.get('phone'), 'phone')
                        _try('#cover_letter', merged.get('cover_letter'), 'cover_letter')
                        _try('textarea[name=cover_letter]', merged.get('cover_letter'), 'cover_letter')
                    for el in page.query_selector_all('input[type=file]'):
                        try:
                            if not el.is_visible():
                                continue
                        except Exception:
                            pass
                        try:
                            el.set_input_files(self.cv_file)
                            if 'resume' not in filled:
                                filled.append('resume')
                            break
                        except Exception:
                            pass
                    for el in page.query_selector_all('input, textarea, select'):
                        try:
                            typ = (el.get_attribute('type') or '').lower()
                        except Exception:
                            typ = ''
                        if typ in ('hidden', 'submit', 'button', 'checkbox', 'radio', 'file'):
                            continue
                        try:
                            if not el.is_visible():
                                continue
                        except Exception:
                            continue
                        if not _is_empty(el):
                            continue
                        label = _label_text(page, el)
                        try:
                            key = (label + ' ' + (el.get_attribute('name') or '')).lower()
                        except Exception:
                            key = label.lower()
                        answer = None
                        for ans_label, ans_value in answers.items():
                            if str(ans_label).lower() in key:
                                answer = ans_value
                                break
                        if answer is not None:
                            if _fill_el(el, answer):
                                filled.append(label or 'answer')
                                continue
                            return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'url': url, 'questions': [label or 'answer'], 'values': dict(merged)})
                        if 'salary' in key or 'compensation' in key or 'expected pay' in key:
                            if _fill_el(el, DEFAULT_ANSWERS['salary']):
                                filled.append('salary')
                        elif 'availability' in key or 'start date' in key or 'notice period' in key or 'when can you start' in key:
                            if _fill_el(el, DEFAULT_ANSWERS['availability']):
                                filled.append('availability')
                        elif 'relocat' in key:
                            if _fill_el(el, 'Yes, open to relocation'):
                                filled.append('relocation')
                        elif 'first name' in key or 'firstname' in key:
                            if _fill_el(el, merged.get('first_name')):
                                filled.append('first_name')
                        elif 'last name' in key or 'lastname' in key or 'surname' in key or 'family name' in key:
                            if _fill_el(el, merged.get('last_name')):
                                filled.append('last_name')
                        elif 'full name' in key or key.strip() == 'name':
                            if _fill_el(el, merged.get('full_name') or ((merged.get('first_name') or '') + ' ' + (merged.get('last_name') or '')).strip()):
                                filled.append('full_name')
                        elif 'email' in key:
                            if _fill_el(el, merged.get('email')):
                                filled.append('email')
                        elif 'phone' in key or 'mobile' in key or 'telephone' in key:
                            if _fill_el(el, merged.get('phone')):
                                filled.append('phone')
                        elif 'linkedin' in key:
                            if _fill_el(el, merged.get('linkedin')):
                                filled.append('linkedin')
                        elif 'github' in key:
                            if _fill_el(el, merged.get('github')):
                                filled.append('github')
                        elif 'location' in key or 'city' in key:
                            if _fill_el(el, merged.get('location')):
                                filled.append('location')
                        elif 'website' in key or 'portfolio' in key:
                            if _fill_el(el, merged.get('website')):
                                filled.append('website')
                        elif 'cover letter' in key or 'cover' in key or 'comments' in key:
                            if _fill_el(el, merged.get('cover_letter')):
                                filled.append('cover_letter')
                    questions: list[str] = []
                    for el in page.query_selector_all('input, textarea, select'):
                        try:
                            typ = (el.get_attribute('type') or '').lower()
                        except Exception:
                            typ = ''
                        if typ in ('hidden', 'submit', 'button', 'checkbox', 'radio', 'file'):
                            continue
                        try:
                            if not el.is_visible():
                                continue
                        except Exception:
                            continue
                        if not _is_empty(el):
                            continue
                        label = _label_text(page, el)
                        if _is_required(page, el, label):
                            try:
                                questions.append(label or (el.get_attribute('name') or 'field'))
                            except Exception:
                                questions.append(label or 'field')
                    if questions:
                        return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'url': url, 'questions': questions, 'values': dict(merged)})
                    from radar.config import load_settings
                    opp_id = str(opp.get('id') or opp.get('opportunity_id') or 'opp')
                    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')
                    shot_dir = Path(load_settings().radar_db).parent / 'receipts'
                    shot_dir.mkdir(parents=True, exist_ok=True)
                    shot_path = shot_dir / (opp_id + '-' + ats + '-' + stamp + '.png')
                    page.screenshot(path=str(shot_path), full_page=True)
                    if self.dry_run:
                        return Result(status='challenge', challenge_kind='review', screenshot_path=str(shot_path), checkpoint={'url': url, 'filled': filled, 'dry_run': True})
                    clicked = False
                    for selector in SUBMIT_SELECTORS:
                        btn = page.query_selector(selector)
                        if btn is None:
                            continue
                        try:
                            if not btn.is_visible():
                                continue
                            btn.click()
                            clicked = True
                            break
                        except Exception:
                            continue
                    if not clicked:
                        return Result(status='failed', error='no submit button found', screenshot_path=str(shot_path))
                    confirmed = False
                    for _ in range(30):
                        page.wait_for_timeout(500)
                        try:
                            body = page.content().lower()
                        except Exception:
                            body = ''
                        if '/confirmation' in page.url or '/thanks' in page.url:
                            confirmed = True
                            break
                        if any(p in body for p in _CONFIRM_PHRASES):
                            confirmed = True
                            break
                    page.screenshot(path=str(shot_path), full_page=True)
                    if confirmed:
                        return Result(status='submitted', receipt=ats + ':' + url, screenshot_path=str(shot_path))
                    return Result(status='failed', error='no confirmation seen', screenshot_path=str(shot_path))
                finally:
                    browser.close()
        except Exception as exc:
            return Result(status='failed', error=str(exc)[:300])
