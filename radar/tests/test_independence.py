import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RADAR_DIR = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve()
BANNED_ROOTS = frozenset(['services', 'mlops', 'ops'])
SOURCE_SUFFIXES = frozenset(['.py', '.sql', '.html', '.js', '.css', '.md', '.toml', '.txt', '.json'])


def _is_source(p):
    return not any(part.startswith('.') or part.endswith('.egg-info') or part in {'__pycache__', 'tests', 'build', 'dist'} for part in p.relative_to(RADAR_DIR).parts)


def _py_files():
    return [p for p in RADAR_DIR.rglob('*.py') if _is_source(p)]


def _text_files():
    for p in RADAR_DIR.rglob('*'):
        if p.is_file() and _is_source(p) and p.suffix in SOURCE_SUFFIXES:
            yield p


def test_no_ruxt_string():
    hits = []
    for p in _text_files():
        if p.resolve() == THIS_FILE or str(p.relative_to(RADAR_DIR)) == 'profile/ruxt_pull.py':
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        if 'ruxt' in text.lower():
            hits.append(str(p.relative_to(RADAR_DIR)))
    assert not hits, 'ruxt found in: ' + ', '.join(hits)


def test_no_forbidden_imports():
    hits = []
    for p in _py_files():
        try:
            tree = ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split('.')[0]
                    if root in BANNED_ROOTS:
                        hits.append(str(p.relative_to(RADAR_DIR)) + ': import ' + alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root = node.module.split('.')[0]
                    if root in BANNED_ROOTS:
                        hits.append(str(p.relative_to(RADAR_DIR)) + ': from ' + node.module + ' import ...')
    assert not hits, 'forbidden imports: ' + '; '.join(hits)


def test_standalone_import_and_migrate(tmp_path):
    if not (RADAR_DIR / 'db.py').exists():
        pytest.skip('radar/db.py not present yet')
    if not (RADAR_DIR / 'api' / 'app.py').exists():
        pytest.skip('radar/api/app.py not present yet')
    dest = tmp_path / 'radar'
    shutil.copytree(RADAR_DIR, dest, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    code = (
        'import radar.db\n'
        'conn = radar.db.connect(":memory:")\n'
        'versions = radar.db.migrate(conn)\n'
        'import radar.api.app\n'
        'app = radar.api.app.create_app()\n'
        'print("migrated", len(versions))\n'
    )
    result = subprocess.run([sys.executable, '-c', code], cwd=str(tmp_path), capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, 'standalone import failed: ' + result.stdout + result.stderr
    assert 'migrated' in result.stdout
