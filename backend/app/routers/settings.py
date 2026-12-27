from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.analyzer import analyze_pending_events
from app.pipeline.translator import translate_untranslated_records
from app.ai.provider import (
    AI_PRESETS,
    AiProviderConfig,
    ai_config_public_dict,
    load_ai_config,
    load_ai_usage,
    save_ai_config,
    test_ai_connection,
)
from app.database import get_db
from app.integrations.glean_archiver import (
    GleanConfig,
    glean_config_public_dict,
    load_glean_config,
    save_glean_config,
    test_glean_connection,
)
from app.models import GleanArchive
from app.pipeline.quota import load_editorial_quota, save_editorial_quota
from app.schemas import (
    AiSettingsOut,
    AiSettingsUpdate,
    EditorialQuotaOut,
    EditorialQuotaUpdate,
    GleanSettingsOut,
    GleanSettingsUpdate,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/ai", response_model=AiSettingsOut)
def get_ai_settings(db: Session = Depends(get_db)):
    cfg = load_ai_config(db)
    usage = load_ai_usage(db)
    return AiSettingsOut(**ai_config_public_dict(cfg, usage))


@router.get("/ai/presets")
def get_ai_presets():
    return AI_PRESETS


@router.put("/ai", response_model=AiSettingsOut)
def update_ai_settings(payload: AiSettingsUpdate, db: Session = Depends(get_db)):
    cfg = save_ai_config(
        db,
        enabled=payload.enabled,
        provider_preset=payload.provider_preset,
        base_url=payload.base_url,
        model=payload.model,
        api_key=payload.api_key,
        clear_api_key=payload.clear_api_key,
        auto_analyze_on_fetch=payload.auto_analyze_on_fetch,
        max_events_per_cycle=payload.max_events_per_cycle,
        daily_request_limit=payload.daily_request_limit,
    )
    usage = load_ai_usage(db)
    return AiSettingsOut(**ai_config_public_dict(cfg, usage))


@router.post("/ai/test")
async def test_ai_settings(payload: AiSettingsUpdate | None = None, db: Session = Depends(get_db)):
    current = load_ai_config(db)
    if payload is None:
        cfg = current
    else:
        cfg = AiProviderConfig(
            enabled=True,
            provider_preset=payload.provider_preset,
            base_url=payload.base_url,
            model=payload.model,
            api_key=(payload.api_key or "").strip() or current.api_key,
        )
    return await test_ai_connection(cfg)


@router.post("/ai/analyze-pending")
async def run_analyze_pending(
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return await analyze_pending_events(db, limit=limit)


@router.post("/translate-pending")
async def run_free_translation_pending(
    limit: int = Query(default=120, ge=10, le=300),
    db: Session = Depends(get_db),
):
    return await translate_untranslated_records(db, event_limit=limit, discourse_limit=limit)


@router.get("/editorial", response_model=EditorialQuotaOut)
def get_editorial_quota(db: Session = Depends(get_db)):
    return EditorialQuotaOut(**load_editorial_quota(db))


@router.put("/editorial", response_model=EditorialQuotaOut)
def update_editorial_quota(payload: EditorialQuotaUpdate, db: Session = Depends(get_db)):
    updated = save_editorial_quota(
        db,
        max_per_source=payload.max_per_source,
        max_per_category=payload.max_per_category,
        max_x_share=payload.max_x_share,
    )
    return EditorialQuotaOut(**updated)


@router.get("/glean", response_model=GleanSettingsOut)
def get_glean_settings(db: Session = Depends(get_db)):
    cfg = load_glean_config(db)
    return GleanSettingsOut(**glean_config_public_dict(cfg))


@router.put("/glean", response_model=GleanSettingsOut)
def update_glean_settings(payload: GleanSettingsUpdate, db: Session = Depends(get_db)):
    cfg = save_glean_config(
        db,
        enabled=payload.enabled,
        base_url=payload.base_url,
        write_token=payload.write_token,
        clear_write_token=payload.clear_write_token,
    )
    return GleanSettingsOut(**glean_config_public_dict(cfg))


@router.post("/glean/test")
async def test_glean_settings(payload: GleanSettingsUpdate | None = None, db: Session = Depends(get_db)):
    current = load_glean_config(db)
    if payload is None:
        cfg = current
    else:
        cfg = GleanConfig(
            enabled=True,
            base_url=payload.base_url or current.base_url,
            write_token=(payload.write_token or "").strip() or current.write_token,
        )
    return await test_glean_connection(cfg)


@router.get("/glean/archives")
def list_glean_archives(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    rows = db.scalars(select(GleanArchive).order_by(GleanArchive.updated_at.desc()).limit(limit)).all()
    return [
        {
            "id": r.id,
            "target_type": r.target_type,
            "target_key": r.target_key,
            "title": r.title,
            "document_id": r.document_id,
            "document_updated_at": r.document_updated_at,
            "action": r.action,
            "status": r.status,
            "error_message": r.error_message,
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]
