'''Ported from model-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Attachments for Model: the proxy takes text only, so each image is
replaced by a text surrogate, a header with type and size plus what
a describer could read from it. The only describer ported is the
optional image command from MODEL_IMAGE_CMD or
MODEL_PROXY_IMAGE_CMD, run as <cmd> <image path> with stdout as
the description. The macOS Vision OCR describer is NOT ported: with
no command configured, the surrogate says no description is
available. Results are cached by SHA256 of label plus base64 data.
'''
from __future__ import annotations

import base64
import hashlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

MAX_DESCRIPTION_CHARS = 6000
DESCRIBE_TIMEOUT_SECONDS = 60
MAX_FILE_BYTES = 10 * 1024 * 1024
_CLIP_MARKER = '\n[… clipped …]\n'
_EXT: dict[str, str] = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/gif': 'gif', 'image/webp': 'webp'}
_MIME: dict[str, str] = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'gif': 'image/gif', 'webp': 'image/webp'}
_IMAGE_PATH = re.compile(r'(?<![\w./-])(/[^\s' + chr(34) + chr(39) + r'`<>|]+\.(?:png|jpe?g|gif|webp))(?![\w/-])', re.IGNORECASE)


@dataclass(frozen=True)
class ImageInput:
    '''One image as base64 data plus its MIME type.'''
    data: str
    mime_type: str


Describer = Callable[[ImageInput], str | None]
_cache: dict[str, str] = {}


def _clip(text: str, max_chars: int) -> str:
    '''Port of clip in session.ts: keep head and tail around a marker.'''
    if max_chars <= 0:
        return ''
    if len(text) <= max_chars:
        return text
    if max_chars <= len(_CLIP_MARKER) + 8:
        return text[:max_chars]
    keep = max_chars - len(_CLIP_MARKER)
    head = -(-keep * 6 // 10)
    return text[:head] + _CLIP_MARKER + text[len(text) - (keep - head):]


def image_surrogate(image: ImageInput, description: str | None = None, label: str = '') -> str:
    '''Pure: the text Model sees in place of one image.'''
    nbytes = len(image.data) * 3 // 4
    header = f'[Attached image{label}: {image.mime_type}, {nbytes / 1024:.1f} KB. Model cannot receive pixels through the proxy, so a text rendering follows.]'
    body = description.strip() if description else ''
    if not body:
        return header + '\n(no text could be extracted from it — no image description command is configured, so a description is unavailable)'
    return header + '\n' + _clip(body, MAX_DESCRIPTION_CHARS)


def _with_temp_image(image: ImageInput, fn: Callable[[str], Any]) -> Any:
    '''Write the image to a temp file with mode 0600, run fn, remove it.'''
    with tempfile.TemporaryDirectory(prefix='model-img-') as tmpdir:
        path = Path(tmpdir) / ('image.' + _EXT.get(image.mime_type, 'bin'))
        path.write_bytes(base64.b64decode(image.data))
        path.chmod(0o600)
        return fn(str(path))


def _run_image_cmd(path: str, cmd: str) -> str | None:
    line = cmd + ' ' + chr(34) + '$1' + chr(34)
    try:
        result = subprocess.run(['/bin/sh', '-c', line, 'sh', path], capture_output=True, text=True, timeout=DESCRIBE_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def default_describer(image: ImageInput, image_cmd: str | None = None) -> str | None:
    '''Only the configured image command; None when none is configured.'''
    cmd = image_cmd or os.environ.get('MODEL_IMAGE_CMD') or os.environ.get('MODEL_PROXY_IMAGE_CMD') or None
    if not cmd:
        return None
    try:
        return _with_temp_image(image, lambda path: _run_image_cmd(path, cmd))
    except (OSError, ValueError):
        return None


def surrogate_for(image: ImageInput, describe: Describer, label: str = '') -> str:
    '''Surrogate for one image, cached by SHA256 of label plus data.'''
    key = hashlib.sha256(label.encode('utf-8') + image.data.encode('utf-8')).hexdigest()
    cached = _cache.get(key)
    if cached is not None:
        return cached
    try:
        description = describe(image)
    except Exception:
        description = None
    surrogate = image_surrogate(image, description, label)
    _cache[key] = surrogate
    return surrogate


def _with_file_surrogates(text: str, describe: Describer) -> str:
    '''Append a surrogate for every readable image file path in text.'''
    extra: list[str] = []
    seen: set[str] = set()
    for match in _IMAGE_PATH.finditer(text):
        path = match.group(1)
        if path in seen:
            continue
        seen.add(path)
        try:
            file_path = Path(path)
            if file_path.stat().st_size > MAX_FILE_BYTES:
                continue
            mime = _MIME.get(file_path.suffix[1:].lower())
            if mime is None:
                continue
            data = base64.b64encode(file_path.read_bytes()).decode('ascii')
            extra.append(surrogate_for(ImageInput(data=data, mime_type=mime), describe, ' file ' + path))
        except (OSError, ValueError):
            continue
    if not extra:
        return text
    return text + '\n\n' + '\n\n'.join(extra)


def inline_attachments(messages: list[dict[str, Any]], describe: Describer | None = None) -> list[dict[str, Any]]:
    '''Replace every image block in user and tool-result messages.'''
    describer = describe or default_describer
    out: list[dict[str, Any]] = []
    for message in messages:
        content = message.get('content')
        if message.get('role') == 'user':
            if isinstance(content, str):
                text = _with_file_surrogates(content, describer)
                out.append(message if text == content else {**message, 'content': text})
                continue
            if isinstance(content, list):
                blocks = [{**block, 'text': _with_file_surrogates(block['text'], describer)} if block.get('type') == 'text' and block.get('text') else block for block in content]
                message = {**message, 'content': blocks}
                content = blocks
        if not isinstance(content, list) or not any(isinstance(block, dict) and block.get('type') == 'image' for block in content):
            out.append(message)
            continue
        blocks = []
        for block in content:
            if block.get('type') != 'image' or not block.get('data'):
                blocks.append(block)
                continue
            image = ImageInput(data=block['data'], mime_type=block.get('mimeType') or 'image/png')
            blocks.append({'type': 'text', 'text': surrogate_for(image, describer)})
        out.append({**message, 'content': blocks})
    return out


def warm_up() -> None:
    '''No-op: the macOS OCR helper is not ported, so nothing to pre-compile.'''
    return None


__all__ = ['ImageInput', 'Describer', 'MAX_DESCRIPTION_CHARS', 'DESCRIBE_TIMEOUT_SECONDS', 'MAX_FILE_BYTES', 'image_surrogate', 'default_describer', 'surrogate_for', 'inline_attachments', 'warm_up']
