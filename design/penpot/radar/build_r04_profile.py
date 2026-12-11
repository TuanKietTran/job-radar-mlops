from radarkit import *


def frame_a():
    c = shell('Profile', 'Profile', subtitle='Profile and facts ledger')
    panel(c, X0, Y0, 648, 740, title='Profile')
    input(c, 304, 160, 600, 'Headline', 'Full-stack engineer, .NET and Python')
    input(c, 304, 236, 288, 'Rate', '$4,800 / month')
    select(c, 616, 236, 288, 'Availability', 'Available now')
    c.text(304, 324, 'Preferred categories', size=12, fill=c.c['muted'])
    tokens = [('Backend', 88), ('Data platform', 128), ('Internal tools', 128), ('API integration', 140)]
    tx = 304
    for label, w in tokens:
        c.rect(tx, 348, w, 32, fill=c.c['raised'], r=8, stroke=c.c['border'])
        c.text(tx + 12, 368, label, size=12, fill=c.c['secondary'])
        tx += w + 12
    c.text(304, 412, 'Skills', size=14, weight=600)
    skills = [('Python', 5, '5 years'), ('.NET', 4, '4 years'), ('TypeScript', 3, '3 years'), ('PostgreSQL', 4, '4 years'), ('Docker', 3, '3 years')]
    y = 448
    for name, level, years in skills:
        c.text(304, y, name, size=13)
        c.text(904, y, years, size=12, mono=True, fill=c.c['secondary'], anchor='end')
        for i in range(5):
            fill = c.c['secondary'] if i < level else c.c['border']
            c.rect(560 + i * 18, y - 9, 12, 4, fill=fill, r=2)
        c.line(304, y + 14, 904, y + 14, color=c.c['border'])
        y += 36
    note(c, 304, 648, 'Profile changes apply to new proposals only')
    button(c, 304, 700, 'Save profile', kind='primary')
    button(c, 452, 700, 'Preview', kind='secondary')
    panel(c, 960, Y0, 448, 740, title='Facts ledger')
    c.text(984, 160, 'Verified', size=12, weight=600, fill=c.c['secondary'])
    facts = [('skill:python', 'Python services and APIs, 5 years'), ('skill:dotnet', '.NET services and background jobs, 4 years'), ('exp:0', 'Checkout rebuild for Halden Freight'), ('exp:1', 'Batch import migration for Corvid Clinic Group'), ('portfolio:7f2c', 'Radar console, live since Jan 2026'), ('portfolio:9a41', 'Invoice parser, 1,200 documents a month')]
    y = 192
    for fid, sentence in facts:
        c.rect(984, y - 14, 3, 40, fill=c.c['accent'])
        c.text(1000, y, fid, size=11, mono=True, fill=c.c['accent'])
        c.text(1000, y + 20, sentence, size=13)
        y += 62
    c.text(984, 596, 'Unverified', size=12, weight=600, fill=c.c['muted'])
    unverified = [('skill:rust', 'Rust services, 1 year'), ('exp:2', 'Mobile app for Tallow and Finch')]
    y = 628
    for fid, sentence in unverified:
        c.text(984, y, fid, size=11, mono=True, fill=c.c['muted'])
        c.text(984, y + 20, sentence, size=13, fill=c.c['muted'])
        y += 56
    note(c, 984, 752, 'Proposals cannot cite unverified facts')
    return c


def frame_b():
    c = shell('Profile', 'Profile', subtitle='Portfolio item')
    panel(c, X0, Y0, 680, 740, title='Portfolio item')
    input(c, 304, 160, 632, 'Title', 'Radar console')
    input(c, 304, 236, 632, 'Summary', 'Self-hosted console for tracking paid projects')
    input(c, 304, 312, 632, 'Evidence URL', 'https://example.com/radar-console')
    select(c, 304, 388, 304, 'Category', 'Internal tools')
    select(c, 632, 388, 304, 'Published', 'Jan 2026')
    input(c, 304, 464, 632, 'Role', 'Design and build, sole owner')
    checkbox(c, 304, 548, 'Evidence verified', checked=True)
    note(c, 304, 584, 'Verification confirms the link and the facts it supports')
    button(c, 304, 648, 'Save item', kind='primary')
    button(c, 440, 648, 'Open evidence', kind='secondary')
    button(c, 608, 648, 'Discard', kind='quiet')
    panel(c, 992, Y0, 416, 740, title='Verification')
    c.text(1016, 160, 'Checks', size=12, weight=600, fill=c.c['secondary'])
    checks = [('Evidence link reachable', True), ('Facts match the evidence', True), ('Owner confirmation', False)]
    y = 192
    for label, done in checks:
        fill = c.c['good'] if done else c.c['border']
        c.circle(1024, y - 4, 5, fill=fill)
        c.text(1040, y, label, size=13, fill=c.c['text'] if done else c.c['muted'])
        y += 44
    status(c, 1016, 340, 'waiting_human')
    c.text(1016, 396, 'Linked facts', size=12, weight=600, fill=c.c['secondary'])
    c.text(1016, 424, 'portfolio:7f2c', size=11, mono=True, fill=c.c['secondary'])
    c.text(1016, 448, 'Radar console, live since Jan 2026', size=13)
    button(c, 1016, 500, 'Re-check evidence', kind='secondary')
    note(c, 1016, 572, 'Re-check runs when the evidence link changes')
    return c


def frame_c():
    c = shell('Profile', 'Profile', subtitle='CV profiles')
    panel(c, X0, Y0, 680, 740, title='CV profiles')
    c.text(304, 164, 'Radar picks the best CV for each job, scoring title, skills and text fit 0-100.', size=13, fill=c.c['secondary'])
    table(c, 304, 196, [('CV', 200), ('Skills', 80, 'right'), ('Text length', 120, 'right'), ('Source', 120), ('Default', 112)], [('DevOps', '18', '7,200 chars', 'Ruxt', 'Default'), ('General', '22', '8,100 chars', 'Ruxt', ''), ('Backend', '20', '7,800 chars', 'Ruxt', ''), ('Full-stack', '24', '8,400 chars', 'PDF upload', ''), ('.NET/Azure', '19', '7,500 chars', 'Ruxt', '')], selected=0)
    c.text(304, 476, 'DevOps', size=14, weight=600)
    c.text(304, 504, 'Best for DevOps engineer, platform and SRE roles', size=13, fill=c.c['secondary'])
    c.text(304, 532, 'Imported 8 Dec 2026 from Ruxt', size=12, fill=c.c['muted'])
    c.text(304, 560, '18 skills, 7,200 characters', size=12, fill=c.c['muted'], mono=True)
    note(c, 304, 648, 'The default CV is used when scores tie')
    button(c, 304, 700, 'Upload PDF', kind='primary')
    button(c, 452, 700, 'Import from Ruxt', kind='secondary')
    panel(c, 992, Y0, 416, 740, title='Best fit')
    c.text(1016, 160, 'For this job', size=12, weight=600, fill=c.c['secondary'])
    c.text(1016, 188, 'DevOps engineer, Ho Chi Minh City', size=13)
    fits = [('DevOps', 92), ('Backend', 81), ('General', 74), ('Full-stack', 68), ('.NET/Azure', 61)]
    y = 240
    for name, score in fits:
        c.text(1016, y, name, size=13)
        c.text(1320, y, str(score), size=13, mono=True, fill=c.c['secondary'], anchor='end')
        range_ring(c, 1352, y - 4, score)
        c.line(1016, y + 14, 1384, y + 14, color=c.c['border'])
        y += 48
    c.text(1016, 500, 'Fit combines title, skills and text,', size=12, fill=c.c['muted'])
    c.text(1016, 524, 'each scored 0-100 for the job.', size=12, fill=c.c['muted'])
    c.text(1016, 560, 'The highest fit is attached to the', size=12, fill=c.c['muted'])
    c.text(1016, 584, 'proposal. The owner reviews it first.', size=12, fill=c.c['muted'])
    return c


write_sheet('R04-Profile-Portfolio.svg', [frame_a(), frame_b(), frame_c()])
