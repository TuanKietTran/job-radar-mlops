from renderkit import *
from renderkit import Canvas, DARK, LIGHT, FONT, MONO, SIZES, write_sheet
import math
import xml.etree.ElementTree as ET
from pathlib import Path

W = 1440
H = 900
X0 = 280
Y0 = 96
CW = 1128

NAV = [('Overview', 'overview'), ('Opportunities', 'opportunities'), ('Profile', 'profile'), ('Proposals', 'proposals'), ('Agents', 'agents'), ('Hierarchy', 'hierarchy'), ('Tasks', 'tasks'), ('Submissions', 'submissions'), ('Policies', 'policies'), ('Sources', 'sources'), ('Model gateway', 'gateway'), ('MLOps', 'mlops'), ('Analytics', 'analytics'), ('Settings', 'settings')]
NAV_LABELS = [label for label, slug in NAV]

__all__ = ['DARK', 'LIGHT', 'FONT', 'MONO', 'SIZES', 'Canvas', 'write_sheet', 'W', 'H', 'X0', 'Y0', 'CW', 'NAV', 'NAV_LABELS', 'shell', 'panel', 'stat', 'button', 'input', 'select', 'checkbox', 'table', 'status', 'range_ring', 'icon', 'keycap', 'note']

def _accent_fill(c):
    return c.c.get('accent_fill', c.c.get('accent'))

def _action_parts(a):
    if isinstance(a, str):
        return a, 'secondary'
    if isinstance(a, dict):
        return a.get('label', ''), a.get('kind', 'secondary')
    if isinstance(a, (list, tuple)):
        if len(a) >= 2:
            return a[0], a[1]
        if len(a) == 1:
            return a[0], 'secondary'
    return str(a), 'secondary'

def _button_width(label):
    return len(label) * 8 + 32

def shell(title, active, subtitle='', theme='dark', actions=()):
    c = Canvas(W, H, title, theme=theme)
    pal = c.c
    bg = pal['bg']
    surface = pal['surface']
    raised = pal['raised']
    border = pal['border']
    text_c = pal['text']
    secondary = pal['secondary']
    muted = pal['muted']
    accent = _accent_fill(c)
    good = pal['good']
    c.rect(0, 0, W, H, fill=bg)
    c.rect(0, 0, 248, H, fill=surface)
    c.line(248, 0, 248, H, color=border, sw=1)
    c.circle(32, 32, 7, fill='none', stroke=text_c, sw=1)
    c.circle(32, 32, 3, fill='none', stroke=text_c, sw=1)
    c.line(32, 32, 38, 26, color=text_c, sw=1)
    c.text(48, 40, 'Project Radar', size=16, fill=text_c, weight=600)
    for i, item in enumerate(NAV):
        label = item[0]
        slug = item[1]
        y = 80 + i * 36
        is_active = label == active or slug == active
        if is_active:
            c.rect(12, y, 224, 32, fill=raised, r=8)
            c.rect(12, y, 2, 32, fill=accent)
        icon(c, slug, 24, y + 8, size=16, color=accent if is_active else secondary)
        c.text(48, y + 22, label, size=14, fill=text_c if is_active else secondary, weight=500 if is_active else 400)
    c.circle(28, H - 36, 4, fill=good)
    c.text(40, H - 32, 'Model · connected', size=12, fill=muted, mono=True)
    c.line(248, 64, W, 64, color=border, sw=1)
    c.text(X0, 40, title, size=20, fill=text_c, weight=500)
    if subtitle:
        c.text(X0, 58, subtitle, size=13, fill=secondary)
    if actions:
        widths = []
        for a in actions:
            label, kind = _action_parts(a)
            widths.append(_button_width(label))
        total = sum(widths) + 12 * (len(actions) - 1)
        x = W - 32 - total
        for a, w in zip(actions, widths):
            label, kind = _action_parts(a)
            button(c, x, 16, label, kind=kind, w=w)
            x = x + w + 12
    return c

def panel(c, x, y, w, h, title=None):
    c.rect(x, y, w, h, fill=c.c['surface'], r=16, stroke=c.c['border'], sw=1)
    if title:
        c.text(x + 20, y + 28, title, size=14, fill=c.c['text'], weight=500)
    return (x, y, w, h)

def stat(c, x, y, w, label, value, change=''):
    c.text(x, y + 14, label, size=12, fill=c.c['muted'])
    c.text(x, y + 42, value, size=24, fill=c.c['text'], weight=500)
    if change:
        if change.startswith('+'):
            col = c.c['good']
        elif change.startswith('-'):
            col = c.c['bad']
        else:
            col = c.c['secondary']
        c.text(x, y + 62, change, size=12, fill=col)

def button(c, x, y, label, kind='primary', w=None):
    if w is None:
        w = _button_width(label)
    h = 32
    pal = c.c
    if kind == 'primary':
        fill = pal.get('accent_fill', pal['accent'])
        c.rect(x, y, w, h, fill=fill, r=8)
        c.text(x + w / 2, y + 22, label, size=14, fill=pal['accent_ink'], weight=500, anchor='middle')
    elif kind == 'quiet':
        c.text(x + w / 2, y + 22, label, size=14, fill=pal['secondary'], weight=500, anchor='middle')
    else:
        c.rect(x, y, w, h, fill=pal['raised'], r=8, stroke=pal['border'], sw=1)
        c.text(x + w / 2, y + 22, label, size=14, fill=pal['text'], weight=500, anchor='middle')
    return w

def input(c, x, y, w, label, value='', placeholder=''):
    pal = c.c
    if label:
        c.text(x, y + 12, label, size=12, fill=pal['muted'])
        fy = y + 18
    else:
        fy = y
    c.rect(x, fy, w, 32, fill=pal['raised'], r=8, stroke=pal['border'], sw=1)
    shown = value if value else placeholder
    col = pal['text'] if value else pal['muted']
    c.text(x + 12, fy + 22, shown, size=14, fill=col)

def select(c, x, y, w, label, value):
    pal = c.c
    if label:
        c.text(x, y + 12, label, size=12, fill=pal['muted'])
        fy = y + 18
    else:
        fy = y
    c.rect(x, fy, w, 32, fill=pal['raised'], r=8, stroke=pal['border'], sw=1)
    c.text(x + 12, fy + 22, value, size=14, fill=pal['text'])
    c.path('M ' + str(x + w - 20) + ' ' + str(fy + 12) + ' L ' + str(x + w - 14) + ' ' + str(fy + 18) + ' L ' + str(x + w - 8) + ' ' + str(fy + 12), stroke=pal['secondary'], sw=1.5)

def checkbox(c, x, y, label, checked=False):
    pal = c.c
    if checked:
        c.rect(x, y, 16, 16, fill=pal.get('accent_fill', pal['accent']), r=4)
        c.path('M ' + str(x + 3) + ' ' + str(y + 8) + ' L ' + str(x + 7) + ' ' + str(y + 12) + ' L ' + str(x + 13) + ' ' + str(y + 4), stroke=pal['accent_ink'], sw=1.5)
    else:
        c.rect(x, y, 16, 16, fill='none', r=4, stroke=pal['border'], sw=1)
    c.text(x + 24, y + 13, label, size=13, fill=pal['text'])

def table(c, x, y, cols, rows, row_h=40, selected=None):
    pal = c.c
    total = 0
    for col in cols:
        total = total + col[1]
    cx = x
    for col in cols:
        label = col[0]
        w = col[1]
        align = col[2] if len(col) > 2 else 'left'
        tx = cx + w - 8 if align == 'right' else cx
        anchor = 'end' if align == 'right' else 'start'
        c.text(tx, y + 20, label, size=12, fill=pal['muted'], anchor=anchor)
        cx = cx + w
    c.line(x, y + 32, x + total, y + 32, color=pal['border'], sw=1)
    for i, row in enumerate(rows):
        ry = y + 32 + i * row_h
        if selected is not None and i == selected:
            c.rect(x, ry, total, row_h, fill=pal['raised'])
        cx = x
        for j, val in enumerate(row):
            if j >= len(cols):
                break
            col = cols[j]
            w = col[1]
            align = col[2] if len(col) > 2 else 'left'
            tx = cx + w - 8 if align == 'right' else cx
            anchor = 'end' if align == 'right' else 'start'
            c.text(tx, ry + row_h / 2 + 5, str(val), size=13, fill=pal['text'], anchor=anchor)
            cx = cx + w
        c.line(x, ry + row_h, x + total, ry + row_h, color=pal['border'], sw=1)

def status(c, x, y, state):
    pal = c.c
    mapping = {'running': 'info', 'paused': 'muted', 'done': 'good', 'failed': 'bad', 'blocked': 'bad', 'waiting_human': 'accent', 'new': 'info', 'shortlisted': 'info', 'submitted': 'info', 'approved': 'good', 'rejected': 'bad'}
    key = mapping.get(state, 'secondary')
    if key == 'accent':
        col = pal.get('accent_fill', pal.get('accent'))
    else:
        col = pal.get(key, pal['secondary'])
    c.circle(x + 4, y - 4, 4, fill=col)
    label = state.replace('_', ' ')
    c.text(x + 14, y, label, size=12, fill=pal['secondary'])

def range_ring(c, cx, cy, score, min_score=70, r=8):
    pal = c.c
    col = pal.get('accent_fill', pal.get('accent')) if score >= min_score else pal['secondary']
    c.circle(cx, cy, r, fill='none', stroke=pal['border'], sw=1)
    c.circle(cx, cy, r * 0.66, fill='none', stroke=pal['border'], sw=1)
    c.circle(cx, cy, r * 0.33, fill='none', stroke=pal['border'], sw=1)
    if score <= 0:
        return
    if score >= 100:
        c.circle(cx, cy, r, fill='none', stroke=col, sw=2)
        return
    a0 = -(math.tau / 2) / 2
    a1 = a0 + score / 100 * 2 * (math.tau / 2)
    x1 = cx + r * math.cos(a0)
    y1 = cy + r * math.sin(a0)
    x2 = cx + r * math.cos(a1)
    y2 = cy + r * math.sin(a1)
    large = 1 if score > 50 else 0
    d = 'M ' + str(round(x1, 1)) + ' ' + str(round(y1, 1)) + ' A ' + str(r) + ' ' + str(r) + ' 0 ' + str(large) + ' 1 ' + str(round(x2, 1)) + ' ' + str(round(y2, 1))
    c.path(d, stroke=col, sw=2)

def icon(c, name, x, y, size=16, color=None):
    pal = c.c
    col = color if color else pal['secondary']
    p = Path(__file__).parent / 'icons' / (name + '.svg')
    if not p.exists():
        c.circle(x + size / 2, y + size / 2, size / 2, fill='none', stroke=col, sw=1)
        return
    try:
        root = ET.parse(str(p)).getroot()
    except Exception:
        c.circle(x + size / 2, y + size / 2, size / 2, fill='none', stroke=col, sw=1)
        return
    inner = ''
    for child in root:
        try:
            inner = inner + ET.tostring(child, encoding='unicode')
        except Exception:
            pass
    scale = size / 24
    sw = 1.5 * 24 / size
    q = chr(34)
    raw = '<g transform=' + q + 'translate(' + str(x) + ',' + str(y) + ') scale(' + str(scale) + ')' + q + ' stroke=' + q + col + q + ' fill=' + q + 'none' + q + ' stroke-width=' + q + str(sw) + q + ' stroke-linecap=' + q + 'round' + q + ' stroke-linejoin=' + q + 'round' + q + '>' + inner + '</g>'
    for attr in ('parts', 'elements', '_parts', '_elements', 'items'):
        lst = getattr(c, attr, None)
        if isinstance(lst, list):
            lst.append(raw)
            return
    if hasattr(c, 'add'):
        try:
            c.add(raw)
            return
        except Exception:
            pass
    if hasattr(c, 'raw'):
        try:
            c.raw(raw)
            return
        except Exception:
            pass
    for child in root:
        tag = child.tag.rsplit('}', 1)[-1]
        if tag == 'circle':
            ccx = x + float(child.get('cx', '0')) * scale
            ccy = y + float(child.get('cy', '0')) * scale
            rr = float(child.get('r', '0')) * scale
            c.circle(ccx, ccy, rr, fill='none', stroke=col, sw=1.5)
        elif tag == 'line':
            c.line(x + float(child.get('x1', '0')) * scale, y + float(child.get('y1', '0')) * scale, x + float(child.get('x2', '0')) * scale, y + float(child.get('y2', '0')) * scale, color=col, sw=1.5)
        elif tag == 'rect':
            c.rect(x + float(child.get('x', '0')) * scale, y + float(child.get('y', '0')) * scale, float(child.get('width', '0')) * scale, float(child.get('height', '0')) * scale, fill='none', stroke=col, sw=1.5)
        elif tag == 'polyline' or tag == 'polygon':
            pts = child.get('points', '').split()
            d = ''
            for k, pt in enumerate(pts):
                pp = pt.split(',')
                if len(pp) < 2:
                    continue
                px = x + float(pp[0]) * scale
                py = y + float(pp[1]) * scale
                if k == 0:
                    d = d + 'M ' + str(round(px, 1)) + ' ' + str(round(py, 1))
                else:
                    d = d + ' L ' + str(round(px, 1)) + ' ' + str(round(py, 1))
            if d:
                c.path(d, stroke=col, sw=1.5)
        elif tag == 'path':
            c.path(child.get('d', ''), stroke=col, sw=1.5)

def keycap(c, x, y, label):
    pal = c.c
    w = len(label) * 8 + 16
    c.rect(x, y, w, 20, fill=pal['raised'], r=4, stroke=pal['border'], sw=1)
    c.text(x + w / 2, y + 14, label, size=11, fill=pal['secondary'], mono=True, anchor='middle')

def note(c, x, y, text):
    c.text(x, y, text, size=12, fill=c.c['muted'])
