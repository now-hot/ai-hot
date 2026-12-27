"""Outbound Webhook push & alerting for Feishu and Telegram with retry, secret scrubbing, and rate-capped Express delivery."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.crawler.security import UnsafeUrlError, validate_public_http_url
from app.database import ensure_utc, utc_now
from app.models import DailyEdition, ExpressPost, SystemSetting

logger = logging.getLogger("aihot.notifier")

_MAX_ATTEMPTS = 3
_TG_TOKEN_RE = re.compile(r"^\d{5,16}:[A-Za-z0-9_-]{3,80}$")
_EXPRESS_STATE_KEY = "webhook_express_state"


def _configured_channels() -> list[str]:
    channels: list[str] = []
    if settings.feishu_webhook_url.get_secret_value().strip():
        channels.append("feishu")
    if settings.telegram_bot_token.get_secret_value().strip() and settings.telegram_chat_id.strip():
        channels.append("telegram")
    return channels


def _scrub_secrets(text: str, *secrets_to_hide: str) -> str:
    cleaned = text or ""
    for sec in secrets_to_hide:
        if sec and len(sec) >= 6:
            cleaned = cleaned.replace(sec, "***")
    return re.sub(r"bot\d+:[A-Za-z0-9_-]+", "bot***", cleaned)


async def _post_with_retry(
    client: httpx.AsyncClient,
    channel: str,
    url: str,
    payload: dict[str, Any],
    *,
    secrets_to_hide: tuple[str, ...] = (),
) -> tuple[bool, str]:
    last_err = ""
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            resp = await client.post(url, json=payload)
            if 200 <= resp.status_code < 300:
                if channel == "feishu":
                    body = resp.json() if resp.content else {}
                    if (
                        isinstance(body, dict)
                        and body.get("code") not in (None, 0)
                        and body.get("StatusCode") not in (None, 0)
                    ):
                        last_err = f"feishu code={body.get('code') or body.get('StatusCode')}"
                    else:
                        return True, "ok"
                elif channel == "telegram":
                    body = resp.json() if resp.content else {}
                    if isinstance(body, dict) and body.get("ok") is False:
                        last_err = f"telegram error={body.get('description') or 'not_ok'}"
                    else:
                        return True, "ok"
                else:
                    return True, "ok"
            else:
                last_err = f"HTTP {resp.status_code}"
        except Exception as exc:
            last_err = _scrub_secrets(f"{type(exc).__name__}: {exc}", *secrets_to_hide)[:220]

        logger.warning("Webhook %s attempt %d/%d failed: %s", channel, attempt, _MAX_ATTEMPTS, last_err)
        if attempt < _MAX_ATTEMPTS:
            await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
    return False, last_err


async def _send_via_proxies(
    channel: str,
    url: str,
    payload: dict[str, Any],
    *,
    proxy_order: list[str | None],
    secrets_to_hide: tuple[str, ...] = (),
) -> tuple[bool, str]:
    last_err = "unattempted"
    for proxy in proxy_order:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), proxy=proxy) as client:
            ok, err = await _post_with_retry(
                client, channel, url, payload, secrets_to_hide=secrets_to_hide
            )
            if ok:
                return True, "ok"
            last_err = err
    return False, last_err


async def send_webhook_message(
    title: str,
    body_markdown: str,
    *,
    kind: str = "brief",
) -> dict[str, Any]:
    """Send a notification to all configured webhook channels (Feishu / Telegram).

    Feishu tries direct egress first (avoiding dead-proxy alert traps on CN hosts) with
    optional crawler_proxy fallback; Telegram tries crawler_proxy first with direct fallback.
    """
    channels = _configured_channels()
    if not channels:
        return {"skipped": True, "reason": "no_channels_configured", "sent": [], "failed": []}

    text = f"{title.strip()}\n\n{body_markdown.strip()}".strip()
    sent: list[str] = []
    failed: list[dict[str, str]] = []
    proxy_url = (settings.crawler_proxy or "").strip() or None

    feishu_url = settings.feishu_webhook_url.get_secret_value().strip()
    if feishu_url:
        try:
            # Resolve DNS off the event loop when direct egress will be attempted
            safe_url = await asyncio.to_thread(
                validate_public_http_url,
                feishu_url,
                allow_private=settings.allow_private_source_urls,
                resolve_dns=not bool(proxy_url),
            )
            order: list[str | None] = [None, proxy_url] if proxy_url else [None]
            ok, err = await _send_via_proxies(
                "feishu",
                safe_url,
                {"msg_type": "text", "content": {"text": text[:3800]}},
                proxy_order=order,
                secrets_to_hide=(feishu_url,),
            )
        except UnsafeUrlError as exc:
            ok, err = False, _scrub_secrets(str(exc), feishu_url)
        if ok:
            sent.append("feishu")
        else:
            failed.append({"channel": "feishu", "error": err})

    tg_token = settings.telegram_bot_token.get_secret_value().strip()
    tg_chat = settings.telegram_chat_id.strip()
    if tg_token and tg_chat:
        if not _TG_TOKEN_RE.match(tg_token):
            failed.append({"channel": "telegram", "error": "Invalid TELEGRAM_BOT_TOKEN format"})
        else:
            tg_url = f"https://api.telegram.org/bot{tg_token}/sendMessage"
            order = [proxy_url, None] if proxy_url else [None]
            ok, err = await _send_via_proxies(
                "telegram",
                tg_url,
                {
                    "chat_id": tg_chat,
                    "text": text[:3900],
                    "disable_web_page_preview": True,
                },
                proxy_order=order,
                secrets_to_hide=(tg_token,),
            )
            if ok:
                sent.append("telegram")
            else:
                failed.append({"channel": "telegram", "error": err})

    logger.info("webhook_dispatch kind=%s sent=%s failed=%d", kind, ",".join(sent) or "none", len(failed))
    return {"skipped": False, "sent": sent, "failed": failed}


async def notify_daily_edition_payload(edition_date_iso: str, markdown: str) -> dict[str, Any]:
    """Push a detached DailyEdition payload to configured Feishu / Telegram channels."""
    if not settings.webhook_notify_daily_brief:
        return {"skipped": True, "reason": "daily_brief_push_disabled", "sent": [], "failed": []}
    lines = [ln for ln in (markdown or "").splitlines() if ln.strip()]
    title = lines[0].lstrip("# ").strip() if lines else f"AI HOT 日报 · {edition_date_iso}"
    origin = (settings.aihot_public_origin or "").rstrip("/")
    digest_link = f"\n\n完整阅读：{origin}/digest?view=edition&date={edition_date_iso}" if origin else ""
    body_lines = [ln for ln in lines[1:22]]
    body = "\n".join(body_lines) + digest_link
    return await send_webhook_message(title, body, kind="daily_edition")


async def notify_daily_edition(edition: DailyEdition) -> dict[str, Any]:
    """Push a newly published DailyEdition summary to configured Feishu / Telegram channels."""
    return await notify_daily_edition_payload(edition.edition_date.isoformat(), edition.markdown or "")


async def notify_breaking_express_posts(db: Session) -> dict[str, Any]:
    """Push high-importance breaking Express posts with DB-persisted deduplication & hourly rate cap."""
    if not settings.webhook_notify_express or not _configured_channels():
        return {"skipped": True, "pushed": 0}

    now = utc_now()
    row = db.get(SystemSetting, _EXPRESS_STATE_KEY)
    state = dict(row.value_json) if (row and isinstance(row.value_json, dict)) else {}
    sent_ids: list[str] = [str(x) for x in (state.get("sent_ids") or [])][-200:]
    sent_set = set(sent_ids)

    hour_ago = now - timedelta(hours=1)
    recent_ts = []
    for ts_str in state.get("recent_push_timestamps") or []:
        try:
            dt = ensure_utc(ts_str if not isinstance(ts_str, str) else __import__("datetime").datetime.fromisoformat(ts_str))
            if dt and dt >= hour_ago:
                recent_ts.append(dt.isoformat())
        except Exception:
            continue

    budget = max(0, int(settings.webhook_express_max_per_hour) - len(recent_ts))
    if budget <= 0:
        return {"skipped": False, "pushed": 0, "reason": "hourly_rate_cap"}

    cutoff = now - timedelta(hours=4)
    candidates = db.scalars(
        select(ExpressPost)
        .where(
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at >= cutoff,
            ExpressPost.importance_score >= float(settings.webhook_express_min_importance),
        )
        .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
        .limit(12)
    ).all()

    fresh = [p for p in candidates if p.id not in sent_set][: min(budget, 3)]
    if not fresh:
        return {"skipped": False, "pushed": 0}

    origin = (settings.aihot_public_origin or "").rstrip("/")
    pushed = 0
    for p in fresh:
        body_txt = (p.translated_text or p.original_text or "").strip()[:500]
        repost_bit = f" · {p.repost_accounts_count} 位监测账号共转" if p.repost_accounts_count else ""
        ev_link = f"\n事件详情：{origin}/events/{p.event_id}" if (origin and p.event_id) else ""
        res = await send_webhook_message(
            f"[AI 速递] {p.author_name} (@{p.author_handle}){repost_bit}",
            f"{body_txt}\n\n原帖：{p.canonical_url}{ev_link}",
            kind="express",
        )
        if res.get("sent"):
            sent_ids.append(p.id)
            recent_ts.append(now.isoformat())
            pushed += 1

    new_state = {
        "sent_ids": sent_ids[-200:],
        "recent_push_timestamps": recent_ts[-50:],
        "updated_at": now.isoformat(),
    }
    if row is None:
        db.add(SystemSetting(key=_EXPRESS_STATE_KEY, value_json=new_state))
    else:
        row.value_json = new_state
    db.commit()
    return {"skipped": False, "pushed": pushed}


async def notify_connector_alert(
    connector: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Push a crawler/connector degradation alert via configured webhook channels."""
    if not settings.webhook_notify_alerts:
        return {"skipped": True, "reason": "alerts_disabled", "sent": [], "failed": []}
    detail_lines = [f"- {k}: {v}" for k, v in (details or {}).items()]
    body = message + ("\n" + "\n".join(detail_lines) if detail_lines else "")
    return await send_webhook_message(f"[AI HOT 告警] {connector}", body, kind="alert")


async def notify_connector_recovery(
    connector: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Push a connector recovery notice after a prior outage alert."""
    if not settings.webhook_notify_alerts:
        return {"skipped": True, "reason": "alerts_disabled", "sent": [], "failed": []}
    detail_lines = [f"- {k}: {v}" for k, v in (details or {}).items()]
    body = message + ("\n" + "\n".join(detail_lines) if detail_lines else "")
    return await send_webhook_message(f"[AI HOT 恢复] {connector}", body, kind="recovery")
