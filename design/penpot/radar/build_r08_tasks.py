from radarkit import *


def frame_acquire():
    c = shell('Tasks', 'Tasks', subtitle='Acquire track and task list')
    panel(c, 280, 96, 1128, 272, title='Acquire track')
    steps = [
        ('Discover', '', 'done', 'retries 0'),
        ('Match', '', 'done', 'retries 0'),
        ('Select', '', 'done', 'retries 0'),
        ('Decide', '', 'done', 'retries 1'),
        ('Draft', '', 'done', 'retries 0'),
        ('Request', 'submission', 'done', 'retries 0'),
        ('Wait for', 'approval', 'waiting_human', 'retries 0'),
        ('Execute', '', 'waiting', 'retries 0'),
        ('Track', '', 'waiting', 'retries 0'),
    ]
    x0 = 312
    x1 = 1376
    step_w = (x1 - x0) // 9
    cy = 196
    c.line(x0 + 59, cy, x1 - 59, cy, color=c.c['border'], sw=1)
    for i, (a, b, state, retries) in enumerate(steps):
        cx = x0 + 59 + i * step_w
        num = '0' + str(i + 1)
        c.text(cx, 164, num, size=11, fill=c.c['muted'], mono=True, anchor='middle')
        if state == 'done':
            c.circle(cx, cy, 12, fill=c.c['good'], stroke=None)
        elif state == 'waiting_human':
            c.circle(cx, cy, 12, fill=c.c['accent'], stroke=None)
        else:
            c.circle(cx, cy, 12, fill=c.c['surface'], stroke=c.c['border'], sw=1)
        if b:
            c.text(cx, 228, a, size=12, fill=c.c['text'], anchor='middle')
            c.text(cx, 246, b, size=12, fill=c.c['text'], anchor='middle')
        else:
            c.text(cx, 228, a, size=12, fill=c.c['text'], anchor='middle')
        if state == 'waiting_human':
            c.text(cx, 268, 'waiting', size=11, fill=c.c['text'], anchor='middle')
        else:
            c.text(cx, 268, state, size=11, fill=c.c['muted'], anchor='middle')
        c.text(cx, 286, retries, size=11, fill=c.c['secondary'], mono=True, anchor='middle')
        if state == 'waiting_human':
            c.text(cx, 308, 'current', size=11, fill=c.c['accent'], anchor='middle')
    c.text(312, 344, 'Amber step waits for owner approval', size=12, fill=c.c['secondary'])
    panel(c, 280, 384, 1128, 484, title='Tasks')
    cols = [('Task', 120, 'start'), ('Title', 380, 'start'), ('State', 140, 'start'), ('Depends on', 264, 'start'), ('Retries', 160, 'start')]
    rows = [
        ['task_3f2a', 'Discover Halden Freight roles', 'done', '-', '0'],
        ['task_7c1d', 'Match Corvid Clinic Group brief', 'done', 'after task_3f2a', '0'],
        ['task_9e4b', 'Draft proposal for Tallow and Finch', 'done', 'after task_7c1d', '1'],
        ['task_2a8f', 'Request submission approval', 'waiting', 'after task_9e4b', '0'],
        ['task_5d6e', 'Execute submission to example.com', 'waiting', 'after task_2a8f', '0'],
    ]
    table(c, 312, 432, cols, rows, row_h=40)
    note(c, 312, 720, 'Tasks run in order, each starts after its dependency completes')
    return c


def frame_resumed():
    c = shell('Tasks', 'Tasks', subtitle='Resumed workflow after restart')
    panel(c, 280, 96, 1128, 320, title='Resumed workflow')
    note(c, 312, 144, 'Checkpoint 2026-12-07 09:12, state saved after draft, resumed at request submission with no work repeated')
    c.text(312, 200, 'Halden Freight, senior platform role, $4,800', size=13, fill=c.c['text'])
    status(c, 312, 240, 'done')
    c.text(460, 240, 'Draft complete, task_9e4b', size=13, fill=c.c['text'])
    status(c, 312, 280, 'waiting_human')
    c.text(460, 280, 'Request submission approval, task_2a8f', size=13, fill=c.c['text'])
    status(c, 312, 320, 'waiting')
    c.text(460, 320, 'Execute submission, task_5d6e', size=13, fill=c.c['text'])
    status(c, 312, 360, 'waiting')
    c.text(460, 360, 'Track outcome, task_8h3j', size=13, fill=c.c['text'])
    panel(c, 280, 432, 1128, 436, title='Restart log')
    log = [
        '2026-12-07 09:10  worker stopped at draft',
        '2026-12-07 09:12  checkpoint saved for task_9e4b',
        '2026-12-07 09:14  worker restarted, checkpoint loaded',
        '2026-12-07 09:15  resumed at request submission',
        '2026-12-07 09:16  approval request sent to owner',
    ]
    y = 488
    for entry in log:
        c.text(312, y, entry, size=12, fill=c.c['secondary'], mono=True)
        y += 36
    note(c, 312, 800, 'Restart repeated no completed step')
    return c


write_sheet('R08-Tasks-Workflows.svg', [frame_acquire(), frame_resumed()])
