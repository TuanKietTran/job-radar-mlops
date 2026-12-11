import html
import subprocess
from pathlib import Path

Q = chr(39)

DARK = {
    'bg': '#111213',
    'surface': '#17181A',
    'raised': '#1E1F22',
    'border': '#2A2B2E',
    'text': '#E8E7E3',
    'secondary': '#B0AFAA',
    'muted': '#7A7974',
    'accent': '#E0A43A',
    'accent_ink': '#1A1406',
    'good': '#6DAE7F',
    'bad': '#D9665B',
    'info': '#8FA3B8',
}

LIGHT = {
    'bg': '#F5F5F2',
    'surface': '#FFFFFF',
    'raised': '#EEEEEA',
    'border': '#DEDDD8',
    'text': '#1B1B1A',
    'secondary': '#4F4E4A',
    'muted': '#7A7974',
    'accent': '#9A6510',
    'accent_fill': '#E0A43A',
    'accent_ink': '#1A1406',
    'good': '#2F7A47',
    'bad': '#B23A3A',
    'info': '#4C6278',
}

FONT = 'Noto Sans'
MONO = 'JetBrains Mono'
SIZES = {11, 12, 13, 14, 16, 20, 24, 32}


def _q(value):
    return Q + str(value) + Q


def _id_attr(name):
    if name:
        return ' id=' + _q(name)
    return ''


def _opacity_attr(opacity):
    if opacity is not None:
        return ' opacity=' + _q(opacity)
    return ''


class Canvas:
    def __init__(self, w, h, title='', theme='dark'):
        self.w = w
        self.h = h
        self.title = title
        self.theme = theme
        self.c = DARK if theme == 'dark' else LIGHT
        self.items = []

    def rect(self, x, y, w, h, fill=None, r=0, stroke=None, sw=1, name='', opacity=None):
        fill_s = fill if fill is not None else 'none'
        stroke_s = stroke if stroke is not None else 'none'
        el = '<rect x=' + _q(x) + ' y=' + _q(y) + ' width=' + _q(w) + ' height=' + _q(h) + ' rx=' + _q(r) + ' fill=' + _q(fill_s) + ' stroke=' + _q(stroke_s) + ' stroke-width=' + _q(sw) + _id_attr(name) + _opacity_attr(opacity) + ' />'
        self.items.append(el)
        return el

    def text(self, x, y, s, size=14, fill=None, weight=400, mono=False, name='', anchor='start'):
        fill_s = fill if fill is not None else self.c['text']
        family = MONO if mono else FONT
        anchor_s = 'middle' if anchor == 'center' else anchor
        el = '<text x=' + _q(x) + ' y=' + _q(y) + ' font-family=' + _q(family) + ' font-size=' + _q(size) + ' font-weight=' + _q(weight) + ' fill=' + _q(fill_s) + ' text-anchor=' + _q(anchor_s) + _id_attr(name) + '>' + html.escape(s) + '</text>'
        self.items.append(el)
        return el

    def line(self, x1, y1, x2, y2, color=None, sw=1):
        color_s = color if color is not None else self.c['border']
        el = '<line x1=' + _q(x1) + ' y1=' + _q(y1) + ' x2=' + _q(x2) + ' y2=' + _q(y2) + ' stroke=' + _q(color_s) + ' stroke-width=' + _q(sw) + ' />'
        self.items.append(el)
        return el

    def circle(self, cx, cy, r, fill=None, stroke=None, sw=1, opacity=None):
        fill_s = fill if fill is not None else 'none'
        stroke_s = stroke if stroke is not None else 'none'
        el = '<circle cx=' + _q(cx) + ' cy=' + _q(cy) + ' r=' + _q(r) + ' fill=' + _q(fill_s) + ' stroke=' + _q(stroke_s) + ' stroke-width=' + _q(sw) + _opacity_attr(opacity) + ' />'
        self.items.append(el)
        return el

    def path(self, d, fill='none', stroke=None, sw=1, opacity=None, name=''):
        stroke_s = stroke if stroke is not None else 'none'
        el = '<path d=' + _q(d) + ' fill=' + _q(fill) + ' stroke=' + _q(stroke_s) + ' stroke-width=' + _q(sw) + _id_attr(name) + _opacity_attr(opacity) + ' />'
        self.items.append(el)
        return el

    def svg(self):
        lines = []
        lines.append('<svg xmlns=' + _q('http://www.w3.org/2000/svg') + ' width=' + _q(self.w) + ' height=' + _q(self.h) + ' viewBox=' + _q('0 0 ' + str(self.w) + ' ' + str(self.h)) + '>')
        lines.append('<title>' + html.escape(self.title) + '</title>')
        lines.extend(self.items)
        lines.append('</svg>')
        return chr(10).join(lines)

    def save(self, path):
        Path(path).write_text(self.svg(), encoding='utf-8')
        return str(path)


def _ident(title):
    out = []
    for ch in title.lower():
        if ch.isalnum():
            out.append(ch)
        elif out and out[-1] != '-':
            out.append('-')
    s = ''.join(out).strip('-')
    if s:
        return s
    return 'frame'


def write_sheet(path, frames, columns=2, gap=80, label=True):
    if not frames:
        return str(path)
    cell_w = max(f.w for f in frames)
    cell_h = max(f.h for f in frames)
    label_h = 24 if label else 0
    rows = (len(frames) + columns - 1) // columns
    sheet_w = gap * (columns + 1) + columns * cell_w
    sheet_h = gap * (rows + 1) + rows * (cell_h + label_h)
    lines = []
    lines.append('<svg xmlns=' + _q('http://www.w3.org/2000/svg') + ' width=' + _q(sheet_w) + ' height=' + _q(sheet_h) + ' viewBox=' + _q('0 0 ' + str(sheet_w) + ' ' + str(sheet_h)) + '>')
    for i, frame in enumerate(frames):
        col = i % columns
        row = i // columns
        x = gap + col * (cell_w + gap)
        y = gap + row * (cell_h + label_h + gap)
        if label:
            lines.append('<text x=' + _q(x) + ' y=' + _q(y + 16) + ' font-family=' + _q(MONO) + ' font-size=' + _q(13) + ' font-weight=' + _q(400) + ' fill=' + _q(DARK['muted']) + ' text-anchor=' + _q('start') + '>' + html.escape(frame.title) + '</text>')
        gid = 'frame-' + _ident(frame.title)
        lines.append('<g id=' + _q(gid) + ' transform=' + _q('translate(' + str(x) + ',' + str(y + label_h) + ')') + '>')
        lines.extend(frame.items)
        lines.append('</g>')
    lines.append('</svg>')
    text_out = chr(10).join(lines)
    Path(path).write_text(text_out, encoding='utf-8')
    png = str(Path(path).with_suffix('.png'))
    subprocess.run(['rsvg-convert', '-z', '0.5', '-o', png, str(path)], check=False)
    return str(path)
