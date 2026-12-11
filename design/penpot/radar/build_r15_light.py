from radarkit import *
import math

CATEGORIES = ['Backend', 'Frontend', 'Data', 'Mobile', 'DevOps', 'AI']

CONTACTS = [
    ('Senior .NET engineer', 'Halden Freight', 0, 92, 6400, -12),
    ('Full-stack developer', 'Corvid Clinic Group', 1, 88, 5200, 0),
    ('Platform engineer', 'Tallow & Finch', 4, 85, 7800, -6),
    ('Data engineer', 'Northgate Logistics', 2, 81, 6100, -8),
    ('Mobile developer', 'Alder and Pine', 3, 79, 4800, -14),
    ('DevOps engineer', 'Beacon Works', 4, 77, 5900, 16),
    ('Backend engineer', 'Halden Freight', 0, 74, 4300, 14),
    ('Site reliability engineer', 'Beacon Works', 4, 73, 6300, 8),
    ('Frontend developer', 'Corvid Clinic Group', 1, 71, 4600, -10),
    ('API engineer', 'Northgate Logistics', 0, 69, 5400, 20),
    ('ML engineer', 'Fernfield Labs', 5, 68, 7200, 10),
    ('QA engineer', 'Tallow and Finch', 2, 65, 3900, -18),
    ('Security engineer', 'Beacon Works', 5, 62, 6800, -12),
    ('Design engineer', 'Alder and Pine', 1, 60, 3700, -20),
    ('Support engineer', 'Alder and Pine', 5, 58, 3500, 20),
    ('Analytics engineer', 'Fernfield Labs', 2, 57, 4900, 0),
    ('.NET developer', 'Northgate Logistics', 0, 55, 4100, -24),
    ('React developer', 'Fernfield Labs', 1, 52, 4400, 12),
    ('Data analyst', 'Halden Freight', 2, 49, 3800, 16),
    ('iOS developer', 'Corvid Clinic Group', 3, 46, 5100, 10),
    ('Android developer', 'Tallow and Finch', 3, 43, 4700, 22),
    ('Cloud engineer', 'Beacon Works', 4, 40, 6600, -20),
]

ROWS_A = [
    ('Senior .NET engineer', 'Halden Freight', 'shortlisted', 'Backend', 92, '$6,400', 'in 9 days'),
    ('Full-stack developer', 'Corvid Clinic Group', 'new', 'Frontend', 88, '$5,200', 'in 12 days'),
    ('Platform engineer', 'Tallow and Finch', 'new', 'DevOps', 85, '$7,800', 'in 6 days'),
    ('Data engineer', 'Northgate Logistics', 'shortlisted', 'Data', 81, '$6,100', 'in 14 days'),
    ('Mobile developer', 'Alder and Pine', 'new', 'Mobile', 78, '$5,900', 'in 21 days'),
    ('AI integration engineer', 'Briarfield Studio', 'new', 'AI', 76, '$7,200', 'in 8 days'),
    ('Backend developer', 'Kestrel Works', 'new', 'Backend', 74, '$4,800', 'in 17 days'),
    ('Frontend developer', 'Marlow and Grey', 'shortlisted', 'Frontend', 71, '$4,600', 'in 11 days'),
    ('DevOps engineer', 'Fern Hollow', 'new', 'DevOps', 68, '$6,700', 'in 19 days'),
    ('Data analyst', 'Wrenfield Labs', 'new', 'Data', 64, '$4,200', 'in 25 days'),
    ('Mobile developer', 'Copperleaf', 'new', 'Mobile', 61, '$5,400', 'in 28 days'),
    ('QA automation engineer', 'Stonebridge', 'new', 'Backend', 58, '$3,900', 'in 30 days'),
]

def bearing_deg(cat, offset):
    return -90 + cat * 60 + offset

def point(cx, cy, score, bearing, r_max):
    rad = math.radians(bearing)
    r = score / 100.0 * r_max
    return (cx + r * math.cos(rad), cy + r * math.sin(rad))

def draw_rings(c, cx, cy, r_max):
    for ring in (25, 50, 75, 100):
        r = ring / 100.0 * r_max
        c.circle(cx, cy, r, stroke=c.c['border'], sw=1)
        c.text(cx + 6, cy - r + 4, str(ring), size=11, mono=True, fill=c.c['muted'])
    for i, name in enumerate(CATEGORIES):
        b = math.radians(-90 + i * 60)
        lx = cx + (r_max + 22) * math.cos(b)
        ly = cy + (r_max + 22) * math.sin(b) + 4
        c.text(lx, ly, name, size=11, mono=True, fill=c.c['muted'], anchor='middle')
        ex = cx + r_max * math.cos(b)
        ey = cy + r_max * math.sin(b)
        c.line(cx, cy, ex, ey, color=c.c['border'], sw=1)

def draw_sweep(c, cx, cy, r_max):
    a1 = math.radians(-80)
    a2 = math.radians(-45)
    x1 = cx + r_max * math.cos(a1)
    y1 = cy + r_max * math.sin(a1)
    x2 = cx + r_max * math.cos(a2)
    y2 = cy + r_max * math.sin(a2)
    d = 'M ' + str(int(cx)) + ' ' + str(int(cy)) + ' L ' + str(int(x1)) + ' ' + str(int(y1)) + ' A ' + str(int(r_max)) + ' ' + str(int(r_max)) + ' 0 0 1 ' + str(int(x2)) + ' ' + str(int(y2)) + ' Z'
    c.path(d, fill=c.c.get('accent_fill', c.c['accent']), opacity=0.14)

def draw_contacts(c, cx, cy, r_max):
    for i, item in enumerate(CONTACTS):
        title, org, cat, score, budget, offset = item
        b = bearing_deg(cat, offset)
        x, y = point(cx, cy, score, b, r_max)
        dot = 3 + (budget - 3500) / 4500.0 * 3.5
        fill = c.c['accent'] if i < 3 else c.c['text']
        c.circle(x, y, dot, fill=fill)
        if i < 3:
            label = title + ' - ' + str(score)
            brad = math.radians(b)
            lr = score / 100.0 * r_max + 45
            lx = cx + lr * math.cos(brad)
            ly = cy + lr * math.sin(brad)
            c.line(x, y, lx, ly, color=c.c['muted'], sw=1)
            tw = len(label) * 7 + 8
            c.rect(lx - tw / 2 - 4, ly - 14, tw + 8, 20, fill=c.c['surface'], r=4, stroke=c.c['border'], sw=1)
            c.text(lx, ly, label, size=12, weight=500, anchor='middle')

def needs_item(c, y, title, org, detail, score):
    c.circle(1056, y + 6, 4, fill=c.c['accent'])
    c.text(1072, y, title, size=14, weight=500)
    c.text(1072, y + 22, org, size=12, fill=c.c['secondary'])
    c.text(1072, y + 42, detail, size=12, fill=c.c['muted'])
    if score is not None:
        range_ring(c, 1380, y + 10, score, min_score=70, r=8)
    else:
        c.text(1332, y, 'Open', size=12, weight=500, fill=c.c['accent'])
    if y < 520:
        c.line(1056, y + 72, 1384, y + 72, color=c.c['border'], sw=1)

def frame_overview():
    c = shell('Overview', 'Overview', subtitle='14 opportunities in range - last pass 14:20', theme='light')
    stat(c, 280, 96, 360, 'Opportunities in range', '14', change='+5 vs last week')
    stat(c, 664, 96, 360, 'Awaiting your approval', '2')
    stat(c, 1048, 96, 360, 'Submitted this month', '3')
    panel(c, 280, 204, 720, 580, title='Fit scope')
    cx = 640
    cy = 504
    r_max = 230
    draw_sweep(c, cx, cy, r_max)
    draw_rings(c, cx, cy, r_max)
    draw_contacts(c, cx, cy, r_max)
    panel(c, 1032, 204, 376, 580, title='Needs you')
    needs_item(c, 280, 'Approve proposal', 'Halden Freight', 'Senior .NET engineer - $6,400', 92)
    needs_item(c, 400, 'Approve submission', 'Corvid Clinic Group', 'Full-stack developer - $5,200', 88)
    needs_item(c, 520, 'Verification challenge', 'Tallow and Finch', 'Confirm portal identity', None)
    button(c, 1056, 648, 'Review approvals', kind='primary', w=328)
    return c

def row_actions(c, x, y):
    names = ['eye', 'bookmark', 'more']
    for j, name in enumerate(names):
        try:
            icon(c, name, x + j * 32, y, size=16, color=c.c['secondary'])
        except Exception:
            c.text(x + j * 32, y + 2, name[0], size=12, fill=c.c['secondary'])

def filters(c, status_value):
    input(c, X0, Y0, 320, 'Search', '', 'Search role or organisation')
    select(c, X0 + 336, Y0, 240, 'Status', status_value)
    select(c, X0 + 592, Y0, 240, 'Category', 'All categories')
    select(c, X0 + 848, Y0, 176, 'Min fit', '70 and above')
    button(c, X0 + 1040, Y0 + 20, 'Reset', kind='quiet', w=88)

def draw_table(c, x, y, rows, selected=None):
    h = 40 + 40 * len(rows)
    panel(c, x, y, CW, h)
    headers = [('Opportunity', 16, 'start'), ('Status', 396, 'start'), ('Category', 526, 'start'), ('Fit', 646, 'start'), ('Budget', 850, 'end'), ('Deadline', 866, 'start'), ('Actions', 976, 'start')]
    for label, dx, anchor in headers:
        c.text(x + dx, y + 14, label, size=12, fill=c.c['muted'], weight=500, anchor=anchor)
    c.line(x + 16, y + 40, x + CW - 16, y + 40, color=c.c['border'])
    for i, row in enumerate(rows):
        ry = y + 40 + i * 40
        if selected is not None and i == selected:
            c.rect(x + 1, ry + 1, CW - 2, 38, fill=c.c['raised'], stroke=c.c['accent'], sw=1, r=8)
        elif i < len(rows) - 1:
            c.line(x + 16, ry + 40, x + CW - 16, ry + 40, color=c.c['border'])
        role, org, state, cat, score, budget, deadline = row
        c.text(x + 16, ry + 8, role, size=13, fill=c.c['text'], weight=500)
        c.text(x + 16, ry + 24, org, size=11, fill=c.c['secondary'])
        status(c, x + 396, ry + 13, state)
        c.text(x + 526, ry + 13, cat, size=13, fill=c.c['secondary'])
        range_ring(c, x + 662, ry + 20, score)
        c.text(x + 740, ry + 13, str(score), size=13, fill=c.c['text'], weight=500, mono=True, anchor='end')
        c.text(x + 850, ry + 13, budget, size=13, fill=c.c['text'], mono=True, anchor='end')
        c.text(x + 866, ry + 13, deadline, size=13, fill=c.c['secondary'])
        row_actions(c, x + 976, ry + 12)

def frame_explorer():
    c = shell('Opportunities', 'Opportunities', subtitle='12 open contacts, 3 shortlisted', theme='light')
    filters(c, 'All statuses')
    draw_table(c, X0, Y0 + 72, ROWS_A, selected=0)
    note(c, X0, Y0 + 72 + 520 + 16, 'Fit is the match score against the active profile. Scores below 70 stay grey.')
    return c

write_sheet('R15-Light-Theme.svg', [frame_overview(), frame_explorer()])
