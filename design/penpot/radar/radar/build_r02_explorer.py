from radarkit import *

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

def frame_a():
    c = shell('Opportunities', 'Opportunities', subtitle='12 open contacts, 3 shortlisted')
    filters(c, 'All statuses')
    draw_table(c, X0, Y0 + 72, ROWS_A, selected=0)
    note(c, X0, Y0 + 72 + 520 + 16, 'Fit is the match score against the active profile. Scores below 70 stay grey.')
    return c

def frame_b():
    c = shell('Opportunities', 'Opportunities', subtitle='Shortlisted, 3 selected')
    filters(c, 'Shortlisted')
    rows_b = [ROWS_A[0], ROWS_A[3], ROWS_A[7]]
    draw_table(c, X0, Y0 + 72, rows_b, selected=0)
    bar_y = Y0 + 72 + 160 + 24
    panel(c, X0, bar_y, CW, 64)
    c.text(X0 + 16, bar_y + 24, '3 selected', size=13, fill=c.c['text'], weight=500)
    button(c, X0 + 720, bar_y + 16, 'Submit shortlisted', kind='primary', w=180)
    button(c, X0 + 916, bar_y + 16, 'Remove', kind='secondary', w=96)
    button(c, X0 + 1028, bar_y + 16, 'Clear', kind='quiet', w=84)
    note(c, X0, bar_y + 80, 'Only shortlisted contacts appear here. Submitting sends the prepared proposal for owner approval.')
    return c

write_sheet('R02-Opportunity-Explorer.svg', [frame_a(), frame_b()])
