'''ITviec submission adapter for Project Radar.'''
from __future__ import annotations
import time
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
    'iframe[title=reCAPTCHA]',
    'iframe[src*=recaptcha]',
    'iframe[src*=hcaptcha]',
    '[data-testid=captcha]',
    '.g-recaptcha',
    '#captcha',
)
SUBMIT_SELECTORS = (
    'button[type=submit]',
    'input[type=submit]',
    'button:has-text(Submit Application)',
    'button:has-text(Submit)',
)
CLOSED_PHRASES = (
    'job is closed',
    'job closed',
    'this job has expired',
    'job expired',
    'no longer available',
    'position has been closed',
)
CONFIRM_PHRASES = (
    'thank you',
    'application has been received',
    'application received',
    'your application has been sent',
    'application sent',
    'successfully applied',
    'applied successfully',
    'we received your application',
)
APPLY_TEXTS = ('Apply Now', 'Apply')
SEND_TEXTS = ('Submit Application', 'Send Application', 'Submit', 'Send')
def _plain(text: str) -> str:
    out = str(text or '')
    for ch in ('#', '*', '`', '>', '_'):
        out = out.replace(ch, '')
    return ' '.join(out.split())
def _body(page: Any) -> str:
    try:
        return str(page.content() or '').lower()
    except Exception:
        return ''
def _shot_path(opp: dict[str, Any]) -> Path:
    opp_id = str(opp.get('id') or 'unknown')
    ts = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    name = opp_id + '-itviec-' + ts + '.png'
    try:
        from radar.config import load_settings
        base = Path(load_settings().radar_db).parent / 'receipts'
    except Exception:
        base = Path('receipts')
    base.mkdir(parents=True, exist_ok=True)
    return base / name
def _click_apply(page: Any) -> bool:
    try:
        link = page.query_selector('a[href*="job_applications/new"]')
        if link is not None:
            link.click()
            return True
    except Exception:
        pass
    for text in APPLY_TEXTS:
        try:
            btn = page.get_by_role('button', name=text).first
            if btn.is_visible():
                btn.click()
                return True
        except Exception:
            pass
        try:
            link = page.get_by_role('link', name=text).first
            if link.is_visible():
                link.click()
                return True
        except Exception:
            pass
    return False
@register
class ItviecAdapter(SubmissionAdapter):
    name = 'itviec'
    real = True
    def __init__(self, storage_state: dict | None = None, cv_file: str | None = None, applicant: dict | None = None, dry_run: bool = False, timeout_ms: int = 45000, headless: bool = True, **_ignored: Any) -> None:
        self.storage_state = storage_state
        self.cv_file = cv_file
        self.applicant = applicant or {}
        self.dry_run = dry_run
        self.timeout_ms = timeout_ms
        self.headless = headless
    def inspect(self, opp: dict[str, Any]) -> list[Field]:
        return [Field('cv', 'CV', 'file', True), Field('cover_letter', 'Cover letter', 'textarea')]
    def _real_allowed(self, opp: dict[str, Any]) -> str | None:
        try:
            from radar.config import load_settings
            settings = load_settings()
            for attr in ('allow_real_submissions', 'real_submissions_allowed', 'allow_real'):
                if hasattr(settings, attr):
                    if not getattr(settings, attr):
                        return 'real submissions are disabled in settings'
                    return None
            return None
        except Exception:
            return 'could not check real-submission settings'
    def submit(self, opp: dict[str, Any], proposal: dict[str, Any] | None, values: dict[str, Any], checkpoint: dict[str, Any] | None = None) -> Result:
        opp = opp or {}
        proposal = proposal or {}
        values = dict(values or {})
        if checkpoint and checkpoint.get('values'):
            merged = dict(checkpoint['values'])
            merged.update(values)
            values = merged
        answers = {}
        if checkpoint and isinstance(checkpoint.get('answers'), dict):
            answers = dict(checkpoint['answers'])
        url = str(opp.get('canonical_url') or opp.get('url') or '').strip()
        if not self.dry_run:
            blocked = self._real_allowed(opp)
            if blocked:
                return Result(status='failed', error=blocked)
        if self.storage_state is None:
            return Result(status='failed', error='no ITviec session stored: add one on the Credentials page')
        if 'itviec.com' not in url:
            return Result(status='failed', error='not an ITviec job URL')
        if sync_playwright is None:
            return Result(status='failed', error='playwright is not installed')
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=self.headless)
                try:
                    context = browser.new_context(storage_state=self.storage_state, locale='en-US')
                    page = context.new_page()
                    if self.dry_run:
                        page.route('**/*', lambda route: route.abort() if route.request.method != 'GET' else route.continue_())
                    page.goto(url, wait_until='domcontentloaded', timeout=self.timeout_ms)
                    for _ in range(20):
                        if 'just a moment' not in str(page.title() or '').lower():
                            break
                        page.wait_for_timeout(500)
                    title = str(page.title() or '').lower()
                    body = _body(page)
                    # Turnstile script (challenges.cloudflare.com) is embedded on every normal job page; only the interstitial title signals a real challenge.
                    if 'just a moment' in title or 'attention required' in title:
                        shot = _shot_path(opp)
                        try:
                            page.screenshot(path=str(shot), full_page=False)
                        except Exception:
                            pass
                        return Result(status='challenge', challenge_kind='captcha', screenshot_path=str(shot), checkpoint={'url': page.url, 'stage': 'job_page'})
                    for sel in CAPTCHA_SELECTORS:
                        try:
                            if page.query_selector(sel) is not None:
                                return Result(status='challenge', challenge_kind='captcha', checkpoint={'url': page.url, 'stage': 'job_page'})
                        except Exception:
                            pass
                    if '/sign_in' in page.url or '/login' in page.url or 'sign-in' in page.url:
                        return Result(status='challenge', challenge_kind='login_required', checkpoint={'url': page.url})
                    if any(p in body for p in CLOSED_PHRASES):
                        return Result(status='failed', error='job closed')
                    if 'you have applied' in body or 'already applied' in body or 'you applied' in body:
                        return Result(status='submitted', receipt='itviec:already-applied:' + url)
                    on_form = '/job_applications/new' in page.url
                    if not on_form:
                        if not _click_apply(page):
                            if 'sign in to apply' in body or 'please sign in' in body:
                                return Result(status='challenge', challenge_kind='login_required', checkpoint={'url': page.url})
                            return Result(status='failed', error='apply button not found')
                        page.wait_for_timeout(1500)
                    form_url = page.url
                    body = _body(page)
                    if 'just a moment' in str(page.title() or '').lower() or 'attention required' in str(page.title() or '').lower():
                        return Result(status='challenge', challenge_kind='captcha', checkpoint={'url': form_url, 'stage': 'apply_form'})
                    if '/sign_in' in form_url or '/login' in form_url:
                        return Result(status='challenge', challenge_kind='login_required', checkpoint={'url': form_url})
                    filled: list[str] = []
                    file_inputs = page.query_selector_all('input[type=file]')
                    cv_selected = False
                    if not file_inputs:
                        cv_selected = True
                    elif 'selected cv' in body or 'current cv' in body:
                        cv_selected = True
                    if not cv_selected:
                        if not self.cv_file:
                            return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'url': form_url, 'questions': ['CV file']})
                        try:
                            file_inputs[0].set_input_files(self.cv_file)
                            filled.append('cv')
                        except Exception as exc:
                            return Result(status='failed', error=str(exc)[:300])
                    cover = str(values.get('cover_letter') or proposal.get('body_md') or proposal.get('cover_letter') or '')
                    cover_plain = _plain(cover)
                    textarea = page.query_selector('textarea')
                    if textarea is not None and cover_plain:
                        try:
                            maxlen = textarea.get_attribute('maxlength')
                            if maxlen:
                                cover_plain = cover_plain[:int(maxlen)]
                        except Exception:
                            pass
                        textarea.fill(cover_plain)
                        filled.append('cover_letter')
                    unresolved: list[str] = []
                    for field in page.query_selector_all('input[required], textarea[required], select[required]'):
                        try:
                            val = ''
                            try:
                                val = str(field.input_value() or '')
                            except Exception:
                                val = str(field.get_attribute('value') or '')
                            if val.strip():
                                continue
                            label = str(field.get_attribute('aria-label') or field.get_attribute('name') or field.get_attribute('placeholder') or 'field')
                            low = label.lower()
                            default = None
                            if 'salary' in low:
                                default = 'Negotiable'
                            elif 'availab' in low or 'start' in low:
                                default = 'Available immediately, remote from Vietnam. Open to relocation (remote preferred; would relocate with visa sponsorship).'
                            elif label in answers and answers[label]:
                                default = str(answers[label])
                            elif label in values and values[label]:
                                default = str(values[label])
                            if default:
                                field.fill(default)
                                filled.append(label)
                            else:
                                unresolved.append(label)
                        except Exception:
                            continue
                    if unresolved:
                        return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'url': form_url, 'questions': unresolved, 'answers': {label: '' for label in unresolved}})
                    shot = _shot_path(opp)
                    try:
                        page.screenshot(path=str(shot), full_page=True)
                    except Exception:
                        pass
                    if self.dry_run:
                        return Result(status='challenge', challenge_kind='review', screenshot_path=str(shot), checkpoint={'url': form_url, 'filled': filled, 'dry_run': True})
                    clicked = False
                    for text in SEND_TEXTS:
                        try:
                            btn = page.get_by_role('button', name=text).first
                            if btn.is_visible():
                                btn.click(timeout=5000)
                                clicked = True
                                break
                        except Exception:
                            continue
                    if not clicked:
                        for sel in SUBMIT_SELECTORS:
                            try:
                                btn = page.query_selector(sel)
                                if btn is not None:
                                    btn.click()
                                    clicked = True
                                    break
                            except Exception:
                                continue
                    if not clicked:
                        return Result(status='failed', error='no submit button found', screenshot_path=str(shot))
                    confirmed = False
                    for _ in range(30):
                        page.wait_for_timeout(500)
                        body = _body(page)
                        if '/confirmation' in page.url or '/thanks' in page.url:
                            confirmed = True
                            break
                        if any(p in body for p in CONFIRM_PHRASES):
                            confirmed = True
                            break
                    try:
                        page.screenshot(path=str(shot), full_page=True)
                    except Exception:
                        pass
                    if confirmed:
                        return Result(status='submitted', receipt='itviec:' + url, screenshot_path=str(shot))
                    return Result(status='failed', error='no confirmation seen', screenshot_path=str(shot))
                finally:
                    browser.close()
        except Exception as exc:
            return Result(status='failed', error=str(exc)[:300])
