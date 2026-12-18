from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import feedparser
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.crawler.base import build_http_client, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.crawler.social import BSKY_PUBLIC_HOST
from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, MonitoredAccount, RawItem
from app.pipeline.deep_reader import clean_summary_text, is_foreign_non_zh_en
from app.pipeline.express_classifier import (
    translate_pending_express_posts,
    upsert_express_post_and_propagation,
)
from app.pipeline.extractor import clean_html_to_excerpt

logger = logging.getLogger("aihot.express")

_X_STATUS_RE = re.compile(
    r"https?://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15}|i)/status/([0-9]{15,20})",
    re.I,
)
_RT_PREFIX_RE = re.compile(r"^RT\s+@([A-Za-z0-9_]{1,15}):\s*(.+)$", re.S)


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
    bsky_accounts = [a for a in accounts if a.bsky_actor and a.status == "active"]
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

    async with build_http_client({"Accept": "application/json"}, timeout_seconds=12.0) as client:
        results = await asyncio.gather(*[_fetch_actor(client, a) for a in bsky_accounts])

    now = utc_now()
    cutoff = now - timedelta(days=7)
    new_posts = 0
    propagations = 0

    for acct, feed_rows, err in results:
        acct.last_fetched_at = now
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
                author_role=orig_acct.role if orig_acct else acct.role,
                author_org=orig_acct.organization if orig_acct else "",
                author_avatar=avatar,
                is_official=bool(orig_acct.is_official) if orig_acct else False,
                primary_account=orig_acct,
                acting_account=acct,
                action_type="repost" if is_repost else ("quote" if quoted_post else "post"),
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
                    author_role=orig_acct.role if orig_acct else (acting_acct.role if acting_acct else "blogger"),
                    author_org=orig_acct.organization if orig_acct else "",
                    author_avatar=str(target_user.get("profile_image_url") or ""),
                    is_official=bool(orig_acct.is_official) if orig_acct else False,
                    primary_account=orig_acct,
                    acting_account=acting_acct,
                    action_type="repost" if rt_ref else ("quote" if quoted_post else "post"),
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
    due = [
        a for a in accounts
        if a.x_handle
        and a.status == "active"
        and (
            a.last_fetched_at is None
            or now - (ensure_utc(a.last_fetched_at) or now) >= timedelta(minutes=max(10, a.poll_interval_minutes))
        )
    ]
    due.sort(key=lambda a: a.priority, reverse=True)
    targets = due[:max_accounts]
    if not targets:
        return {"accounts_polled": 0, "new_posts": 0}

    lookup = _build_account_lookup(accounts)
    new_posts = 0

    async with build_http_client({"Accept": "application/rss+xml, application/xml, */*"}, timeout_seconds=15.0) as client:
        for acct in targets:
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

    already_linked_raw_ids = set(
        db.scalars(select(ExpressPost.raw_item_id).where(ExpressPost.raw_item_id.is_not(None))).all()
    )

    raw_items = db.scalars(
        select(RawItem)
        .where(RawItem.published_at >= cutoff, RawItem.published_at <= now + timedelta(minutes=5))
        .options(selectinload(RawItem.source), selectinload(RawItem.event_links))
        .order_by(RawItem.published_at.desc())
        .limit(limit)
    ).all()

    new_posts = 0
    scanned = 0
    seen_github_repo_days: set[tuple[str, str]] = set()

    for ri in raw_items:
        if ri.id in already_linked_raw_ids:
            continue
        src = ri.source
        if src is None:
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
    return {"scanned": scanned, "new_posts": new_posts}


async def run_express_collection_cycle(
    db: Session,
    *,
    poll_remote: bool = True,
    translate: bool = True,
) -> dict[str, Any]:
    """Run one complete AI Express collection, projection, repost-merge, and translation cycle."""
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

    if poll_remote and accounts:
        now = utc_now()
        due_bsky = [
            a for a in accounts
            if a.bsky_actor
            and (
                a.last_fetched_at is None
                or now - (ensure_utc(a.last_fetched_at) or now) >= timedelta(minutes=max(10, a.poll_interval_minutes))
            )
        ]
        if due_bsky:
            bsky_stats = await fetch_bsky_monitored_accounts(
                db,
                due_bsky[:24],
                all_accounts=accounts,
                recent_events=recent_events,
            )
        x_api_stats = await fetch_x_official_accounts(db, accounts, recent_events=recent_events)
        x_prov_stats = await fetch_x_provider_accounts(db, accounts, recent_events=recent_events)
        rsshub_stats = await fetch_x_rsshub_accounts(db, accounts, recent_events=recent_events)

    translated = 0
    if translate and settings.enable_free_translation:
        translated = await translate_pending_express_posts(db, limit=80)

    return {
        "projected_new": proj_stats["new_posts"],
        "bsky_new": bsky_stats["new_posts"],
        "x_api_new": x_api_stats["new_posts"],
        "x_provider_new": x_prov_stats["new_posts"],
        "rsshub_new": rsshub_stats["new_posts"],
        "translated": translated,
    }
