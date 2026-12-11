from radarkit import *

DARK_TOKENS = [
    ('bg', '#111213'),
    ('surface', '#17181A'),
    ('raised', '#1E1F22'),
    ('border', '#2A2B2E'),
    ('text', '#E8E7E3'),
    ('secondary', '#B0AFAA'),
    ('muted', '#7A7974'),
    ('accent', '#E0A43A'),
    ('accent_ink', '#1A1406'),
    ('good', '#6DAE7F'),
    ('bad', '#D9665B'),
    ('info', '#8FA3B8'),
]

LIGHT_TOKENS = [
    ('bg', '#F5F5F2'),
    ('surface', '#FFFFFF'),
    ('raised', '#EEEEEA'),
    ('border', '#DEDDD8'),
    ('text', '#1B1B1A'),
    ('secondary', '#4F4E4A'),
    ('muted', '#7A7974'),
    ('accent', '#9A6510'),
    ('accent_fill', '#E0A43A'),
    ('accent_ink', '#1A1406'),
    ('good', '#2F7A47'),
    ('bad', '#B23A3A'),
    ('info', '#4C6278'),
]

TYPE_ROWS = [
    (32, 'Heading'),
    (24, 'Title'),
    (20, 'Section'),
    (16, 'Body large'),
    (14, 'Body'),
    (13, 'Meta'),
    (12, 'Caption'),
    (11, 'Fine print'),
]

STATUS_STATES = ['running', 'paused', 'done', 'failed', 'blocked', 'waiting_human', 'new', 'shortlisted', 'submitted', 'approved', 'rejected']

TABLE_COLS = [('Opportunity', 280, 'start'), ('Budget', 140, 'end'), ('Fit', 96, 'end')]

TABLE_ROWS = [
    ['Halden Freight', '$4,800', '82'],
    ['Corvid Clinic Group', '$6,200', '71'],
    ['Tallow and Finch', '$3,900', '48'],
]

def ramp(c, x, y, tokens):
    for i, item in enumerate(tokens):
        name = item[0]
        hexv = item[1]
        ry = y + i * 48
        c.rect(x, ry, 56, 32, fill=hexv, r=4, stroke=c.c['border'])
        c.text(x + 72, ry + 10, name, size=12, mono=True, fill=c.c['text'])
        c.text(x + 200, ry + 10, hexv, size=12, mono=True, fill=c.c['secondary'])
    return c

def frame_a():
    c = shell('Foundations', 'Overview', subtitle='Colour ramp', theme='dark')
    panel(c, X0, Y0, 548, 740, title='Dark')
    panel(c, X0 + 580, Y0, 548, 740, title='Light')
    ramp(c, X0 + 16, Y0 + 64, DARK_TOKENS)
    ramp(c, X0 + 580 + 16, Y0 + 64, LIGHT_TOKENS)
    return c

def frame_b():
    c = shell('Foundations', 'Overview', subtitle='Type and components', theme='dark')
    panel(c, X0, Y0, 548, 400, title='Type scale')
    ty = Y0 + 64
    for size, label in TYPE_ROWS:
        c.text(X0 + 16, ty, label, size=size, weight=500, fill=c.c['text'])
        c.text(X0 + 400, ty + 4, str(size), size=12, mono=True, fill=c.c['secondary'])
        ty = ty + size + 12
    panel(c, X0 + 580, Y0, 548, 400, title='Controls')
    px = X0 + 580 + 16
    py = Y0 + 64
    button(c, px, py, 'Approve proposal', kind='primary', w=160)
    button(c, px + 176, py, 'Save draft', kind='secondary', w=160)
    button(c, px + 352, py, 'Cancel', kind='quiet', w=148)
    input(c, px, py + 64, 516, 'Opportunity', 'Halden Freight')
    select(c, px, py + 136, 516, 'Status', 'Shortlisted')
    checkbox(c, px, py + 208, 'Only shortlisted', True)
    checkbox(c, px, py + 240, 'Hide rejected', False)
    note(c, px, py + 284, 'Controls use sentence case labels')
    panel(c, X0, Y0 + 432, 548, 340, title='Table and status')
    panel(c, X0 + 580, Y0 + 432, 548, 340, title='Keys and range ring')
    tx = X0 + 16
    ty2 = Y0 + 432 + 56
    table(c, tx, ty2, TABLE_COLS, TABLE_ROWS, row_h=40, selected=1)
    c.rect(tx, ty2 + 120, 516, 40, fill=None, stroke=c.c['info'], r=8)
    sy = ty2 + 176
    for i, state in enumerate(STATUS_STATES):
        sx = tx + (i % 3) * 170
        syy = sy + (i // 3) * 24
        status(c, sx, syy, state)
    kx = X0 + 580 + 16
    ky = Y0 + 432 + 56
    keycap(c, kx, ky, 'Ctrl')
    keycap(c, kx + 72, ky, 'K')
    keycap(c, kx + 144, ky, 'Enter')
    keycap(c, kx + 232, ky, 'Esc')
    ry = ky + 96
    for i, score in enumerate([12, 48, 71, 93]):
        cx = kx + 56 + i * 120
        cy = ry + 28
        range_ring(c, cx, cy, score, min_score=70, r=28)
        c.text(cx, cy + 44, str(score), size=14, mono=True, fill=c.c['text'], anchor='middle')
        if score >= 70:
            label = 'Meets minimum'
        else:
            label = 'Below minimum'
        c.text(cx, cy + 68, label, size=11, fill=c.c['secondary'], anchor='middle')
    note(c, kx, ky + 232, 'Amber at 70 and above')
    return c

write_sheet('R00-Foundations.svg', [frame_a(), frame_b()])
