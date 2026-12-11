'''HTTP API for CV variants.'''
from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile

from radar.db import get_conn

router = APIRouter(prefix='/api/profile/variants', tags=['profile'])

MAX_PDF_BYTES = 15 * 1024 * 1024


def _public(variant):
    '''Variant dict without cv_text, or None.'''
    if variant is None:
        return None
    return {k: v for k, v in variant.items() if k != 'cv_text'}


def _normalize_best(result):
    '''Normalize best_variant_for output to (variant, fit_score, fit_reasons).'''
    if result is None:
        return None, None, None
    if isinstance(result, tuple) and len(result) == 3:
        variant, score, reasons = result
        return _public(variant), score, reasons
    if isinstance(result, dict) and isinstance(result.get('variant'), dict):
        return _public(result['variant']), result.get('fit_score'), result.get('fit_reasons')
    if isinstance(result, dict):
        variant = _public(result)
        score = variant.pop('fit_score', None)
        reasons = variant.pop('fit_reasons', None)
        return variant, score, reasons
    return None, None, None


@router.get('')
def list_variants_endpoint(conn: sqlite3.Connection = Depends(get_conn)) -> list[dict[str, Any]]:
    from radar.profile.cv_import import list_variants
    return list_variants(conn)


@router.post('/import', status_code=201)
async def import_variant_endpoint(name: str = Form(...), file: UploadFile | None = File(default=None), text: str | None = Form(default=None), make_default: bool = Form(default=False), conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    from radar.profile.cv_import import import_cv
    has_file = file is not None and bool(file.filename)
    has_text = text is not None and text.strip() != ''
    if has_file == has_text:
        raise HTTPException(status_code=422, detail='exactly one of file and text is required')
    name = (name or '').strip()
    if not name:
        raise HTTPException(status_code=422, detail='name is required')
    if len(name) > 200:
        raise HTTPException(status_code=422, detail='name exceeds 200 characters')
    if has_text and len(text or '') > 1000000:
        raise HTTPException(status_code=422, detail='text exceeds 1000000 characters')
    try:
        if has_file:
            data = await file.read(MAX_PDF_BYTES + 1)
            if len(data) > MAX_PDF_BYTES:
                raise ValueError('PDF exceeds 15 MB')
            if not data.startswith(b'%PDF-'):
                raise ValueError('file must be a PDF')
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.pdf')
            try:
                tmp.write(data)
                tmp.close()
                return import_cv(conn, name, pdf_path=Path(tmp.name), source='upload:' + (file.filename or ''), make_default=make_default)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return import_cv(conn, name, text=text, make_default=make_default)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get('/best/{opportunity_id}')
def best_variant_endpoint(opportunity_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    from radar.opportunities.store import get as get_opportunity
    from radar.profile.cv_import import best_variant_for
    opp = get_opportunity(conn, opportunity_id)
    if opp is None:
        raise HTTPException(status_code=404, detail='opportunity not found')
    result = best_variant_for(conn, opp)
    if result is None:
        return {'variant': None}
    variant, score, reasons = _normalize_best(result)
    return {'variant': variant, 'fit_score': score, 'fit_reasons': reasons}


@router.get('/{variant_id}')
def get_variant_endpoint(variant_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    from radar.profile.cv_import import get_variant, variant_facts
    variant = get_variant(conn, variant_id)
    if variant is None:
        raise HTTPException(status_code=404, detail='variant not found')
    facts = variant_facts(conn, variant.get('id') or variant_id)
    return {**variant, 'facts': facts}


@router.delete('/{variant_id}', status_code=204)
def delete_variant_endpoint(variant_id: str, conn: sqlite3.Connection = Depends(get_conn)) -> Response:
    from radar.profile.cv_import import delete_variant
    if not delete_variant(conn, variant_id):
        raise HTTPException(status_code=404, detail='variant not found')
    return Response(status_code=204)
