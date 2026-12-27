from __future__ import annotations

from contextlib import asynccontextmanager
import hashlib

from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import MutableHeaders
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.provider import load_ai_config
from app.config import settings
from app.database import SessionLocal, engine, get_db, init_db
from app.crawler.express_collector import get_fxtwitter_health, sync_raw_items_into_express
from app.models import DailyEdition, Event, ExpressPost, MonitoredAccount, RawItem, Source
from app.pipeline.content_skills import seed_builtin_content_skills
from app.routers import admin_auth, agent, digest, discourse, events, express, graph, insights, items, mcp, muse, rankings, settings as settings_router, sources, stream, studio
from app.scheduler import get_core_sources_health, start_scheduler, stop_scheduler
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

_ETAG_CACHE_PATHS = frozenset({
    "/api/events",
    "/api/events/overview",
    "/api/editions",
    "/api/editions/intraday",
    "/api/editions/weekly",
    "/api/topics",
    "/api/rankings",
    "/api/rankings/heat",
    "/api/digests/profiles",
})


def _normalize_etag_token(raw: str) -> str:
    tag = raw.strip()
    if tag.startswith("W/") or tag.startswith("w/"):
        tag = tag[2:].strip()
    if len(tag) >= 2 and tag[0] == '"' and tag[-1] == '"':
        inner = tag[1:-1]
        if inner.endswith("-gzip"):
            inner = inner[:-5]
        return f'"{inner}"'
    return tag


def _if_none_match_matches(inm_header: str, current_etag: str) -> bool:
    if not inm_header:
        return False
    cur_norm = _normalize_etag_token(current_etag)
    for part in inm_header.split(","):
        token = part.strip()
        if not token:
            continue
        if token == "*" or _normalize_etag_token(token) == cur_norm:
            return True
    return False


def _merge_vary_header(existing: str | None, additions: tuple[str, ...]) -> str:
    tokens: list[str] = []
    seen: set[str] = set()
    for part in (existing or "").split(","):
        t = part.strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            tokens.append(t)
    for add in additions:
        if add.lower() not in seen:
            seen.add(add.lower())
            tokens.append(add)
    return ", ".join(tokens)


@app.middleware("http")
async def conditional_etag_middleware(request: Request, call_next):
    response = await call_next(request)
    if (
        request.method not in ("GET", "HEAD")
        or response.status_code != 200
        or request.url.path not in _ETAG_CACHE_PATHS
        or "etag" in response.headers
    ):
        return response
    ctype = (response.headers.get("content-type") or "").lower()
    if "application/json" not in ctype:
        return response

    chunks = [chunk async for chunk in response.body_iterator]
    body = b"".join(chunks)
    etag = f'W/"{hashlib.sha256(body).hexdigest()[:16]}"'

    out_headers = MutableHeaders(raw=list(response.headers.raw))
    out_headers["etag"] = etag
    # Never cache transient syncing/unavailable ranking payloads
    is_transient_ranking = request.url.path == "/api/rankings" and (
        b'"state":"syncing"' in body or b'"state": "syncing"' in body or b'"state":"unavailable"' in body
    )
    if is_transient_ranking:
        out_headers["cache-control"] = "no-store"
    elif "cache-control" not in out_headers:
        out_headers["cache-control"] = "private, max-age=20"
    out_headers["vary"] = _merge_vary_header(out_headers.get("vary"), ("Cookie", "Accept-Encoding"))
    if "content-length" in out_headers:
        del out_headers["content-length"]

    if _if_none_match_matches(request.headers.get("if-none-match") or "", etag):
        not_modified = Response(status_code=304)
        for keep in ("etag", "cache-control", "vary", "expires", "date"):
            val = out_headers.get(keep)
            if val is not None:
                not_modified.headers[keep] = val
        return not_modified

    out_resp = Response(
        content=b"" if request.method == "HEAD" else body,
        status_code=response.status_code,
        media_type="application/json",
    )
    out_resp.raw_headers = [
        (k, v)
        for k, v in out_headers.raw
        if k.lower() != b"content-length"
    ] + [(b"content-length", str(len(body)).encode("ascii"))]
    return out_resp

def _enable_head_on_router(router_obj) -> None:
    """Enable HTTP HEAD on read-only GET endpoints so RSS/SEO/uptime probes work cleanly."""
    from fastapi.routing import APIRoute

    for route in getattr(router_obj, "routes", ()):
        if isinstance(route, APIRoute) and route.methods == {"GET"} and route.path != "/mcp":
            route.methods = {"GET", "HEAD"}
        orig = getattr(route, "original_router", None)
        if orig is not None:
            _enable_head_on_router(orig)


for _rt in (
    admin_auth.router,
    agent.router,
    events.router,
    express.router,
    insights.router,
    discourse.router,
    graph.router,
    rankings.router,
    muse.router,
    items.router,
    sources.router,
    digest.router,
    studio.router,
    settings_router.router,
    mcp.router,
    stream.router,
):
    _enable_head_on_router(_rt)
    app.include_router(_rt)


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
        "connectors": {
            "x_fxtwitter": get_fxtwitter_health(db),
            "core_sources": get_core_sources_health(db),
        },
    }


_enable_head_on_router(app)
