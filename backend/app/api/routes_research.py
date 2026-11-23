"""Authenticated read-only access to stored financial research. No provider/sample fallback."""

import hashlib
import json
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db.session import get_db
from ..db.models import FinancialResearchSnapshotRow, FinancialResearchSourceRow,ResearchUniverseEntryRow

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
    from ..config import get_settings
    entry=None
    if not get_settings().is_production() and get_settings().database_url.startswith('sqlite:///'):
        entry=db.get(ResearchUniverseEntryRow,ticker.upper())
        if entry and entry.status=='completed' and entry.snapshot_id:
            current=db.get(FinancialResearchSnapshotRow,entry.snapshot_id)
            if current:row=current
    if hashlib.sha256(row.payload_json.encode()).hexdigest() != row.id:
        raise HTTPException(409, "Integridad del snapshot inválida")
    assessment=None
    if entry and entry.assessment_json:
        from ..research.universe_valuation import current_assessment
        assessment=current_assessment(json.loads(entry.assessment_json),entry.status,entry.updated_at)
    return {
        "snapshot_id": row.id,
        "created_at": row.created_at,
        "research": json.loads(row.payload_json),
        "valuation_assessment":assessment,
        "research_state":entry.status if entry else 'historical',
    }
