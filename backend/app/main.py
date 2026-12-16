from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.provider import load_ai_config
from app.config import settings
from app.database import SessionLocal, engine, get_db, init_db
from app.crawler.express_collector import sync_raw_items_into_express
from app.models import DailyEdition, Event, ExpressPost, MonitoredAccount, RawItem, Source
from app.pipeline.content_skills import seed_builtin_content_skills
from app.routers import admin_auth, agent, digest, discourse, events, express, graph, insights, items, mcp, muse, rankings, settings as settings_router, sources, stream, studio
from app.scheduler import start_scheduler, stop_scheduler
from app.seed_express_accounts import seed_monitored_accounts
from app.seed_sources import seed_initial_sources
from app.seed_muse import seed_muse


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_initial_sources(db)
        seed_builtin_content_skills(db)
        seed_muse(db)
        seed_monitored_accounts(db)
        sync_raw_items_into_express(db, lookback_days=14, limit=400)
    finally:
        db.close()

    if settings.enable_embedded_scheduler:
        start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
    dependencies=[Depends(admin_auth.guest_access)],
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(admin_auth.router)
app.include_router(agent.router)
app.include_router(events.router)
app.include_router(express.router)
app.include_router(insights.router)
app.include_router(discourse.router)
app.include_router(graph.router)
app.include_router(rankings.router)
app.include_router(muse.router)
app.include_router(items.router)
app.include_router(sources.router)
app.include_router(digest.router)
app.include_router(studio.router)
app.include_router(settings_router.router)
app.include_router(mcp.router)
app.include_router(stream.router)


@app.get("/api/editions", tags=["digests"])
def public_editions(db: Session = Depends(get_db)):
    stmt = select(
        DailyEdition.edition_date, DailyEdition.markdown, DailyEdition.event_ids, DailyEdition.created_at
    ).order_by(DailyEdition.edition_date.desc()).limit(30)
    return db.execute(stmt).mappings().all()


@app.get("/api/health", tags=["system"])
def health_check(db: Session = Depends(get_db)):
    ai_cfg = load_ai_config(db)
    return {
        "ok": True,
        "name": settings.app_name,
        "version": settings.app_version,
        "database_dialect": engine.dialect.name,
        "embedded_scheduler_enabled": settings.enable_embedded_scheduler,
        "ai_enabled": ai_cfg.is_ready,
        "counts": {
            "sources": db.scalar(select(func.count(Source.id))) or 0,
            "raw_items": db.scalar(select(func.count(RawItem.id))) or 0,
            "events": db.scalar(select(func.count(Event.id))) or 0,
            "monitored_accounts": db.scalar(select(func.count(MonitoredAccount.id)).where(MonitoredAccount.status == "active")) or 0,
            "express_posts": db.scalar(select(func.count(ExpressPost.id))) or 0,
        },
    }
