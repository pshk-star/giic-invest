"""Authenticated read-only access to stored financial research. No provider/sample fallback."""

import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db.session import get_db
from ..db.models import FinancialResearchSnapshotRow, FinancialResearchSourceRow

router = APIRouter(prefix="/research", tags=["financial research"])


@router.get("/companies")
def companies(db: Session = Depends(get_db)):
    return [
        r
        for r in db.scalars(
            select(FinancialResearchSnapshotRow.ticker)
            .distinct()
            .order_by(FinancialResearchSnapshotRow.ticker)
        )
    ]


@router.get("/sources/{sha}")
def source(sha: str, db: Session = Depends(get_db)):
    row = db.get(FinancialResearchSourceRow, sha)
    if not row:
        raise HTTPException(404, "Documento no disponible")
    if hashlib.sha256(row.content).hexdigest() != sha:
        raise HTTPException(409, "Integridad del documento inválida")
    return Response(
        row.content,
        media_type=row.media_type,
        headers={
            "ETag": sha,
            "Cache-Control": "private, max-age=3600",
            "Content-Disposition": f'attachment; filename="{sha}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.get("/{ticker}")
def research(ticker: str, db: Session = Depends(get_db)):
    row = db.scalar(
        select(FinancialResearchSnapshotRow)
        .where(FinancialResearchSnapshotRow.ticker == ticker.upper())
        .order_by(
            FinancialResearchSnapshotRow.created_at.desc(),
            FinancialResearchSnapshotRow.id.desc(),
        )
        .limit(1)
    )
    if not row:
        raise HTTPException(
            404, "No hay una ingesta financiera almacenada para este emisor"
        )
    if hashlib.sha256(row.payload_json.encode()).hexdigest() != row.id:
        raise HTTPException(409, "Integridad del snapshot inválida")
    return {
        "snapshot_id": row.id,
        "created_at": row.created_at,
        "research": json.loads(row.payload_json),
    }
