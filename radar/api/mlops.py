'''MLOps endpoint: optional synthetic training metrics from the repo.'''
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter

router = APIRouter(prefix='/api', tags=['mlops'])

NOTE = 'training on synthetic data; not proof of real-world performance'


@router.get('/mlops')
def mlops() -> dict:
    repo_root = Path(__file__).resolve().parent.parent.parent
    evidence_dir = repo_root / 'docs' / 'evidence' / 'mlops'
    files: list[dict] = []
    if evidence_dir.is_dir():
        for path in sorted(evidence_dir.glob('*-metrics.json')):
            try:
                files.append({'name': path.name, 'metrics': json.loads(path.read_text(encoding='utf-8'))})
            except (OSError, ValueError) as exc:
                files.append({'name': path.name, 'error': str(exc)})
    return {
        'synthetic': True,
        'note': NOTE,
        # Available only when at least one file parsed: error-only files
        # are not usable metrics, so they must not read as operational.
        'available': any('metrics' in f for f in files),
        'files': files,
    }
