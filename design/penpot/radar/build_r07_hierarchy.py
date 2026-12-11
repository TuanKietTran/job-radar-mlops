from radarkit import *

NODE_H = 76
NODE_W = 280


def node(c, x, y, role, task, state, amber=False):
    stroke = c.c['accent'] if amber else c.c['border']
    c.rect(x, y, NODE_W, NODE_H, fill=c.c['raised'], r=12, stroke=stroke, sw=1)
    c.text(x + 16, y + 24, role, size=13, weight=600, fill=c.c['text'])
    c.text(x + 16, y + 44, task, size=12, fill=c.c['secondary'])
    status(c, x + 16, y + 60, state)


def connect(c, x1, y1, x2, y2):
    mid = (x1 + x2) // 2
    c.line(x1, y1, mid, y1, color=c.c['border'], sw=1)
    c.line(mid, y1, mid, y2, color=c.c['border'], sw=1)
    c.line(mid, y2, x2, y2, color=c.c['border'], sw=1)


def frame_a():
    c = shell('Hierarchy', 'Hierarchy', subtitle='Dispatch tree')
    panel(c, X0, Y0, CW, 740, title='Dispatch tree')
    x0 = X0 + 32
    x1 = X0 + 408
    x2 = X0 + 784
    cy = 440
    node(c, x0, cy, 'Coordinator', 'Routing work to specialists', 'running')
    node(c, x1, 176, 'Researcher', 'Scanning Halden Freight brief', 'running')
    node(c, x1, 336, 'Pricing', 'Modelling rate for Corvid Clinic', 'running')
    node(c, x1, 496, 'Writer', 'Drafting proposal for Tallow and Finch', 'running')
    node(c, x1, 656, 'Verifier', 'Checking evidence before submission', 'waiting_human', amber=True)
    node(c, x2, 136, 'Source scout', 'Checking source listings', 'running')
    node(c, x2, 256, 'Triage', 'Scoring new opportunities', 'running')
    node(c, x2, 376, 'Rate model', 'Comparing rate bands', 'running')
    node(c, x2, 496, 'Proposal draft', 'Writing draft sections', 'running')
    node(c, x2, 616, 'Evidence check', 'Verifying claims and links', 'paused')
    node(c, x2, 736, 'Submission check', 'Confirming portal requirements', 'done')
    connect(c, x0 + NODE_W, cy + 38, x1, 214)
    connect(c, x0 + NODE_W, cy + 38, x1, 374)
    connect(c, x0 + NODE_W, cy + 38, x1, 534)
    connect(c, x0 + NODE_W, cy + 38, x1, 694)
    connect(c, x1 + NODE_W, 214, x2, 174)
    connect(c, x1 + NODE_W, 214, x2, 294)
    connect(c, x1 + NODE_W, 374, x2, 414)
    connect(c, x1 + NODE_W, 534, x2, 534)
    connect(c, x1 + NODE_W, 694, x2, 654)
    connect(c, x1 + NODE_W, 694, x2, 774)
    note(c, X0, 852, 'Amber marks the node waiting for the owner')
    return c


def frame_b():
    c = shell('Hierarchy', 'Hierarchy', subtitle='Node detail - verifier')
    panel(c, X0, Y0, 624, 740, title='Agents')
    table(c, X0 + 16, Y0 + 56, [('Agent', 160, 'start'), ('Current task', 280, 'start'), ('Status', 136, 'start')], [['Coordinator', 'Routing work to specialists', 'running'], ['Researcher', 'Scanning Halden Freight brief', 'running'], ['Pricing', 'Modelling rate for Corvid Clinic', 'running'], ['Writer', 'Drafting proposal for Tallow and Finch', 'running'], ['Verifier', 'Checking evidence before submission', 'waiting_human']], row_h=40, selected=4)
    note(c, X0 + 16, Y0 + 360, 'Select a row to inspect messages and artifacts')
    dx = X0 + 664
    panel(c, X0 + 648, Y0, 480, 740, title='Verifier - detail')
    status(c, dx, Y0 + 56, 'waiting_human')
    c.text(dx, Y0 + 92, 'Checking evidence before submission', size=13, fill=c.c['secondary'])
    c.text(dx, Y0 + 124, 'Checkpoint 09:04', size=12, mono=True, fill=c.c['muted'])
    c.text(dx, Y0 + 164, 'Messages', size=13, weight=600, fill=c.c['text'])
    c.text(dx, Y0 + 192, '09:02  Evidence list received from writer', size=12, fill=c.c['secondary'])
    c.text(dx, Y0 + 216, '09:05  Two links need a second source', size=12, fill=c.c['secondary'])
    c.text(dx, Y0 + 240, '09:07  Paused for owner review', size=12, fill=c.c['secondary'])
    c.text(dx, Y0 + 284, 'Artifacts', size=13, weight=600, fill=c.c['text'])
    c.text(dx, Y0 + 312, 'evidence_checklist.md', size=12, mono=True, fill=c.c['secondary'])
    c.text(dx, Y0 + 336, 'rate_model.json', size=12, mono=True, fill=c.c['secondary'])
    c.text(dx, Y0 + 360, 'proposal_draft_v3.md', size=12, mono=True, fill=c.c['secondary'])
    button(c, dx, Y0 + 640, 'Resume', kind='primary', w=120)
    button(c, dx + 136, Y0 + 640, 'Pause', kind='secondary', w=120)
    return c


write_sheet('R07-Agent-Hierarchy.svg', [frame_a(), frame_b()])
