"""Shared publication rules for Muse web, syndication, discovery and Telegram."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.crawler.security import UnsafeUrlError, validate_public_http_url
from app.database import ensure_utc, utc_now
from app.models import MuseResource


Kind = Literal["connector", "bot", "tool", "skill", "guide", "workflow", "community", "invite", "news"]
KINDS = {
    "connector": "连接器", "bot": "TG Bot", "tool": "工具", "skill": "Skills",
    "guide": "教程", "workflow": "任务模板", "community": "社区", "invite": "邀请", "news": "动态",
}
REPO_PATH = re.compile(r"/[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_.-]{1,100}")
INVITE = re.compile(r"邀请|放码|invite(?:s|d)?\b|invitation|waitlist", re.I)
POST_PATHS = {
    "x.com": r"/[a-zA-Z0-9_]{1,15}/status/\d{1,24}",
    "t.me": r"/[a-zA-Z][a-zA-Z0-9_]{3,31}/\d{1,16}",
    "www.reddit.com": r"/r/[a-zA-Z0-9_]+/comments/[a-zA-Z0-9]+(?:/[\w%-]+)?",
    "muse.ai": r"/blog/[a-z0-9-]+",
}


def canonical_url(raw: str, *, invitation: bool = False) -> str:
    """Store only the public destination, never tracking parameters or private invites."""
    raw = raw.strip()
    if len(raw) > 640 or re.search(r"[\s\\\x00-\x1f\x7f]", raw):
        raise ValueError("请填写完整的公开链接。")
    try:
        validate_public_http_url(raw, allow_private=False, resolve_dns=False)
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower().rstrip(".")
        port = parts.port
    except (ValueError, UnsafeUrlError):
        raise ValueError("请使用公开的 HTTPS 网页。") from None
    if (parts.scheme != "https" or port not in (None, 443) or "@" in parts.netloc
            or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}", host)):
        raise ValueError("请使用公开的 HTTPS 网页。")
    host = {"www.github.com": "github.com", "twitter.com": "x.com", "www.x.com": "x.com",
            "reddit.com": "www.reddit.com", "www.muse.ai": "muse.ai"}.get(host, host)
    path = parts.path.rstrip("/")
    if re.search(r"(?i)%2e|%2f|%5c|(?:^|/)\.{1,2}(?:/|$)|[\u202a-\u202e\u2066-\u2069]", path):
        raise ValueError("请提供网页的直接链接。")
    if invitation and not re.fullmatch(POST_PATHS.get(host, r"(?!)"), path):
        raise ValueError("邀请信息只收录 X、Telegram、Reddit 的公开帖子或 Muse 官方公告。")
    if host == "t.me" and not re.fullmatch(r"/[a-zA-Z][a-zA-Z0-9_]{3,31}(?:/\d{1,16})?", path):
        raise ValueError("请提供公开的 Telegram 页面。")
    if host == "muse.ai" and re.match(r"^/(?:join|invite)/", path):
        raise ValueError("请勿提交个人邀请链接。")
    if host == "github.com" and REPO_PATH.fullmatch(path):
        path = path.removesuffix(".git").lower()
    # A pasted URL with a session or access key must never be published.
    return f"https://{host}{path}"


def repo_name(url: str) -> str | None:
    parts = urlsplit(url)
    return parts.path[1:] if parts.netloc == "github.com" and REPO_PATH.fullmatch(parts.path) else None


def invite_caption(url: str) -> tuple[str, str]:
    host = urlsplit(url).hostname
    label = {"t.me": "Telegram", "x.com": "X", "www.reddit.com": "Reddit", "muse.ai": "Muse 博客"}[host]
    return f"{label} · Muse 邀请分享", "请到原帖核对名额与参与条件。仅在 Muse 官方页面注册，勿向第三方提供验证码。"


def published(now: datetime):
    return select(MuseResource).where(
        MuseResource.status == "published", MuseResource.published_at <= now,
        or_(MuseResource.expires_at.is_(None), MuseResource.expires_at > now),
    )


def public_origin() -> str:
    return settings.aihot_public_origin or "http://127.0.0.1:3002"


def resource_view(item: MuseResource) -> dict:
    checked = ensure_utc(item.checked_at)
    baseline = item.star_history.get(str(checked.date() - timedelta(days=7))) if checked else None
    return {
        "id": item.id, "url": item.url, "title": item.title, "summary": item.summary,
        "kind": item.kind, "origin": item.origin, "tags": item.tags,
        "guidance": item.guidance, "prompt": item.prompt, "repo": repo_name(item.url),
        "published_at": ensure_utc(item.published_at), "expires_at": ensure_utc(item.expires_at),
        "checked_at": checked, "pushed_at": ensure_utc(item.pushed_at),
        "stars": item.stars, "archived": item.archived,
        "growth": item.stars - baseline if baseline is not None and item.stars is not None else None,
    }


def latest(db: Session, *, kinds: list[str] | None = None, query: str = "", limit: int = 40,
           since: datetime | None = None, until: datetime | None = None) -> list[MuseResource]:
    stmt = published(until or utc_now())
    if kinds:
        stmt = stmt.where(MuseResource.kind.in_(kinds))
    if since:
        # Official articles carry their original publication date even when discovered later.
        stmt = stmt.where(or_(MuseResource.published_at > since, MuseResource.created_at > since))
    if query:
        stmt = stmt.where(or_(
            MuseResource.title.icontains(query, autoescape=True),
            MuseResource.summary.icontains(query, autoescape=True),
            MuseResource.url.icontains(query, autoescape=True),
        ))
    return list(db.scalars(stmt.order_by(MuseResource.published_at.desc(), MuseResource.id).limit(limit)))
