"""A wheel must contain its own executable app, frontend, migrations and demo."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile


def test_wheel_build_and_run_without_source_checkout(tmp_path):
    source = Path(__file__).resolve().parents[1]
    build = subprocess.run([sys.executable, '-m', 'build', '--wheel', '--no-isolation',
                            '--outdir', str(tmp_path / 'dist'), str(source)],
                           capture_output=True, text=True, timeout=120)
    assert build.returncode == 0, build.stdout + build.stderr
    wheel = next((tmp_path / 'dist').glob('*.whl'))
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        for required in ('radar/__main__.py', 'radar/api/app.py', 'radar/agents/runtime.py',
                         'radar/migrations/0001_core.sql', 'radar/web/index.html',
                         'radar/web/assets/app.js', 'radar/demo/profile.example.json',
                         'radar/tests/fixtures/sources/rss.xml'):
            assert required in names
        assert not any('/.env' in name or '__pycache__' in name for name in names)
        archive.extractall(tmp_path / 'installed')
    work = tmp_path / 'empty-working-directory'
    work.mkdir()
    env = {**os.environ, 'PYTHONPATH': str(tmp_path / 'installed'),
           'RADAR_DB': str(tmp_path / 'standalone.db'), 'LLM_PROVIDER': 'mock',
           'RADAR_FIXTURE_MODE': 'true'}
    result = subprocess.run([sys.executable, '-c',
        'from radar.db import connect,migrate; from radar.api.app import create_app; '
        'from radar.demo.seed import seed; import json; '
        'c=connect(); versions=migrate(c); counts=seed(c); '
        'from radar.connectors.runner import run_due; results=run_due(c); '
        'print(json.dumps({"migrations":len(versions),"counts":counts,"sources":results,"missing":create_app().state.routers_missing}))'],
        cwd=work, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    outcome = json.loads(result.stdout)
    assert outcome['migrations'] >= 15
    assert outcome['counts']['profile'] == 1
    assert not outcome['missing']
    assert sum(source['created'] for source in outcome['sources']) >= 4
