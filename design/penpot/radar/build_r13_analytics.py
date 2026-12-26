from radarkit import *

WEEKS = ['W01', 'W04', 'W07', 'W10', 'W12']
WEEK_X = [0, 3, 6, 9, 11]

DISCOVERED = [28, 32, 30, 36, 34, 38, 42, 40, 44, 46, 43, 48]
MATCHED = [18, 20, 19, 22, 21, 24, 26, 25, 27, 28, 27, 30]
DRAFTED = [10, 11, 10, 13, 12, 14, 15, 14, 16, 17, 16, 18]
SUBMITTED = [5, 6, 5, 7, 6, 8, 8, 7, 9, 9, 8, 10]
WON = [1, 1, 0, 2, 1, 2, 2, 1, 2, 3, 2, 3]

CATEGORIES = [
    ('Backend', 24, '21', '5'),
    ('Frontend', 19, '21', '4'),
    ('Data', 17, '24', '4'),
    ('DevOps', 14, '21', '3'),
    ('Mobile', 11, '18', '2'),
]


def _line(c, x0, x1, y0, y1, values, vmax, color, sw, opacity):
    pts = []
    for i, v in enumerate(values):
        x = x0 + i * (x1 - x0) / 11.0
        y = y1 - (v / vmax) * (y1 - y0)
        pts.append('%.1f %.1f' % (x, y))
    c.path('M ' + ' L '.join(pts), stroke=color, sw=sw, opacity=opacity)


def frame_a():
    c = shell('Analytics', 'Analytics', subtitle='Pipeline over 12 weeks · 2026')
    stat(c, 280, 96, 360, 'Discovered in 12 weeks', '461')
    stat(c, 664, 96, 360, 'Submitted in 12 weeks', '88')
    stat(c, 1048, 96, 360, 'Won in 12 weeks', '20')
    panel(c, 280, 204, 720, 580, title='Weekly pipeline')
    legend = [
        ('Discovered', c.c['secondary'], 1.0),
        ('Matched', c.c['muted'], 1.0),
        ('Drafted', c.c['text'], 0.55),
        ('Submitted', c.c['text'], 0.9),
        ('Won', c.c['accent'], 1.0),
    ]
    lx = 312
    for label, color, _op in legend:
        c.circle(lx + 3, 262, 3, fill=color)
        c.text(lx + 12, 266, label, size=12, fill=c.c['secondary'])
        lx += 132
    x0 = 344
    x1 = 968
    y0 = 288
    y1 = 688
    for v in [0, 10, 20, 30, 40, 50]:
        y = y1 - (v / 50.0) * (y1 - y0)
        c.line(x0, y, x1, y, color=c.c['border'])
        c.text(x0 - 8, y + 4, str(v), size=11, fill=c.c['muted'], mono=True, anchor='end')
    for idx, label in zip(WEEK_X, WEEKS):
        x = x0 + idx * (x1 - x0) / 11.0
        c.text(x, 712, label, size=11, fill=c.c['muted'], mono=True, anchor='middle')
    _line(c, x0, x1, y0, y1, DISCOVERED, 50, c.c['secondary'], 2, 1.0)
    _line(c, x0, x1, y0, y1, MATCHED, 50, c.c['muted'], 2, 1.0)
    _line(c, x0, x1, y0, y1, DRAFTED, 50, c.c['text'], 1, 0.55)
    _line(c, x0, x1, y0, y1, SUBMITTED, 50, c.c['text'], 2, 0.9)
    _line(c, x0, x1, y0, y1, WON, 50, c.c['accent'], 2, 1.0)
    panel(c, 1032, 204, 376, 580, title='Win rate by category')
    y = 264
    for name, rate, _sub, _won in CATEGORIES:
        c.text(1056, y, name, size=12, weight=500)
        c.text(1384, y, str(rate) + '%', size=12, mono=True, anchor='end')
        c.rect(1056, y + 20, 328, 4, fill=c.c['border'], r=2)
        c.rect(1056, y + 20, int(328 * rate / 30.0), 4, fill=c.c['secondary'], r=2)
        y += 60
    c.line(1056, 576, 1384, 576, color=c.c['border'])
    c.text(1056, 604, 'Outcomes by category', size=13, weight=500)
    table(c, 1056, 624, [('Category', 148, 'start'), ('Submitted', 90, 'end'), ('Won', 90, 'end')], [[name, sub, won] for name, _rate, sub, won in CATEGORIES[:3]], row_h=36)
    return c


def frame_b():
    c = shell('MLOps', 'MLOps', subtitle='Model versions and training data')
    panel(c, 280, 96, 1128, 64, title=None)
    c.text(312, 124, 'Synthetic training data. Not evidence of real-world performance', size=13, fill=c.c['secondary'])
    c.text(1376, 124, 'Provider Model · Model model', size=12, fill=c.c['muted'], mono=True, anchor='end')
    cards = [
        (280, 'Match v1', 'done', [('Precision', '0.81'), ('Recall', '0.74'), ('AUC', '0.88'), ('Rows', '12,400 synthetic'), ('Trained', '2026-11-28'), ('Deployed', '2026-12-02')]),
        (664, 'Ranking v1', 'done', [('NDCG', '0.79'), ('Precision at 10', '0.68'), ('Latency', '41 ms'), ('Rows', '9,800 synthetic'), ('Trained', '2026-11-30'), ('Deployed', '2026-12-03')]),
        (1048, 'Salary v1', 'done', [('MAE', '$412'), ('Median error', '$288'), ('Range', '$3,200 to $9,800'), ('Rows', '6,200 synthetic'), ('Trained', '2026-11-25'), ('Deployed', '2026-12-01')]),
    ]
    for x, title, state, metrics in cards:
        panel(c, x, 192, 360, 312, title=title)
        status(c, x + 24, 248, state)
        y = 292
        for label, value in metrics:
            c.text(x + 24, y, label, size=12, fill=c.c['secondary'])
            c.text(x + 184, y, value, size=12, mono=True)
            y += 28
    panel(c, 280, 536, 1128, 332, title='Recent training runs')
    table(c, 312, 592, [('Run', 220, 'start'), ('Model', 180, 'start'), ('Rows', 140, 'end'), ('Metric', 300, 'start'), ('Finished', 224, 'end')], [['run-2026-12-04', 'Match v1', '12,400', 'Precision 0.81', '2026-12-04'], ['run-2026-12-02', 'Ranking v1', '9,800', 'NDCG 0.79', '2026-12-02'], ['run-2026-11-28', 'Salary v1', '6,200', 'MAE $412', '2026-11-28']], row_h=40)
    note(c, 312, 800, 'All runs use synthetic data only')
    return c


write_sheet('R13-MLOps-Analytics.svg', [frame_a(), frame_b()])
