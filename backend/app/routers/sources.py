from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.analyzer import analyze_pending_events
from app.ai.provider import load_ai_config
from app.crawler.manager import fetch_single_source, fetch_sources_batch, select_due_sources
from app.crawler.security import UnsafeUrlError, validate_public_http_url
from app.database import ensure_utc, get_db
from app.models import FetchRun, RawItem, Source
from app.schemas import FetchTriggerResult, SourceCreate, SourceOut, SourceUpdate
from app.seed_sources import INITIAL_SOURCES, SOURCE_PACKS

router = APIRouter(prefix="/api/sources", tags=["sources"])


@router.get("", response_model=list[SourceOut])
def list_sources(db: Session = Depends(get_db)):
    rows = db.scalars(select(Source).order_by(Source.priority.desc(), Source.name.asc())).all()
    return [SourceOut.model_validate(s) for s in rows]


@router.get("/public", response_model=list[SourceOut])
def public_source_status(db: Session = Depends(get_db)):
    # Never publish operator-supplied feed URLs, request options or error details.
    specs = {s["slug"]: s for s in INITIAL_SOURCES}
    rows = db.scalars(select(Source).where(Source.slug.in_(specs)).order_by(Source.priority.desc(), Source.name))
    return [
        SourceOut(
            **{k: v for k, v in specs[row.slug].items() if k not in {"config_json", "enabled"}},
            id=row.id,
            enabled=row.enabled,
            last_fetched_at=row.last_fetched_at,
            last_success_at=row.last_success_at,
            consecutive_failures=row.consecutive_failures,
            total_items=row.total_items,
        )
        for row in rows
    ]


@router.get("/metrics")
def get_source_metrics(db: Session = Depends(get_db), public_only: bool = False):
    runs = db.scalars(select(FetchRun).order_by(FetchRun.started_at.desc()).limit(200)).all()
    sources_map = {s.id: s for s in db.scalars(select(Source)).all()}

    total_runs = len(runs)
    ok_runs = sum(1 for r in runs if r.status in ("ok", "not_modified"))
    success_rate = round((ok_runs / total_runs) * 100, 1) if total_runs else 100.0
    durations = [r.duration_ms for r in runs if isinstance(r.duration_ms, int)]
    avg_fetch_ms = round(sum(durations) / len(durations), 1) if durations else 0.0

    # Discovery Lag (first_seen_at - published_at) & Processing Latency (processed_at - first_seen_at)
    recent_items = db.scalars(select(RawItem).order_by(RawItem.first_seen_at.desc()).limit(150)).all()
    lag_minutes: list[float] = []
    proc_ms: list[float] = []
    for ri in recent_items:
        pub = ensure_utc(ri.published_at)
        seen = ensure_utc(ri.first_seen_at)
        proc = ensure_utc(ri.processed_at)
        if pub and seen:
            diff_min = (seen - pub).total_seconds() / 60.0
            # Filter out historical archives older than 7 days when computing live discovery lag
            if 0.0 <= diff_min <= 7 * 24 * 60:
                lag_minutes.append(diff_min)
        if seen and proc:
            pdiff = (proc - seen).total_seconds() * 1000.0
            if pdiff >= 0:
                proc_ms.append(pdiff)

    recent_run_rows = []
    public_names = {s["slug"]: s["name"] for s in INITIAL_SOURCES}
    for r in runs[:25]:
        src = sources_map.get(r.source_id)
        if public_only and (not src or src.slug not in public_names):
            continue
        recent_run_rows.append({
            "id": r.id,
            "source_id": r.source_id,
            "source_name": public_names[src.slug] if public_only else (src.name if src else "已删除信源"),
            "source_slug": src.slug if src else "",
            "started_at": ensure_utc(r.started_at).isoformat() if r.started_at else None,
            "status": r.status,
            "fetched_count": r.fetched_count,
            "new_items_count": r.new_items_count,
            "duration_ms": r.duration_ms,
            "error_message": None if public_only else r.error_message,
        })

    return {
        "total_runs_sampled": total_runs,
        "source_success_rate_pct": success_rate,
        "avg_fetch_duration_ms": avg_fetch_ms,
        "avg_discovery_lag_minutes": round(sum(lag_minutes) / len(lag_minutes), 1) if lag_minutes else None,
        "avg_processing_latency_ms": round(sum(proc_ms) / len(proc_ms), 1) if proc_ms else 0.0,
        "recent_runs": recent_run_rows,
    }


@router.get("/packs")
def list_source_packs(db: Session = Depends(get_db)):
    all_sources = db.scalars(select(Source)).all()
    packs_out = []
    for p in SOURCE_PACKS:
        members = [s for s in all_sources if s.pack_slug == p["slug"]]
        enabled_count = sum(1 for s in members if s.enabled)
        packs_out.append({
            "slug": p["slug"],
            "name": p["name"],
            "description": p["description"],
            "total_sources": len(members),
            "enabled_sources": enabled_count,
            "all_enabled": len(members) > 0 and enabled_count == len(members),
        })
    return packs_out


@router.post("/packs/{pack_slug}/toggle")
def toggle_source_pack(pack_slug: str, enabled: bool = Query(...), db: Session = Depends(get_db)):
    members = db.scalars(select(Source).where(Source.pack_slug == pack_slug)).all()
    if not members:
        raise HTTPException(status_code=404, detail=f"未找到主题包: {pack_slug}")
    for s in members:
        s.enabled = enabled
    db.commit()
    return {"ok": True, "pack_slug": pack_slug, "enabled": enabled, "updated_count": len(members)}


@router.get("/export")
def export_sources(db: Session = Depends(get_db)):
    rows = db.scalars(select(Source).order_by(Source.priority.desc(), Source.name.asc())).all()
    return {
        "version": "1.0",
        "count": len(rows),
        "sources": [
            {
                "slug": s.slug,
                "name": s.name,
                "source_type": s.source_type,
                "url": s.url,
                "group_name": s.group_name,
                "credibility_tier": s.credibility_tier,
                "default_category": s.default_category,
                "language": s.language,
                "priority": s.priority,
                "poll_interval_minutes": s.poll_interval_minutes,
                "enabled": s.enabled,
                "config_json": s.config_json,
            }
            for s in rows
        ],
    }


@router.post("", response_model=SourceOut, status_code=201)
def create_source(payload: SourceCreate, db: Session = Depends(get_db)):
    try:
        validate_public_http_url(payload.url, resolve_dns=False)
    except UnsafeUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    exists = db.scalar(select(Source.id).where(Source.slug == payload.slug))
    if exists:
        raise HTTPException(status_code=409, detail=f"信源 slug '{payload.slug}' 已存在")
    src = Source(**payload.model_dump())
    db.add(src)
    db.commit()
    db.refresh(src)
    return SourceOut.model_validate(src)


@router.patch("/{source_id}", response_model=SourceOut)
def update_source(source_id: str, payload: SourceUpdate, db: Session = Depends(get_db)):
    src = db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="信源不存在")
    updates = payload.model_dump(exclude_unset=True)
    if "url" in updates and updates["url"]:
        try:
            validate_public_http_url(updates["url"], resolve_dns=False)
        except UnsafeUrlError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    for k, v in updates.items():
        setattr(src, k, v)
    db.commit()
    db.refresh(src)
    return SourceOut.model_validate(src)


@router.delete("/{source_id}")
def delete_source(source_id: str, db: Session = Depends(get_db)):
    src = db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="信源不存在")
    db.delete(src)
    db.commit()
    return {"ok": True}


@router.post("/fetch-all", response_model=FetchTriggerResult)
async def trigger_fetch_all(
    due_only: bool = Query(default=False),
    group: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    if due_only:
        targets = select_due_sources(db)
    else:
        stmt = select(Source).where(Source.enabled.is_(True)).order_by(Source.priority.desc())
        if group:
            stmt = stmt.where(Source.group_name == group)
        targets = db.scalars(stmt).all()

    result = await fetch_sources_batch(db, targets)

    ai_cfg = load_ai_config(db)
    if ai_cfg.is_ready and ai_cfg.auto_analyze_on_fetch and result["new_items"] > 0:
        await analyze_pending_events(db, limit=ai_cfg.max_events_per_cycle)

    return FetchTriggerResult(
        sources_processed=result["sources_processed"],
        fetched_items=result["fetched_items"],
        new_items=result["new_items"],
        events_created_or_updated=result["events_created_or_updated"],
        errors=result["errors"],
    )


@router.post("/{source_id}/fetch")
async def trigger_single_fetch(source_id: str, db: Session = Depends(get_db)):
    src = db.get(Source, source_id)
    if src is None:
        raise HTTPException(status_code=404, detail="信源不存在")
    outcome = await fetch_single_source(db, src)
    return outcome
