from __future__ import annotations

import json
import re
import time as pytime
from collections import Counter, OrderedDict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer, selectinload

from app.ai.provider import (
    assert_ai_budget_available,
    chat_completion,
    load_ai_config,
    record_ai_usage,
)
from app.config import settings
from app.crawler.base import build_http_client
from app.crawler.express_collector import (
    extract_x_status_id,
    fetch_x_fxtwitter_thread,
    run_express_collection_cycle,
    sync_raw_items_into_express,
)
from app.crawler.security import UnsafeUrlError, safe_http_get, validate_public_http_url
from app.database import ensure_utc, get_db, utc_now
from app.models import Event, ExpressPost, ExpressPropagation, MonitoredAccount
from app.pipeline.classifier import extract_entities
from app.pipeline.deep_reader import clean_summary_text, is_foreign_non_zh_en
from app.pipeline.express_classifier import (
    EXPRESS_CATEGORY_LABELS,
    translate_pending_express_posts,
    upsert_express_post_and_propagation,
    viral_verdict,
)
from app.pipeline.intraday_brief import event_has_substantive_summary, get_brief_selected_event_ids
from app.routers.admin_auth import guest_access
from app.schemas import (
    AccountRecommendationCreate,
    ExpressIngestBatchRequest,
    MonitoredAccountBatchImport,
    MonitoredAccountCreate,
    MonitoredAccountOut,
    MonitoredAccountUpdate,
)
from app.seed_express_accounts import ACCOUNT_ROLE_LABELS, seed_monitored_accounts

router = APIRouter(prefix="/api/express", tags=["express"])

CST = timezone(timedelta(hours=8))
_HANDLE_RE = re.compile(r"^[A-Za-z0-9_.-]{2,64}$")


class ExpressAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(..., min_length=2, max_length=240)
    date: str = Field(default="today", max_length=24)
    role: str = Field(default="all", max_length=32)
    category: str = Field(default="", max_length=32)
    use_ai: bool = True


class ExpressFetchUrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    url: str = Field(..., min_length=15, max_length=512)
    translate: bool = True


def _resolve_window_utc(date_param: str, now_utc: datetime) -> tuple[datetime, datetime, str]:
    now_cst = now_utc.astimezone(CST)
    today_cst = now_cst.date()
    clean = (date_param or "today").strip().lower()

    if clean == "yesterday":
        d = today_cst - timedelta(days=1)
        start = datetime.combine(d, time(0, 0), tzinfo=CST).astimezone(timezone.utc)
        end = datetime.combine(today_cst, time(0, 0), tzinfo=CST).astimezone(timezone.utc)
        return start, end, d.isoformat()
    if clean == "7d":
        return now_utc - timedelta(days=7), now_utc + timedelta(minutes=5), "近 7 天"
    if clean == "14d":
        return now_utc - timedelta(days=14), now_utc + timedelta(minutes=5), "近 14 天"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", clean):
        try:
            d = date.fromisoformat(clean)
            start = datetime.combine(d, time(0, 0), tzinfo=CST).astimezone(timezone.utc)
            end = datetime.combine(d + timedelta(days=1), time(0, 0), tzinfo=CST).astimezone(timezone.utc)
            return start, end, d.isoformat()
        except ValueError:
            pass

    # Default: "today" in Beijing Time (UTC+8)
    start = datetime.combine(today_cst, time(0, 0), tzinfo=CST).astimezone(timezone.utc)
    return start, now_utc + timedelta(minutes=5), today_cst.isoformat()


_BOOTSTRAPPED_BINDS: set[int] = set()


def _ensure_express_bootstrapped(db: Session) -> None:
    bind_id = id(db.get_bind())
    if settings.response_cache_enabled and bind_id in _BOOTSTRAPPED_BINDS:
        return
    if db.scalar(select(MonitoredAccount.id).limit(1)) is None:
        seed_monitored_accounts(db)
    if db.scalar(select(ExpressPost.id).limit(1)) is None:
        sync_raw_items_into_express(db, lookback_days=14, limit=400)
    if settings.response_cache_enabled:
        _BOOTSTRAPPED_BINDS.add(bind_id)


def _matches_query(post: ExpressPost, needle: str) -> bool:
    if not needle:
        return True
    nl = needle.lower()
    if (
        nl in (post.author_handle or "").lower()
        or nl in (post.author_name or "").lower()
        or nl in (post.author_org or "").lower()
        or nl in (post.original_text or "").lower()
        or nl in (post.translated_text or "").lower()
    ):
        return True
    if any(nl in str(e).lower() for e in (post.entities_json or [])):
        return True
    if any(nl in str(t).lower() for t in (post.tags_json or [])):
        return True
    for prop in post.propagations or []:
        if prop.account and (nl in prop.account.handle.lower() or nl in prop.account.display_name.lower()):
            return True
    return False


_REPLY_LEAD_RE = re.compile(r"^\s*@\w{1,30}\b")
_MEDIA_BLOG_NOISE_HANDLES = frozenset({"thedecoder_ai", "techcrunch", "theverge", "venturebeat"})
_GH_REPO_URL_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
_GH_OWNER_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+)(?:/|$)", re.I)
_AVATAR_ALLOWED_HOSTS = frozenset({
    "pbs.twimg.com",
    "abs.twimg.com",
    "cdn.bsky.app",
    "avatars.githubusercontent.com",
    "github.com",
})
_AVATAR_GH_PNG_PATH_RE = re.compile(r"^/[A-Za-z0-9_.-]+\.png$")
_AVATAR_CACHE_MAX = 400
_AVATAR_CACHE_TTL_SEC = 6 * 3600
_AVATAR_MAX_BYTES = 512 * 1024
_avatar_cache: OrderedDict[str, tuple[float, bytes, str]] = OrderedDict()


def _github_avatar_from_hint(repo_or_url: str | None) -> str:
    raw = (repo_or_url or "").strip()
    if not raw:
        return ""
    m = _GH_OWNER_RE.search(raw)
    if m:
        owner = m.group(1)
    elif "/" in raw and not raw.startswith("http"):
        owner = raw.split("/", 1)[0].strip()
    else:
        return ""
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", owner):
        return f"https://github.com/{owner}.png?size=80"
    return ""


def _resolve_account_avatar(acct: MonitoredAccount) -> str:
    if acct.avatar_url and acct.avatar_url.strip():
        return acct.avatar_url.strip()
    if acct.github_repo:
        return _github_avatar_from_hint(acct.github_repo)
    return ""


def _resolve_post_avatar(
    post: ExpressPost,
    avatar_by_id: dict[str, str],
    avatar_by_handle: dict[str, str],
) -> str:
    if post.author_avatar and post.author_avatar.strip():
        return post.author_avatar.strip()
    if post.primary_account_id and avatar_by_id.get(post.primary_account_id):
        return avatar_by_id[post.primary_account_id]
    hk = (post.author_handle or "").strip().lower()
    if hk and avatar_by_handle.get(hk):
        return avatar_by_handle[hk]
    if post.platform == "github":
        return _github_avatar_from_hint(post.canonical_url)
    return ""


def _validate_avatar_proxy_url(raw_url: str) -> str:
    clean = (raw_url or "").strip()
    if not clean or len(clean) > 640:
        raise HTTPException(status_code=400, detail="Invalid avatar url")
    parts = urlsplit(clean)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.username or parts.password or host not in _AVATAR_ALLOWED_HOSTS:
        raise HTTPException(status_code=400, detail="Avatar host is not allowed")
    if host == "github.com" and not _AVATAR_GH_PNG_PATH_RE.fullmatch(parts.path or ""):
        raise HTTPException(status_code=400, detail="Invalid GitHub avatar path")
    try:
        validate_public_http_url(clean, allow_private=False)
    except UnsafeUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return clean


@router.get("/avatar")
async def proxy_express_avatar(url: str = Query(..., min_length=12, max_length=640)):
    """Proxy & cache whitelisted X/Bluesky/GitHub profile avatars so visitors in China load avatars reliably."""
    clean_url = _validate_avatar_proxy_url(url)
    now_mono = pytime.monotonic()
    cached = _avatar_cache.get(clean_url)
    if cached is not None:
        exp, body, ctype = cached
        if exp > now_mono:
            _avatar_cache.move_to_end(clean_url)
            return Response(
                content=body,
                media_type=ctype,
                headers={
                    "Cache-Control": "public, max-age=86400, stale-while-revalidate=604800",
                    "X-Content-Type-Options": "nosniff",
                },
            )
        _avatar_cache.pop(clean_url, None)

    try:
        async with build_http_client(
            {"User-Agent": "Mozilla/5.0", "Accept": "image/avif,image/webp,image/png,image/jpeg,*/*"},
            timeout_seconds=8.0,
        ) as client:
            resp = await safe_http_get(client, clean_url, allow_private=False, max_retries=1)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Failed to fetch avatar") from exc

    if resp.status_code != 200:
        raise HTTPException(status_code=404, detail="Avatar unavailable")

    final_host = (urlsplit(str(getattr(resp, "url", "") or "")).hostname or "").lower()
    if final_host and final_host not in _AVATAR_ALLOWED_HOSTS:
        raise HTTPException(status_code=400, detail="Redirected avatar host is not allowed")

    ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not ctype.startswith("image/") or "svg" in ctype:
        raise HTTPException(status_code=415, detail="Unsupported avatar content type")

    body = resp.content or b""
    if not body or len(body) > _AVATAR_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Avatar too large")

    if len(_avatar_cache) >= _AVATAR_CACHE_MAX:
        _avatar_cache.popitem(last=False)
    _avatar_cache[clean_url] = (now_mono + _AVATAR_CACHE_TTL_SEC, body, ctype)

    return Response(
        content=body,
        media_type=ctype,
        headers={
            "Cache-Control": "public, max-age=86400, stale-while-revalidate=604800",
            "X-Content-Type-Options": "nosniff",
        },
    )


def _post_github_repo_key(post: ExpressPost) -> str:
    if post.platform != "github":
        return ""
    m = _GH_REPO_URL_RE.search(post.canonical_url or "")
    if m:
        return m.group(1).lower()
    return f"gh:{post.author_handle.lower()}"


def _filter_and_dedupe_express_window(
    posts: list[ExpressPost],
    events_by_id: dict[str, Event],
    *,
    allow_raw: bool = False,
) -> list[ExpressPost]:
    """Strip media-blog spam, foreign noise, bare title-only official stubs, and repeated daily GitHub builds."""
    if allow_raw:
        return posts
    cleaned: list[ExpressPost] = []
    seen_gh_day: set[tuple[str, str]] = set()
    for p in posts:
        if p.platform == "blog" and p.author_handle.lower() in _MEDIA_BLOG_NOISE_HANDLES:
            continue
        # Bare X replies ("@someone ...") without quote context are noise unless widely reposted
        if (
            p.platform == "x"
            and _REPLY_LEAD_RE.match(p.original_text or "")
            and not p.quoted_post_json
            and (p.repost_accounts_count or 0) < 2
        ):
            continue
        if is_foreign_non_zh_en(p.original_text) and (p.language or "").lower() not in ("zh", "en"):
            continue
        # Hide bare single-line title-only official/blog stubs unless linked Event has substantive summary
        if p.platform in ("official", "blog") and p.raw_item_id:
            orig_lines = [ln.strip() for ln in (p.original_text or "").splitlines() if ln.strip()]
            zh_lines = [ln.strip() for ln in (p.translated_text or "").splitlines() if ln.strip()]
            has_body = len(orig_lines) >= 2 or len(zh_lines) >= 2 or len((p.original_text or "").strip()) >= 110
            if not has_body:
                ev = events_by_id.get(p.event_id) if p.event_id else None
                if not (ev and event_has_substantive_summary(ev)):
                    continue
        # Collapse duplicate daily GitHub builds from the same repo (keep newest first since posts are DESC)
        gh_key = _post_github_repo_key(p)
        if gh_key:
            ts = ensure_utc(p.published_at)
            day_str = ts.astimezone(CST).date().isoformat() if ts else "na"
            if (gh_key, day_str) in seen_gh_day:
                continue
            seen_gh_day.add((gh_key, day_str))
        cleaned.append(p)
    return cleaned


def _serialize_express_post(
    post: ExpressPost,
    *,
    brief_event_ids: set[str],
    events_by_id: dict[str, Event],
    forced_actor: ExpressPropagation | None = None,
    avatar_by_id: dict[str, str] | None = None,
    avatar_by_handle: dict[str, str] | None = None,
) -> dict[str, Any]:
    ev = events_by_id.get(post.event_id) if post.event_id else None
    in_brief = bool(post.event_id and post.event_id in brief_event_ids)
    has_deep = bool(ev and (ev.deep_article_json or event_has_substantive_summary(ev)))

    # If an official/github post has a single-line title only, dynamically attach linked Event's clean summary
    orig_text = post.original_text or ""
    trans_text = post.translated_text or orig_text
    if ev and post.platform in ("official", "blog", "github") and "\n" not in trans_text.strip():
        ev_sum_zh = clean_summary_text(trans_text, ev.summary_zh)
        if not ev_sum_zh and isinstance(ev.deep_brief_json, dict):
            for para in ev.deep_brief_json.get("detailed_paragraphs_zh") or []:
                cand = clean_summary_text(trans_text, str(para or ""))
                if cand:
                    ev_sum_zh = cand[:320]
                    break
        if ev_sum_zh:
            trans_text = f"{trans_text.strip()}\n\n{ev_sum_zh}"
        ev_sum_en = clean_summary_text(orig_text, ev.summary)
        if ev_sum_en and "\n" not in orig_text.strip():
            orig_text = f"{orig_text.strip()}\n\n{ev_sum_en}"

    propagations_out: list[dict[str, Any]] = []
    seen_handles: set[str] = set()
    for prop in post.propagations or []:
        acct = prop.account
        if acct is None or acct.status != "active":
            continue
        key = f"{acct.handle.lower()}:{prop.action_type}"
        if key in seen_handles:
            continue
        seen_handles.add(key)
        propagations_out.append(
            {
                "account_handle": acct.handle,
                "account_name": acct.display_name,
                "account_role": acct.role,
                "account_role_label": ACCOUNT_ROLE_LABELS.get(acct.role, "博主"),
                "is_official": acct.is_official,
                "action_type": prop.action_type,
                "acted_at": ensure_utc(prop.acted_at),
                "comment_text": prop.comment_text or "",
                "comment_text_zh": prop.comment_text_zh or prop.comment_text or "",
                "action_url": prop.action_url or post.canonical_url,
            }
        )

    reposters = [
        p
        for p in propagations_out
        if p["action_type"] in ("repost", "quote")
        and p["account_handle"].lower() != (post.author_handle or "").lower()
    ]
    card_id = f"{post.id}:{forced_actor.id}" if forced_actor else post.id
    viral, viral_reason = viral_verdict(
        platform=post.platform,
        author_role=post.author_role,
        is_official=bool(post.is_official),
        express_category=post.express_category,
        metrics=dict(post.metrics_json or {}),
        repost_accounts_count=len(reposters),
        published_at=post.published_at,
    )

    return {
        "id": card_id,
        "post_id": post.id,
        "platform": post.platform,
        "external_post_id": post.external_post_id,
        "canonical_url": post.canonical_url,
        "author_handle": post.author_handle,
        "author_name": post.author_name,
        "author_role": post.author_role,
        "author_role_label": ACCOUNT_ROLE_LABELS.get(post.author_role, "博主"),
        "author_org": post.author_org,
        "author_avatar": _resolve_post_avatar(post, avatar_by_id or {}, avatar_by_handle or {}),
        "is_official": post.is_official,
        "original_text": orig_text,
        "translated_text": trans_text,
        "has_distinct_original": bool(
            trans_text
            and orig_text
            and trans_text.strip() != orig_text.strip()
        ),
        "language": post.language,
        "translation_status": post.translation_status,
        "is_ai_relevant": post.is_ai_relevant,
        "express_category": post.express_category,
        "express_category_label": EXPRESS_CATEGORY_LABELS.get(post.express_category, "观点访谈"),
        "entities": list(post.entities_json or []),
        "tags": list(post.tags_json or []),
        "media": list(post.media_json or []),
        "quoted_post": post.quoted_post_json,
        "metrics": dict(post.metrics_json or {}),
        "repost_accounts_count": len(reposters),
        "propagations": propagations_out,
        "reposted_by": reposters,
        "forced_reposter": (
            {
                "account_handle": forced_actor.account.handle,
                "account_name": forced_actor.account.display_name,
                "action_type": forced_actor.action_type,
                "acted_at": ensure_utc(forced_actor.acted_at),
            }
            if forced_actor and forced_actor.account
            else None
        ),
        "importance_score": round(float(post.importance_score or 0.0), 1),
        "velocity_score": round(float(post.velocity_score or 0.0), 1),
        "event_id": post.event_id,
        "event_title": (ev.title_zh or ev.title) if ev else None,
        "event_credibility": ev.credibility_status if ev else None,
        "in_daily_brief": in_brief,
        "is_viral": viral,
        "viral_reason": viral_reason,
        "has_deep_article": has_deep,
        "published_at": ensure_utc(post.published_at),
        "first_seen_at": ensure_utc(post.first_seen_at),
        "last_activity_at": ensure_utc(post.last_activity_at),
    }


def _build_quick_questions(q: str, posts: list[ExpressPost]) -> list[str]:
    questions: list[str] = []
    clean_q = q.strip()
    if clean_q:
        questions.append(f"一手账号与 X 上大家怎么看 {clean_q}？")

    questions.extend([
        "今天大家在聊什么核心 AI 热点？",
        "今天发布了哪些新模型与产品更新？",
    ])

    ent_counts: Counter[str] = Counter()
    founder_names: list[str] = []
    for p in posts[:80]:
        for e in p.entities_json or []:
            ent_counts[str(e)] += 1
        if p.author_role in ("founder", "researcher") and p.author_name not in founder_names:
            founder_names.append(p.author_name)

    for ent, _ in ent_counts.most_common(2):
        cand = f"{ent} 最新有哪些一手动态与社区评价？"
        if cand not in questions and ent.lower() != clean_q.lower():
            questions.append(cand)
            break

    if founder_names:
        questions.append(f"{founder_names[0]} 最新分享了什么观点？")

    return questions[:4]


@router.get("")
def list_express_posts(
    date: str = Query(default="today", max_length=24),
    q: str = Query(default="", max_length=160),
    role: str = Query(default="all", pattern="^(all|company|founder|researcher|developer|blogger|investor|cn_creator)$"),
    handles: str = Query(default="", max_length=1200),
    category: str = Query(default="", max_length=32),
    ai_only: bool = Query(default=True),
    merge_reposts: bool = Query(default=True),
    brief_only: bool = Query(default=False),
    official_only: bool = Query(default=False),
    viral_only: bool = Query(default=False),
    sort: str = Query(default="latest", pattern="^(latest|hot|rising)$"),
    post_id: str = Query(default="", max_length=64),
    limit: int = Query(default=150, ge=1, le=300),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    _ensure_express_bootstrapped(db)
    now = utc_now()
    start_utc, end_utc, date_label = _resolve_window_utc(date, now)
    fallback_window = False

    base_stmt = (
        select(ExpressPost)
        .options(selectinload(ExpressPost.propagations).selectinload(ExpressPropagation.account))
        .order_by(ExpressPost.published_at.desc(), ExpressPost.id)
    )

    if post_id.strip():
        window_posts = db.scalars(base_stmt.where(ExpressPost.id == post_id.strip())).all()
    else:
        window_posts = db.scalars(
            base_stmt.where(
                ExpressPost.published_at >= start_utc,
                ExpressPost.published_at <= end_utc,
            ).limit(800)
        ).all()
        if not window_posts and date.strip().lower() == "today":
            # Graceful dev/cold-start fallback to most recent 48h when today's crawl hasn't run yet
            recent_start = now - timedelta(hours=48)
            window_posts = db.scalars(
                base_stmt.where(ExpressPost.published_at >= recent_start, ExpressPost.published_at <= end_utc).limit(500)
            ).all()
            if window_posts:
                fallback_window = True
                date_label = "最近 48 小时"

    active_account_rows = db.scalars(
        select(MonitoredAccount).where(MonitoredAccount.status == "active")
    ).all()
    monitored_total = len(active_account_rows)
    avatar_by_id: dict[str, str] = {}
    avatar_by_handle: dict[str, str] = {}
    for acct_row in active_account_rows:
        av = _resolve_account_avatar(acct_row)
        if not av:
            continue
        avatar_by_id[acct_row.id] = av
        if acct_row.handle:
            avatar_by_handle[acct_row.handle.strip().lower()] = av
        if acct_row.x_handle:
            avatar_by_handle[acct_row.x_handle.strip().lower()] = av
    brief_event_ids = get_brief_selected_event_ids(db)

    linked_eids = [p.event_id for p in window_posts if p.event_id]
    events_by_id: dict[str, Event] = {}
    if linked_eids:
        for ev in db.scalars(
            select(Event)
            .where(Event.id.in_(linked_eids))
            .options(defer(Event.deep_article_json))
        ).all():
            events_by_id[ev.id] = ev

    window_posts = _filter_and_dedupe_express_window(
        list(window_posts),
        events_by_id,
        allow_raw=bool(post_id.strip()),
    )

    ai_count = sum(1 for p in window_posts if p.is_ai_relevant)
    non_ai_count = len(window_posts) - ai_count
    total_repost_actions = sum(
        1
        for p in window_posts
        for prop in (p.propagations or [])
        if prop.action_type in ("repost", "quote")
    )

    handle_filter_set = {
        h.strip().lstrip("@").lower() for h in handles.split(",") if h.strip()
    }
    needle = q.strip()

    # Pre-category / pre-role scoped list for accurate facet counts
    ai_scoped = [p for p in window_posts if (not ai_only or p.is_ai_relevant)]
    if official_only:
        ai_scoped = [p for p in ai_scoped if p.is_official]
    if brief_only:
        ai_scoped = [p for p in ai_scoped if p.event_id and p.event_id in brief_event_ids]
    if handle_filter_set:
        ai_scoped = [
            p
            for p in ai_scoped
            if p.author_handle.lower() in handle_filter_set
            or any(
                prop.account and prop.account.handle.lower() in handle_filter_set
                for prop in (p.propagations or [])
            )
        ]
    if needle:
        ai_scoped = [p for p in ai_scoped if _matches_query(p, needle)]

    # Role counts across current query/date/toggles
    role_counts: dict[str, dict[str, int]] = {
        rk: {"count": 0, "brief_selected": 0} for rk in ACCOUNT_ROLE_LABELS
    }
    for p in ai_scoped:
        rk = p.author_role if p.author_role in role_counts else "blogger"
        role_counts[rk]["count"] += 1
        if p.event_id and p.event_id in brief_event_ids:
            role_counts[rk]["brief_selected"] += 1

    role_scoped = [p for p in ai_scoped if role == "all" or p.author_role == role]

    # 10-category counts across current role + query + date + toggles
    cat_counts: dict[str, int] = {ck: 0 for ck in EXPRESS_CATEGORY_LABELS}
    for p in role_scoped:
        ck = p.express_category if p.express_category in cat_counts else "opinion"
        cat_counts[ck] += 1

    filtered = [p for p in role_scoped if not category or p.express_category == category]

    if sort == "hot":
        filtered.sort(
            key=lambda p: (
                p.repost_accounts_count,
                p.importance_score,
                int((p.metrics_json or {}).get("likes") or 0) + int((p.metrics_json or {}).get("reposts") or 0) * 2,
                ensure_utc(p.published_at) or now,
            ),
            reverse=True,
        )
    elif sort == "rising":
        filtered.sort(
            key=lambda p: (
                p.velocity_score,
                p.repost_accounts_count,
                ensure_utc(p.last_activity_at) or now,
            ),
            reverse=True,
        )
    else:
        filtered.sort(key=lambda p: ensure_utc(p.published_at) or now, reverse=True)

    # Leaderboards computed on window AI posts
    author_activity: dict[str, dict[str, Any]] = {}
    for p in window_posts:
        if not p.is_ai_relevant:
            continue
        hk = p.author_handle.lower()
        resolved_av = _resolve_post_avatar(p, avatar_by_id, avatar_by_handle)
        entry = author_activity.setdefault(
            hk,
            {
                "handle": p.author_handle,
                "name": p.author_name,
                "role": p.author_role,
                "role_label": ACCOUNT_ROLE_LABELS.get(p.author_role, "博主"),
                "org": p.author_org,
                "avatar": resolved_av,
                "is_official": p.is_official,
                "count": 0,
                "impact_score": 0.0,
            },
        )
        if not entry["avatar"] and resolved_av:
            entry["avatar"] = resolved_av
        entry["count"] += 1
        entry["impact_score"] = round(entry["impact_score"] + float(p.importance_score or 0.0), 1)
        for prop in p.propagations or []:
            if prop.action_type in ("repost", "quote") and prop.account and prop.account.status == "active":
                rk = prop.account.handle.lower()
                rentry = author_activity.setdefault(
                    rk,
                    {
                        "handle": prop.account.handle,
                        "name": prop.account.display_name,
                        "role": prop.account.role,
                        "role_label": ACCOUNT_ROLE_LABELS.get(prop.account.role, "博主"),
                        "org": prop.account.organization,
                        "avatar": _resolve_account_avatar(prop.account),
                        "is_official": prop.account.is_official,
                        "count": 0,
                        "impact_score": 0.0,
                    },
                )
                rentry["count"] += 1
                rentry["impact_score"] = round(rentry["impact_score"] + float(p.importance_score or 0.0) * 0.4, 1)

    most_active = sorted(author_activity.values(), key=lambda x: (x["count"], x["impact_score"]), reverse=True)[:10]
    highest_impact = sorted(author_activity.values(), key=lambda x: (x["impact_score"], x["count"]), reverse=True)[:8]

    most_propagated_posts = sorted(
        (p for p in window_posts if p.is_ai_relevant),
        key=lambda p: (p.repost_accounts_count, p.velocity_score, p.importance_score),
        reverse=True,
    )[:5]
    official_first_posts = [p for p in window_posts if p.is_official and p.is_ai_relevant][:5]

    # Serialize posts (merged vs unmerged propagation rows), optionally pre-filtered to viral-only for fast SSR
    def _is_post_viral(post_obj: ExpressPost) -> bool:
        active_reposters = {
            pr.account.handle.lower()
            for pr in (post_obj.propagations or [])
            if pr.account
            and pr.account.status == "active"
            and pr.action_type in ("repost", "quote")
            and pr.account.handle.lower() != (post_obj.author_handle or "").lower()
        }
        v, _ = viral_verdict(
            platform=post_obj.platform,
            author_role=post_obj.author_role,
            is_official=bool(post_obj.is_official),
            express_category=post_obj.express_category,
            metrics=dict(post_obj.metrics_json or {}),
            repost_accounts_count=len(active_reposters),
            published_at=post_obj.published_at,
            now=now,
        )
        return v

    viral_filtered_count = sum(1 for p in filtered if _is_post_viral(p))
    effective_filtered = [p for p in filtered if _is_post_viral(p)] if (viral_only and not post_id.strip()) else filtered

    posts_out: list[dict[str, Any]] = []
    if merge_reposts:
        for p in effective_filtered[:limit]:
            posts_out.append(
                _serialize_express_post(
                    p,
                    brief_event_ids=brief_event_ids,
                    events_by_id=events_by_id,
                    avatar_by_id=avatar_by_id,
                    avatar_by_handle=avatar_by_handle,
                )
            )
    else:
        expanded: list[tuple[datetime, ExpressPost, ExpressPropagation | None]] = []
        for p in effective_filtered:
            props = [pr for pr in (p.propagations or []) if pr.account and pr.account.status == "active"]
            if len(props) <= 1:
                expanded.append((ensure_utc(p.published_at) or now, p, None))
            else:
                for pr in props:
                    expanded.append((ensure_utc(pr.acted_at) or ensure_utc(p.published_at) or now, p, pr))
        if sort == "latest":
            expanded.sort(key=lambda t: t[0], reverse=True)
        for _ts, p, pr in expanded[:limit]:
            posts_out.append(
                _serialize_express_post(
                    p,
                    brief_event_ids=brief_event_ids,
                    events_by_id=events_by_id,
                    forced_actor=pr,
                    avatar_by_id=avatar_by_id,
                    avatar_by_handle=avatar_by_handle,
                )
            )

    brief_selected_in_filtered = sum(
        1 for p in filtered if p.event_id and p.event_id in brief_event_ids
    )

    return {
        "as_of": now,
        "date_label": date_label,
        "fallback_window": fallback_window,
        "viral_only": bool(viral_only and not post_id.strip()),
        "stats": {
            "monitored_accounts": monitored_total,
            "total_in_window": len(window_posts),
            "ai_relevant_count": ai_count,
            "non_ai_count": non_ai_count,
            "repost_count": total_repost_actions,
            "unique_filtered_count": len(filtered),
            "viral_filtered_count": viral_filtered_count,
            "brief_selected_count": brief_selected_in_filtered,
        },
        "role_counts": role_counts,
        "category_counts": [
            {"key": ck, "label": label, "count": cat_counts.get(ck, 0)}
            for ck, label in EXPRESS_CATEGORY_LABELS.items()
        ],
        "quick_questions": _build_quick_questions(needle, filtered or ai_scoped),
        "leaderboards": {
            "most_active": most_active,
            "highest_impact": highest_impact,
            "most_propagated": [
                {
                    "id": p.id,
                    "author_name": p.author_name,
                    "author_handle": p.author_handle,
                    "text": (p.translated_text or p.original_text)[:96],
                    "repost_accounts_count": p.repost_accounts_count,
                    "velocity_score": round(p.velocity_score, 1),
                }
                for p in most_propagated_posts
            ],
            "official_firsts": [
                {
                    "id": p.id,
                    "author_name": p.author_name,
                    "author_handle": p.author_handle,
                    "text": (p.translated_text or p.original_text)[:96],
                    "published_at": ensure_utc(p.published_at),
                }
                for p in official_first_posts
            ],
        },
        "posts": posts_out,
    }


@router.get("/accounts")
def list_monitored_accounts(
    role: str = Query(default="all", pattern="^(all|company|founder|researcher|developer|blogger|investor|cn_creator)$"),
    status: str = Query(default="active", pattern="^(active|pending|paused|rejected|all)$"),
    q: str = Query(default="", max_length=120),
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    _ensure_express_bootstrapped(db)
    effective_status = "active" if guest else status
    stmt = select(MonitoredAccount).order_by(MonitoredAccount.priority.desc(), MonitoredAccount.display_name.asc())
    if effective_status != "all":
        stmt = stmt.where(MonitoredAccount.status == effective_status)
    if role != "all":
        stmt = stmt.where(MonitoredAccount.role == role)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                MonitoredAccount.handle.ilike(pat),
                MonitoredAccount.display_name.ilike(pat),
                MonitoredAccount.organization.ilike(pat),
                MonitoredAccount.bio.ilike(pat),
            )
        )
    rows = db.scalars(stmt.limit(600)).all()

    all_active = db.scalars(select(MonitoredAccount.role).where(MonitoredAccount.status == "active")).all()
    role_totals = Counter(all_active)
    pending_count = (
        0
        if guest
        else (db.scalar(select(func.count(MonitoredAccount.id)).where(MonitoredAccount.status == "pending")) or 0)
    )

    accounts_out = []
    for r in rows:
        item = MonitoredAccountOut.model_validate(r)
        if not item.avatar_url:
            item.avatar_url = _resolve_account_avatar(r)
        accounts_out.append(item)

    return {
        "total_active": sum(role_totals.values()),
        "pending_count": pending_count,
        "role_totals": {rk: role_totals.get(rk, 0) for rk in ACCOUNT_ROLE_LABELS},
        "accounts": accounts_out,
    }


@router.post("/ask")
async def ask_express_intelligence(
    payload: ExpressAskRequest,
    db: Session = Depends(get_db),
    guest: bool = Depends(guest_access),
):
    """Search Express posts and return a source-cited intelligence answer (zero-cost deterministic + optional Admin AI)."""
    _ensure_express_bootstrapped(db)
    now = utc_now()
    start_utc, end_utc, date_label = _resolve_window_utc(payload.date, now)

    candidates = db.scalars(
        select(ExpressPost)
        .where(ExpressPost.is_ai_relevant.is_(True), ExpressPost.published_at >= now - timedelta(days=7))
        .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
        .limit(240)
    ).all()

    in_window = [p for p in candidates if start_utc <= (ensure_utc(p.published_at) or now) <= end_utc]
    pool = in_window if in_window else candidates

    if payload.role and payload.role != "all":
        pool = [p for p in pool if p.author_role == payload.role]
    if payload.category:
        pool = [p for p in pool if p.express_category == payload.category]

    q_text = payload.question.strip()
    q_entities = extract_entities(q_text)
    tokens = [
        tok.lower()
        for tok in re.findall(r"[A-Za-z0-9_.-]{2,}|[\u4e00-\u9fff]{2,}", q_text)
        if tok.lower() not in {"今天", "大家", "什么", "怎么看", "哪些", "最新", "说了", "关于", "一手", "账号", "动态", "消息", "热点"}
    ]

    want_products = any(w in q_text for w in ("产品", "发布", "新模型", "模型", "上线", "更新"))

    scored: list[tuple[float, ExpressPost]] = []
    for p in pool:
        hay = f"{p.author_handle} {p.author_name} {p.author_org} {p.original_text} {p.translated_text or ''}".lower()
        p_ents = set(p.entities_json or [])
        ent_hits = len(set(q_entities) & p_ents)
        tok_hits = sum(1 for t in tokens[:6] if t in hay)
        cat_hit = 1.5 if (want_products and p.express_category in ("new_model", "product_launch")) else 0.0
        if q_entities or tokens:
            if ent_hits == 0 and tok_hits == 0 and not (want_products and cat_hit > 0):
                continue
        score = ent_hits * 35.0 + tok_hits * 18.0 + cat_hit * 15.0 + float(p.importance_score or 0.0) * 0.4 + p.repost_accounts_count * 8.0
        scored.append((score, p))

    if not scored and not q_entities:
        scored = [(float(p.importance_score or 0.0) + p.repost_accounts_count * 8.0, p) for p in pool]

    scored.sort(key=lambda pair: pair[0], reverse=True)
    top_posts = [p for _, p in scored[:8]]

    citations = [
        {
            "index": idx,
            "post_id": p.id,
            "author_name": p.author_name,
            "author_handle": p.author_handle,
            "author_role_label": ACCOUNT_ROLE_LABELS.get(p.author_role, "博主"),
            "category_label": EXPRESS_CATEGORY_LABELS.get(p.express_category, "观点访谈"),
            "text_zh": (p.translated_text or p.original_text or "")[:240],
            "canonical_url": p.canonical_url,
            "event_id": p.event_id,
            "published_at": ensure_utc(p.published_at),
        }
        for idx, p in enumerate(top_posts, start=1)
    ]

    if not top_posts:
        return {
            "question": q_text,
            "mode": "empty",
            "answer_md": "当前时间与筛选范围内未检索到直接匹配的一手速递。可尝试切换到「近 7 天」或放宽分类筛选后重新提问。",
            "citations": [],
        }

    # Optional Admin Platform AI synthesis (never triggered by anonymous guests)
    if not guest and payload.use_ai:
        cfg = load_ai_config(db)
        if cfg.is_ready:
            try:
                assert_ai_budget_available(db, cfg)
                ctx_lines = [
                    f"[{c['index']}] {c['author_name']} (@{c['author_handle']} · {c['author_role_label']} · {c['category_label']}): {c['text_zh']}"
                    for c in citations
                ]
                reply = await chat_completion(
                    cfg,
                    [
                        {
                            "role": "system",
                            "content": (
                                "你是 AI HOT 情报问答助手。仅根据提供的站内一手速递材料回答用户问题，用 [1]、[2] 标注引用来源编号。"
                                "区分官方确认事实与个人观点，不编造材料之外的信息，控制在 250 字以内，条理清晰。"
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"用户问题：{q_text}\n\n站内速递材料：\n" + "\n".join(ctx_lines),
                        },
                    ],
                    temperature=0.2,
                    max_tokens=700,
                )
                record_ai_usage(db, succeeded=True)
                if reply and reply.strip():
                    return {
                        "question": q_text,
                        "mode": "platform_ai",
                        "model_used": cfg.model,
                        "answer_md": reply.strip(),
                        "citations": citations,
                    }
            except Exception:
                record_ai_usage(db, succeeded=False)

    # Zero-key deterministic structured citation synthesis
    ent_counter: Counter[str] = Counter()
    cat_counter: Counter[str] = Counter()
    for p in top_posts:
        cat_counter[EXPRESS_CATEGORY_LABELS.get(p.express_category, "观点访谈")] += 1
        for e in p.entities_json or []:
            ent_counter[str(e)] += 1

    focus_ents = "、".join(k for k, _ in ent_counter.most_common(4)) or "AI 核心生态"
    focus_cats = "、".join(f"{k}({v})" for k, v in cat_counter.most_common(3))
    lines = [
        f"基于站内检索到的 **{len(top_posts)} 条高相关一手速递**（聚焦 **{focus_ents}**，主要集中在 {focus_cats}）：",
        "",
    ]
    for c in citations[:5]:
        snippet = c["text_zh"].replace("\n", " ").strip()
        if len(snippet) > 135:
            snippet = snippet[:134].rstrip() + "…"
        lines.append(
            f"- **[{c['index']}] {c['author_name']} (@{c['author_handle']} · {c['author_role_label']})**：{snippet}"
        )

    return {
        "question": q_text,
        "mode": "citation_synthesis",
        "date_label": date_label,
        "answer_md": "\n".join(lines),
        "citations": citations,
    }


@router.post("/recommendations", status_code=202)
def recommend_account(payload: AccountRecommendationCreate, db: Session = Depends(get_db)):
    """Bounded reader recommendation endpoint. Enters pending moderation queue without active crawling."""
    raw_handle = payload.handle.strip().lstrip("@")
    if "x.com/" in raw_handle or "twitter.com/" in raw_handle:
        raw_handle = raw_handle.rstrip("/").split("/")[-1].split("?")[0]
    if not _HANDLE_RE.fullmatch(raw_handle):
        raise HTTPException(status_code=422, detail="请填写有效的账号 Handle（字母、数字、下划线或域名）。")

    now = utc_now()
    recent_pending = (
        db.scalar(
            select(func.count(MonitoredAccount.id)).where(
                MonitoredAccount.status == "pending",
                MonitoredAccount.created_at > now - timedelta(hours=1),
            )
        )
        or 0
    )
    if recent_pending >= 40:
        raise HTTPException(status_code=429, detail="近期推荐较多，请稍后再试。")

    exists = db.scalar(select(MonitoredAccount).where(func.lower(MonitoredAccount.handle) == raw_handle.lower()))
    if exists is not None:
        raise HTTPException(status_code=409, detail="该账号已在监测名单或待审核队列中。")

    acct = MonitoredAccount(
        handle=raw_handle,
        display_name=(payload.display_name or raw_handle).strip()[:120],
        role=payload.role,
        organization=payload.organization.strip()[:120],
        x_handle=raw_handle if "." not in raw_handle else "",
        bsky_actor=raw_handle if "." in raw_handle else "",
        status="pending",
        recommend_reason=payload.reason.strip()[:420],
        priority=75,
    )
    db.add(acct)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该账号已在监测名单或待审核队列中。") from None
    return {"accepted": True, "handle": raw_handle}


# === Admin-only Account Management & Ingestion Endpoints ===


@router.post("/accounts", response_model=MonitoredAccountOut, status_code=201)
def create_monitored_account(payload: MonitoredAccountCreate, db: Session = Depends(get_db)):
    clean_handle = payload.handle.strip().lstrip("@")
    if not _HANDLE_RE.fullmatch(clean_handle):
        raise HTTPException(status_code=422, detail="账号 Handle 格式不合法")
    if payload.rss_url:
        try:
            validate_public_http_url(payload.rss_url, resolve_dns=False)
        except UnsafeUrlError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if db.scalar(select(MonitoredAccount.id).where(func.lower(MonitoredAccount.handle) == clean_handle.lower())):
        raise HTTPException(status_code=409, detail=f"账号 @{clean_handle} 已存在")

    data = payload.model_dump()
    data["handle"] = clean_handle
    if not data["x_handle"] and "." not in clean_handle:
        data["x_handle"] = clean_handle
    acct = MonitoredAccount(**data)
    db.add(acct)
    db.commit()
    db.refresh(acct)
    return MonitoredAccountOut.model_validate(acct)


@router.post("/accounts/batch")
def batch_import_accounts(payload: MonitoredAccountBatchImport, db: Session = Depends(get_db)):
    existing = {
        h.lower() for h in db.scalars(select(MonitoredAccount.handle)).all()
    }
    added = 0
    skipped = 0
    for item in payload.accounts:
        clean_handle = item.handle.strip().lstrip("@")
        if not _HANDLE_RE.fullmatch(clean_handle) or clean_handle.lower() in existing:
            skipped += 1
            continue
        if item.rss_url:
            try:
                validate_public_http_url(item.rss_url, resolve_dns=False)
            except UnsafeUrlError:
                skipped += 1
                continue
        data = item.model_dump()
        data["handle"] = clean_handle
        if not data["x_handle"] and "." not in clean_handle:
            data["x_handle"] = clean_handle
        db.add(MonitoredAccount(**data))
        existing.add(clean_handle.lower())
        added += 1
    db.commit()
    return {"ok": True, "added": added, "skipped": skipped}


@router.patch("/accounts/{account_id}", response_model=MonitoredAccountOut)
def update_monitored_account(account_id: str, payload: MonitoredAccountUpdate, db: Session = Depends(get_db)):
    acct = db.get(MonitoredAccount, account_id)
    if acct is None:
        raise HTTPException(status_code=404, detail="监测账号不存在")
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("rss_url"):
        try:
            validate_public_http_url(updates["rss_url"], resolve_dns=False)
        except UnsafeUrlError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    for k, v in updates.items():
        setattr(acct, k, v)
    db.commit()
    db.refresh(acct)
    return MonitoredAccountOut.model_validate(acct)


@router.delete("/accounts/{account_id}")
def delete_monitored_account(account_id: str, db: Session = Depends(get_db)):
    acct = db.get(MonitoredAccount, account_id)
    if acct is None:
        raise HTTPException(status_code=404, detail="监测账号不存在")
    db.delete(acct)
    db.commit()
    return {"ok": True}


@router.post("/fetch")
async def trigger_express_fetch(db: Session = Depends(get_db)):
    _ensure_express_bootstrapped(db)
    stats = await run_express_collection_cycle(db, poll_remote=True, translate=True)
    return {"ok": True, **stats}


@router.post("/fetch-url")
async def fetch_and_ingest_x_url(payload: ExpressFetchUrlRequest, db: Session = Depends(get_db)):
    """Fetch a single public X post or author thread via FxTwitter /2/thread/{id} and ingest into AI Express."""
    if not settings.x_fxtwitter_enabled:
        raise HTTPException(status_code=503, detail="FxTwitter 连接器当前已禁用（X_FXTWITTER_ENABLED=false）")
    post_id = extract_x_status_id(payload.url)
    if not post_id:
        raise HTTPException(status_code=422, detail="请提供有效的 X 推文链接或推文数字 ID")

    data = await fetch_x_fxtwitter_thread(post_id)
    if data is None:
        raise HTTPException(status_code=502, detail="无法从 FxTwitter 读取该推文（可能不存在、私密或上游暂时不可用）")

    _ensure_express_bootstrapped(db)
    accounts = db.scalars(select(MonitoredAccount).where(MonitoredAccount.status == "active")).all()
    by_handle = {a.handle.lower(): a for a in accounts}
    for a in accounts:
        if a.x_handle:
            by_handle[a.x_handle.lower()] = a

    orig_h = data["author_handle"]
    orig_acct = by_handle.get(orig_h.lower())
    merged_metrics = {**data["metrics"], "fx_thread_enriched": True}

    post, created = upsert_express_post_and_propagation(
        db,
        platform="x",
        external_post_id=data["post_id"],
        canonical_url=data["canonical_url"],
        original_text=data["text"],
        author_handle=orig_acct.handle if orig_acct else orig_h,
        author_name=orig_acct.display_name if orig_acct else data["author_name"],
        author_role=orig_acct.role if orig_acct else "blogger",
        author_org=orig_acct.organization if orig_acct else "",
        author_avatar=data["author_avatar"] or (orig_acct.avatar_url if orig_acct else ""),
        is_official=bool(orig_acct.is_official) if orig_acct else False,
        primary_account=orig_acct,
        acting_account=orig_acct,
        action_type="post",
        acted_at=data["published_at"],
        media=data["media"],
        quoted_post=data["quoted_post"],
        metrics=merged_metrics,
        published_at=data["published_at"],
    )
    db.commit()

    if payload.translate and settings.enable_free_translation and post.translated_text is None:
        await translate_pending_express_posts(db, limit=5)
        db.refresh(post)

    return {
        "ok": True,
        "created": created,
        "thread_count": data["thread_count"],
        "post": {
            "id": post.id,
            "external_post_id": post.external_post_id,
            "canonical_url": post.canonical_url,
            "author_handle": post.author_handle,
            "author_name": post.author_name,
            "original_text": post.original_text,
            "translated_text": post.translated_text,
            "media": list(post.media_json or []),
            "metrics": dict(post.metrics_json or {}),
            "published_at": ensure_utc(post.published_at),
        },
    }


@router.post("/ingest")
async def ingest_external_express_batch(payload: ExpressIngestBatchRequest, db: Session = Depends(get_db)):
    """Admin/webhook batch ingest endpoint for external X collectors, deduplicating by post ID & merging reposts."""
    _ensure_express_bootstrapped(db)
    accounts = db.scalars(select(MonitoredAccount)).all()
    by_handle = {a.handle.lower(): a for a in accounts}
    for a in accounts:
        if a.x_handle:
            by_handle[a.x_handle.lower()] = a

    created_count = 0
    merged_count = 0
    for item in payload.items:
        try:
            validate_public_http_url(item.canonical_url, resolve_dns=False)
        except UnsafeUrlError:
            continue
        orig_h = item.author_handle.strip().lstrip("@")
        orig_acct = by_handle.get(orig_h.lower())
        actor_h = (item.reposted_by_handle or orig_h).strip().lstrip("@")
        acting_acct = by_handle.get(actor_h.lower()) or orig_acct

        _, created = upsert_express_post_and_propagation(
            db,
            platform=item.platform,
            external_post_id=item.external_post_id,
            canonical_url=item.canonical_url,
            original_text=item.original_text,
            translated_text=item.translated_text,
            author_handle=orig_acct.handle if orig_acct else orig_h,
            author_name=orig_acct.display_name if orig_acct else (item.author_name or orig_h),
            author_role=orig_acct.role if orig_acct else item.author_role,
            author_org=orig_acct.organization if orig_acct else item.author_org,
            author_avatar=item.author_avatar or (orig_acct.avatar_url if orig_acct else ""),
            is_official=bool(orig_acct.is_official) if orig_acct else (item.author_role == "company"),
            primary_account=orig_acct,
            acting_account=acting_acct,
            action_type=item.action_type,
            comment_text=item.comment_text,
            media=item.media,
            quoted_post=item.quoted_post,
            metrics=item.metrics,
            published_at=item.published_at,
        )
        if created:
            created_count += 1
        else:
            merged_count += 1

    db.commit()
    return {"ok": True, "new_posts": created_count, "merged_propagations": merged_count}
