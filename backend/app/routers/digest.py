from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.analyzer import generate_ai_digest_overview
from app.database import get_db, utc_now
from app.integrations.glean_archiver import archive_markdown_to_glean
from app.models import Digest, GleanArchive
from app.pipeline.digest import PERIOD_META, brief_events_query, generate_digest_markdown
from app.schemas import DigestGenerateRequest, DigestOut

router = APIRouter(prefix="/api/digests", tags=["digests"])


def _window_hours(payload: DigestGenerateRequest) -> int:
    if "window_hours" in payload.model_fields_set:
        return payload.window_hours
    return PERIOD_META[payload.period_type][1]


def _serialize_digest(db: Session, d: Digest) -> DigestOut:
    arc = db.scalar(
        select(GleanArchive).where(
            GleanArchive.target_type == "digest",
            GleanArchive.target_key == d.digest_date,
        )
    )
    arc_dict = (
        {
            "document_id": arc.document_id,
            "document_updated_at": arc.document_updated_at,
            "action": arc.action,
            "status": arc.status,
            "error_message": arc.error_message,
            "updated_at": arc.updated_at.isoformat() if arc.updated_at else None,
        }
        if arc
        else None
    )
    return DigestOut(
        id=d.id,
        digest_date=d.digest_date,
        period_type=d.period_type or "daily",
        window_hours=d.window_hours,
        title=d.title,
        markdown_content=d.markdown_content,
        event_count=d.event_count,
        ai_enhanced=d.ai_enhanced,
        created_at=d.created_at,
        glean_archive=arc_dict,
    )


@router.get("", response_model=list[DigestOut])
def list_digests(limit: int = Query(default=15, ge=1, le=50), db: Session = Depends(get_db)):
    rows = db.scalars(select(Digest).order_by(Digest.created_at.desc()).limit(limit)).all()
    return [_serialize_digest(db, d) for d in rows]


@router.post("/preview", response_model=DigestOut)
def preview_digest(payload: DigestGenerateRequest, db: Session = Depends(get_db)):
    # Never load a stored digest or its private archive metadata for a preview.
    digest = generate_digest_markdown(
        db,
        window_hours=_window_hours(payload),
        limit=payload.limit,
        period_type=payload.period_type,
        preview=True,
    )
    return DigestOut.model_validate(digest)


@router.post("/generate", response_model=DigestOut)
async def create_digest(payload: DigestGenerateRequest, db: Session = Depends(get_db)):
    effective_hours = _window_hours(payload)
    now = utc_now()
    events = list(db.scalars(brief_events_query(now, effective_hours, payload.limit, with_sources=True)))
    ai_overview = await generate_ai_digest_overview(db, events) if payload.use_ai and events else None

    digest = generate_digest_markdown(
        db,
        window_hours=effective_hours,
        limit=payload.limit,
        ai_overview=ai_overview,
        period_type=payload.period_type,
        as_of=now,
        events=events,
    )
    return _serialize_digest(db, digest)


@router.post("/{digest_id}/archive-glean")
async def archive_digest_to_glean(digest_id: str, db: Session = Depends(get_db)):
    digest = db.get(Digest, digest_id)
    if digest is None:
        raise HTTPException(status_code=404, detail="简报不存在")

    try:
        arc = await archive_markdown_to_glean(
            db,
            target_type="digest",
            target_key=digest.digest_date,
            title=digest.title,
            markdown_content=digest.markdown_content,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "ok": True,
        "archive": {
            "document_id": arc.document_id,
            "document_updated_at": arc.document_updated_at,
            "action": arc.action,
            "status": arc.status,
            "updated_at": arc.updated_at.isoformat() if arc.updated_at else None,
        },
    }
