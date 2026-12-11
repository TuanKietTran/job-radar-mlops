from radarkit import *


def version(c, x, y, tag, title, meta, desc, selected=False):
    stroke = c.c['accent'] if selected else c.c['border']
    c.rect(x, y, 176, 104, fill=c.c['raised'], r=12, stroke=stroke, sw=1)
    c.text(x + 16, y + 24, tag, size=12, weight=600, fill=c.c['muted'], mono=True)
    c.text(x + 16, y + 44, title, size=13, weight=500)
    c.text(x + 16, y + 64, meta, size=11, fill=c.c['muted'], mono=True)
    c.text(x + 16, y + 84, desc, size=12, fill=c.c['secondary'])
    return


def plan_row(c, x, y, task, hours):
    c.text(x, y, task, size=13)
    c.text(x + 496, y, hours, size=13, mono=True, anchor='end')
    return


def claim(c, x, y, line1, line2, fact):
    c.text(x, y, line1, size=13, weight=500)
    c.text(x, y + 20, line2, size=13, weight=500)
    c.text(x, y + 42, fact, size=11, fill=c.c['muted'], mono=True)
    return


def frame_a():
    c = shell('Proposal workshop', 'Proposals', subtitle='Halden Freight - Senior .NET engineer')
    panel(c, X0, Y0, 208, 600, title='Versions')
    version(c, X0 + 16, Y0 + 48, 'v1', 'Agent draft', '14 Feb 2026, 09:12', 'First pass from brief')
    version(c, X0 + 16, Y0 + 164, 'v2', 'Agent draft', '14 Feb 2026, 11:40', 'Tightened approach')
    version(c, X0 + 16, Y0 + 280, 'v3', 'Your edit', '14 Feb 2026, 14:05', 'Priced and checked', selected=True)
    c.text(X0 + 16, Y0 + 416, 'v3 is under review', size=12, fill=c.c['secondary'])
    c.text(X0 + 16, Y0 + 436, 'v1 and v2 stay readable', size=12, fill=c.c['muted'])
    panel(c, 504, Y0, 560, 600, title='Proposal - v3')
    c.text(520, Y0 + 48, 'Intro', size=12, weight=600, fill=c.c['muted'])
    c.text(520, Y0 + 72, 'Halden Freight runs regional freight', size=13)
    c.text(520, Y0 + 92, 'booking on .NET 8 services that need', size=13)
    c.text(520, Y0 + 112, 'steady delivery, not a rebuild', size=13)
    c.text(520, Y0 + 152, 'Approach', size=12, weight=600, fill=c.c['muted'])
    c.text(520, Y0 + 176, 'Audit the booking flow first, then', size=13)
    c.text(520, Y0 + 196, 'rebuild the slow endpoints in place', size=13)
    c.text(520, Y0 + 216, 'and ship behind a feature flag', size=13)
    c.text(520, Y0 + 256, 'Plan', size=12, weight=600, fill=c.c['muted'])
    plan_row(c, 520, Y0 + 280, 'Discovery and audit', '12 h')
    plan_row(c, 520, Y0 + 304, 'API and booking flow', '28 h')
    plan_row(c, 520, Y0 + 328, 'Testing and handover', '10 h')
    c.line(520, Y0 + 348, 1048, Y0 + 348, color=c.c['border'], sw=1)
    plan_row(c, 520, Y0 + 372, 'Total', '50 h')
    c.text(520, Y0 + 412, 'Pricing', size=12, weight=600, fill=c.c['muted'])
    c.text(520, Y0 + 444, '$5,600 fixed', size=20, weight=600)
    c.text(520, Y0 + 468, 'Fixed price covers the plan above', size=12, fill=c.c['muted'])
    panel(c, 1080, Y0, 328, 600, title='Claims ledger')
    c.rect(1080, Y0, 328, 600, fill=None, r=16, stroke=c.c['accent'], sw=1)
    claim(c, 1096, Y0 + 48, 'Built .NET 8 API serving', '12k requests daily', 'skill:dotnet')
    claim(c, 1096, Y0 + 128, 'Cut checkout latency 38', 'percent in 2025', 'exp:2')
    claim(c, 1096, Y0 + 208, 'Led migration of 14 services', 'to containers', 'portfolio:7f2c')
    c.text(1096, Y0 + 288, 'Delivered invoicing module', size=13, weight=500, fill=c.c['muted'])
    c.text(1096, Y0 + 308, 'in 6 weeks', size=13, weight=500, fill=c.c['muted'])
    c.line(1096, Y0 + 284, 1096 + 220, Y0 + 284, color=c.c['muted'], sw=1)
    c.line(1096, Y0 + 304, 1096 + 80, Y0 + 304, color=c.c['muted'], sw=1)
    c.text(1096, Y0 + 332, 'No supporting fact, removed', size=12, fill=c.c['bad'])
    c.text(1096, Y0 + 392, '4 claims, 3 supported', size=12, fill=c.c['secondary'])
    c.text(1096, Y0 + 412, 'Ledger is the check before approval', size=12, fill=c.c['muted'])
    button(c, 504, Y0 + 624, 'Approve', kind='primary', w=160)
    button(c, 680, Y0 + 624, 'Revise with instructions', kind='secondary', w=240)
    return c


def frame_b():
    c = shell('Proposal workshop', 'Proposals', subtitle='Halden Freight - Senior .NET engineer')
    c.text(X0, Y0, 'Revise v3', size=20, weight=600)
    c.text(X0, Y0 + 28, 'Send instructions to the agent for a new version', size=13, fill=c.c['secondary'])
    panel(c, X0, Y0 + 64, 720, 440, title='Revise proposal')
    input(c, X0 + 32, Y0 + 128, 656, 'Instructions', value='', placeholder='Shorten the approach, keep the price fixed')
    c.text(X0 + 32, Y0 + 208, 'What stays the same', size=12, weight=600, fill=c.c['muted'])
    checkbox(c, X0 + 32, Y0 + 232, 'Keep pricing at $5,600 fixed', checked=True)
    checkbox(c, X0 + 32, Y0 + 264, 'Keep the three supported claims', checked=True)
    c.text(X0 + 32, Y0 + 312, 'The agent drafts v4 from these instructions', size=12, fill=c.c['secondary'])
    c.text(X0 + 32, Y0 + 332, 'v3 stays readable in the version rail', size=12, fill=c.c['muted'])
    button(c, X0 + 32, Y0 + 384, 'Send revision', kind='primary', w=160)
    button(c, X0 + 208, Y0 + 384, 'Cancel', kind='quiet', w=120)
    panel(c, 1032, Y0 + 64, 376, 440, title='v3 summary')
    c.text(1048, Y0 + 128, 'Halden Freight', size=13, weight=500)
    c.text(1048, Y0 + 152, 'Senior .NET engineer', size=12, fill=c.c['secondary'])
    c.text(1048, Y0 + 192, 'Pricing', size=12, weight=600, fill=c.c['muted'])
    c.text(1048, Y0 + 220, '$5,600 fixed', size=16, weight=600)
    c.text(1048, Y0 + 260, 'Claims', size=12, weight=600, fill=c.c['muted'])
    c.text(1048, Y0 + 284, '3 supported, 1 removed', size=13)
    c.text(1048, Y0 + 324, 'Plan total', size=12, weight=600, fill=c.c['muted'])
    c.text(1048, Y0 + 348, '50 h across 3 stages', size=13)
    return c


write_sheet('R05-Proposal-Workshop.svg', [frame_a(), frame_b()])
