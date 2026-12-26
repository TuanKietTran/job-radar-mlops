'''Ported from muse-proxy (MIT-NC, Copyright (c) 2026 TuanKietTran).

Port of attachments.test.ts cases that still apply (the macOS Vision
OCR describer is not ported, so there is no OCR case). Client cases
from the same brief land here once client.py is unblocked on
session.py.
'''
import base64
import json
import tempfile
from pathlib import Path

from radar.gateway.museproxy.attachments import MAX_DESCRIPTION_CHARS, ImageInput, image_surrogate, inline_attachments


def _png_data(nbytes=2048):
    return base64.b64encode(bytes(nbytes)).decode('ascii')


def test_surrogate_has_header_and_description():
    text = image_surrogate(ImageInput(data=_png_data(), mime_type='image/png'), 'hello')
    assert text.startswith('[Attached image: image/png, 2.0 KB')
    assert text.endswith(chr(10) + 'hello')


def test_surrogate_says_so_when_nothing_extracted_and_clips_long_text():
    assert 'no text could be extracted' in image_surrogate(ImageInput(data='AAAA', mime_type='image/png'), None)
    long_text = image_surrogate(ImageInput(data='AAAA', mime_type='image/png'), 'x' * (MAX_DESCRIPTION_CHARS * 3))
    assert len(long_text) < MAX_DESCRIPTION_CHARS + 300


def test_inline_attachments_replaces_images_keeps_text_and_message_count_and_caches():
    calls = []
    def describe(image):
        calls.append(1)
        return 'desc'
    png = {'type': 'image', 'data': _png_data(), 'mimeType': 'image/png'}
    messages = [
        {'role': 'user', 'content': [{'type': 'text', 'text': 'look'}, png]},
        {'role': 'user', 'content': 'plain'},
        {'role': 'toolResult', 'content': [png]},
    ]
    out = inline_attachments(messages, describe)
    assert len(out) == 3
    assert out[1] is messages[1]
    first = out[0]['content']
    assert [b['type'] for b in first] == ['text', 'text']
    assert 'desc' in first[1]['text']
    assert len(calls) == 1
    assert png['data'] not in json.dumps(out)


def test_failing_describer_still_yields_header_only_surrogate():
    def boom(image):
        raise RuntimeError('boom')
    out = inline_attachments([{'role': 'user', 'content': [{'type': 'image', 'data': 'QUJD', 'mimeType': 'image/jpeg'}]}], boom)
    assert 'no text could be extracted' in out[0]['content'][0]['text']


def test_image_file_path_in_user_text_gets_surrogate_unknown_paths_and_other_roles_left_alone():
    tmpdir = tempfile.mkdtemp(prefix='muse-test-')
    file = str(Path(tmpdir) / 'pi-clipboard-1.png')
    Path(file).write_bytes(bytes([7]) * 300)
    def describe(image):
        return 'OCR TEXT'
    out = inline_attachments([
        {'role': 'user', 'content': file + ' what is this? also /nope/missing.png'},
        {'role': 'user', 'content': [{'type': 'text', 'text': 'see ' + file + '.'}]},
        {'role': 'assistant', 'content': 'I looked at ' + file},
    ], describe)
    assert '/nope/missing.png' + chr(10) * 2 + '[Attached image file ' in out[0]['content']
    assert 'pi-clipboard-1.png: image/png' in out[0]['content']
    assert 'OCR TEXT' in out[0]['content']
    assert 'OCR TEXT' in out[1]['content'][0]['text']
    assert out[2]['content'] == 'I looked at ' + file
