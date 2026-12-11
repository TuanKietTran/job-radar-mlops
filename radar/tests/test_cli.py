'''Tests for radar.cli: parser defaults and offline commands.'''
from __future__ import annotations

from radar.cli import build_parser, main


def test_parser_defaults():
    parser = build_parser()
    serve = parser.parse_args(['serve'])
    assert serve.host == '127.0.0.1'
    assert serve.port == 8000
    worker = parser.parse_args(['worker'])
    assert worker.workers is None
    rank = parser.parse_args(['rank'])
    assert rank.limit == 20
    discover = parser.parse_args(['discover'])
    assert discover.source is None
    assert discover.due is False


def test_migrate_and_status(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv('RADAR_DB', str(tmp_path / 'radar.db'))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    assert main(['migrate']) == 0
    assert main(['migrate']) == 0
    assert main(['status']) == 0
    out = capsys.readouterr().out
    assert 'db:' in out
    assert 'migrations applied:' in out


def test_rank_empty(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv('RADAR_DB', str(tmp_path / 'radar.db'))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    assert main(['migrate']) == 0
    assert main(['rank']) == 0
    assert main(['rank', '--limit', '5']) == 0
    out = capsys.readouterr().out
    assert out.strip() != ''


def test_demo_mock(monkeypatch, tmp_path):
    monkeypatch.setenv('RADAR_DB', str(tmp_path / 'radar.db'))
    monkeypatch.setenv('LLM_PROVIDER', 'mock')
    assert main(['demo']) == 0
