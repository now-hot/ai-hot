"""Artificial Analysis metrics and the site's separate editorial activity chart."""

from __future__ import annotations

import asyncio
import logging
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import lru_cache

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.config import settings
from app.crawler.base import build_http_client
from app.crawler.security import safe_http_get
from app.database import ensure_utc, get_db, utc_now
from app.models import Event, SystemSetting

router = APIRouter(prefix="/api/rankings", tags=["rankings"])
logger = logging.getLogger(__name__)

# Public display is opt-in. Never read the earlier, mixed-source cache here.
_API = "https://artificialanalysis.ai/api/v2/language/models"
_refresh_lock = asyncio.Lock()
_TTL = 3 * 3600


def _metric(value: object) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid metric")
    return value


def _model(item: dict, plan: str) -> dict:
    # Match the precise AA variant, including its effort level. Do not combine
    # models by name or fill missing measurements from a different provider.
    if not all(isinstance(item.get(key), str) and item[key].strip() for key in ("id", "name")):
        raise ValueError("Missing model identity")
    evaluations = item.get("evaluations") or {}
    performance = item.get("performance_v3") or {}
    cost = item.get("artificial_analysis_intelligence_index_cost") or {}
    task = cost.get("cost_per_task") or {}
    coding = _metric(evaluations.get("frontiercode_v2_0")) if plan == "pro" else None
    if coding is not None and coding > 1:
        raise ValueError("Unexpected FrontierCode scale")
    return {
        "id": item["id"], "name": item["name"], "organization": (item.get("model_creator") or {}).get("name") or "",
        "intelligence": _metric(evaluations.get("artificial_analysis_intelligence_index")),
        "coding": coding, "speed": _metric(performance.get("mean_output_tokens_per_second")),
        "cost": _metric(task.get("total_cost")),
    }


async def _download(plan: str) -> dict:
    url = _API + ("/free" if plan == "free" else "")
    key = settings.aa_api_key.get_secret_value().strip()
    models = {}
    page, pages, version, size = 1, 1, None, None
    async with build_http_client({"x-api-key": key, "Accept": "application/json"}, timeout_seconds=8) as client:
        while page <= pages:
            response = await safe_http_get(
                client, url, params={"page": page}, max_bytes=8_000_000,
                max_redirects=0, max_retries=0, allow_private=False,
            )
            response.raise_for_status()
            body = response.json()
            meta = body["pagination"]
            batch = body["data"]
            if page == 1:
                pages, size = meta["total_pages"], meta["page_size"]
                version = _metric(body["intelligence_index_version"])
                if not version or type(pages) is not int or not 1 <= pages <= 20 or type(size) is not int or size <= 0:
                    raise ValueError("Invalid AA snapshot metadata")
            if (meta["page"] != page or meta["total_pages"] != pages or meta["page_size"] != size
                    or meta["has_more"] is not (page < pages) or body["intelligence_index_version"] != version
                    or not isinstance(batch, list) or not 0 < len(batch) <= size or (page < pages and len(batch) != size)):
                raise ValueError("Incomplete or inconsistent AA snapshot")
            for item in batch:
                model = _model(item, plan)
                if model["id"] in models:
                    raise ValueError("Repeated model between pages")
                models[model["id"]] = model
            page += 1
    if not any(m["intelligence"] is not None for m in models.values()):
        raise ValueError("Missing Intelligence Index")
    return {"version": version, "models": list(models.values())}


async def _refresh(bind: Engine, cache_key: str, plan: str) -> dict:
    async with _refresh_lock:
        with Session(bind) as session:
            saved = session.get(SystemSetting, cache_key)
            if saved and saved.value_json["next_check"] > utc_now().timestamp():
                return saved.value_json
        try:
            data = await asyncio.wait_for(_download(plan), timeout=30)
            now = utc_now()
            cache = {**data, "updated": now.isoformat(), "next_check": now.timestamp() + _TTL}
        except Exception as exc:
            # Do not publish failures, partial results, or old figures as a current ranking.
            logger.warning("Artificial Analysis synchronization failed (%s)", type(exc).__name__)
            now = utc_now()
            delay = 3600
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                retry_after = exc.response.headers.get("Retry-After", "")
                if retry_after.isdigit() and len(retry_after) <= 8:
                    delay = max(delay, int(retry_after))
            cache = {"next_check": now.timestamp() + delay}
        with Session(bind) as session:
            session.merge(SystemSetting(key=cache_key, value_json=cache, updated_at=now))
            session.commit()
        return cache


@router.get("")
async def rankings(background: BackgroundTasks, db: Session = Depends(get_db)):
    plan = settings.aa_public_rankings
    if plan not in ("free", "pro") or not settings.aa_api_key.get_secret_value().strip():
        return {"state": "external"}
    bind = db.get_bind()
    cache_key = f"public_rankings_aa_v2_{plan}"
    with Session(bind) as session:
        saved = session.get(SystemSetting, cache_key)
        cache = saved.value_json if saved else {}
    if cache.get("next_check", 0) <= utc_now().timestamp():
        if not _refresh_lock.locked():
            background.add_task(_refresh, bind, cache_key, plan)
        return {"state": "syncing"}
    if not cache.get("models"):
        return {"state": "unavailable"}
    return {"state": "ready", "version": cache["version"], "updated": cache["updated"], "models": cache["models"]}


# A family may be mentioned in both the title and the extracted entities. Count each event once.
_FAMILIES = {
    "GPT": ("GPT", "ChatGPT"), "Claude": ("Claude",), "Gemini": ("Gemini",),
    "DeepSeek": ("DeepSeek", "深度求索"), "Grok": ("Grok",), "Qwen": ("Qwen", "通义千问", "千问"),
    "Llama": ("Llama",), "Kimi": ("Kimi",), "GLM": ("GLM", "ChatGLM"),
    "Mistral": ("Mistral", "Mixtral"), "MiniMax": ("MiniMax",), "Gemma": ("Gemma",),
    "豆包": ("豆包", "Doubao"), "混元": ("混元", "Hunyuan"), "文心": ("文心一言", "ERNIE"),
    "Phi": ("Phi",), "Nova": ("Amazon Nova",), "Command R": ("Command R",),
    "Yi": ("Yi-1", "Yi-34B", "Yi-6B"), "Nemotron": ("Nemotron",),
}
_ALIASES = {alias.casefold(): family for family, names in _FAMILIES.items() for alias in names}
_FAMILY_PATTERN = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, sorted(_ALIASES, key=len, reverse=True))) + r")(?![a-z])",
    re.IGNORECASE | re.ASCII,
)


def _heat(db: Session, days: int, now: datetime) -> dict:
    start = now - timedelta(days=days)
    previous = start - timedelta(days=days)
    first = ensure_utc(db.scalar(select(func.min(Event.last_activity_at))))
    comparable = bool(first and first <= previous)
    news, community, before = Counter(), Counter(), Counter()
    examples: dict[str, list[dict]] = defaultdict(list)
    scanned = 0
    rows = db.execute(
        select(Event.id, Event.title, Event.title_zh, Event.entities_json, Event.content_kind, Event.last_activity_at)
        .where(Event.last_activity_at > previous, Event.last_activity_at <= now)
        .order_by(Event.last_activity_at.desc(), Event.id)
        .execution_options(yield_per=500)
    )
    for event_id, title, title_zh, entities, kind, activity in rows:
        current = ensure_utc(activity) > start
        if current:
            scanned += 1
        names = {_ALIASES[m.group().casefold()] for m in _FAMILY_PATTERN.finditer(f"{title or ''} {title_zh or ''}")}
        names.update(_ALIASES[s.casefold()] for s in (entities or []) if isinstance(s, str) and s.casefold() in _ALIASES)
        for name in names:
            if not current:
                before[name] += 1
                continue
            (community if kind == "discourse" else news)[name] += 1
            if len(examples[name]) < 5:
                examples[name].append({"id": event_id, "title": title_zh or title, "time": ensure_utc(activity).isoformat()})
    items = [
        {"name": name, "score": news[name] + community[name], "news": news[name],
         "community": community[name], "previous": before[name] if comparable else None, "events": events}
        for name, events in examples.items()
    ]
    items.sort(key=lambda x: (-x["score"], x["name"]))
    return {
        "days": days, "updated": now.isoformat(), "scanned": scanned, "comparable": comparable,
        "coverage_start": max(first, start).isoformat() if first else None, "items": items,
    }


@lru_cache(maxsize=6)
def _cached_heat(bind: Engine, days: int, bucket: int) -> dict:
    with Session(bind) as session:
        return _heat(session, days, utc_now())


@router.get("/heat")
def heat(days: int = 7, db: Session = Depends(get_db)):
    if days not in (1, 7, 30):
        raise HTTPException(422, "请选择 1、7 或 30 天")
    return _cached_heat(db.get_bind(), days, int(utc_now().timestamp()) // 300)
