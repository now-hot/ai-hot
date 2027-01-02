from __future__ import annotations

import asyncio
import logging
import re
import time
import weakref
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import feedparser
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.crawler.base import build_http_client, parse_datetime_utc
from app.crawler.security import UnsafeUrlError, safe_http_get
from app.crawler.social import BSKY_PUBLIC_HOST
from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, MonitoredAccount, RawItem, SystemSetting
from app.pipeline.deep_reader import clean_summary_text, is_foreign_non_zh_en
from app.pipeline.express_classifier import (
    backlink_orphan_express_posts,
    compute_express_scores,
    promote_breaking_express_posts_to_events,
    translate_pending_express_posts,
    upsert_express_post_and_propagation,
)
from app.pipeline.extractor import clean_html_to_excerpt

logger = logging.getLogger("aihot.express")

_EXPRESS_WRITE_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()


def get_express_write_lock() -> asyncio.Lock:
    """Return a per-event-loop lock serializing express_posts writers inside a worker."""
    loop = asyncio.get_running_loop()
    lock = _EXPRESS_WRITE_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _EXPRESS_WRITE_LOCKS[loop] = lock
    return lock

_CONNECTOR_HEALTH_KEY = "connector_health:express"
_last_heavy_x_cycle: datetime | None = None
_bsky_last_polled_at: dict[str, datetime] = {}
_bsky_fail_streak: dict[str, int] = {}
_bsky_backoff_until: dict[str, datetime] = {}
_rsshub_last_polled_at: dict[str, datetime] = {}
_fx_last_polled_at: dict[str, datetime] = {}
_fx_fail_streak: dict[str, int] = {}
_fx_backoff_until: dict[str, datetime] = {}
_fx_runtime_stats: dict[str, Any] = {
    "last_cycle_at": None,
    "last_duration_ms": 0,
    "last_polled": 0,
    "last_new_posts": 0,
    "last_failed": 0,
    "consecutive_degraded_cycles": 0,
    "last_circuit_break_at": None,
    "cooldown_until": None,
    "rate_limit_streak": 0,
    "active_base_url": None,
}

_FX_PERMANENT_STATUS = frozenset({400, 404, 410})
_FX_HARD_ABORT_STATUS = frozenset({400, 410, 503})
_FX_CIRCUIT_BREAKER_THRESHOLD = 15
_FX_MAX_POST_AGE_DAYS = 7
# Bare replies ("@someone ...") without a quote lack context and read as noise in the feed.
_FX_REPLY_LEAD_RE = re.compile(r"^\s*@\w{1,30}\b")
_FX_STALE_MINUTES = 8
_FX_PREFERRED_MODE_TTL_HOURS = 6
_FX_MEDIA_RESCUE_SKIP_REPLIES_MINUTES = 30


def _fx_pacing_delay() -> float:
    return max(0.0, float(getattr(settings, "x_fxtwitter_request_interval_seconds", 0.6) or 0.0))


def _parse_retry_after_seconds(resp: Any) -> int:
    headers = getattr(resp, "headers", None)
    if not headers:
        return 0
    raw = str(headers.get("retry-after") or headers.get("Retry-After") or "").strip()
    if raw.isdigit():
        return max(0, min(int(raw), 3600))
    return 0


def _get_fx_global_cooldown(db: Session | None) -> tuple[datetime | None, int]:
    """Read DB-backed global 429 cooldown so worker restarts never resume hammering FxTwitter."""
    mem_until = _parse_iso_dt(_fx_runtime_stats.get("cooldown_until"))
    mem_streak = int(_fx_runtime_stats.get("rate_limit_streak") or 0)
    store = _load_express_health_store(db)
    stored_fx = store.get("x_fxtwitter") if isinstance(store.get("x_fxtwitter"), dict) else None
    if stored_fx is not None:
        db_until = _parse_iso_dt(stored_fx.get("cooldown_until"))
        db_streak = int(stored_fx.get("rate_limit_streak") or 0)
        if db_until is not None and (mem_until is None or db_until > mem_until):
            return db_until, max(db_streak, mem_streak)
        if mem_until is None:
            return db_until, db_streak
    return mem_until, mem_streak


def _parse_iso_dt(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return ensure_utc(value)
    if isinstance(value, str) and value.strip():
        try:
            return ensure_utc(datetime.fromisoformat(value.strip()))
        except ValueError:
            return None
    return None


def _get_acct_connector_ts(
    acct: MonitoredAccount,
    conn: str,
    mem: dict[str, datetime],
    key: str,
) -> datetime | None:
    if acct.last_fetched_at is None:
        return None
    if key in mem:
        return ensure_utc(mem[key])
    cstate = acct.connector_state_json if isinstance(acct.connector_state_json, dict) else {}
    sub = cstate.get(conn) if isinstance(cstate.get(conn), dict) else {}
    return _parse_iso_dt(sub.get("last_polled_at"))


def _set_acct_connector_state(acct: MonitoredAccount, conn: str, patch: dict[str, Any]) -> None:
    cstate = dict(acct.connector_state_json) if isinstance(acct.connector_state_json, dict) else {}
    sub = dict(cstate.get(conn)) if isinstance(cstate.get(conn), dict) else {}
    for k, v in patch.items():
        if v is None:
            sub.pop(k, None)
        elif isinstance(v, datetime):
            sub[k] = ensure_utc(v).isoformat()
        else:
            sub[k] = v
    cstate[conn] = sub
    acct.connector_state_json = cstate


def _get_acct_fx_backoff(acct: MonitoredAccount, fx_key: str) -> tuple[int, datetime | None]:
    if fx_key in _fx_backoff_until or fx_key in _fx_fail_streak:
        return int(_fx_fail_streak.get(fx_key, 0)), _fx_backoff_until.get(fx_key)
    cstate = acct.connector_state_json if isinstance(acct.connector_state_json, dict) else {}
    sub = cstate.get("fx") if isinstance(cstate.get("fx"), dict) else {}
    return int(sub.get("fail_streak") or 0), _parse_iso_dt(sub.get("backoff_until"))


def _get_acct_bsky_backoff(acct: MonitoredAccount, bsky_key: str) -> tuple[int, datetime | None]:
    if bsky_key in _bsky_backoff_until or bsky_key in _bsky_fail_streak:
        return int(_bsky_fail_streak.get(bsky_key, 0)), _bsky_backoff_until.get(bsky_key)
    cstate = acct.connector_state_json if isinstance(acct.connector_state_json, dict) else {}
    sub = cstate.get("bsky") if isinstance(cstate.get("bsky"), dict) else {}
    return int(sub.get("fail_streak") or 0), _parse_iso_dt(sub.get("backoff_until"))


def _load_express_health_store(db: Session | None) -> dict[str, Any]:
    if db is None:
        return {}
    try:
        row = db.get(SystemSetting, _CONNECTOR_HEALTH_KEY)
        if row and isinstance(row.value_json, dict):
            return dict(row.value_json)
    except Exception:
        return {}
    return {}


def _save_express_health_store(db: Session, section: str, data: dict[str, Any]) -> None:
    row = db.get(SystemSetting, _CONNECTOR_HEALTH_KEY)
    payload = dict(row.value_json) if (row and isinstance(row.value_json, dict)) else {}
    clean: dict[str, Any] = {}
    for k, v in data.items():
        clean[k] = ensure_utc(v).isoformat() if isinstance(v, datetime) else v
    payload[section] = clean
    payload["updated_at"] = utc_now().isoformat()
    if row is None:
        db.add(SystemSetting(key=_CONNECTOR_HEALTH_KEY, value_json=payload))
    else:
        row.value_json = payload


def reset_express_poll_state() -> None:
    """Reset in-memory per-connector poll timestamps and backoff state."""
    global _last_heavy_x_cycle
    _last_heavy_x_cycle = None
    _bsky_last_polled_at.clear()
    _bsky_fail_streak.clear()
    _bsky_backoff_until.clear()
    _rsshub_last_polled_at.clear()
    _fx_last_polled_at.clear()
    _fx_fail_streak.clear()
    _fx_backoff_until.clear()
    _fx_runtime_stats.update(
        {
            "last_cycle_at": None,
            "last_duration_ms": 0,
            "last_polled": 0,
            "last_new_posts": 0,
            "last_failed": 0,
            "consecutive_degraded_cycles": 0,
            "last_circuit_break_at": None,
            "cooldown_until": None,
            "rate_limit_streak": 0,
            "active_base_url": None,
        }
    )


def get_fxtwitter_health(db: Session | None = None) -> dict[str, Any]:
    """Return DB-backed runtime health summary for the free fxtwitter X connector.

    Reading from SystemSetting allows separate api and worker containers to share
    live connector telemetry and detect a stale/stalled worker automatically.
    """
    paid_configured = bool(
        settings.x_bearer_token.get_secret_value().strip()
        or (settings.x_provider_base_url or "").strip()
    )
    yielding = paid_configured and not settings.x_fxtwitter_force
    now = utc_now()

    store = _load_express_health_store(db)
    stored_fx = store.get("x_fxtwitter") if isinstance(store.get("x_fxtwitter"), dict) else None

    if stored_fx is not None:
        last_cycle = _parse_iso_dt(stored_fx.get("last_cycle_at"))
        last_break = _parse_iso_dt(stored_fx.get("last_circuit_break_at"))
        cooldown_until = _parse_iso_dt(stored_fx.get("cooldown_until"))
        last_polled = int(stored_fx.get("last_polled") or 0)
        last_new = int(stored_fx.get("last_new_posts") or 0)
        last_failed = int(stored_fx.get("last_failed") or 0)
        last_duration_ms = int(stored_fx.get("last_duration_ms") or 0)
        degraded_cycles = int(stored_fx.get("consecutive_degraded_cycles") or 0)
        backed_off = int(stored_fx.get("backed_off_handles") or 0)
        rest_id_cached = int(stored_fx.get("rest_id_cached_handles") or 0)
        protected_cnt = int(stored_fx.get("protected_handles") or 0)
        alt_mode_cnt = int(stored_fx.get("preferred_alt_handles") or 0)
        active_base_url = stored_fx.get("active_base_url") or settings.x_fxtwitter_base_url
    else:
        last_cycle = _parse_iso_dt(_fx_runtime_stats.get("last_cycle_at"))
        last_break = _parse_iso_dt(_fx_runtime_stats.get("last_circuit_break_at"))
        cooldown_until = _parse_iso_dt(_fx_runtime_stats.get("cooldown_until"))
        last_polled = int(_fx_runtime_stats.get("last_polled") or 0)
        last_new = int(_fx_runtime_stats.get("last_new_posts") or 0)
        last_failed = int(_fx_runtime_stats.get("last_failed") or 0)
        last_duration_ms = int(_fx_runtime_stats.get("last_duration_ms") or 0)
        degraded_cycles = int(_fx_runtime_stats.get("consecutive_degraded_cycles") or 0)
        backed_off = sum(1 for ts in _fx_backoff_until.values() if ts > now)
        rest_id_cached = int(_fx_runtime_stats.get("rest_id_cached_handles") or 0)
        protected_cnt = int(_fx_runtime_stats.get("protected_handles") or 0)
        alt_mode_cnt = int(_fx_runtime_stats.get("preferred_alt_handles") or 0)
        active_base_url = _fx_runtime_stats.get("active_base_url") or settings.x_fxtwitter_base_url

    if not settings.x_fxtwitter_enabled:
        status = "disabled"
    elif yielding:
        status = "yielding"
    elif cooldown_until is not None and now < cooldown_until:
        status = "cooling_down"
    elif degraded_cycles >= 3:
        status = "degraded"
    elif last_cycle is None:
        status = "idle"
    elif (now - last_cycle) > timedelta(minutes=_FX_STALE_MINUTES):
        status = "stale"
    else:
        status = "healthy"

    return {
        "status": status,
        "enabled": settings.x_fxtwitter_enabled,
        "yielding_to_paid": yielding,
        "active_base_url": active_base_url,
        "last_cycle_at": last_cycle.isoformat() if last_cycle else None,
        "last_duration_ms": last_duration_ms,
        "last_polled": last_polled,
        "last_new_posts": last_new,
        "last_failed": last_failed,
        "consecutive_degraded_cycles": degraded_cycles,
        "backed_off_handles": backed_off,
        "rest_id_cached_handles": rest_id_cached,
        "protected_handles": protected_cnt,
        "preferred_alt_handles": alt_mode_cnt,
        "last_circuit_break_at": last_break.isoformat() if last_break else None,
        "cooldown_until": cooldown_until.isoformat() if (cooldown_until and now < cooldown_until) else None,
    }


_X_STATUS_RE = re.compile(
    r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15}|i)/status/([0-9]{15,20})",
    re.I,
)
_X_ANY_STATUS_RE = re.compile(
    r"https?://(?:www\.|api\.)?(?:x|twitter|fxtwitter|vxtwitter|fixupx)\.com/"
    r"(?:(?:2/(?:thread|status))|(?:[A-Za-z0-9_]{1,15}|i)/status)/([0-9]{15,20})",
    re.I,
)
_X_POST_ID_RE = re.compile(r"^[0-9]{15,20}$")
_THREAD_HINT_RE = re.compile(
    r"(?:🧵|\bthread\b|\b1/\d*\b|👇|↓|长文|串推|展开说说|(?:[:：]\s*)$)",
    re.I,
)
_RT_PREFIX_RE = re.compile(r"^RT\s+@([A-Za-z0-9_]{1,15}):\s*(.+)$", re.S)


def extract_x_status_id(url_or_id: str) -> str | None:
    """Extract a numeric X status ID from a bare ID or x.com/twitter.com/fxtwitter.com URL."""
    raw = (url_or_id or "").strip()
    if not raw:
        return None
    if _X_POST_ID_RE.fullmatch(raw):
        return raw
    m = _X_ANY_STATUS_RE.search(raw)
    if m:
        return m.group(1)
    return None


def _fx_base_urls() -> list[str]:
    base_urls: list[str] = []
    for raw_base in (settings.x_fxtwitter_base_url, settings.x_fxtwitter_fallback_base_url):
        clean_base = (raw_base or "").strip().rstrip("/")
        if clean_base and clean_base not in base_urls:
            base_urls.append(clean_base)
    return base_urls or ["https://api.fxtwitter.com"]


def _snowflake_to_utc(post_id: str) -> datetime | None:
    if not post_id.isdigit() or len(post_id) < 17:
        return None
    try:
        ts = ((int(post_id) >> 22) + 1288834974657) / 1000.0
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        if dt > utc_now() + timedelta(minutes=10):
            return None
        return dt
    except Exception:
        return None


def _build_account_lookup(accounts: list[MonitoredAccount]) -> dict[str, MonitoredAccount]:
    by_key: dict[str, MonitoredAccount] = {}
    for acct in accounts:
        by_key[acct.handle.lower()] = acct
        if acct.x_handle:
            by_key[acct.x_handle.lower()] = acct
        if acct.bsky_actor:
            by_key[acct.bsky_actor.lower()] = acct
    return by_key


def _extract_bsky_media_and_quote(post: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    embed = post.get("embed")
    if not isinstance(embed, dict):
        return [], None

    media_out: list[dict[str, Any]] = []
    quoted_out: dict[str, Any] | None = None
    etype = str(embed.get("$type") or "")

    def _collect_images(img_container: dict[str, Any]) -> None:
        for img in img_container.get("images") or []:
            if isinstance(img, dict) and (img.get("thumb") or img.get("fullsize")):
                media_out.append(
                    {
                        "type": "image",
                        "url": str(img.get("fullsize") or img.get("thumb"))[:640],
                        "preview_url": str(img.get("thumb") or img.get("fullsize"))[:640],
                        "alt": str(img.get("alt") or "")[:200],
                    }
                )

    def _collect_video(vid_container: dict[str, Any]) -> None:
        thumb = vid_container.get("thumbnail")
        playlist = vid_container.get("playlist")
        if thumb or playlist:
            media_out.append(
                {
                    "type": "video",
                    "url": str(playlist or thumb)[:640],
                    "preview_url": str(thumb or "")[:640],
                }
            )

    def _collect_record(rec_container: dict[str, Any]) -> None:
        nonlocal quoted_out
        rec = rec_container.get("record")
        if not isinstance(rec, dict):
            return
        # recordWithMedia nests another `record`
        if isinstance(rec.get("record"), dict) and "author" in rec.get("record", {}):
            rec = rec["record"]
        val = rec.get("value") or {}
        q_author = rec.get("author") or {}
        q_text = str(val.get("text") or "").strip()
        q_handle = str(q_author.get("handle") or "").strip()
        q_uri = str(rec.get("uri") or "").strip()
        if q_text and q_handle:
            rkey = q_uri.rstrip("/").split("/")[-1] if q_uri else ""
            quoted_out = {
                "author_handle": q_handle,
                "author_name": str(q_author.get("displayName") or q_handle),
                "text": q_text[:600],
                "url": f"https://bsky.app/profile/{q_handle}/post/{rkey}" if rkey else "",
            }

    if "images" in etype:
        _collect_images(embed)
    elif "video" in etype:
        _collect_video(embed)
    elif "recordWithMedia" in etype:
        if isinstance(embed.get("media"), dict):
            _collect_images(embed["media"])
            _collect_video(embed["media"])
        if isinstance(embed.get("record"), dict):
            _collect_record(embed["record"])
    elif "record" in etype:
        _collect_record(embed)
    elif "external" in etype and isinstance(embed.get("external"), dict):
        ext = embed["external"]
        if ext.get("thumb"):
            media_out.append(
                {
                    "type": "image",
                    "url": str(ext.get("uri") or ext["thumb"])[:640],
                    "preview_url": str(ext["thumb"])[:640],
                    "alt": str(ext.get("title") or "")[:200],
                }
            )

    return media_out[:4], quoted_out


async def fetch_bsky_monitored_accounts(
    db: Session,
    accounts: list[MonitoredAccount],
    *,
    all_accounts: list[MonitoredAccount] | None = None,
    recent_events: list[Event] | None = None,
    max_concurrency: int = 5,
) -> dict[str, int]:
    """Zero-API-key live account polling via Bluesky public AppView, capturing original posts, reposts & quotes."""
    now_pre = utc_now()
    bsky_accounts: list[MonitoredAccount] = []
    for a in accounts:
        if not a.bsky_actor or a.status != "active":
            continue
        bsky_key = a.id or a.bsky_actor.lower()
        _, bsky_until = _get_acct_bsky_backoff(a, bsky_key)
        if bsky_until is not None and now_pre < bsky_until:
            continue
        bsky_accounts.append(a)
    if not bsky_accounts:
        return {"accounts_polled": 0, "new_posts": 0, "propagations": 0}

    lookup = _build_account_lookup(all_accounts or accounts)
    sem = asyncio.Semaphore(max(1, max_concurrency))

    async def _fetch_actor(client, acct: MonitoredAccount) -> tuple[MonitoredAccount, list[dict[str, Any]], str | None]:
        url = (
            f"{BSKY_PUBLIC_HOST}/xrpc/app.bsky.feed.getAuthorFeed"
            f"?actor={quote(acct.bsky_actor)}&limit=16&filter=posts_no_replies"
        )
        async with sem:
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code != 200:
                    return acct, [], f"HTTP {resp.status_code}"
                feed = (resp.json() or {}).get("feed") or []
                return acct, feed if isinstance(feed, list) else [], None
            except Exception as exc:
                return acct, [], str(exc)

    # Release any open read transaction before parallel Bluesky HTTP I/O.
    db.commit()
    async with build_http_client({"Accept": "application/json"}, timeout_seconds=12.0) as client:
        results = await asyncio.gather(*[_fetch_actor(client, a) for a in bsky_accounts])

    now = utc_now()
    cutoff = now - timedelta(days=7)
    new_posts = 0
    propagations = 0

    for acct, feed_rows, err in results:
        bsky_key = acct.id or acct.bsky_actor.lower()
        _bsky_last_polled_at[bsky_key] = now
        acct.last_fetched_at = now
        if err in ("HTTP 400", "HTTP 404"):
            prev_streak, _ = _get_acct_bsky_backoff(acct, bsky_key)
            streak = prev_streak + 1
            until = now + timedelta(hours=min(6 * (2 ** (streak - 1)), 24))
            _bsky_fail_streak[bsky_key] = streak
            _bsky_backoff_until[bsky_key] = until
            _set_acct_connector_state(
                acct,
                "bsky",
                {
                    "last_polled_at": now,
                    "fail_streak": streak,
                    "backoff_until": until,
                    "last_error": err,
                },
            )
            continue
        _bsky_fail_streak.pop(bsky_key, None)
        _bsky_backoff_until.pop(bsky_key, None)
        _set_acct_connector_state(
            acct,
            "bsky",
            {"last_polled_at": now, "fail_streak": None, "backoff_until": None, "last_error": None},
        )
        if err or not feed_rows:
            continue
        for row in feed_rows:
            if not isinstance(row, dict):
                continue
            post = row.get("post")
            if not isinstance(post, dict):
                continue
            record = post.get("record") or {}
            if record.get("reply"):
                continue
            text = str(record.get("text") or "").strip()
            uri = str(post.get("uri") or "").strip()
            author_obj = post.get("author") or {}
            orig_handle = str(author_obj.get("handle") or "").strip()
            if not text or not uri or not orig_handle:
                continue

            pub_ts = parse_datetime_utc(record.get("createdAt") or post.get("indexedAt")) or now
            if pub_ts < cutoff:
                continue

            reason = row.get("reason")
            is_repost = isinstance(reason, dict) and "reasonRepost" in str(reason.get("$type") or "")
            acted_at = parse_datetime_utc(reason.get("indexedAt")) if is_repost else pub_ts

            # Update avatar on monitored account if available
            avatar = str(author_obj.get("avatar") or "")
            if not is_repost and avatar and not acct.avatar_url:
                acct.avatar_url = avatar[:640]

            orig_acct = lookup.get(orig_handle.lower()) or (None if is_repost else acct)
            rkey = uri.rstrip("/").split("/")[-1]
            post_url = f"https://bsky.app/profile/{orig_handle}/post/{rkey}"
            media, quoted_post = _extract_bsky_media_and_quote(post)

            external = ((post.get("embed") or {}).get("external") or {}) if isinstance(post.get("embed"), dict) else {}
            ext_title = str(external.get("title") or "").strip()
            ext_uri = str(external.get("uri") or "").strip()
            full_text = text
            if ext_title and ext_title not in text:
                full_text = f"{text}\n🔗 {ext_title}" + (f" ({ext_uri})" if ext_uri else "")

            metrics = {
                "likes": int(post.get("likeCount") or 0),
                "reposts": int(post.get("repostCount") or 0),
                "replies": int(post.get("replyCount") or 0),
                "quotes": int(post.get("quoteCount") or 0),
            }

            _, created = upsert_express_post_and_propagation(
                db,
                platform="bluesky",
                external_post_id=uri[:250],
                canonical_url=post_url,
                original_text=full_text,
                author_handle=orig_acct.handle if orig_acct else orig_handle,
                author_name=orig_acct.display_name if orig_acct else str(author_obj.get("displayName") or orig_handle),
                author_role=orig_acct.role if orig_acct else "blogger",
                author_org=orig_acct.organization if orig_acct else "",
                author_avatar=avatar,
                is_official=bool(orig_acct.is_official) if orig_acct else False,
                primary_account=orig_acct,
                acting_account=acct,
                action_type="repost" if is_repost else "post",
                acted_at=acted_at or pub_ts,
                media=media,
                quoted_post=quoted_post,
                metrics=metrics,
                published_at=pub_ts,
                recent_events=recent_events,
            )
            propagations += 1
            if created:
                new_posts += 1

    db.commit()
    return {"accounts_polled": len(bsky_accounts), "new_posts": new_posts, "propagations": propagations}


async def fetch_x_official_accounts(
    db: Session,
    accounts: list[MonitoredAccount],
    *,
    recent_events: list[Event] | None = None,
) -> dict[str, int]:
    """Official X API v2 recent search connector when X_BEARER_TOKEN is configured."""
    bearer = settings.x_bearer_token.get_secret_value().strip()
    if not bearer:
        return {"batches_polled": 0, "new_posts": 0}

    x_accounts = [a for a in accounts if a.x_handle and a.status == "active"]
    if not x_accounts:
        return {"batches_polled": 0, "new_posts": 0}

    lookup = _build_account_lookup(accounts)
    # Pack handles into X search query batches <= 460 chars (`from:a OR from:b ...`)
    batches: list[list[MonitoredAccount]] = []
    cur: list[MonitoredAccount] = []
    cur_len = 0
    for acct in x_accounts:
        clause = f"from:{acct.x_handle}"
        if cur and cur_len + len(clause) + 4 > 460:
            batches.append(cur)
            cur = []
            cur_len = 0
        cur.append(acct)
        cur_len += len(clause) + 4
    if cur:
        batches.append(cur)

    headers = {
        "Authorization": f"Bearer {bearer}",
        "Accept": "application/json",
    }
    new_posts = 0
    now = utc_now()

    async with build_http_client(headers, timeout_seconds=15.0) as client:
        for batch in batches[:12]:
            query_str = " OR ".join(f"from:{a.x_handle}" for a in batch)
            url = (
                "https://api.x.com/2/tweets/search/recent"
                f"?query={quote(query_str)}&max_results=50"
                "&tweet.fields=created_at,public_metrics,referenced_tweets,attachments,lang"
                "&expansions=author_id,referenced_tweets.id,referenced_tweets.id.author_id,attachments.media_keys"
                "&user.fields=name,username,profile_image_url"
                "&media.fields=type,url,preview_image_url,duration_ms"
            )
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code != 200:
                    logger.warning("X API v2 returned HTTP %d", resp.status_code)
                    break
                payload = resp.json() or {}
            except Exception as exc:
                logger.warning("X API v2 request failed: %s", exc)
                break

            includes = payload.get("includes") or {}
            users_by_id = {u["id"]: u for u in (includes.get("users") or []) if isinstance(u, dict) and u.get("id")}
            tweets_by_id = {t["id"]: t for t in (includes.get("tweets") or []) if isinstance(t, dict) and t.get("id")}
            media_by_key = {
                m["media_key"]: m for m in (includes.get("media") or []) if isinstance(m, dict) and m.get("media_key")
            }

            for acct in batch:
                acct.last_fetched_at = now

            for tw in payload.get("data") or []:
                if not isinstance(tw, dict) or not tw.get("id"):
                    continue
                actor_user = users_by_id.get(tw.get("author_id") or "", {})
                actor_handle = str(actor_user.get("username") or "").strip()
                acting_acct = lookup.get(actor_handle.lower())

                refs = tw.get("referenced_tweets") or []
                rt_ref = next((r for r in refs if isinstance(r, dict) and r.get("type") == "retweeted"), None)
                qt_ref = next((r for r in refs if isinstance(r, dict) and r.get("type") == "quoted"), None)
                reply_ref = next((r for r in refs if isinstance(r, dict) and r.get("type") == "replied_to"), None)
                if reply_ref and not rt_ref and not qt_ref:
                    continue

                target_tw = tweets_by_id.get(rt_ref["id"], tw) if rt_ref else tw
                target_id = str(target_tw.get("id") or tw["id"])
                target_user = users_by_id.get(target_tw.get("author_id") or "", actor_user)
                orig_handle = str(target_user.get("username") or actor_handle or "x_user")
                orig_acct = lookup.get(orig_handle.lower())

                text = str(target_tw.get("text") or tw.get("text") or "").strip()
                if not text:
                    continue

                quoted_post = None
                if qt_ref and qt_ref.get("id") in tweets_by_id:
                    qtw = tweets_by_id[qt_ref["id"]]
                    quser = users_by_id.get(qtw.get("author_id") or "", {})
                    qh = str(quser.get("username") or "x_user")
                    quoted_post = {
                        "author_handle": qh,
                        "author_name": str(quser.get("name") or qh),
                        "text": str(qtw.get("text") or "")[:600],
                        "url": f"https://x.com/{qh}/status/{qtw['id']}",
                    }

                media_items: list[dict[str, Any]] = []
                mkeys = ((target_tw.get("attachments") or {}).get("media_keys") or [])
                for mk in mkeys[:4]:
                    mobj = media_by_key.get(mk)
                    if isinstance(mobj, dict):
                        mtype = "video" if mobj.get("type") in ("video", "animated_gif") else "image"
                        media_items.append(
                            {
                                "type": mtype,
                                "url": str(mobj.get("url") or mobj.get("preview_image_url") or "")[:640],
                                "preview_url": str(mobj.get("preview_image_url") or mobj.get("url") or "")[:640],
                                "duration_sec": round(int(mobj["duration_ms"]) / 1000) if mobj.get("duration_ms") else None,
                            }
                        )

                pm = target_tw.get("public_metrics") or tw.get("public_metrics") or {}
                metrics = {
                    "likes": int(pm.get("like_count") or 0),
                    "reposts": int(pm.get("retweet_count") or 0),
                    "replies": int(pm.get("reply_count") or 0),
                    "quotes": int(pm.get("quote_count") or 0),
                    "views": int(pm.get("impression_count") or 0),
                }
                pub_ts = parse_datetime_utc(target_tw.get("created_at")) or _snowflake_to_utc(target_id) or now
                act_ts = parse_datetime_utc(tw.get("created_at")) or pub_ts

                _, created = upsert_express_post_and_propagation(
                    db,
                    platform="x",
                    external_post_id=target_id,
                    canonical_url=f"https://x.com/{orig_handle}/status/{target_id}",
                    original_text=text,
                    author_handle=orig_acct.handle if orig_acct else orig_handle,
                    author_name=orig_acct.display_name if orig_acct else str(target_user.get("name") or orig_handle),
                    author_role=orig_acct.role if orig_acct else "blogger",
                    author_org=orig_acct.organization if orig_acct else "",
                    author_avatar=str(target_user.get("profile_image_url") or ""),
                    is_official=bool(orig_acct.is_official) if orig_acct else False,
                    primary_account=orig_acct,
                    acting_account=acting_acct,
                    action_type="repost" if rt_ref else "post",
                    acted_at=act_ts,
                    action_url=f"https://x.com/{actor_handle}/status/{tw['id']}" if actor_handle else "",
                    media=media_items,
                    quoted_post=quoted_post,
                    metrics=metrics,
                    published_at=pub_ts,
                    recent_events=recent_events,
                )
                if created:
                    new_posts += 1
            db.commit()

    return {"batches_polled": min(len(batches), 12), "new_posts": new_posts}


async def fetch_x_rsshub_accounts(
    db: Session,
    accounts: list[MonitoredAccount],
    *,
    recent_events: list[Event] | None = None,
    max_accounts: int = 24,
) -> dict[str, int]:
    """Optional self-hosted RSSHub X timeline bridge for watched accounts when RSSHUB_BASE_URL is configured."""
    base_url = (settings.rsshub_base_url or "").strip().rstrip("/")
    if not base_url:
        return {"accounts_polled": 0, "new_posts": 0}

    now = utc_now()
    due = []
    for a in accounts:
        if not a.x_handle or a.status != "active":
            continue
        rss_key = a.id or a.x_handle.lower()
        last_rss = _get_acct_connector_ts(a, "rsshub", _rsshub_last_polled_at, rss_key)
        if last_rss is None or now - last_rss >= timedelta(minutes=max(10, a.poll_interval_minutes)):
            due.append(a)
    due.sort(key=lambda a: a.priority, reverse=True)
    targets = due[:max_accounts]
    if not targets:
        return {"accounts_polled": 0, "new_posts": 0}

    lookup = _build_account_lookup(accounts)
    new_posts = 0

    async with build_http_client({"Accept": "application/rss+xml, application/xml, */*"}, timeout_seconds=15.0) as client:
        for acct in targets:
            rss_key = acct.id or acct.x_handle.lower()
            _rsshub_last_polled_at[rss_key] = now
            _set_acct_connector_state(acct, "rsshub", {"last_polled_at": now})
            acct.last_fetched_at = now
            feed_url = f"{base_url}/twitter/user/{quote(acct.x_handle)}"
            try:
                resp = await safe_http_get(client, feed_url, allow_private=settings.allow_private_source_urls)
                if resp.status_code != 200:
                    continue
                parsed = feedparser.parse(resp.content)
            except Exception:
                continue

            for entry in (parsed.entries or [])[:15]:
                link = str(entry.get("link") or "").strip()
                m = _X_STATUS_RE.search(link)
                post_id = m.group(2) if m else str(entry.get("id") or link)[-64:]
                raw_html = str(entry.get("summary") or entry.get("description") or "")
                soup = BeautifulSoup(raw_html, "html.parser")
                media: list[dict[str, Any]] = []
                for img in soup.find_all("img")[:4]:
                    src = str(img.get("src") or "").strip()
                    if src.startswith(("http://", "https://")):
                        media.append({"type": "image", "url": src[:640], "preview_url": src[:640]})
                for vid in soup.find_all("video")[:2]:
                    vsrc = str(vid.get("src") or vid.get("poster") or "").strip()
                    if vsrc.startswith(("http://", "https://")):
                        media.append({"type": "video", "url": vsrc[:640], "preview_url": str(vid.get("poster") or vsrc)[:640]})

                text = clean_html_to_excerpt(raw_html, max_chars=900) or str(entry.get("title") or "").strip()
                if not text:
                    continue

                rt_match = _RT_PREFIX_RE.match(text)
                is_rt = rt_match is not None
                orig_handle = rt_match.group(1) if rt_match else acct.x_handle
                clean_body = rt_match.group(2).strip() if rt_match else text
                orig_acct = lookup.get(orig_handle.lower()) or (None if is_rt else acct)
                pub_ts = _snowflake_to_utc(post_id) or parse_datetime_utc(entry.get("published_parsed") or entry.get("published")) or now

                _, created = upsert_express_post_and_propagation(
                    db,
                    platform="x",
                    external_post_id=post_id,
                    canonical_url=f"https://x.com/{orig_handle}/status/{post_id}" if post_id.isdigit() else link,
                    original_text=clean_body,
                    author_handle=orig_acct.handle if orig_acct else orig_handle,
                    author_name=orig_acct.display_name if orig_acct else orig_handle,
                    author_role=orig_acct.role if orig_acct else acct.role,
                    author_org=orig_acct.organization if orig_acct else "",
                    is_official=bool(orig_acct.is_official) if orig_acct else False,
                    primary_account=orig_acct,
                    acting_account=acct,
                    action_type="repost" if is_rt else "post",
                    acted_at=now if is_rt else pub_ts,
                    media=media,
                    published_at=pub_ts,
                    recent_events=recent_events,
                )
                if created:
                    new_posts += 1
            db.commit()

    return {"accounts_polled": len(targets), "new_posts": new_posts}


def _fx_interval_minutes(acct: MonitoredAccount) -> int:
    """Conservative tiered polling to keep steady-state traffic well below anti-abuse thresholds.

    With ~29 high-priority (5m), ~72 mid-priority (10m), and ~2 low-priority (20m)
    accounts, steady-state demand is ~13.1 accounts/min (~1.3% of fxtwitter's 1000 req/min/IP
    ceiling), evenly paced across 2-minute ticks at <=25 accounts/cycle.
    """
    if acct.priority >= 94:
        return 4
    if acct.priority >= 86:
        return 8
    return 15


def _fx_due_sort_key(acct: MonitoredAccount, last_fx: datetime | None, now: datetime) -> tuple[float, int]:
    """Order due accounts by overdue ratio (bucketed) then priority to prevent starving lower tiers."""
    if last_fx is None:
        return (10.0, acct.priority)
    interval_sec = _fx_interval_minutes(acct) * 60.0
    overdue_ratio = (now - (ensure_utc(last_fx) or now)).total_seconds() / interval_sec
    return (round(overdue_ratio * 2) / 2.0, acct.priority)


def _fx_published_at(post: dict[str, Any], post_id: str, now: datetime) -> datetime:
    """Resolve post timestamp with genuine Snowflake fallback when created_timestamp is missing/invalid."""
    raw_ts = post.get("created_timestamp")
    if isinstance(raw_ts, (int, float)) and raw_ts > 0:
        return parse_datetime_utc(raw_ts)
    if isinstance(raw_ts, str) and raw_ts.strip():
        clean = raw_ts.strip()
        if clean.isdigit():
            return parse_datetime_utc(int(clean))
        try:
            return parse_datetime_utc(date_parser.parse(clean))
        except Exception:
            pass
    return _snowflake_to_utc(post_id) or now


def _fx_media(post: dict[str, Any]) -> list[dict[str, Any]]:
    media: list[dict[str, Any]] = []
    raw = post.get("media") or {}
    if not isinstance(raw, dict):
        return media
    for photo in raw.get("photos") or []:
        if isinstance(photo, dict) and photo.get("url"):
            media.append({
                "type": "image",
                "url": str(photo["url"])[:640],
                "preview_url": str(photo["url"])[:640],
            })
    for video in raw.get("videos") or []:
        if isinstance(video, dict) and (video.get("url") or video.get("thumbnail_url")):
            media.append({
                "type": "video",
                "url": str(video.get("url") or video.get("thumbnail_url"))[:640],
                "preview_url": str(video.get("thumbnail_url") or "")[:640],
            })
    return media[:4]


def _fx_quoted(post: dict[str, Any]) -> dict[str, Any] | None:
    quoted = post.get("quote") or post.get("quoted_post")
    if not isinstance(quoted, dict):
        return None
    q_author = quoted.get("author") or {}
    q_handle = str(q_author.get("screen_name") or "").strip()
    q_text = str(quoted.get("text") or "").strip()
    if not q_handle or not q_text:
        return None
    return {
        "author_handle": q_handle,
        "author_name": str(q_author.get("name") or q_handle),
        "text": q_text[:600],
        "url": str(quoted.get("url") or f"https://x.com/{q_handle}/status/{quoted.get('id', '')}"),
    }


def _fx_mode_url(base: str, target_ref: str, mode: str, count: int) -> str:
    if mode == "with_replies":
        return f"{base}/2/profile/{target_ref}/statuses?with_replies=1&count={count}"
    if mode == "media":
        return f"{base}/2/profile/{target_ref}/media?count={min(count, 12)}"
    return f"{base}/2/profile/{target_ref}/statuses?count={count}"


def _fx_candidate_modes(preferred_mode: str, *, skip_with_replies: bool = False) -> list[str]:
    modes: list[str] = []
    if preferred_mode == "with_replies" and settings.x_fxtwitter_with_replies_fallback:
        modes.append("with_replies")
    elif preferred_mode == "media" and settings.x_fxtwitter_media_fallback:
        modes.append("media")
    if "statuses" not in modes:
        modes.append("statuses")
    if (
        settings.x_fxtwitter_with_replies_fallback
        and not skip_with_replies
        and "with_replies" not in modes
    ):
        modes.append("with_replies")
    if settings.x_fxtwitter_media_fallback and "media" not in modes:
        modes.append("media")
    return modes


def _fx_flatten_results(raw_results: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_results, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "thread" and isinstance(item.get("statuses"), list):
            for sub in item["statuses"]:
                if isinstance(sub, dict):
                    out.append(sub)
        else:
            out.append(item)
    return out


async def fetch_x_fxtwitter_accounts(
    db: Session,
    accounts: list[MonitoredAccount],
    *,
    recent_events: list[Event] | None = None,
    max_accounts: int | None = None,
) -> dict[str, int]:
    """Free X timeline connector via FxEmbed/fxtwitter (no key, no login).

    Refactored multi-stage acquisition pipeline:
    1. Caches numeric X `rest_id` (`id:<rest_id>`) per account to bypass flaky `UserByScreenName` lookups.
    2. Stateful fallback cascade (`statuses` -> `?with_replies=1` -> `/media`), remembering each
       account's working `preferred_mode` for 6 hours to halve redundant 500 retries.
    3. Profile verification probe (`/2/profile/{handle}`) to distinguish genuinely non-existent (404)
       or `protected: True` accounts (24h quiet skip) from transient timeline glitches.
    """
    if not settings.x_fxtwitter_enabled:
        return {"accounts_polled": 0, "new_posts": 0, "failed": 0}
    paid_configured = bool(
        settings.x_bearer_token.get_secret_value().strip()
        or (settings.x_provider_base_url or "").strip()
    )
    if paid_configured and not settings.x_fxtwitter_force:
        return {"accounts_polled": 0, "new_posts": 0, "failed": 0}

    base_urls = _fx_base_urls()

    cap = max_accounts or settings.x_fxtwitter_max_accounts_per_cycle
    tl_count = max(5, min(int(getattr(settings, "x_fxtwitter_timeline_count", 15) or 15), 40))
    now = utc_now()
    cooldown_until, prev_rl_streak = _get_fx_global_cooldown(db)
    if cooldown_until is not None and now < cooldown_until:
        logger.info("fxtwitter_cooldown_active until=%s", cooldown_until.isoformat())
        return {"accounts_polled": 0, "new_posts": 0, "failed": 0}

    pacing = _fx_pacing_delay()
    cutoff = now - timedelta(days=_FX_MAX_POST_AGE_DAYS)
    due_pairs: list[tuple[MonitoredAccount, datetime | None]] = []
    for a in accounts:
        raw_handle = (a.x_handle or "").strip().lstrip("@")
        if not raw_handle or a.status != "active":
            continue
        fx_key = a.id or raw_handle.lower()
        _, backoff_until = _get_acct_fx_backoff(a, fx_key)
        if backoff_until is not None and now < backoff_until:
            continue
        last_fx = _get_acct_connector_ts(a, "fx", _fx_last_polled_at, fx_key)
        if last_fx is None or now - last_fx >= timedelta(minutes=_fx_interval_minutes(a)):
            due_pairs.append((a, last_fx))

    due_pairs.sort(key=lambda pair: _fx_due_sort_key(pair[0], pair[1], now), reverse=True)
    targets = due_pairs[:cap]
    if not targets:
        return {"accounts_polled": 0, "new_posts": 0, "failed": 0}

    lookup = _build_account_lookup(accounts)
    t0 = time.monotonic()
    attempted = 0
    new_posts = 0
    failed = 0
    consecutive_upstream_errors = 0
    succeeded = 0
    active_base_idx = 0
    circuit_broke = False
    hit_429 = False
    retry_after_sec = 0
    early_transient_failures: list[tuple[MonitoredAccount, str, str]] = []

    # Release any open read transaction before entering the FxTwitter HTTP loop.
    db.commit()
    async with build_http_client(
        {"Accept": "application/json", "User-Agent": "AIHOT-X-Collector/1.0 (+https://aihot.toolscc.xyz)"},
        timeout_seconds=14.0,
    ) as client:
        for idx, (acct, prev_fx_ts) in enumerate(targets):
            attempted += 1
            handle = acct.x_handle.strip().lstrip("@").lower()
            fx_key = acct.id or handle

            cstate = acct.connector_state_json if isinstance(acct.connector_state_json, dict) else {}
            fx_sub = cstate.get("fx") if isinstance(cstate.get("fx"), dict) else {}
            rest_id = str(fx_sub.get("rest_id") or "").strip()
            if not rest_id.isdigit():
                rest_id = ""
            preferred_mode = str(fx_sub.get("preferred_mode") or "statuses")
            mode_set_at = _parse_iso_dt(fx_sub.get("mode_set_at"))
            if preferred_mode != "statuses" and (
                mode_set_at is None or (now - mode_set_at) >= timedelta(hours=_FX_PREFERRED_MODE_TTL_HOURS)
            ):
                preferred_mode = "statuses"
            media_rescued_at = _parse_iso_dt(fx_sub.get("media_rescued_at"))
            skip_with_replies = bool(
                preferred_mode == "statuses"
                and settings.x_fxtwitter_media_fallback
                and media_rescued_at is not None
                and (now - media_rescued_at) < timedelta(minutes=_FX_MEDIA_RESCUE_SKIP_REPLIES_MINUTES)
            )

            status_code: int | None = None
            payload: dict[str, Any] = {}
            used_mode = "statuses"
            ssrf_aborted = False
            is_protected_account = False
            profile_confirmed_404 = False
            probed_profile = False

            async def _probe_profile(base_host: str) -> int | None:
                nonlocal rest_id, is_protected_account, profile_confirmed_404, retry_after_sec, ssrf_aborted, probed_profile
                probed_profile = True
                try:
                    p_resp = await safe_http_get(
                        client,
                        f"{base_host}/2/profile/{quote(handle)}",
                        allow_private=settings.allow_private_source_urls,
                        max_retries=0,
                    )
                    p_code = p_resp.status_code
                    if p_code == 429:
                        retry_after_sec = max(retry_after_sec, _parse_retry_after_seconds(p_resp))
                        return 429
                    if p_code == 200:
                        p_json = p_resp.json() or {}
                        p_user = p_json.get("user") if isinstance(p_json, dict) else None
                        if isinstance(p_user, dict):
                            if p_user.get("protected") is True:
                                is_protected_account = True
                            uid = str(p_user.get("id") or "").strip()
                            if uid.isdigit():
                                rest_id = uid
                            av = str(p_user.get("avatar_url") or "").strip()
                            if av and not acct.avatar_url:
                                acct.avatar_url = av[:640]
                            return 200
                    if p_code == 404:
                        profile_confirmed_404 = True
                    return p_code
                except UnsafeUrlError as exc:
                    logger.error("fxtwitter_ssrf_blocked base=%s error=%s", base_host, exc)
                    ssrf_aborted = True
                    return None
                except Exception:
                    return None

            modes = _fx_candidate_modes(preferred_mode, skip_with_replies=skip_with_replies)

            for attempt_base_idx in range(active_base_idx, len(base_urls)):
                base = base_urls[attempt_base_idx]

                for m_idx, mode in enumerate(modes):
                    target_ref = f"id:{rest_id}" if rest_id else quote(handle)
                    url = _fx_mode_url(base, target_ref, mode, tl_count)
                    has_more_modes = m_idx + 1 < len(modes)
                    first_failure_reason: str | None = None
                    try:
                        resp = await safe_http_get(
                            client,
                            url,
                            allow_private=settings.allow_private_source_urls,
                            max_retries=0 if has_more_modes else 1,
                        )
                        status_code = resp.status_code
                        if status_code == 429:
                            retry_after_sec = max(retry_after_sec, _parse_retry_after_seconds(resp))
                            break
                        if status_code == 204:
                            status_code = 200
                            payload = {"code": 200, "results": []}
                            used_mode = mode
                            active_base_idx = attempt_base_idx
                            break
                        if status_code == 200:
                            cand_payload = resp.json() or {}
                            cand_code = cand_payload.get("code") if isinstance(cand_payload, dict) else 500
                            if cand_code in (200, None):
                                payload = cand_payload
                                used_mode = mode
                                active_base_idx = attempt_base_idx
                                if mode != preferred_mode and m_idx > 0:
                                    logger.info(
                                        "fxtwitter_%s_recovered handle=%s target=%s base=%s",
                                        mode,
                                        handle,
                                        target_ref,
                                        base,
                                    )
                                break
                            status_code = int(cand_code)
                        if status_code in _FX_HARD_ABORT_STATUS:
                            break
                        first_failure_reason = f"http_{status_code}"
                    except UnsafeUrlError as exc:
                        logger.error("fxtwitter_ssrf_blocked base=%s error=%s", base, exc)
                        ssrf_aborted = True
                        break
                    except Exception as exc:
                        status_code = None
                        first_failure_reason = type(exc).__name__

                    # Spurious 404 on /statuses when rest_id isn't cached yet: verify via /2/profile/{handle}
                    if (
                        status_code == 404
                        and not rest_id
                        and not probed_profile
                        and (succeeded > 0 or consecutive_upstream_errors < 4)
                    ):
                        if pacing > 0:
                            await asyncio.sleep(min(pacing, 0.35))
                        p_code = await _probe_profile(base)
                        if ssrf_aborted or is_protected_account or profile_confirmed_404:
                            break
                        if p_code == 429:
                            status_code = 429
                            break
                        if rest_id:
                            # Retry the exact current mode directly by id:<rest_id>!
                            id_url = _fx_mode_url(base, f"id:{rest_id}", mode, tl_count)
                            try:
                                id_resp = await safe_http_get(
                                    client,
                                    id_url,
                                    allow_private=settings.allow_private_source_urls,
                                    max_retries=0,
                                )
                                if id_resp.status_code == 429:
                                    retry_after_sec = max(retry_after_sec, _parse_retry_after_seconds(id_resp))
                                    status_code = 429
                                    break
                                if id_resp.status_code in (200, 204):
                                    id_payload = {"code": 200, "results": []} if id_resp.status_code == 204 else (id_resp.json() or {})
                                    if isinstance(id_payload, dict) and id_payload.get("code") in (200, None):
                                        status_code = 200
                                        payload = id_payload
                                        used_mode = mode
                                        active_base_idx = attempt_base_idx
                                        logger.info(
                                            "fxtwitter_rest_id_recovered handle=%s rest_id=%s mode=%s",
                                            handle,
                                            rest_id,
                                            mode,
                                        )
                                        break
                                status_code = id_resp.status_code
                            except UnsafeUrlError as exc:
                                logger.error("fxtwitter_ssrf_blocked base=%s error=%s", base, exc)
                                ssrf_aborted = True
                                break
                            except Exception:
                                status_code = None

                    if not has_more_modes:
                        break
                    if not (succeeded > 0 or consecutive_upstream_errors < 6):
                        break
                    if status_code not in (500, 404, None):
                        break
                    _ = first_failure_reason
                    if pacing > 0:
                        await asyncio.sleep(min(pacing, 0.4))

                if ssrf_aborted or is_protected_account or profile_confirmed_404 or status_code in (200, 429):
                    break

                # If all timeline modes returned 500 on an account without rest_id while upstream is alive,
                # check /2/profile/{handle} once to detect protected accounts or cache rest_id.
                if status_code == 500 and not rest_id and not probed_profile and succeeded > 0:
                    p_code = await _probe_profile(base)
                    if ssrf_aborted or is_protected_account or profile_confirmed_404:
                        break
                    if p_code == 429:
                        status_code = 429
                        break

                # Fail over to secondary FxEmbed host if configured
                if attempt_base_idx + 1 < len(base_urls):
                    logger.warning(
                        "fxtwitter_failover handle=%s from=%s to=%s status=%s",
                        handle,
                        base,
                        base_urls[attempt_base_idx + 1],
                        status_code,
                    )
                    active_base_idx = attempt_base_idx + 1
                    continue
                break

            if ssrf_aborted:
                failed += 1
                circuit_broke = True
                break

            if is_protected_account:
                until_24h = now + timedelta(hours=24)
                _fx_fail_streak.pop(fx_key, None)
                _fx_backoff_until[fx_key] = until_24h
                _fx_last_polled_at[fx_key] = now
                _set_acct_connector_state(
                    acct,
                    "fx",
                    {
                        "last_polled_at": now,
                        "account_state": "protected",
                        "rest_id": rest_id or None,
                        "fail_streak": None,
                        "backoff_until": until_24h,
                        "schema_ver": 2,
                    },
                )
                logger.info("fxtwitter_account_protected handle=%s rest_id=%s backoff=24h", handle, rest_id or "-")
                db.commit()
                if idx + 1 < len(targets) and pacing > 0:
                    await asyncio.sleep(pacing)
                continue

            if status_code is None:
                failed += 1
                if succeeded > 0:
                    prev_streak, _ = _get_acct_fx_backoff(acct, fx_key)
                    streak = prev_streak + 1
                    until = now + timedelta(minutes=min(6 * streak, 20))
                    _fx_fail_streak[fx_key] = streak
                    _fx_backoff_until[fx_key] = until
                    _set_acct_connector_state(
                        acct,
                        "fx",
                        {
                            "fail_streak": streak,
                            "backoff_until": until,
                            "rest_id": rest_id or None,
                            "schema_ver": 2,
                        },
                    )
                else:
                    early_transient_failures.append((acct, fx_key, rest_id))
                consecutive_upstream_errors += 1
                if consecutive_upstream_errors >= _FX_CIRCUIT_BREAKER_THRESHOLD and (
                    succeeded == 0 or consecutive_upstream_errors >= 2 * _FX_CIRCUIT_BREAKER_THRESHOLD
                ):
                    circuit_broke = True
                    logger.warning(
                        "fxtwitter circuit breaker tripped after %d/%d accounts (network/parse error)",
                        attempted,
                        len(targets),
                    )
                    break
                db.commit()
                if idx + 1 < len(targets) and pacing > 0:
                    await asyncio.sleep(pacing)
                continue

            payload_code = payload.get("code") if isinstance(payload, dict) else None
            effective_code = status_code if status_code != 200 else (payload_code if payload_code not in (200, None) else 200)
            if effective_code != 200:
                failed += 1
                is_true_permanent = profile_confirmed_404 or (
                    effective_code in _FX_PERMANENT_STATUS and not rest_id
                )
                if is_true_permanent:
                    if consecutive_upstream_errors == 0 or succeeded > 0:
                        prev_streak, _ = _get_acct_fx_backoff(acct, fx_key)
                        streak = prev_streak + 1
                        backoff_min = min(30 * (2 ** (streak - 1)), 180)
                        until = now + timedelta(minutes=backoff_min)
                        _fx_fail_streak[fx_key] = streak
                        _fx_backoff_until[fx_key] = until
                        _set_acct_connector_state(
                            acct,
                            "fx",
                            {
                                "fail_streak": streak,
                                "backoff_until": until,
                                "account_state": "not_found" if profile_confirmed_404 else "error",
                                "schema_ver": 2,
                            },
                        )
                    else:
                        consecutive_upstream_errors += 1
                else:
                    if effective_code != 429 and succeeded > 0:
                        # Upstream is responsive; apply bounded 6-20m self-healing backoff so valid
                        # accounts are retried promptly instead of locked out for hours.
                        prev_streak, _ = _get_acct_fx_backoff(acct, fx_key)
                        streak = prev_streak + 1
                        until = now + timedelta(minutes=min(6 * streak, 20))
                        _fx_fail_streak[fx_key] = streak
                        _fx_backoff_until[fx_key] = until
                        _set_acct_connector_state(
                            acct,
                            "fx",
                            {
                                "fail_streak": streak,
                                "backoff_until": until,
                                "rest_id": rest_id or None,
                                "schema_ver": 2,
                            },
                        )
                    elif effective_code != 429:
                        early_transient_failures.append((acct, fx_key, rest_id))
                    consecutive_upstream_errors += 1

                if effective_code == 429 or (
                    consecutive_upstream_errors >= _FX_CIRCUIT_BREAKER_THRESHOLD
                    and (succeeded == 0 or consecutive_upstream_errors >= 2 * _FX_CIRCUIT_BREAKER_THRESHOLD)
                ):
                    circuit_broke = True
                    if effective_code == 429:
                        hit_429 = True
                    logger.warning(
                        "fxtwitter circuit breaker tripped after %d/%d accounts (status=%s)",
                        attempted,
                        len(targets),
                        effective_code,
                    )
                    break
                db.commit()
                if idx + 1 < len(targets) and pacing > 0:
                    await asyncio.sleep(pacing)
                continue

            consecutive_upstream_errors = 0
            succeeded += 1
            _fx_fail_streak.pop(fx_key, None)
            _fx_backoff_until.pop(fx_key, None)
            _fx_last_polled_at[fx_key] = now

            timeline_posts = _fx_flatten_results(payload.get("results"))
            for post in timeline_posts:
                if not isinstance(post, dict) or not post.get("id"):
                    continue
                if post.get("replying_to"):
                    continue  # replies lack context; originals, quotes, and monitored reposts only

                author = post.get("author") or {}
                author_sn = str(author.get("screen_name") or "").strip()
                author_sn_low = author_sn.lower()
                is_repost_of_other = bool(author_sn_low and author_sn_low != handle)
                is_self_repost = bool(post.get("reposted_by")) and not is_repost_of_other

                if not is_repost_of_other:
                    cand_uid = str(author.get("id") or "").strip()
                    if cand_uid.isdigit():
                        rest_id = cand_uid

                text = _fx_post_body_text(post)
                if not text:
                    continue
                if _FX_REPLY_LEAD_RE.match(text) and not (post.get("quote") or post.get("quoted_post")):
                    continue

                post_id = str(post["id"])
                pub_ts = _fx_published_at(post, post_id, now)
                if pub_ts < cutoff:
                    continue

                avatar = str(author.get("avatar_url") or "")
                quoted = _fx_quoted(post)
                metrics = {
                    "likes": int(post.get("likes") or 0),
                    "reposts": int(post.get("reposts") or 0),
                    "replies": int(post.get("replies") or 0),
                    "quotes": int(post.get("quotes") or 0),
                    "views": int(post.get("views") or 0),
                    "fx_refreshed_at": now.isoformat(),
                }

                if is_repost_of_other:
                    orig_acct = lookup.get(author_sn_low)
                    if orig_acct is not None:
                        orig_uid = str(author.get("id") or "").strip()
                        if orig_uid.isdigit():
                            _set_acct_connector_state(orig_acct, "fx", {"rest_id": orig_uid, "schema_ver": 2})
                    existing_target = (
                        db.scalar(
                            select(ExpressPost.id).where(
                                ExpressPost.platform == "x",
                                ExpressPost.external_post_id == post_id,
                            )
                        )
                        if orig_acct is None
                        else None
                    )
                    # Zero-pollution gate: only record repost amplification for monitored accounts
                    # or posts already tracked in ExpressPost.
                    if orig_acct is None and existing_target is None:
                        continue
                    acted_ts = now if prev_fx_ts is not None else pub_ts
                    _, created = upsert_express_post_and_propagation(
                        db,
                        platform="x",
                        external_post_id=post_id,
                        canonical_url=str(post.get("url") or f"https://x.com/{author_sn}/status/{post_id}"),
                        original_text=text,
                        author_handle=orig_acct.handle if orig_acct else author_sn,
                        author_name=orig_acct.display_name if orig_acct else str(author.get("name") or author_sn),
                        author_role=orig_acct.role if orig_acct else "blogger",
                        author_org=orig_acct.organization if orig_acct else "",
                        author_avatar=avatar or (orig_acct.avatar_url if orig_acct else ""),
                        is_official=bool(orig_acct.is_official) if orig_acct else False,
                        primary_account=orig_acct,
                        acting_account=acct,
                        action_type="repost",
                        acted_at=acted_ts,
                        media=_fx_media(post),
                        quoted_post=quoted,
                        metrics=metrics,
                        published_at=pub_ts,
                        recent_events=recent_events,
                    )
                    if created:
                        new_posts += 1
                    continue

                # Original post (or self-repost refreshing metrics)
                if not is_self_repost and avatar and not acct.avatar_url:
                    acct.avatar_url = avatar[:640]

                orig_acct = lookup.get(handle) or acct
                post_url = str(post.get("url") or f"https://x.com/{handle}/status/{post_id}")
                _, created = upsert_express_post_and_propagation(
                    db,
                    platform="x",
                    external_post_id=post_id,
                    canonical_url=post_url,
                    original_text=text,
                    author_handle=orig_acct.handle,
                    author_name=orig_acct.display_name,
                    author_role=orig_acct.role,
                    author_org=orig_acct.organization,
                    author_avatar=avatar or orig_acct.avatar_url or "",
                    is_official=bool(orig_acct.is_official),
                    primary_account=orig_acct,
                    acting_account=acct,
                    action_type="post",
                    acted_at=pub_ts,
                    media=_fx_media(post),
                    quoted_post=quoted,
                    metrics=metrics,
                    published_at=pub_ts,
                    recent_events=recent_events,
                )
                if created:
                    new_posts += 1

                # Cross-link quote propagation onto the quoted post when it belongs to a tracked post/account
                raw_quote = post.get("quote") or post.get("quoted_post")
                if quoted and isinstance(raw_quote, dict) and raw_quote.get("id"):
                    q_id = str(raw_quote["id"])
                    q_handle = quoted["author_handle"].lower()
                    if q_id != post_id and q_handle != handle:
                        q_acct = lookup.get(q_handle)
                        q_exists = (
                            db.scalar(
                                select(ExpressPost.id).where(
                                    ExpressPost.platform == "x",
                                    ExpressPost.external_post_id == q_id,
                                )
                            )
                            if q_acct is None
                            else True
                        )
                        if q_acct is not None or q_exists:
                            q_pub = _fx_published_at(raw_quote, q_id, pub_ts)
                            if q_pub >= cutoff:
                                upsert_express_post_and_propagation(
                                    db,
                                    platform="x",
                                    external_post_id=q_id,
                                    canonical_url=quoted["url"],
                                    original_text=quoted["text"],
                                    author_handle=q_acct.handle if q_acct else quoted["author_handle"],
                                    author_name=q_acct.display_name if q_acct else quoted["author_name"],
                                    author_role=q_acct.role if q_acct else "blogger",
                                    author_org=q_acct.organization if q_acct else "",
                                    is_official=bool(q_acct.is_official) if q_acct else False,
                                    primary_account=q_acct,
                                    acting_account=acct,
                                    action_type="quote",
                                    acted_at=pub_ts,
                                    comment_text=text[:600],
                                    action_url=post_url,
                                    published_at=q_pub,
                                    recent_events=recent_events,
                                )

            # Only persist `with_replies` as preferred_mode (it includes pure-text tweets).
            # `/media` is a single-cycle rescue fallback only so pure-text posts (e.g. Tibo teasers) are never skipped on future polls.
            pref_to_save = "with_replies" if used_mode == "with_replies" else None
            mode_ts_to_save = (
                (mode_set_at or now)
                if (pref_to_save and used_mode == preferred_mode and mode_set_at is not None)
                else (now if pref_to_save else None)
            )
            _set_acct_connector_state(
                acct,
                "fx",
                {
                    "last_polled_at": now,
                    "fail_streak": None,
                    "backoff_until": None,
                    "account_state": "ok",
                    "rest_id": rest_id or None,
                    "preferred_mode": pref_to_save,
                    "mode_set_at": mode_ts_to_save,
                    "media_rescued_at": now if used_mode == "media" else None,
                    "schema_ver": 2,
                },
            )
            acct.last_fetched_at = now
            # Commit per account BEFORE awaiting sleep/next network request so no PG row lock is ever held across await.
            db.commit()

            if idx + 1 < len(targets) and pacing > 0:
                await asyncio.sleep(pacing)

    if succeeded > 0 and early_transient_failures:
        for e_acct, e_key, e_rest_id in early_transient_failures:
            prev_streak, _ = _get_acct_fx_backoff(e_acct, e_key)
            streak = prev_streak + 1
            until = now + timedelta(minutes=min(6 * streak, 20))
            _fx_fail_streak[e_key] = streak
            _fx_backoff_until[e_key] = until
            _set_acct_connector_state(
                e_acct,
                "fx",
                {
                    "fail_streak": streak,
                    "backoff_until": until,
                    "rest_id": e_rest_id or None,
                    "schema_ver": 2,
                },
            )
        db.commit()

    duration_ms = int((time.monotonic() - t0) * 1000)
    prev_store = _load_express_health_store(db).get("x_fxtwitter") or {}
    prev_streak_val = int(
        prev_store.get("consecutive_degraded_cycles")
        if isinstance(prev_store, dict) and prev_store.get("consecutive_degraded_cycles") is not None
        else (_fx_runtime_stats.get("consecutive_degraded_cycles") or 0)
    )
    if attempted > 0 and (failed / attempted) > 0.5:
        next_degraded = prev_streak_val + 1
    else:
        next_degraded = 0

    backed_off_now = 0
    rest_id_cached_cnt = 0
    protected_cnt = 0
    alt_mode_cnt = 0
    for a in accounts:
        if not a.x_handle or a.status != "active":
            continue
        c_sub = (a.connector_state_json or {}).get("fx") if isinstance(a.connector_state_json, dict) else None
        if isinstance(c_sub, dict):
            if str(c_sub.get("rest_id") or "").isdigit():
                rest_id_cached_cnt += 1
            if c_sub.get("account_state") == "protected":
                protected_cnt += 1
            if c_sub.get("preferred_mode") in ("with_replies", "media"):
                alt_mode_cnt += 1
            if c_sub.get("account_state") == "protected":
                continue
        _, bu = _get_acct_fx_backoff(a, a.id or a.x_handle.lower())
        if bu is not None and bu > now:
            backed_off_now += 1

    last_break_ts = (
        now
        if circuit_broke
        else _parse_iso_dt(prev_store.get("last_circuit_break_at") if isinstance(prev_store, dict) else _fx_runtime_stats.get("last_circuit_break_at"))
    )
    if hit_429:
        next_rl_streak = prev_rl_streak + 1
        cooldown_sec = max(min(15 * (2 ** (next_rl_streak - 1)), 60) * 60, retry_after_sec)
        next_cooldown_until: datetime | None = now + timedelta(seconds=cooldown_sec)
        logger.warning(
            "fxtwitter_429_global_cooldown streak=%d cooldown_sec=%d until=%s",
            next_rl_streak,
            cooldown_sec,
            next_cooldown_until.isoformat(),
        )
    elif succeeded > 0:
        next_rl_streak = 0
        next_cooldown_until = None
    else:
        next_rl_streak = prev_rl_streak
        next_cooldown_until = cooldown_until if (cooldown_until and cooldown_until > now) else None

    active_host = base_urls[min(active_base_idx, len(base_urls) - 1)]
    fx_snapshot = {
        "last_cycle_at": now,
        "last_duration_ms": duration_ms,
        "last_polled": attempted,
        "last_new_posts": new_posts,
        "last_failed": failed,
        "consecutive_degraded_cycles": next_degraded,
        "backed_off_handles": backed_off_now,
        "rest_id_cached_handles": rest_id_cached_cnt,
        "protected_handles": protected_cnt,
        "preferred_alt_handles": alt_mode_cnt,
        "last_circuit_break_at": last_break_ts,
        "cooldown_until": next_cooldown_until,
        "rate_limit_streak": next_rl_streak,
        "active_base_url": active_host,
    }
    _fx_runtime_stats.update(fx_snapshot)
    _save_express_health_store(db, "x_fxtwitter", fx_snapshot)
    db.commit()

    if failed:
        logger.warning(
            "fxtwitter_cycle_degraded polled=%d new=%d failed=%d duration_ms=%d degraded_streak=%d host=%s",
            attempted,
            new_posts,
            failed,
            duration_ms,
            next_degraded,
            active_host,
        )
    return {"accounts_polled": attempted, "new_posts": new_posts, "failed": failed}


def _fx_post_body_text(post: dict[str, Any]) -> str:
    text = str(post.get("text") or "").strip()
    article = post.get("article") if isinstance(post.get("article"), dict) else None
    if article and article.get("title"):
        title = str(article["title"]).strip()
        if title and title not in text:
            text = f"{title}\n\n{text}".strip()
    return text


async def _fetch_x_fxtwitter_thread_outcome(
    url_or_id: str,
    *,
    client: Any | None = None,
    max_segments: int = 8,
) -> tuple[int | None, dict[str, Any] | None, int]:
    """Fetch /2/thread/{id} returning (status_code, parsed_thread_or_None, retry_after_sec)."""
    post_id = extract_x_status_id(url_or_id)
    if not post_id:
        return 400, None, 0

    base_urls = _fx_base_urls()
    retry_after_sec = 0

    async def _do_fetch(http_client: Any) -> tuple[int | None, dict[str, Any]]:
        nonlocal retry_after_sec
        last_code: int | None = None
        for base in base_urls:
            url = f"{base}/2/thread/{post_id}"
            try:
                resp = await safe_http_get(
                    http_client,
                    url,
                    allow_private=settings.allow_private_source_urls,
                    max_retries=1,
                )
                last_code = resp.status_code
                if last_code == 429:
                    retry_after_sec = max(retry_after_sec, _parse_retry_after_seconds(resp))
                if last_code == 200:
                    data = resp.json() or {}
                    if isinstance(data, dict) and data.get("code") in (200, None) and isinstance(data.get("status"), dict):
                        return 200, data
                    return int(data.get("code")) if isinstance(data, dict) and str(data.get("code")).isdigit() else 500, {}
                if last_code in _FX_PERMANENT_STATUS or last_code in (401, 429):
                    return last_code, {}
            except UnsafeUrlError as exc:
                logger.error("fxtwitter_thread_ssrf_blocked base=%s error=%s", base, exc)
                return None, {}
            except Exception:
                last_code = None
                continue
        return last_code, {}

    if client is not None:
        status_code, payload = await _do_fetch(client)
    else:
        async with build_http_client(
            {"Accept": "application/json", "User-Agent": "AIHOT-X-Collector/1.0 (+https://aihot.toolscc.xyz)"},
            timeout_seconds=12.0,
        ) as own_client:
            status_code, payload = await _do_fetch(own_client)

    if status_code != 200 or not isinstance(payload.get("status"), dict):
        return status_code, None, retry_after_sec

    now = utc_now()
    root = payload["status"]
    root_id = str(root.get("id") or post_id)
    root_author = root.get("author") or payload.get("author") or {}
    root_author_id = str(root_author.get("id") or "").strip()
    root_handle = str(root_author.get("screen_name") or "").strip()
    root_name = str(root_author.get("name") or root_handle or "X User").strip()
    root_avatar = str(root_author.get("avatar_url") or "").strip()

    raw_thread = payload.get("thread") if isinstance(payload.get("thread"), list) else []
    ordered_nodes: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    root_in_thread = False
    for node in raw_thread:
        if not isinstance(node, dict):
            continue
        nid = str(node.get("id") or "")
        if nid == root_id:
            root_in_thread = True
        n_author = str((node.get("author") or {}).get("screen_name") or "").strip()
        if root_handle and n_author and n_author.lower() != root_handle.lower():
            continue
        if nid and nid in seen_ids:
            continue
        if nid:
            seen_ids.add(nid)
        ordered_nodes.append(node)

    if not root_in_thread:
        ordered_nodes.insert(0, root)
        seen_ids.add(root_id)

    paragraphs: list[str] = []
    media_all: list[dict[str, Any]] = []
    seen_media_urls: set[str] = set()
    total_chars = 0
    for node in ordered_nodes[:max(1, max_segments)]:
        seg_text = _fx_post_body_text(node)
        if seg_text and seg_text not in paragraphs:
            if total_chars + len(seg_text) > 3600 and paragraphs:
                break
            paragraphs.append(seg_text)
            total_chars += len(seg_text)
        for m in _fx_media(node):
            murl = m.get("url") or ""
            if murl and murl not in seen_media_urls and len(media_all) < 6:
                seen_media_urls.add(murl)
                media_all.append(m)

    full_text = "\n\n".join(paragraphs).strip()
    if not full_text:
        return 500, None, retry_after_sec

    pub_ts = _fx_published_at(root, root_id, now)
    quoted = _fx_quoted(root)
    metrics: dict[str, Any] = {
        "likes": int(root.get("likes") or 0),
        "reposts": int(root.get("reposts") or 0),
        "replies": int(root.get("replies") or 0),
        "quotes": int(root.get("quotes") or 0),
        "views": int(root.get("views") or 0),
    }
    if len(paragraphs) > 1:
        metrics["thread_count"] = len(paragraphs)

    canonical_url = str(
        root.get("url")
        or (f"https://x.com/{root_handle}/status/{root_id}" if root_handle else f"https://x.com/i/status/{root_id}")
    )
    return (
        200,
        {
            "post_id": root_id,
            "canonical_url": canonical_url,
            "text": full_text,
            "paragraphs": paragraphs,
            "author_id": root_author_id if root_author_id.isdigit() else "",
            "author_handle": root_handle or "x_creator",
            "author_name": root_name,
            "author_avatar": root_avatar,
            "published_at": pub_ts,
            "media": media_all,
            "quoted_post": quoted,
            "metrics": metrics,
            "thread_count": len(paragraphs),
        },
        retry_after_sec,
    )


async def fetch_x_fxtwitter_thread(
    url_or_id: str,
    *,
    client: Any | None = None,
    max_segments: int = 8,
) -> dict[str, Any] | None:
    """Fetch a single X status + author self-thread via FxTwitter's fast /2/thread/{id} endpoint."""
    _, parsed, _ = await _fetch_x_fxtwitter_thread_outcome(
        url_or_id,
        client=client,
        max_segments=max_segments,
    )
    return parsed


def _needs_fx_thread_enrichment(post: ExpressPost, now: datetime | None = None) -> tuple[bool, int]:
    """Return (eligible, priority_score) for /2/thread/{id} stub healing, thread unrolling & live metric refresh."""
    if post.platform != "x":
        return False, 0
    if not _X_POST_ID_RE.fullmatch((post.external_post_id or "").strip()):
        return False, 0
    metrics = post.metrics_json if isinstance(post.metrics_json, dict) else {}
    if metrics.get("fx_unavailable"):
        return False, 0

    ref_now = ensure_utc(now) or utc_now()
    last_refreshed = _parse_iso_dt(metrics.get("fx_refreshed_at"))

    if not metrics.get("fx_thread_enriched"):
        # If previous attempt recently encountered 401/404 once, wait 15m before confirming unavailability
        if int(metrics.get("fx_unavailable_count") or 0) > 0 and last_refreshed is not None:
            if (ref_now - last_refreshed) < timedelta(minutes=15):
                return False, 0
        is_stub = (
            (post.author_handle or "").lower() in ("", "x_creator", "x_user", "unknown")
            or "/i/status/" in (post.canonical_url or "")
            or (post.raw_item_id is not None and not post.media_json)
        )
        if is_stub:
            return True, 100
        if _THREAD_HINT_RE.search(post.original_text or ""):
            return True, 75

    # Stage 2: Periodic live engagement & late self-thread refresh for recent (<24h) X posts
    if not getattr(settings, "x_fxtwitter_metric_refresh_enabled", True):
        return False, 0
    if not (post.is_ai_relevant or post.primary_account_id is not None):
        return False, 0

    pub_ts = ensure_utc(post.published_at) or ref_now
    age_hours = max(0.0, (ref_now - pub_ts).total_seconds() / 3600.0)
    if age_hours > 24.0:
        return False, 0

    anchor_ts = last_refreshed or ensure_utc(post.first_seen_at) or pub_ts
    since_refresh_min = max(0.0, (ref_now - anchor_ts).total_seconds() / 60.0)
    if age_hours <= 3.0 and since_refresh_min >= 15.0:
        return True, 60
    if 3.0 < age_hours <= 24.0 and since_refresh_min >= 75.0:
        return True, 40

    return False, 0


async def enrich_x_posts_via_fxtwitter_thread(
    db: Session,
    *,
    limit: int | None = None,
    accounts: list[MonitoredAccount] | None = None,
    recent_events: list[Event] | None = None,
) -> dict[str, int]:
    """Enrich stub/thread X posts and refresh recent (<24h) X post engagement metrics via /2/thread/{id}."""
    if not settings.x_fxtwitter_enabled:
        return {"checked": 0, "enriched": 0, "failed": 0}
    cap = settings.x_fxtwitter_thread_enrich_limit if limit is None else int(limit)
    if cap <= 0:
        return {"checked": 0, "enriched": 0, "failed": 0}

    now = utc_now()
    cooldown_until, prev_rl_streak = _get_fx_global_cooldown(db)
    if cooldown_until is not None and now < cooldown_until:
        return {"checked": 0, "enriched": 0, "failed": 0}

    pacing = _fx_pacing_delay()
    cutoff = now - timedelta(days=_FX_MAX_POST_AGE_DAYS)
    recent_x = db.scalars(
        select(ExpressPost)
        .where(ExpressPost.platform == "x", ExpressPost.published_at >= cutoff)
        .order_by(ExpressPost.published_at.desc())
        .limit(160)
    ).all()

    scored_candidates: list[tuple[int, float, datetime, ExpressPost]] = []
    for post in recent_x:
        ok, prio = _needs_fx_thread_enrichment(post, now=now)
        if ok:
            scored_candidates.append(
                (prio, float(post.importance_score or 0.0), ensure_utc(post.published_at) or now, post)
            )

    if not scored_candidates:
        return {"checked": 0, "enriched": 0, "failed": 0}

    scored_candidates.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    targets = [p for _, _, _, p in scored_candidates[:cap]]

    if accounts is None:
        accounts = list(db.scalars(select(MonitoredAccount).where(MonitoredAccount.status == "active")).all())
    lookup = _build_account_lookup(accounts)

    checked = 0
    enriched = 0
    failed = 0
    consecutive_errors = 0
    # Release any read transaction before entering network I/O loop.
    db.commit()

    async with build_http_client(
        {"Accept": "application/json", "User-Agent": "AIHOT-X-Collector/1.0 (+https://aihot.toolscc.xyz)"},
        timeout_seconds=12.0,
    ) as client:
        for idx, post in enumerate(targets):
            checked += 1
            code, data, retry_after_sec = await _fetch_x_fxtwitter_thread_outcome(
                post.external_post_id,
                client=client,
            )
            if code == 429:
                failed += 1
                next_rl_streak = prev_rl_streak + 1
                cooldown_sec = max(min(15 * (2 ** (next_rl_streak - 1)), 60) * 60, retry_after_sec)
                next_cd = now + timedelta(seconds=cooldown_sec)
                _fx_runtime_stats["cooldown_until"] = next_cd
                _fx_runtime_stats["rate_limit_streak"] = next_rl_streak
                prev_fx = dict((_load_express_health_store(db).get("x_fxtwitter")) or _fx_runtime_stats)
                prev_fx["cooldown_until"] = next_cd
                prev_fx["rate_limit_streak"] = next_rl_streak
                _save_express_health_store(db, "x_fxtwitter", prev_fx)
                logger.warning("fxtwitter_thread_429_cooldown cooldown_sec=%d until=%s", cooldown_sec, next_cd.isoformat())
                break

            if code in (401, 404):
                failed += 1
                cur_m = dict(post.metrics_json or {})
                unavail_cnt = int(cur_m.get("fx_unavailable_count") or 0) + 1
                cur_m["fx_unavailable_count"] = unavail_cnt
                cur_m["fx_refreshed_at"] = now.isoformat()
                if unavail_cnt >= 2:
                    cur_m["fx_unavailable"] = True
                post.metrics_json = cur_m
                db.commit()
                if idx + 1 < len(targets) and pacing > 0:
                    await asyncio.sleep(pacing)
                continue

            if data is None:
                failed += 1
                consecutive_errors += 1
                if consecutive_errors >= 5:
                    break
                if idx + 1 < len(targets) and pacing > 0:
                    await asyncio.sleep(pacing)
                continue

            consecutive_errors = 0
            orig_handle = data["author_handle"]
            orig_acct = lookup.get(orig_handle.lower())
            if orig_acct is not None and data.get("author_id"):
                _set_acct_connector_state(orig_acct, "fx", {"rest_id": data["author_id"], "schema_ver": 2})

            merged_metrics = {
                **data["metrics"],
                "fx_thread_enriched": True,
                "fx_refreshed_at": now.isoformat(),
                "fx_unavailable_count": 0,
            }

            upsert_express_post_and_propagation(
                db,
                platform="x",
                external_post_id=post.external_post_id,
                canonical_url=data["canonical_url"],
                original_text=data["text"],
                author_handle=orig_acct.handle if orig_acct else orig_handle,
                author_name=orig_acct.display_name if orig_acct else data["author_name"],
                author_role=orig_acct.role if orig_acct else post.author_role,
                author_org=orig_acct.organization if orig_acct else post.author_org,
                author_avatar=data["author_avatar"] or (orig_acct.avatar_url if orig_acct else post.author_avatar),
                is_official=bool(orig_acct.is_official) if orig_acct else post.is_official,
                primary_account=orig_acct,
                acting_account=orig_acct,
                action_type="post",
                acted_at=data["published_at"],
                media=data["media"],
                quoted_post=data["quoted_post"],
                metrics=merged_metrics,
                published_at=data["published_at"],
                recent_events=recent_events,
            )
            if (post.author_handle or "").lower() in ("", "x_creator", "x_user", "unknown") and orig_handle:
                post.author_handle = orig_handle[:120]
                post.author_name = data["author_name"][:160]
            if "/i/status/" in (post.canonical_url or "") and "/i/status/" not in data["canonical_url"]:
                post.canonical_url = data["canonical_url"][:1024]
            if data["media"] and len(data["media"]) > len(post.media_json or []):
                post.media_json = list(data["media"])[:6]
            enriched += 1
            # Commit per post BEFORE sleeping/fetching next thread so no row lock is held across await.
            db.commit()

            if idx + 1 < len(targets) and pacing > 0:
                await asyncio.sleep(pacing)

    db.commit()
    return {"checked": checked, "enriched": enriched, "failed": failed}


async def fetch_x_provider_accounts(
    db: Session,
    accounts: list[MonitoredAccount],
    *,
    recent_events: list[Event] | None = None,
) -> dict[str, int]:
    """Authorized third-party X JSON provider connector (SocialData / TwitterAPI.io / custom gateway)."""
    base_url = (settings.x_provider_base_url or "").strip().rstrip("/")
    if not base_url:
        return {"batches_polled": 0, "new_posts": 0}

    api_key = settings.x_provider_api_key.get_secret_value().strip()
    x_accounts = [a for a in accounts if a.x_handle and a.status == "active"]
    if not x_accounts:
        return {"batches_polled": 0, "new_posts": 0}

    lookup = _build_account_lookup(accounts)
    batches: list[list[MonitoredAccount]] = []
    cur: list[MonitoredAccount] = []
    cur_len = 0
    for acct in x_accounts:
        clause = f"from:{acct.x_handle}"
        if cur and cur_len + len(clause) + 4 > 420:
            batches.append(cur)
            cur = []
            cur_len = 0
        cur.append(acct)
        cur_len += len(clause) + 4
    if cur:
        batches.append(cur)

    headers: dict[str, str] = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
        headers["X-API-Key"] = api_key

    now = utc_now()
    new_posts = 0
    async with build_http_client(headers, timeout_seconds=15.0) as client:
        for batch in batches[:10]:
            q = " OR ".join(f"from:{a.x_handle}" for a in batch)
            url = f"{base_url}/search?query={quote(q)}&type=Latest"
            try:
                resp = await safe_http_get(client, url, allow_private=settings.allow_private_source_urls)
                if resp.status_code != 200:
                    break
                payload = resp.json() or {}
            except Exception:
                break

            for acct in batch:
                acct.last_fetched_at = now

            tweets = payload.get("tweets") or payload.get("data") or []
            for tw in tweets:
                if not isinstance(tw, dict):
                    continue
                rt_obj = tw.get("retweeted_status") if isinstance(tw.get("retweeted_status"), dict) else None
                qt_obj = tw.get("quoted_status") if isinstance(tw.get("quoted_status"), dict) else None
                actor_user = tw.get("user") or tw.get("author") or {}
                actor_handle = str(actor_user.get("screen_name") or actor_user.get("userName") or actor_user.get("username") or "").strip()
                acting_acct = lookup.get(actor_handle.lower())

                target = rt_obj or tw
                target_id = str(target.get("id_str") or target.get("id") or "").strip()
                target_user = target.get("user") or target.get("author") or actor_user
                orig_handle = str(target_user.get("screen_name") or target_user.get("userName") or target_user.get("username") or actor_handle or "x_user").strip()
                orig_acct = lookup.get(orig_handle.lower())
                text = str(target.get("full_text") or target.get("text") or "").strip()
                if not target_id or not text:
                    continue

                quoted_post = None
                if qt_obj:
                    qu = qt_obj.get("user") or qt_obj.get("author") or {}
                    qh = str(qu.get("screen_name") or qu.get("userName") or "x_user")
                    qid = str(qt_obj.get("id_str") or qt_obj.get("id") or "")
                    qtxt = str(qt_obj.get("full_text") or qt_obj.get("text") or "").strip()
                    if qtxt:
                        quoted_post = {
                            "author_handle": qh,
                            "author_name": str(qu.get("name") or qh),
                            "text": qtxt[:600],
                            "url": f"https://x.com/{qh}/status/{qid}" if qid else "",
                        }

                metrics = {
                    "likes": int(target.get("favorite_count") or target.get("likeCount") or 0),
                    "reposts": int(target.get("retweet_count") or target.get("retweetCount") or 0),
                    "replies": int(target.get("reply_count") or target.get("replyCount") or 0),
                    "quotes": int(target.get("quote_count") or target.get("quoteCount") or 0),
                    "views": int(target.get("views_count") or target.get("viewCount") or 0),
                }
                pub_ts = parse_datetime_utc(target.get("tweet_created_at") or target.get("createdAt") or target.get("created_at")) or _snowflake_to_utc(target_id) or now

                _, created = upsert_express_post_and_propagation(
                    db,
                    platform="x",
                    external_post_id=target_id,
                    canonical_url=f"https://x.com/{orig_handle}/status/{target_id}",
                    original_text=text,
                    author_handle=orig_acct.handle if orig_acct else orig_handle,
                    author_name=orig_acct.display_name if orig_acct else str(target_user.get("name") or orig_handle),
                    author_role=orig_acct.role if orig_acct else (acting_acct.role if acting_acct else "blogger"),
                    author_org=orig_acct.organization if orig_acct else "",
                    author_avatar=str(target_user.get("profile_image_url_https") or target_user.get("profilePicture") or ""),
                    is_official=bool(orig_acct.is_official) if orig_acct else False,
                    primary_account=orig_acct,
                    acting_account=acting_acct,
                    action_type="repost" if rt_obj else ("quote" if quoted_post else "post"),
                    acted_at=now if rt_obj else pub_ts,
                    quoted_post=quoted_post,
                    metrics=metrics,
                    published_at=pub_ts,
                    recent_events=recent_events,
                )
                if created:
                    new_posts += 1
            db.commit()

    return {"batches_polled": min(len(batches), 10), "new_posts": new_posts}


def sync_raw_items_into_express(db: Session, *, lookback_days: int = 14, limit: int = 500) -> dict[str, int]:
    """Project verified first-hand RawItems & public X posts into ExpressPost mapped to MonitoredAccounts.

    Ensures AI Express works out-of-the-box with zero API fees using official lab feeds, GitHub releases,
    watched researcher/developer blogs, and X posts, while keeping canonical deduplication by post ID.
    """
    accounts = db.scalars(select(MonitoredAccount).where(MonitoredAccount.status == "active")).all()
    if not accounts:
        return {"scanned": 0, "new_posts": 0}

    lookup = _build_account_lookup(accounts)
    by_rss: dict[str, MonitoredAccount] = {}
    by_repo: dict[str, MonitoredAccount] = {}
    by_entity: dict[str, MonitoredAccount] = {}

    # Sort by priority descending so primary official account wins entity fallback
    for acct in sorted(accounts, key=lambda a: (a.is_official, a.priority), reverse=True):
        if acct.rss_url:
            by_rss[acct.rss_url.rstrip("/").lower()] = acct
        if acct.github_repo:
            by_repo[acct.github_repo.lower()] = acct
        for ent in acct.entity_aliases or []:
            ek = str(ent).strip().lower()
            if ek and ek not in by_entity and (acct.is_official or acct.role in ("company", "researcher", "developer")):
                by_entity[ek] = acct

    now = utc_now()
    cutoff = now - timedelta(days=lookback_days)

    recent_events = db.scalars(
        select(Event)
        .where(Event.last_activity_at >= cutoff)
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
        .limit(180)
    ).all()
    events_by_id = {ev.id: ev for ev in recent_events}

    existing_by_raw_id = {
        ep.raw_item_id: ep
        for ep in db.scalars(
            select(ExpressPost).where(
                ExpressPost.raw_item_id.is_not(None),
                ExpressPost.published_at >= cutoff - timedelta(days=2),
            )
        ).all()
        if ep.raw_item_id
    }

    raw_items = db.scalars(
        select(RawItem)
        .where(RawItem.published_at >= cutoff, RawItem.published_at <= now + timedelta(minutes=5))
        .options(selectinload(RawItem.source), selectinload(RawItem.event_links))
        .order_by(RawItem.published_at.desc())
        .limit(limit)
    ).all()

    new_posts = 0
    updated_posts = 0
    scanned = 0
    seen_github_repo_days: set[tuple[str, str]] = set()

    for ri in raw_items:
        existing_ep = existing_by_raw_id.get(ri.id)
        if existing_ep is not None:
            metrics = dict(ri.raw_metrics_json or {})
            linked_event_id = ri.event_links[0].event_id if ri.event_links else None
            cur_m = dict(existing_ep.metrics_json or {})
            changed = False
            inc_likes = int(metrics.get("points") or metrics.get("likes") or 0)
            inc_views = int(metrics.get("impressions") or metrics.get("downloads") or 0)
            inc_vph = float(metrics.get("impressions_per_hour") or 0.0)
            if inc_likes > int(cur_m.get("likes") or 0):
                cur_m["likes_delta"] = inc_likes - int(cur_m.get("likes") or 0)
                cur_m["likes"] = inc_likes
                changed = True
            if inc_views > int(cur_m.get("views") or 0):
                cur_m["views_delta"] = inc_views - int(cur_m.get("views") or 0)
                cur_m["views"] = inc_views
                changed = True
            if inc_vph > float(cur_m.get("velocity_per_hour") or 0.0):
                cur_m["velocity_per_hour"] = inc_vph
                changed = True
            if changed:
                cur_m["metrics_updated_at"] = now.isoformat()
                existing_ep.metrics_json = cur_m
                matched_p = lookup.get((existing_ep.author_handle or "").lower())
                prio = matched_p.priority if matched_p else 80
                imp, vel = compute_express_scores(
                    is_official=bool(existing_ep.is_official),
                    author_priority=prio,
                    express_category=existing_ep.express_category,
                    entities=list(existing_ep.entities_json or []),
                    metrics=cur_m,
                    repost_accounts_count=max(1, int(existing_ep.repost_accounts_count or 0) + 1)
                    if existing_ep.repost_accounts_count
                    else (1 if matched_p else 0),
                    published_at=existing_ep.published_at,
                    now=now,
                )
                existing_ep.importance_score = imp
                existing_ep.velocity_score = vel
            if existing_ep.event_id is None and linked_event_id:
                existing_ep.event_id = linked_event_id
                changed = True
            if not existing_ep.translated_text and (ri.title_zh or ri.excerpt_zh):
                existing_ep.translated_text = (ri.title_zh or ri.excerpt_zh or "").strip() or None
                if existing_ep.translated_text:
                    existing_ep.translation_status = "free_translated"
                    changed = True
            if changed:
                updated_posts += 1
            continue
        src = ri.source
        if src is None or src.source_type == "x_express":
            continue
        scanned += 1
        metrics = dict(ri.raw_metrics_json or {})
        linked_event_id = ri.event_links[0].event_id if ri.event_links else None

        # Case 1: X status post (from xpaiming, rsshub_bridge, or direct X links; skip xbangdan topic clusters & low-signal noise)
        x_match = _X_STATUS_RE.search(ri.canonical_url or "") or _X_STATUS_RE.search(ri.discussion_url or "")
        if x_match or (src.source_type == "x_rankings" and src.slug != "xbangdan-topics"):
            if src.slug == "xbangdan-topics":
                continue
            post_id = x_match.group(2) if x_match else (ri.external_id or "").removeprefix("x:")
            if not post_id:
                continue
            raw_author = (ri.author or (x_match.group(1) if x_match and x_match.group(1) != "i" else "") or "").strip().lstrip("@")
            matched_acct = lookup.get(raw_author.lower()) if raw_author else None
            # For public hot boards, only admit watched accounts OR verified AI-relevant technical posts (skip spam/crypto/account-reselling)
            body = f"{ri.title}\n{ri.excerpt}".strip() if (ri.excerpt and ri.excerpt not in ri.title) else ri.title
            if matched_acct is None and any(noise in body for noise in ("代充", "引流", "割韭菜", "日入", "接单", "变现课")):
                continue
            role = matched_acct.role if matched_acct else "blogger"
            x_metrics = {
                "likes": metrics.get("points") or metrics.get("likes"),
                "views": metrics.get("impressions"),
                "velocity_per_hour": metrics.get("impressions_per_hour"),
                "reposts": metrics.get("reposts"),
                "replies": metrics.get("num_comments"),
            }
            zh_body = ri.title_zh or ri.excerpt_zh
            _, created = upsert_express_post_and_propagation(
                db,
                platform="x",
                external_post_id=post_id,
                canonical_url=f"https://x.com/{raw_author or 'i'}/status/{post_id}" if post_id.isdigit() else ri.canonical_url,
                original_text=body,
                translated_text=zh_body,
                author_handle=matched_acct.handle if matched_acct else (raw_author or "x_creator"),
                author_name=matched_acct.display_name if matched_acct else (raw_author or "X Creator"),
                author_role=role,
                author_org=matched_acct.organization if matched_acct else "",
                is_official=bool(matched_acct.is_official) if matched_acct else False,
                primary_account=matched_acct,
                acting_account=matched_acct,
                action_type="post",
                metrics=x_metrics,
                tags=list(ri.tags_json or []),
                default_entities=list(ri.entities_json or []),
                published_at=ri.published_at,
                raw_item_id=ri.id,
                event_id=linked_event_id,
                recent_events=recent_events,
            )
            if created:
                new_posts += 1
            continue

        # Case 2: Match first-hand Official, GitHub Release, Bluesky, or Watched Researcher/Developer RSS
        # Never project secondary tech media RSS (e.g. The Decoder / TechCrunch) into AI Express social feed.
        if src.group_name == "media" or src.credibility_tier == "media":
            continue
        if is_foreign_non_zh_en(ri.title):
            continue

        matched_acct: MonitoredAccount | None = None
        src_url_clean = (src.url or "").rstrip("/").lower()
        repo_slug = str(metrics.get("repo") or "").strip().lower()
        author_handle_hint = str(metrics.get("author_handle") or ri.author or "").strip().lstrip("@").lower()

        if src_url_clean in by_rss:
            matched_acct = by_rss[src_url_clean]
        elif repo_slug and repo_slug in by_repo:
            matched_acct = by_repo[repo_slug]
        elif author_handle_hint and author_handle_hint in lookup:
            matched_acct = lookup[author_handle_hint]
        elif src.group_name == "official":
            for ent in ri.entities_json or []:
                ek = str(ent).strip().lower()
                if ek in by_entity:
                    matched_acct = by_entity[ek]
                    break

        if matched_acct is None:
            continue

        platform = (
            "bluesky"
            if src.source_type == "bluesky"
            else "github"
            if src.source_type == "github_release"
            else "official"
            if src.group_name == "official"
            else "blog"
        )

        # Collapse multiple daily GitHub releases from the same repo (e.g. llama.cpp b13413/14/15/17) to 1 latest build per day
        if platform == "github" and repo_slug:
            day_key = (ensure_utc(ri.published_at) or now).date().isoformat()
            if (repo_slug, day_key) in seen_github_repo_days:
                continue
            seen_github_repo_days.add((repo_slug, day_key))

        ext_id = (ri.external_id or ri.canonical_url)[:250]
        clean_excerpt = clean_summary_text(ri.title, ri.excerpt)
        clean_excerpt_zh = clean_summary_text(ri.title_zh or ri.title, ri.excerpt_zh)

        # If official/blog RawItem is metadata_only (empty excerpt), try borrowing clean summary from linked Event
        linked_ev = events_by_id.get(linked_event_id) if linked_event_id else None
        if not clean_excerpt and linked_ev is not None:
            clean_excerpt = clean_summary_text(ri.title, linked_ev.summary)
        if not clean_excerpt_zh and linked_ev is not None:
            clean_excerpt_zh = clean_summary_text(ri.title_zh or ri.title, linked_ev.summary_zh)
            if not clean_excerpt_zh and isinstance(linked_ev.deep_brief_json, dict):
                for para in linked_ev.deep_brief_json.get("detailed_paragraphs_zh") or []:
                    cand = clean_summary_text(ri.title_zh or ri.title, str(para or ""))
                    if cand:
                        clean_excerpt_zh = cand[:320]
                        break

        # Never project bare title-only official/blog stubs into AI Express (leaves feed clean and substantive)
        if platform in ("official", "blog") and not clean_excerpt and not clean_excerpt_zh:
            continue

        orig_parts = [ri.title.strip()]
        if clean_excerpt:
            orig_parts.append(clean_excerpt)
        orig_text = "\n\n".join(orig_parts)

        zh_parts: list[str] = []
        if ri.title_zh:
            zh_parts.append(ri.title_zh.strip())
        if clean_excerpt_zh:
            zh_parts.append(clean_excerpt_zh)
        zh_text = "\n\n".join(zh_parts) if zh_parts else None

        item_metrics = {
            "likes": metrics.get("likes") or metrics.get("points"),
            "reposts": metrics.get("reposts") or metrics.get("boosts"),
            "replies": metrics.get("num_comments"),
            "views": metrics.get("impressions") or metrics.get("downloads"),
        }
        _, created = upsert_express_post_and_propagation(
            db,
            platform=platform,
            external_post_id=ext_id,
            canonical_url=ri.canonical_url,
            original_text=orig_text,
            translated_text=zh_text,
            author_handle=matched_acct.handle,
            author_name=matched_acct.display_name,
            author_role=matched_acct.role,
            author_org=matched_acct.organization,
            author_avatar=matched_acct.avatar_url,
            is_official=matched_acct.is_official,
            primary_account=matched_acct,
            acting_account=matched_acct,
            action_type="post",
            metrics=item_metrics,
            tags=list(ri.tags_json or []),
            default_entities=list(ri.entities_json or []),
            published_at=ri.published_at,
            raw_item_id=ri.id,
            event_id=linked_event_id,
            recent_events=recent_events,
        )
        if created:
            new_posts += 1

    db.commit()
    return {"scanned": scanned, "new_posts": new_posts, "updated_posts": updated_posts}


async def run_express_collection_cycle(
    db: Session,
    *,
    poll_remote: bool = True,
    translate: bool = True,
) -> dict[str, Any]:
    """Run one complete AI Express collection, projection, backlink, repost-merge, and translation cycle."""
    async with get_express_write_lock():
        return await _run_express_collection_cycle_unlocked(
            db,
            poll_remote=poll_remote,
            translate=translate,
        )


async def _run_express_collection_cycle_unlocked(
    db: Session,
    *,
    poll_remote: bool = True,
    translate: bool = True,
) -> dict[str, Any]:
    cycle_t0 = time.monotonic()
    accounts = db.scalars(select(MonitoredAccount).where(MonitoredAccount.status == "active")).all()
    cutoff = utc_now() - timedelta(days=7)
    recent_events = db.scalars(
        select(Event)
        .where(Event.last_activity_at >= cutoff)
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
        .limit(150)
    ).all()

    proj_stats = sync_raw_items_into_express(db, lookback_days=14)
    bsky_stats = {"accounts_polled": 0, "new_posts": 0, "propagations": 0}
    x_api_stats = {"batches_polled": 0, "new_posts": 0}
    x_prov_stats = {"batches_polled": 0, "new_posts": 0}
    rsshub_stats = {"accounts_polled": 0, "new_posts": 0}
    fx_stats = {"accounts_polled": 0, "new_posts": 0, "failed": 0}
    thread_stats = {"checked": 0, "enriched": 0, "failed": 0}

    if poll_remote and accounts:
        now = utc_now()
        due_bsky = []
        for a in accounts:
            if not a.bsky_actor:
                continue
            bsky_key = a.id or a.bsky_actor.lower()
            _, bsky_until = _get_acct_bsky_backoff(a, bsky_key)
            if bsky_until is not None and now < bsky_until:
                continue
            last_bsky = _get_acct_connector_ts(a, "bsky", _bsky_last_polled_at, bsky_key)
            if last_bsky is None or now - last_bsky >= timedelta(minutes=max(10, a.poll_interval_minutes)):
                due_bsky.append(a)
        if due_bsky:
            bsky_stats = await fetch_bsky_monitored_accounts(
                db,
                due_bsky[:24],
                all_accounts=accounts,
                recent_events=recent_events,
            )
        # The express job now runs every 2 minutes for near-real-time X via
        # fxtwitter; paid/heavier connectors keep their old 5-minute cadence.
        global _last_heavy_x_cycle
        if _last_heavy_x_cycle is None or now - _last_heavy_x_cycle >= timedelta(minutes=5):
            _last_heavy_x_cycle = now
            x_api_stats = await fetch_x_official_accounts(db, accounts, recent_events=recent_events)
            x_prov_stats = await fetch_x_provider_accounts(db, accounts, recent_events=recent_events)
            rsshub_stats = await fetch_x_rsshub_accounts(db, accounts, recent_events=recent_events)
        fx_stats = await fetch_x_fxtwitter_accounts(db, accounts, recent_events=recent_events)
        thread_stats = await enrich_x_posts_via_fxtwitter_thread(
            db,
            accounts=accounts,
            recent_events=recent_events,
        )

    promoted = promote_breaking_express_posts_to_events(db, lookback_hours=48, limit=24)
    backlinked = backlink_orphan_express_posts(db, lookback_hours=72, limit=120, recent_events=recent_events)

    translated = 0
    if translate and settings.enable_free_translation:
        translated = await translate_pending_express_posts(db, limit=80)

    duration_ms = int((time.monotonic() - cycle_t0) * 1000)
    return {
        "projected_new": proj_stats["new_posts"],
        "projected_updated": proj_stats.get("updated_posts", 0),
        "bsky_polled": bsky_stats["accounts_polled"],
        "bsky_new": bsky_stats["new_posts"],
        "x_api_new": x_api_stats["new_posts"],
        "x_provider_new": x_prov_stats["new_posts"],
        "rsshub_new": rsshub_stats["new_posts"],
        "x_fxtwitter_polled": fx_stats["accounts_polled"],
        "x_fxtwitter_new": fx_stats["new_posts"],
        "x_fxtwitter_failed": fx_stats["failed"],
        "x_thread_checked": thread_stats["checked"],
        "x_thread_enriched": thread_stats["enriched"],
        "backlinked_events": backlinked,
        "promoted_events": promoted,
        "translated": translated,
        "duration_ms": duration_ms,
    }
