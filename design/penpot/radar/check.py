#!/usr/bin/env python3
'''
Design gate for Project Radar Penpot sheets.
Runs build.py, then validates every R*.svg in this folder.
Colours, sizes and families come from renderkit when it exists,
otherwise from the DESIGN.md token values below.
Exit 0 only when every sheet passes; exit 1 on any violation.
'''
from __future__ import annotations
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

FALLBACK_DARK = {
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
FALLBACK_LIGHT = {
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
FALLBACK_FONT = 'Noto Sans'
FALLBACK_MONO = 'JetBrains Mono'
FALLBACK_SIZES = {11, 12, 13, 14, 16, 20, 24, 32}
BANNED = ['ai-' + 'powered', 'seam' + 'less', 'super' + 'charge', 'un' + 'lock', 'ma' + 'gic', 'revolu' + 'tionize', 'game-' + 'changing', 'effort' + 'less', 'lo' + 'rem']
CAPS_ALLOW = {'API', 'URL', 'RSS', 'CSV', 'JSON', 'HTTP', 'MLOps', 'MLOPS', 'DISCOVER_ONLY', 'ASSISTED', 'AUTONOMOUS', 'CAPTCHA', 'MFA'}
FORBIDDEN_TAGS = {'linearGradient', 'radialGradient', 'filter', 'image'}
ALLOWED_HOSTS = ('example.com', 'example.org', 'example.net')


def load_tokens():
    try:
        import renderkit
        dark = dict(renderkit.DARK)
        light = dict(renderkit.LIGHT)
        font = renderkit.FONT
        mono = renderkit.MONO
        sizes = set(renderkit.SIZES)
    except Exception:
        dark = FALLBACK_DARK
        light = FALLBACK_LIGHT
        font = FALLBACK_FONT
        mono = FALLBACK_MONO
        sizes = set(FALLBACK_SIZES)
    colours = {v.lower() for v in list(dark.values()) + list(light.values())}
    colours.add('none')
    colours.add('currentcolor')
    return colours, font, mono, sizes


def local(tag):
    return tag.rsplit('}', 1)[-1]


def style_map(style):
    out = {}
    for part in style.split(';'):
        if ':' not in part:
            continue
        key, val = part.split(':', 1)
        out[key.strip().lower()] = val.strip()
    return out


def first_family(value):
    return value.split(',')[0].strip().strip(chr(39))


def parse_size(value):
    text = value.strip().lower()
    if text.endswith('px'):
        text = text[:-2]
    return float(text)


def host_allowed(host):
    host = host.lower().strip('.')
    for allowed in ALLOWED_HOSTS:
        if host == allowed or host.endswith('.' + allowed):
            return True
    return False


def find_urls(text):
    hosts = []
    for token in text.split():
        clean = token.strip('.,;:()[]<>')
        low = clean.lower()
        if '://' in low:
            rest = low.split('://', 1)[1]
            host = rest.split('/')[0].split(':')[0]
            hosts.append(host)
        elif low.startswith('www.'):
            hosts.append(low.split('/')[0])
        elif '.' in clean:
            parts = clean.split('.')
            if len(parts) >= 2 and parts[-1].lower() in ('com', 'org', 'net', 'io', 'dev', 'app', 'ai', 'co'):
                hosts.append(clean.lower())
    return hosts


def validate(path, colours, font, mono, sizes):
    violations = []
    try:
        tree = ET.parse(path)
    except Exception as exc:
        return 0, ['unparsable: ' + str(exc)]
    root = tree.getroot()
    count = len(list(root.iter()))
    vb = root.get('viewBox')
    box = None
    if vb is None:
        violations.append('no viewBox on root svg')
    else:
        try:
            nums = [float(v) for v in vb.replace(',', ' ').split()]
            if len(nums) == 4:
                box = nums
            else:
                violations.append('viewBox needs 4 numbers')
        except ValueError:
            violations.append('viewBox not numeric')
    for elem in root.iter():
        tag = local(elem.tag)
        if tag in FORBIDDEN_TAGS:
            violations.append('forbidden element <' + tag + '>')
        style = style_map(elem.get('style', ''))
        pairs = []
        for attr in ('fill', 'stroke', 'stop-color', 'color'):
            if elem.get(attr) is not None:
                pairs.append((attr, elem.get(attr)))
            if attr in style:
                pairs.append((attr, style[attr]))
        for attr, value in pairs:
            val = value.strip().lower()
            if val.startswith('url('):
                violations.append(attr + ' uses url reference on <' + tag + '>')
            elif val not in colours:
                violations.append('colour ' + value.strip() + ' not in tokens (' + attr + ' on <' + tag + '>)')
        size_val = elem.get('font-size') or style.get('font-size')
        if size_val is not None:
            try:
                size = parse_size(size_val)
                if size not in sizes and int(size) not in sizes:
                    violations.append('font-size ' + size_val + ' not in sizes')
            except ValueError:
                violations.append('font-size ' + size_val + ' not numeric')
        fam_val = elem.get('font-family') or style.get('font-family')
        if fam_val is not None:
            fam = first_family(fam_val)
            if fam != font and fam != mono:
                violations.append('font-family ' + fam + ' not in tokens')
        if tag == 'text' and box is not None:
            x = elem.get('x')
            y = elem.get('y')
            if x is None or y is None:
                violations.append('text element without x or y')
            else:
                try:
                    xv = float(x.replace(',', ' ').split()[0])
                    yv = float(y.replace(',', ' ').split()[0])
                    if not (box[0] <= xv <= box[0] + box[2] and box[1] <= yv <= box[1] + box[3]):
                        violations.append('text at (' + str(xv) + ', ' + str(yv) + ') outside viewBox')
                except (ValueError, IndexError):
                    violations.append('text x or y not numeric')
    text = ''.join(root.itertext())
    if '!' in text:
        violations.append('text contains an exclamation mark')
    for ch in sorted(set(text)):
        code = ord(ch)
        if (0x1F000 <= code <= 0x1FAFF) or (0x2600 <= code <= 0x27BF):
            violations.append('emoji ' + ch + ' in text')
    low = text.lower()
    for word in BANNED:
        if word in low:
            violations.append('banned word ' + word + ' in text')
    for host in sorted(set(find_urls(text))):
        if host and not host_allowed(host):
            violations.append('url host ' + host + ' not example.com, example.org or example.net')
    for token in text.split():
        word = token.strip('.,;:()[]<>')
        if len(word) > 4 and word.isupper() and word not in CAPS_ALLOW:
            if all(c.isupper() or c == '_' or c.isdigit() for c in word):
                violations.append('all-caps word ' + word + ' in text')
    seen = set()
    uniq = []
    for v in violations:
        if v not in seen:
            seen.add(v)
            uniq.append(v)
    return count, uniq


def run_build():
    build = HERE / 'build.py'
    if not build.exists():
        print('build.py missing')
        return 1
    result = subprocess.run([sys.executable, str(build)], cwd=str(HERE), capture_output=True, text=True)
    if result.stdout.strip():
        print(result.stdout.rstrip())
    if result.stderr.strip():
        print(result.stderr.rstrip())
    return result.returncode


def main():
    if run_build() != 0:
        print('check failed: build.py failed')
        return 1
    colours, font, mono, sizes = load_tokens()
    sheets = sorted(HERE.glob('R*.svg'))
    if not sheets:
        print('no sheets found')
        return 1
    failed = False
    for path in sheets:
        count, violations = validate(path, colours, font, mono, sizes)
        stem = path.stem
        if violations:
            failed = True
            extra = ''
            if len(violations) > 3:
                extra = ' (+' + str(len(violations) - 3) + ' more)'
            print(stem + ': ' + '; '.join(violations[:3]) + extra)
        else:
            print(stem + ': ok (' + str(count) + ' elements)')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
