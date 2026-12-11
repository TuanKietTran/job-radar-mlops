from radarkit import *


def frame_a():
    c = shell('Automation policies', 'Policies', subtitle='Mode, limits and approval rules')
    panel(c, X0, Y0, CW, 264, title='Mode')
    track_y = Y0 + 128
    x1 = X0 + 160
    x2 = X0 + 564
    x3 = X0 + 968
    c.line(x1, track_y, x3, track_y, color=c.c['border'], sw=1)
    c.line(x1, track_y, x2, track_y, color=c.c['accent'], sw=2)
    c.circle(x1, track_y, 8, fill=c.c['raised'], stroke=c.c['secondary'], sw=1)
    c.circle(x2, track_y, 10, fill=c.c['accent'], stroke=c.c['accent'], sw=1)
    c.circle(x3, track_y, 8, fill=c.c['raised'], stroke=c.c['secondary'], sw=1)
    c.text(x1, track_y - 32, 'DISCOVER_ONLY', size=12, mono=True, fill=c.c['secondary'], anchor='middle')
    c.text(x2, track_y - 32, 'ASSISTED', size=12, mono=True, fill=c.c['text'], anchor='middle')
    c.text(x3, track_y - 32, 'AUTONOMOUS', size=12, mono=True, fill=c.c['secondary'], anchor='middle')
    c.text(x1, track_y + 32, 'Find and rank, send nothing', size=12, fill=c.c['secondary'], anchor='middle')
    c.text(x2, track_y + 32, 'Draft proposals, owner approves sends', size=12, fill=c.c['text'], anchor='middle')
    c.text(x3, track_y + 32, 'Send when fit and budget pass', size=12, fill=c.c['secondary'], anchor='middle')
    c.text(x2, track_y + 64, 'Current', size=11, fill=c.c['muted'], anchor='middle')
    checkbox(c, x3 - 36, track_y + 64, 'Owner confirms sends', True)
    panel(c, X0, Y0 + 280, CW, 440, title='Policy')
    lx = X0 + 16
    rx = X0 + 580
    ly = Y0 + 344
    input(c, lx, ly, 516, 'Minimum fit', '70')
    input(c, lx, ly + 72, 516, 'Minimum budget', '$1,500')
    input(c, lx, ly + 144, 516, 'Daily submissions', '3')
    input(c, rx, ly, 516, 'Weekly submissions', '10')
    select(c, rx, ly + 72, 516, 'Approved platforms', 'Example.com')
    input(c, rx, ly + 144, 516, 'Excluded categories', 'Gambling, staffing')
    py = ly + 216
    c.text(lx, py + 4, 'Pause all automation', size=13, weight=500, fill=c.c['text'])
    c.text(lx, py + 28, 'Discovery, drafts and sends stop until resumed', size=12, fill=c.c['secondary'])
    c.rect(rx + 468, py, 48, 24, fill=c.c['raised'], r=12, stroke=c.c['border'])
    c.circle(rx + 480, py + 12, 8, fill=c.c['secondary'])
    button(c, lx, py + 72, 'Save policy', kind='secondary', w=160)
    note(c, lx + 176, py + 80, 'Changes apply to the next decide run')
    return c


def frame_b():
    c = shell('Automation policies', 'Policies', subtitle='Dry run decide')
    panel(c, X0, Y0, CW, 312, title='Dry run decide')
    c.text(X0 + 16, Y0 + 64, 'Halden Freight', size=16, weight=500, fill=c.c['text'])
    c.text(X0 + 16, Y0 + 92, 'Senior Python developer, Example.com', size=12, fill=c.c['secondary'])
    c.text(X0 + 1020, Y0 + 64, 'Fit', size=12, fill=c.c['muted'], anchor='middle')
    range_ring(c, X0 + 1020, Y0 + 100, 82, min_score=70, r=20)
    c.text(X0 + 1020, Y0 + 136, '82', size=16, mono=True, fill=c.c['text'], anchor='middle')
    status(c, X0 + 16, Y0 + 128, 'waiting_human')
    c.text(X0 + 16, Y0 + 168, 'Decision: Needs approval', size=14, weight=500, fill=c.c['text'])
    c.text(X0 + 16, Y0 + 200, 'Mode is Assisted, so sends need owner approval', size=13, fill=c.c['secondary'])
    c.text(X0 + 16, Y0 + 228, 'Fit 82 meets minimum 70', size=13, fill=c.c['secondary'])
    c.text(X0 + 16, Y0 + 256, 'Budget $4,800 meets minimum $1,500', size=13, fill=c.c['secondary'])
    panel(c, X0, Y0 + 328, CW, 392, title='Checks')
    cols = [('Check', 320, 'start'), ('Result', 140, 'start'), ('Detail', 636, 'start')]
    rows = [
        ['Minimum fit', 'Pass', '82 meets 70'],
        ['Minimum budget', 'Pass', '$4,800 meets $1,500'],
        ['Daily limit', 'Pass', '2 of 3 submissions used'],
        ['Platform', 'Pass', 'Example.com is approved'],
        ['Category', 'Pass', 'Logistics is not excluded'],
    ]
    table(c, X0 + 16, Y0 + 384, cols, rows, row_h=40)
    note(c, X0 + 16, Y0 + 648, 'Dry run only, nothing was sent')
    return c


write_sheet('R10-Automation-Policies.svg', [frame_a(), frame_b()])
