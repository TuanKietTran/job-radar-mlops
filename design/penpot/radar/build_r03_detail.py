from radarkit import *


def _bar(c, y, label, score, note_text):
    c.text(952, y, label, size=12, weight=500)
    c.text(1360, y, str(score), size=12, mono=True, anchor='end')
    c.rect(952, y + 20, 408, 4, fill=c.c['border'], r=2)
    if score > 0:
        c.rect(952, y + 20, int(408 * score / 100), 4, fill=c.c['secondary'], r=2)
    c.text(952, y + 36, note_text, size=11, fill=c.c['muted'])


def _li(c, y, text):
    c.circle(332, y - 4, 4, fill=c.c['muted'])
    c.text(344, y, text, size=13)


def frame_a():
    c = shell('Opportunity detail', 'Opportunities', subtitle='Halden Freight — Senior Python developer')
    c.text(312, 120, 'Halden Freight · Posted 2026-12-02 · Source example.com/jobs/halden-freight-billing', size=13, fill=c.c['secondary'])
    c.text(312, 148, 'Budget $4,800 · Deadline 2026-12-18 · Remote · Fixed price', size=13, fill=c.c['secondary'])
    button(c, 1216, 112, 'Draft proposal', kind='primary')
    c.line(312, 176, 1376, 176, color=c.c['border'])
    panel(c, 312, 200, 600, 272, title='Requirements')
    _li(c, 244, 'Python 3.12 and FastAPI for the billing service')
    _li(c, 268, 'PostgreSQL migrations for invoice and payment tables')
    _li(c, 292, 'Stripe-style payment reconciliation, test-covered')
    _li(c, 316, 'Docker setup for local and staging environments')
    _li(c, 340, 'Handover notes and runbook for the support team')
    panel(c, 312, 488, 600, 180, title='Deliverables')
    _li(c, 532, 'Working billing service with tests')
    _li(c, 556, 'Migration scripts and rollback plan')
    _li(c, 580, 'Staging deployment and smoke checks')
    _li(c, 604, 'Runbook and handover notes')
    panel(c, 312, 684, 600, 168, title='Skills')
    c.text(328, 728, 'Python, FastAPI, PostgreSQL, Docker, pytest', size=13)
    c.text(328, 756, 'Also: SQLAlchemy, Redis, GitHub Actions', size=13, fill=c.c['secondary'])
    c.text(328, 784, 'Profile evidence: 3 similar billing rebuilds', size=12, fill=c.c['secondary'])
    panel(c, 936, 200, 440, 652, title='Match breakdown')
    range_ring(c, 1000, 272, 82, min_score=70, r=40)
    c.text(1064, 256, '82', size=32, weight=600, mono=True, fill=c.c['accent'])
    c.text(1064, 292, 'Match score · Minimum 70', size=12, fill=c.c['secondary'])
    c.text(952, 336, 'Confidence high — 7 of 7 components scored', size=12, fill=c.c['secondary'])
    c.text(952, 360, 'Hard fails: none', size=12, fill=c.c['secondary'])
    _bar(c, 392, 'Skills', 88, 'Python and FastAPI cover 9 of 10 skills')
    _bar(c, 452, 'Semantic', 84, 'Brief language matches past freight work')
    _bar(c, 512, 'Experience', 79, 'Three similar billing rebuilds in profile')
    _bar(c, 572, 'Budget', 81, 'Budget sits in the usual range for scope')
    _bar(c, 632, 'Deadline', 76, 'Deadline allows two review cycles')
    _bar(c, 692, 'Complexity', 74, 'Scope is bounded, one integration point')
    _bar(c, 752, 'History', 86, 'Source has a clean record, no prior contact')
    return c


def frame_b():
    c = shell('Opportunity detail', 'Opportunities', subtitle='Northgate Betting Co — Sports betting odds feed')
    c.text(312, 120, 'Northgate Betting Co · Posted 2026-12-02 · Source example.com/jobs/northgate-odds', size=13, fill=c.c['secondary'])
    c.text(312, 148, 'Budget $6,200 · Deadline 2026-12-22 · Remote · Fixed price', size=13, fill=c.c['secondary'])
    button(c, 1176, 112, 'Back to opportunities', kind='secondary')
    c.line(312, 176, 1376, 176, color=c.c['border'])
    panel(c, 312, 200, 600, 272, title='Requirements')
    _li(c, 244, 'Realtime odds feed over WebSocket, sub-second updates')
    _li(c, 268, 'Exchange API integration with retry and backoff')
    _li(c, 292, 'PostgreSQL storage for odds history and audit')
    _li(c, 316, 'Alerting for feed gaps and stale prices')
    _li(c, 340, 'Handover notes and runbook for the support team')
    panel(c, 312, 488, 600, 180, title='Deliverables')
    _li(c, 532, 'Working odds feed service with tests')
    _li(c, 556, 'Exchange client with retry and backoff')
    _li(c, 580, 'Staging deployment and smoke checks')
    _li(c, 604, 'Runbook and handover notes')
    panel(c, 312, 684, 600, 168, title='Skills')
    c.text(328, 728, 'Python, WebSocket, PostgreSQL, Docker, pytest', size=13)
    c.text(328, 756, 'Also: Redis, asyncio, GitHub Actions', size=13, fill=c.c['secondary'])
    c.text(328, 784, 'Profile evidence: 2 realtime feed projects', size=12, fill=c.c['secondary'])
    panel(c, 936, 200, 440, 652, title='Match breakdown')
    range_ring(c, 1000, 272, 0, min_score=70, r=40)
    c.text(1064, 256, '0', size=32, weight=600, mono=True)
    c.text(1064, 292, 'Match score · Minimum 70', size=12, fill=c.c['secondary'])
    c.text(952, 336, 'Confidence high — stopped at hard fail', size=12, fill=c.c['secondary'])
    c.text(952, 360, 'Hard fails: excluded category gambling', size=12, fill=c.c['bad'])
    c.text(952, 384, 'Policy P-04 excludes gambling and betting work', size=12, fill=c.c['secondary'])
    _bar(c, 416, 'Skills', 0, 'Not scored — hard fail stops matching')
    _bar(c, 476, 'Semantic', 0, 'Not scored — hard fail stops matching')
    _bar(c, 536, 'Experience', 0, 'Not scored — hard fail stops matching')
    _bar(c, 596, 'Budget', 0, 'Not scored — hard fail stops matching')
    _bar(c, 656, 'Deadline', 0, 'Not scored — hard fail stops matching')
    _bar(c, 716, 'Complexity', 0, 'Not scored — hard fail stops matching')
    _bar(c, 776, 'History', 0, 'Not scored — hard fail stops matching')
    return c


write_sheet('R03-Opportunity-Detail.svg', [frame_a(), frame_b()])
