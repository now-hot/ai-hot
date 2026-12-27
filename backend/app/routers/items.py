from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import RawItem
from app.pipeline.quota import QuotaPolicy, apply_quota, load_editorial_quota
from app.schemas import RawItemOut

router = APIRouter(prefix="/api/items", tags=["items"])


@router.get("", response_model=list[RawItemOut])
def list_raw_items(
    q: str = Query(default="", max_length=160),
    source_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    diversify: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(RawItem).options(selectinload(RawItem.source))
    if source_id:
        stmt = stmt.where(RawItem.source_id == source_id)
    if category:
        stmt = stmt.where(RawItem.category == category)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                RawItem.title.ilike(pat),
                RawItem.title_zh.ilike(pat),
                RawItem.excerpt.ilike(pat),
                RawItem.excerpt_zh.ilike(pat),
            )
        )

    if diversify and offset == 0 and not source_id:
        quota = load_editorial_quota(db)
        pool = db.scalars(stmt.order_by(RawItem.published_at.desc(), RawItem.first_seen_at.desc()).limit(min(limit * 3, 240))).all()
        rows = apply_quota(
            pool,
            QuotaPolicy(
                limit=limit,
                max_per_source=quota["max_per_source"],
                max_per_category=quota["max_per_category"] * 2,
                strict=False,
            ),
            source_key=lambda ri: ri.source_id,
            category_key=lambda ri: ri.category or "industry",
        )
    else:
        rows = db.scalars(stmt.order_by(RawItem.published_at.desc(), RawItem.first_seen_at.desc()).offset(offset).limit(limit)).all()
    return [
        RawItemOut(
            id=ri.id,
            source_id=ri.source_id,
            source_name=ri.source.name if ri.source else "",
            source_slug=ri.source.slug if ri.source else "",
            credibility_tier=ri.source.credibility_tier if ri.source else "media",
            canonical_url=ri.canonical_url,
            title=ri.title,
            title_zh=ri.title_zh,
            excerpt=ri.excerpt,
            excerpt_zh=ri.excerpt_zh,
            author=ri.author,
            language=ri.language,
            content_kind=ri.content_kind or "news",
            discussion_url=ri.discussion_url,
            category=ri.category,
            entities_json=list(ri.entities_json or []),
            tags_json=list(ri.tags_json or []),
            raw_metrics_json=dict(ri.raw_metrics_json or {}),
            published_at=ri.published_at,
            first_seen_at=ri.first_seen_at,
            processed_at=ri.processed_at,
        )
        for ri in rows
    ]
