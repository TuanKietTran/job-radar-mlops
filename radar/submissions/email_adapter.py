'''Email submission adapter. Applies by email via the owner SMTP account.'''
from __future__ import annotations
import hashlib
import re
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path
from typing import Any
from .adapters import register
from .base import Result, SubmissionAdapter
_KEYWORDS = ('apply', 'application', 'resume', 'cv', 'send', 'email us', 'hiring', 'jobs', 'careers', 'talent')
_SKIP_LOCAL = {'noreply', 'no-reply', 'privacy', 'support', 'press'}
_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}')
_WORD_RE = re.compile(r'[A-Za-z0-9._%+-]+')
_NL = chr(10)

def _text_of(opp: dict) -> str:
    parts = [str(opp.get('description') or '')]
    raw = opp.get('raw_evidence') or ''
    if isinstance(raw, dict):
        parts.append(' '.join(str(v) for v in raw.values()))
    elif isinstance(raw, list):
        parts.append(' '.join(str(v) for v in raw))
    elif raw:
        parts.append(str(raw))
    return ' '.join(p for p in parts if p)

def _decode_bracket(text: str) -> str:
    out = text
    for token, repl in (('[at]', '@'), ('(at)', '@'), ('[AT]', '@'), ('(AT)', '@'), ('[dot]', '.'), ('(dot)', '.'), ('[DOT]', '.'), ('(DOT)', '.')):
        out = out.replace(' ' + token + ' ', repl)
        out = out.replace(' ' + token, repl)
        out = out.replace(token + ' ', repl)
        out = out.replace(token, repl)
    return out

def _is_skip(email: str) -> bool:
    email = email.strip().strip('.,;:!?)]}')
    if '@' not in email:
        return True
    local, domain = email.rsplit('@', 1)
    local = local.lower()
    domain = domain.lower().strip('.')
    if not local or not domain:
        return True
    if local in _SKIP_LOCAL:
        return True
    if local.startswith('noreply') or local.startswith('no-reply'):
        return True
    if 'example' in domain or 'example' in local:
        return True
    if domain.endswith('.invalid') or domain == 'invalid':
        return True
    return False

def _obfuscated(text: str) -> list[tuple[str, int]]:
    words = [(m.group(0), m.start()) for m in _WORD_RE.finditer(text)]
    found: list[tuple[str, int]] = []
    i = 0
    while i < len(words):
        if words[i][0].lower() != 'at':
            i += 1
            continue
        if i == 0 or i + 3 >= len(words):
            i += 1
            continue
        local = words[i - 1][0]
        domain = words[i + 1][0]
        j = i + 2
        parts = [domain]
        ok = False
        while j + 1 < len(words) and words[j][0].lower() == 'dot':
            parts.append(words[j + 1][0])
            j += 2
            ok = True
        if not ok:
            i += 1
            continue
        email = local + '@' + '.'.join(parts)
        found.append((email, words[i - 1][1]))
        i = j
    return found

def find_apply_email(opp: dict) -> str | None:
    text = _decode_bracket(_text_of(opp))
    cands: list[tuple[str, int]] = []
    for m in _EMAIL_RE.finditer(text):
        cands.append((m.group(0), m.start()))
    cands.extend(_obfuscated(text))
    seen: set[str] = set()
    scored: list[tuple[int, int, str]] = []
    lower = text.lower()
    for email, start in cands:
        clean = email.strip().strip('.,;:!?)]}')
        key = clean.lower()
        if key in seen or _is_skip(clean):
            continue
        seen.add(key)
        window = lower[max(0, start - 120):start]
        score = 1 if any(k in window for k in _KEYWORDS) else 0
        scored.append((-score, start, clean))
    if not scored:
        return None
    scored.sort()
    return scored[0][2]

def _strip_markdown(text: Any) -> str:
    if not text:
        return ''
    out = str(text)
    chunks = out.split('```')
    out = ''.join(chunks[0::2])
    while '[' in out and '](' in out:
        a = out.find('[')
        b = out.find('](', a)
        c = out.find(')', b) if b != -1 else -1
        if a == -1 or b == -1 or c == -1:
            break
        out = out[:a] + out[a + 1:b] + out[c + 1:]
    cleaned: list[str] = []
    in_tag = False
    for ch in out:
        if ch == '<':
            in_tag = True
            continue
        if ch == '>':
            in_tag = False
            continue
        if in_tag:
            continue
        if ch in '#*_`>':
            continue
        cleaned.append(ch)
    return ''.join(cleaned).strip()

def _clean_filename(cv_file: str) -> str:
    name = Path(cv_file).name
    clean = ''.join(ch for ch in name if ch.isalnum() or ch in '._-')
    if not clean:
        clean = 'cv.pdf'
    if not clean.lower().endswith('.pdf'):
        clean += '.pdf'
    return clean

@register
class EmailAdapter(SubmissionAdapter):
    name = 'email'
    real = True
    def __init__(self, smtp: dict | None = None, cv_file: str | None = None, applicant: dict | None = None, dry_run: bool = False, **_ignored: Any) -> None:
        self.smtp = smtp
        self.cv_file = cv_file
        self.applicant = applicant or {}
        self.dry_run = dry_run
    def _real_allowed(self) -> str | None:
        from radar.config import load_settings
        if not load_settings().radar_allow_real_submissions:
            return 'real submissions are disabled (RADAR_ALLOW_REAL_SUBMISSIONS=false)'
        return None
    def _build(self, opp: dict, proposal: dict | None, to: str) -> tuple[EmailMessage, str, str, str]:
        app = self.applicant or {}
        full = str(app.get('full_name') or '').strip()
        from_addr = str((self.smtp or {}).get('from_addr') or '').strip()
        title = str(opp.get('title') or 'Application').strip()
        body_md = ''
        if proposal:
            body_md = str(proposal.get('body_md') or proposal.get('cover_letter') or '')
        body = _strip_markdown(body_md)
        sig: list[str] = []
        if full:
            sig.append(full)
        if app.get('phone'):
            sig.append(str(app.get('phone')))
        for key in ('email', 'linkedin', 'github', 'website', 'portfolio_url'):
            if app.get(key):
                sig.append(str(app.get(key)))
        if sig:
            body = body + _NL + _NL + '--' + _NL + _NL.join(sig) if body else _NL.join(sig)
        domain = from_addr.rsplit('@', 1)[-1] if '@' in from_addr else 'invalid'
        opp_id = str(opp.get('id') or '')
        digest = hashlib.sha256(opp_id.encode()).hexdigest()[:16]
        message_id = make_msgid(idstring=digest, domain=domain)
        msg = EmailMessage()
        msg['From'] = full + ' <' + from_addr + '>' if full else from_addr
        msg['To'] = to
        msg['Subject'] = 'Application: ' + title + ' - ' + full if full else 'Application: ' + title
        msg['Message-ID'] = message_id
        msg.set_content(body)
        return msg, body, message_id, _clean_filename(self.cv_file or 'cv.pdf')
    def submit(self, opp: dict[str, Any], proposal: dict[str, Any] | None, values: dict[str, Any], checkpoint: dict[str, Any] | None = None) -> Result:
        if not self.dry_run:
            blocked = self._real_allowed()
            if blocked is not None:
                return Result(status='failed', error=blocked)
        to = find_apply_email(opp)
        if not to:
            return Result(status='failed', error='no apply email found')
        if not self.smtp or not str((self.smtp or {}).get('host') or '').strip():
            return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'questions': ['SMTP account (add one on the Credentials page)']})
        if not self.cv_file:
            return Result(status='challenge', challenge_kind='needs_answer', checkpoint={'questions': ['CV file']})
        checkpoint = checkpoint or {}
        try:
            cv_bytes = Path(self.cv_file).read_bytes()
        except Exception as exc:
            return Result(status='failed', error='cv file not found: ' + str(exc)[:200])
        msg, body, message_id, filename = self._build(opp, proposal, to)
        msg.add_attachment(cv_bytes, maintype='application', subtype='pdf', filename=filename)
        if self.dry_run:
            return Result(status='challenge', challenge_kind='review', checkpoint={'to': to, 'subject': str(msg['Subject']), 'body_preview': body[:800], 'attachment': filename, 'message_id': message_id, 'dry_run': True})
        sent = checkpoint.get('sent_message_id')
        if sent:
            return Result(status='submitted', receipt='email:' + str(sent), checkpoint={'message_id': message_id, 'sent_message_id': str(sent)})
        smtp = self.smtp or {}
        host = str(smtp.get('host'))
        try:
            port = int(smtp.get('port') or 587)
        except (TypeError, ValueError):
            port = 587
        try:
            if port == 465:
                server = smtplib.SMTP_SSL(host, port, timeout=30)
            else:
                server = smtplib.SMTP(host, port, timeout=30)
                server.starttls()
            try:
                server.login(str(smtp.get('username') or ''), str(smtp.get('password') or ''))
                server.send_message(msg)
            finally:
                try:
                    server.quit()
                except Exception:
                    pass
        except smtplib.SMTPAuthenticationError:
            return Result(status='challenge', challenge_kind='login_required', checkpoint={'message_id': message_id, 'to': to}, error='smtp authentication failed')
        except Exception as exc:
            return Result(status='failed', error=str(exc)[:300], checkpoint={'message_id': message_id})
        return Result(status='submitted', receipt='email:' + message_id, checkpoint={'message_id': message_id, 'sent_message_id': message_id})
