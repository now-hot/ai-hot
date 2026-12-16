"""Small, bounded discovery jobs. Reader-supplied destinations are never crawled."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.crawler.base import build_http_client
from app.crawler.security import safe_http_get
from app.database import SessionLocal, ensure_utc, utc_now
from app.models import MuseResource, RawItem
from app.pipeline.classifier import MUSE_RE
from app.pipeline.muse import INVITE, canonical_url, invite_caption, repo_name
from app.seed_muse import seed_muse

log = logging.getLogger("aihot.muse")
GITHUB = "https://api.github.com"
TOOL = re.compile(r"telegram|bot\b|插件|集成|工具|连接器|connector|skill|教程|workflow", re.I)


def _store(db: Session, row: MuseResource) -> bool:
    if db.scalar(select(MuseResource.id).where(MuseResource.url == row.url)):
        return False
    try:
        with db.begin_nested():
            db.add(row)
        return True
    except IntegrityError:
        return False


def _blog(db: Session, html: str) -> int:
    added = 0
    for link in BeautifulSoup(html, "html.parser").select('a[href^="/blog/"]')[:25]:
        path = link["href"]
        heading, stamp = link.find("h2"), link.find("time")
        if not heading or not stamp or not re.fullmatch(r"/blog/[a-z0-9-]+", path):
            continue
        try:
            date = ensure_utc(datetime.fromisoformat(stamp.get("datetime", "")))
        except ValueError:
            continue
        title = heading.get_text(" ", strip=True)[:96]
        desc = link.find("p")
        added += _store(db, MuseResource(
            url="https://muse.ai" + path, title=title, summary=desc.get_text(" ", strip=True)[:420] if desc else title,
            tags=["官方博客"], kind="news", origin="official", channel="blog",
            status="published", published_at=date,
        ))
    return added


def _metadata(row: MuseResource, data: dict, now: datetime) -> None:
    stars = data.get("stargazers_count")
    if not isinstance(stars, int) or stars < 0:
        return
    row.stars = stars
    row.checked_at = now
    row.archived = bool(data.get("archived"))
    cutoff = str(now.date() - timedelta(days=8))
    row.star_history = {k: v for k, v in row.star_history.items() if k >= cutoff} | {str(now.date()): stars}
    if data.get("pushed_at"):
        try:
            row.pushed_at = ensure_utc(datetime.fromisoformat(data["pushed_at"]))
        except (ValueError, TypeError):
            log.warning("Invalid GitHub date, keeping the previous push time")


def _discover_repo(db: Session, data: dict, now: datetime) -> bool:
    name = data.get("full_name") or ""
    description = " ".join((data.get("description") or "").split())
    if (data.get("fork") or data.get("archived") or INVITE.search(name + " " + description)
            or not MUSE_RE.search(name + " " + description)
            or not repo_name("https://github.com/" + name)):
        return False
    url = canonical_url("https://github.com/" + name)
    text = (name + " " + description).lower()
    kind = ("bot" if "telegram" in text else "connector" if "connector" in text or "mcp" in text
            else "skill" if "skill" in text else "tool")
    row = MuseResource(
        title=name.split("/")[-1][:96], url=url, kind=kind, channel="github", tags=["GitHub"],
        summary=description[:420] or name, star_history={},
    )
    _metadata(row, data, now)
    return _store(db, row)


def _social(db: Session, url: str, text: str, date: datetime, now: datetime) -> bool:
    if not MUSE_RE.search(text) or date > now or date < now - timedelta(days=2):
        return False
    invitation = bool(INVITE.search(text))
    if not invitation and not TOOL.search(text):
        return False
    try:
        url = canonical_url(url, invitation=invitation)
    except ValueError:
        return False
    # Never copy a code, private contact details or the post body into this directory.
    if invitation:
        if date <= now - timedelta(hours=24):
            return False
        title, summary = invite_caption(url)
    else:
        title, summary = "Muse 社区工具分享", "请核对原帖后补充工具名称和介绍。"
    return _store(db, MuseResource(
        url=url, title=title, summary=summary, channel="social",
        kind="invite" if invitation else "community",
        expires_at=date + timedelta(hours=24) if invitation else None,
    ))


def _stream(db: Session, now: datetime) -> int:
    rows = db.execute(select(RawItem.canonical_url, RawItem.title, RawItem.excerpt, RawItem.published_at).where(
        RawItem.content_kind == "discourse", RawItem.published_at >= now - timedelta(days=2),
        (RawItem.title.ilike("%muse%") | RawItem.excerpt.ilike("%muse%")),
    ).order_by(RawItem.published_at.desc()).limit(80))
    return sum(_social(db, url, f"{title} {excerpt}", ensure_utc(at), now) for url, title, excerpt, at in rows)


def _telegram(db: Session, channel: str, html: str, now: datetime) -> int:
    count = 0
    for msg in BeautifulSoup(html, "html.parser").select("div[data-post]")[-25:]:
        path, date = msg.get("data-post"), msg.find("time")
        if not date or not re.fullmatch(re.escape(channel) + r"/\d+", path, re.I):
            continue
        try:
            posted = ensure_utc(datetime.fromisoformat(date.get("datetime", "")))
        except ValueError:
            continue
        count += _social(db, "https://t.me/" + path, msg.get_text(" ", strip=True), posted, now)
    return count


async def refresh_muse(db: Session) -> dict:
    now = utc_now()
    stats = {"blog": 0, "social": _stream(db, now), "github": 0, "checked": 0, "errors": 0}
    db.commit()
    candidates = db.execute(select(MuseResource.id, MuseResource.url).where(
        MuseResource.status == "published", MuseResource.url.like("https://github.com/%"),
        ~MuseResource.url.like("https://github.com/%/%/%"),
    ).order_by(MuseResource.checked_at.asc().nulls_first(), MuseResource.id).limit(40)).all()
    db.commit()
    channels = [ch.strip() for ch in settings.muse_telegram_channels.split(",")
                if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{3,31}", ch.strip())][:8]
    async with build_http_client(timeout_seconds=12) as client:
        # Fetch fixed public endpoints only. Hold no database write lock across network I/O.
        async def get(url: str, **params):
            try:
                res = await safe_http_get(client, url, params=params or None, allow_private=False,
                                          max_redirects=0, max_retries=0, max_bytes=2_500_000)
                res.raise_for_status()
                return res.json() if url.startswith(GITHUB) else res.text
            except Exception as exc:
                log.warning("Muse update unavailable (%s): %s", url.split("/")[2], type(exc).__name__)
                stats["errors"] += 1
                return None

        blog = await get("https://muse.ai/blog")
        if blog:
            stats["blog"] = _blog(db, blog)
            db.commit()
        for ch in channels:
            html = await get("https://t.me/s/" + ch)
            if html:
                stats["social"] += _telegram(db, ch, html, now)
                db.commit()
        for phrase in ('"Meta Muse"', '"muse.ai"'):
            result = await get(GITHUB + "/search/repositories", q=phrase + " fork:false archived:false",
                               sort="updated", per_page=25)
            if isinstance(result, dict):
                for item in result.get("items", [])[:25]:
                    stats["github"] += _discover_repo(db, item, now)
                db.commit()
        repos = [(key, name) for key, url in candidates if (name := repo_name(url))][:20]
        for start in range(0, len(repos), 3):
            batch = repos[start:start + 3]
            pages = await asyncio.gather(*(get(GITHUB + "/repos/" + name) for _, name in batch))
            for (key, name), data in zip(batch, pages):
                if not isinstance(data, dict) or (data.get("full_name") or "").lower() != name.lower():
                    continue
                row = db.get(MuseResource, key)
                if row:
                    _metadata(row, data, now)
                    stats["checked"] += 1
            db.commit()
    return stats


async def run_muse() -> dict:
    with SessionLocal() as db:
        seed_muse(db)
        stats = await refresh_muse(db)
        log.info("Muse collection: %s", stats)
        return stats
