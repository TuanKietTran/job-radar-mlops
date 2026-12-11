from radarkit import *

COLS = [('Source', 190, 'start'), ('Robots decision', 520, 'start'), ('Last run', 150, 'start'), ('Items', 90, 'end'), ('Status', 146, 'start')]

SOURCES = [
    ('github_bounties', 'API, 4 label queries', '2026-12-08', '88', 'running'),
    ('hn_freelance', 'Hacker News threads, full link hrefs stored', '2026-12-08', '188', 'running'),
    ('remoteok', 'robots allows all, link back required', '2026-12-08', '99', 'running'),
    ('itviec', 'robots allows, except /subscriptions/new', '2026-12-08', '—', 'running'),
    ('arbeitnow', 'robots allows all, API path allowed', '2026-12-08', '—', 'running'),
    ('jobicy', 'robots allows /api/v2/remote-jobs', '2026-12-08', '—', 'running'),
    ('himalayas', 'robots 403, Cloudflare challenge', '2026-12-08', '—', 'disabled'),
    ('jobsgo', 'robots allows, except /candidate* and /access/*', '2026-12-08', '—', 'new'),
]

EXCLUDED = [
    ('TopCV', 'Cloudflare challenge for automated clients'),
    ('TopDev', 'Blocks honest clients, robots disallows all on api'),
    ('Glints', 'Robots disallows job listing pages'),
    ('CareerViet', 'Robots disallows /vi/jobs/* and /en/jobs/*'),
    ('VietnamWorks', 'Apply endpoints disallowed, no adapter built'),
    ('Remotive', 'Robots disallows automated access'),
    ('We Work Remotely', 'Terms forbid a job search service'),
]

def frame_a():
    c = shell('Sources', 'Sources', subtitle='Eight sources, checked 2026-12-08')
    panel(c, X0, Y0, 1128, 440, title='Sources')
    table_x = X0 + 16
    table_y = Y0 + 56
    rows = [[s[0], s[1], s[2], s[3], s[4]] for s in SOURCES]
    table(c, table_x, table_y, COLS, rows, row_h=40)
    note(c, table_x, 496, 'Robots decision is the 2026-12-08 check; items are kept items')
    panel(c, X0, 552, 1128, 308, title='Excluded sources')
    for i, ex in enumerate(EXCLUDED):
        y = 612 + i * 30
        c.text(X0 + 16, y, ex[0], size=13, weight=600, fill=c.c['text'])
        c.text(X0 + 216, y, ex[1], size=13, fill=c.c['secondary'])
    note(c, X0 + 16, 828, 'Excluded sources are not fetched')
    return c

def frame_b():
    c = shell('Sources', 'Sources', subtitle='Himalayas is disabled, Radar never evades a challenge')
    panel(c, X0, Y0, 688, 500, title='Himalayas')
    c.text(X0 + 16, 160, 'api · Checked 2026-12-08 · Last run 2026-12-08', size=13, fill=c.c['secondary'])
    status(c, X0 + 16, 192, 'blocked')
    c.text(X0 + 16, 232, 'Last response', size=12, weight=500, fill=c.c['secondary'])
    c.text(X0 + 16, 268, 'HTTP 403', size=24, weight=600, mono=True)
    c.text(X0 + 16, 296, 'Cloudflare challenge on 2026-12-08', size=13, fill=c.c['secondary'])
    c.line(X0 + 16, 324, X0 + 672, 324, color=c.c['border'])
    c.text(X0 + 16, 356, 'Robots check', size=12, weight=500, fill=c.c['secondary'])
    c.text(X0 + 16, 388, 'robots.txt returned 403', size=13, fill=c.c['secondary'])
    c.text(X0 + 16, 412, 'from a Cloudflare bot check', size=13, fill=c.c['secondary'])
    c.text(X0 + 16, 448, 'so it could not be verified', size=13, fill=c.c['muted'])
    note(c, X0 + 16, 492, 'Disabled on prod, not paused for one run')
    c.text(X0 + 16, 540, 'Source himalayas', size=12, mono=True, fill=c.c['secondary'])
    panel(c, X0 + 720, Y0, 408, 500, title='What happens now')
    c.text(X0 + 736, 160, 'Radar stopped this source', size=13)
    c.text(X0 + 736, 184, 'and does not retry it', size=13)
    c.text(X0 + 736, 220, 'It never evades a challenge', size=13)
    c.text(X0 + 736, 244, 'or impersonates a browser', size=13)
    c.text(X0 + 736, 280, 'Other sources kept running', size=13)
    c.text(X0 + 736, 304, 'on schedule', size=13)
    c.text(X0 + 736, 340, 'The source stays disabled', size=13)
    c.text(X0 + 736, 364, 'until the owner re-enables it', size=13)
    c.text(X0 + 736, 400, 'No items were kept from it', size=13)
    c.text(X0 + 736, 424, 'in this run', size=13)
    button(c, X0 + 736, 472, 'Open source', kind='secondary')
    panel(c, X0, 612, 1128, 248, title='Run log')
    c.text(X0 + 16, 668, '14:32  HTTP 403 from the Himalayas API', size=12, mono=True, fill=c.c['secondary'])
    c.text(X0 + 16, 696, '14:32  Himalayas disabled on prod', size=12, mono=True, fill=c.c['secondary'])
    c.text(X0 + 16, 724, '14:31  88 items kept from github_bounties', size=12, mono=True, fill=c.c['secondary'])
    c.text(X0 + 16, 752, '14:28  Run started on schedule', size=12, mono=True, fill=c.c['secondary'])
    c.text(X0 + 16, 780, '14:28  8 sources checked', size=12, mono=True, fill=c.c['secondary'])
    c.text(X0 + 16, 808, '14:20  Previous run finished', size=12, mono=True, fill=c.c['secondary'])
    return c

write_sheet('R11-Source-Connectors.svg', [frame_a(), frame_b()])
