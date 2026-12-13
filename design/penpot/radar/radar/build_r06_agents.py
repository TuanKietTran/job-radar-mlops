from radarkit import *

AGENTS = [
    ('agt-lead-01', 'Lead', 'Coordination, approvals', 'running', '8 / 2', '24,600', '09:04'),
    ('agt-scout-01', 'Scout', 'Sources, deduplication', 'running', '12 / 3', '48,200', '09:02'),
    ('agt-scout-02', 'Scout, child', 'Source watch', 'running', '6 / 1', '14,200', '08:58'),
    ('agt-match-01', 'Matcher', 'Fit scoring, ranking', 'running', '9 / 2', '38,400', '09:01'),
    ('agt-match-02', 'Matcher, child', 'Budget check', 'paused', '4 / 0', '9,700', '08:41'),
    ('agt-write-01', 'Writer', 'Drafts, tailoring', 'running', '7 / 4', '31,800', '08:57'),
    ('agt-review-01', 'Reviewer', 'Proof, policy', 'waiting_human', '3 / 2', '11,200', '08:33'),
    ('agt-submit-01', 'Submitter', 'Portal, receipts', 'blocked', '2 / 1', '6,900', '08:20'),
    ('agt-research-01', 'Researcher', 'Company notes', 'done', '5 / 0', '7,400', '07:52'),
]

ROLES = [
    ('Scout', 62400, '62,400'),
    ('Matcher', 48100, '48,100'),
    ('Writer', 31800, '31,800'),
    ('Lead', 24600, '24,600'),
    ('Reviewer', 11200, '11,200'),
    ('Researcher', 7400, '7,400'),
    ('Submitter', 6900, '6,900'),
]

ROLE_ROWS = [
    ('Scout', '2 agents', 'Finds new sources and removes duplicates'),
    ('Matcher', '2 agents', 'Scores fit and ranks the shortlist'),
    ('Writer', '1 agent', 'Drafts proposals and tailors each one'),
    ('Reviewer', '1 agent', 'Checks proof and policy before sending'),
    ('Submitter', '1 agent', 'Files submissions and keeps receipts'),
    ('Researcher', '1 agent', 'Keeps company notes up to date'),
    ('Lead', '1 agent', 'Coordinates the workforce and approvals'),
]

AX = X0 + 16
RX = AX + 150
SX = RX + 120
MX = SX + 240
STX = MX + 80
TKX = STX + 140
TOX = TKX + 100
LAX = TOX + 110


def frame_a():
    c = shell('Agent control center', 'Agents', subtitle='Workforce, 9 agents')
    stat(c, X0, Y0, 270, 'Agents running', '6')
    stat(c, X0 + 286, Y0, 270, 'Agents paused', '1')
    stat(c, X0 + 572, Y0, 270, 'Tasks open', '15')
    stat(c, X0 + 858, Y0, 270, 'Tokens today', '192,400')
    c.text(X0, 188, 'Selected: agt-review-01', size=13, fill=c.c['secondary'])
    button(c, X0 + 240, 164, 'Pause', kind='quiet', w=96)
    button(c, X0 + 348, 164, 'Resume', kind='quiet', w=96)
    button(c, X0 + 456, 164, 'Cancel', kind='quiet', w=96)
    panel(c, X0, 208, CW, 440, title='Workforce')
    hy = 208 + 64
    c.text(AX, hy, 'Agent', size=12, fill=c.c['muted'])
    c.text(RX, hy, 'Role', size=12, fill=c.c['muted'])
    c.text(SX, hy, 'Skills', size=12, fill=c.c['muted'])
    c.text(MX, hy, 'Model', size=12, fill=c.c['muted'])
    c.text(STX, hy, 'Status', size=12, fill=c.c['muted'])
    c.text(TKX, hy, 'Tasks done / open', size=12, fill=c.c['muted'])
    c.text(TOX, hy, 'Tokens', size=12, fill=c.c['muted'])
    c.text(LAX, hy, 'Last active', size=12, fill=c.c['muted'])
    for i, row in enumerate(AGENTS):
        aid, role, skills, state, tasks, tokens, active = row
        top = 208 + 72 + i * 40
        base = top + 26
        if i > 0:
            c.line(X0 + 16, top, X0 + CW - 16, top, color=c.c['border'], sw=1)
        c.text(AX, base, aid, size=13, mono=True)
        c.text(RX, base, role, size=13)
        c.text(SX, base, skills, size=13, fill=c.c['secondary'])
        c.text(MX, base, 'model', size=13, mono=True, fill=c.c['secondary'])
        status(c, STX, top + 10, state)
        c.text(TKX, base, tasks, size=13, mono=True)
        c.text(TOX, base, tokens, size=13, mono=True)
        c.text(LAX, base, active, size=13, mono=True, fill=c.c['secondary'])
    panel(c, X0, 664, CW, 204, title='Tokens by role')
    for i, item in enumerate(ROLES):
        role, value, shown = item
        top = 664 + 48 + i * 22
        base = top + 14
        c.text(X0 + 16, base, role, size=12)
        width = int(600 * value / 62400)
        c.rect(X0 + 180, top + 4, width, 6, fill=c.c['secondary'], r=3, opacity=0.55)
        c.text(X0 + CW - 16, base, shown, size=12, mono=True, anchor='end')
    return c


def frame_b():
    c = shell('Agent control center', 'Agents', subtitle='Create agent')
    stat(c, X0, Y0, 270, 'Agents', '9')
    stat(c, X0 + 286, Y0, 270, 'Workers', '8')
    stat(c, X0 + 572, Y0, 270, 'Roles in use', '7')
    stat(c, X0 + 858, Y0, 270, 'Tokens today', '192,400')
    panel(c, X0, 176, 688, 692, title='Roles in use')
    for i, item in enumerate(ROLE_ROWS):
        role, count, desc = item
        top = 176 + 52 + i * 68
        c.text(X0 + 16, top + 22, role, size=14, weight=500)
        c.text(X0 + 688 - 16, top + 22, count, size=12, mono=True, fill=c.c['secondary'], anchor='end')
        c.text(X0 + 16, top + 44, desc, size=12, fill=c.c['secondary'])
        if i < len(ROLE_ROWS) - 1:
            c.line(X0 + 16, top + 56, X0 + 688 - 16, top + 56, color=c.c['border'], sw=1)
    note(c, X0 + 16, 176 + 692 - 48, 'New agents start paused until reviewed')
    px = X0 + 720
    panel(c, px, 176, 408, 692, title='Create agent')
    fx = px + 16
    fw = 376
    select(c, fx, 232, fw, 'Role', 'Scout')
    input(c, fx, 304, fw, 'Skills', 'Sources, deduplication')
    select(c, fx, 376, fw, 'Model route', 'model')
    select(c, fx, 448, fw, 'Parent agent', 'agt-lead-01')
    checkbox(c, fx, 528, 'Start paused', checked=True)
    c.text(fx, 584, 'Workers: 8 (environment)', size=12, mono=True, fill=c.c['secondary'])
    button(c, fx, 616, 'Create agent', kind='secondary', w=180)
    button(c, fx + 196, 616, 'Cancel', kind='quiet', w=100)
    return c


write_sheet('R06-Agent-Control-Center.svg', [frame_a(), frame_b()])
