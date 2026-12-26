from radarkit import *

ROUTES = [
    ['Match', 'model'],
    ['Score', 'model'],
    ['Draft proposal', 'model'],
    ['Review', 'model'],
    ['Recover chat', 'model'],
]

CALLS = [
    ('Match', '14:20:04', 0, 2400, 1240, 312, ''),
    ('Score', '14:20:07', 40, 1800, 980, 214, ''),
    ('Draft', '14:20:10', 20, 6400, 3120, 845, ''),
    ('Match', '14:20:18', 60, 2100, 1180, 290, ''),
    ('Score', '14:20:21', 10, 3200, 1450, 402, 're-armed chat 1/4'),
    ('Review', '14:20:26', 80, 1500, 860, 188, ''),
    ('Match', '14:20:29', 30, 2800, 1320, 334, ''),
    ('Draft', '14:20:33', 0, 7200, 3480, 912, ''),
    ('Score', '14:20:41', 50, 1900, 1020, 256, ''),
    ('Match', '14:20:44', 20, 2600, 1280, 301, ''),
    ('Review', '14:20:48', 70, 4100, 2100, 478, 're-armed chat 2/4'),
    ('Match', '14:20:53', 10, 2300, 1210, 298, ''),
    ('Score', '14:20:56', 90, 1700, 940, 205, ''),
    ('Test', '14:20:59', 0, 2900, 1100, 342, ''),
]

PROMPT_LINES = [
    'Score this role against the profile',
    'Halden Freight - Senior .NET engineer',
    'Budget $6,400, remote, .NET and Python',
    'List the three strongest matches',
    'Keep the reply short and specific',
]

REPLY_LINES = [
    'Strongest matches',
    '.NET and Python full-stack work',
    'Remote delivery for logistics clients',
    'Platform and data work in 2026',
]


def frame_a():
    c = shell('Model gateway', 'Model gateway', subtitle='Model provider, routes and recent calls')
    panel(c, X0, Y0, 548, 248, title='Provider')
    icon(c, 'gateway', X0 + 16, Y0 + 56, size=16)
    c.text(X0 + 40, Y0 + 56, 'Model', size=20, weight=600, fill=c.c['text'])
    c.text(X0 + 40, Y0 + 84, 'Model model', size=13, fill=c.c['secondary'])
    status(c, X0 + 16, Y0 + 116, 'running')
    c.text(X0 + 16, Y0 + 152, 'Base URL', size=12, fill=c.c['muted'])
    c.text(X0 + 136, Y0 + 152, 'https://api.example.com/v1', size=12, mono=True, fill=c.c['text'])
    c.text(X0 + 16, Y0 + 180, 'Key', size=12, fill=c.c['muted'])
    c.text(X0 + 136, Y0 + 180, 'Set', size=12, mono=True, fill=c.c['good'])
    c.text(X0 + 16, Y0 + 208, 'Timeout', size=12, fill=c.c['muted'])
    c.text(X0 + 136, Y0 + 208, '30 s', size=12, mono=True, fill=c.c['text'])
    c.text(X0 + 16, Y0 + 236, 'Retries', size=12, fill=c.c['muted'])
    c.text(X0 + 136, Y0 + 236, '3', size=12, mono=True, fill=c.c['text'])
    panel(c, X0 + 580, Y0, 548, 248, title='Routes')
    table(c, X0 + 596, Y0 + 56, [('Role', 260, 'start'), ('Model', 200, 'start')], ROUTES, row_h=28)
    note(c, X0 + 596, Y0 + 208, 'All roles use model model')
    panel(c, X0, Y0 + 280, 1128, 460, title='Trace waterfall - last 14 calls')
    bar_x = 520
    bar_w = 560
    axis_y = Y0 + 280 + 64
    c.text(X0 + 16, axis_y, 'Call', size=11, mono=True, fill=c.c['muted'])
    c.text(bar_x, axis_y, '0 s', size=11, mono=True, fill=c.c['muted'])
    c.text(bar_x + 124, axis_y, '2 s', size=11, mono=True, fill=c.c['muted'])
    c.text(bar_x + 249, axis_y, '4 s', size=11, mono=True, fill=c.c['muted'])
    c.text(bar_x + 373, axis_y, '6 s', size=11, mono=True, fill=c.c['muted'])
    c.text(bar_x + 498, axis_y, '8 s', size=11, mono=True, fill=c.c['muted'])
    c.text(1100, axis_y, 'Latency and tokens', size=11, mono=True, fill=c.c['muted'])
    c.line(bar_x, axis_y + 16, bar_x + bar_w, axis_y + 16, color=c.c['border'], sw=1)
    for i, item in enumerate(CALLS):
        role = item[0]
        when = item[1]
        start = item[2]
        dur = item[3]
        tin = item[4]
        tout = item[5]
        note_text = item[6]
        y = axis_y + 40 + i * 24
        c.text(X0 + 16, y, role, size=12, fill=c.c['text'])
        c.text(X0 + 116, y, when, size=11, mono=True, fill=c.c['muted'])
        bw = int(dur / 9000.0 * 560)
        c.rect(bar_x + start, y - 11, bw, 12, fill=c.c['accent'], r=4)
        lat = '%.1f s' % (dur / 1000.0)
        toks = str(tin) + ' / ' + str(tout)
        c.text(1100, y, lat + '  ' + toks, size=11, mono=True, fill=c.c['secondary'])
        if note_text != '':
            c.text(1280, y, note_text, size=11, fill=c.c['muted'])
    return c


def frame_b():
    c = shell('Model gateway', 'Model gateway', subtitle='Test prompt and reply')
    panel(c, X0, Y0, 548, 740, title='Test prompt')
    px = X0 + 16
    select(c, px, Y0 + 64, 516, 'Role', 'Score')
    input(c, px, Y0 + 136, 516, 'Model', 'model')
    c.text(px, Y0 + 224, 'Prompt', size=12, fill=c.c['muted'])
    c.rect(px, Y0 + 248, 516, 180, fill=c.c['raised'], r=12, stroke=c.c['border'])
    for i, line_text in enumerate(PROMPT_LINES):
        c.text(px + 16, Y0 + 276 + i * 24, line_text, size=13, fill=c.c['text'])
    button(c, px, Y0 + 472, 'Send test prompt', kind='primary', w=180)
    checkbox(c, px, Y0 + 536, 'Save reply to trace log', True)
    note(c, px, Y0 + 584, 'Test calls use the same route as match')
    panel(c, X0 + 580, Y0, 548, 740, title='Reply')
    rx = X0 + 596
    status(c, rx, Y0 + 64, 'done')
    c.text(rx, Y0 + 112, 'Score 82', size=24, weight=600, fill=c.c['text'])
    range_ring(c, rx + 140, Y0 + 120, 82, min_score=70, r=8)
    for i, line_text in enumerate(REPLY_LINES):
        c.text(rx, Y0 + 168 + i * 28, line_text, size=14, fill=c.c['text'])
    stat(c, rx, Y0 + 320, 240, 'Tokens in', '1,240')
    stat(c, rx + 260, Y0 + 320, 240, 'Tokens out', '312')
    c.text(rx, Y0 + 424, 'Latency 2.4 s', size=12, mono=True, fill=c.c['secondary'])
    c.text(rx, Y0 + 452, 'Model model', size=12, mono=True, fill=c.c['secondary'])
    c.text(rx, Y0 + 480, 'Call 14:20:04', size=12, mono=True, fill=c.c['secondary'])
    note(c, rx, Y0 + 536, 'Reply is a test, not sent to a client')
    return c


write_sheet('R12-Model-Gateway.svg', [frame_a(), frame_b()])
