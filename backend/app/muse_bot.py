"""Optional Muse *directory* bot. Explicit start only, no Muse account access."""
from __future__ import annotations

import asyncio
import logging
import os
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, ensure_utc, init_db, utc_now
from app.models import MuseResource, MuseSubscriber
from app.pipeline.muse import KINDS, latest, public_origin, published

log = logging.getLogger("aihot.muse.bot")
COMMANDS = {
    "/invite": ["invite"], "/connectors": ["connector"], "/tools": ["tool", "skill"],
    "/bots": ["bot"], "/news": ["news"], "/new": None,
}
HELP = """AI HOT · Muse 生态导航
/invite 公开邀请与入口
/connectors 连接器
/bots 机器人
/tools 工具与技能
/github 开源排行
/news 动态
/new 最近收录
/search 加关键词搜索
/subscribe invite 订阅邀请
/subscribe bot connector 订阅机器人和连接器
/subscribe all 订阅全部
/unsubscribe 取消并移除订阅
仅用于查询公开资料。请勿发送验证码、邀请码或私人消息。"""


def _links(rows: list[MuseResource]) -> str:
    return "\n\n".join(
        f"【{KINDS[row.kind]}】{row.title}\n{public_origin()}/muse?item={row.id}" for row in rows
    )


def reply(db: Session, message: dict) -> str | None:
    chat = message.get("chat") or {}
    if chat.get("type") != "private" or not chat.get("id") or not message.get("text"):
        return None
    chat_id = str(chat["id"])
    args = message["text"].strip().split()
    if not args or not args[0].startswith("/"):
        return None
    cmd = args[0].lower().split("@")[0]
    if cmd in ("/subscribe", "/unsubscribe"):
        sub = db.get(MuseSubscriber, chat_id)
        if cmd == "/unsubscribe":
            if sub:
                db.delete(sub)
                db.commit()
            return "已取消订阅。"
        kinds = list(dict.fromkeys(args[1:]))
        if kinds == ["all"]:
            kinds = list(KINDS)
        if not kinds or any(k not in KINDS for k in kinds):
            return "请选择订阅类别，如 /subscribe invite 或 /subscribe all\n" + "、".join(KINDS)
        if not sub:
            sub = MuseSubscriber(chat_id=chat_id)
            db.add(sub)
        sub.kinds = kinds
        sub.notified_at = utc_now()
        db.commit()
        return "已订阅" + "、".join(KINDS[k] for k in kinds) + "。用 /unsubscribe 取消。"
    if cmd == "/github":
        rows = list(db.scalars(published(utc_now()).where(
            MuseResource.stars.is_not(None), MuseResource.archived.is_(False),
        ).order_by(MuseResource.stars.desc(), MuseResource.id).limit(8)))
    elif cmd == "/search":
        query = " ".join(args[1:])[:80]
        if not query:
            return "请输入搜索词，如 /search Telegram"
        rows = latest(db, query=query, limit=8)
    elif cmd in COMMANDS:
        rows = latest(db, kinds=COMMANDS[cmd], limit=8)
    else:
        return HELP
    text = _links(rows) or "暂时没有匹配的公开资源。"
    if cmd == "/invite":
        text += "\n\n官方注册 https://muse.ai/join\n名额请以原帖和官方页面为准。"
    return text


async def _send(client: httpx.AsyncClient, chat_id: str, text: str) -> bool:
    response = await client.post("sendMessage", json={
        "chat_id": chat_id, "text": text, "link_preview_options": {"is_disabled": True},
    })
    if response.status_code == 403:
        return False
    response.raise_for_status()
    if not response.json().get("ok"):
        raise ValueError("Delivery failed")
    return True


async def notify(client: httpx.AsyncClient) -> None:
    until = utc_now()
    with SessionLocal() as db:
        subscribers = list(db.scalars(select(MuseSubscriber)))
    for sub in subscribers:
        with SessionLocal() as db:
            rows = latest(db, kinds=sub.kinds, since=ensure_utc(sub.notified_at), until=until, limit=9)
        if not rows:
            continue
        text = "Muse 新收录\n\n" + _links(rows[:8])
        if len(rows) > 8:
            text += f"\n更多内容 {public_origin()}/muse?sort=fresh"
        try:
            delivered = await _send(client, sub.chat_id, text)
        except (httpx.HTTPError, ValueError):
            log.warning("Muse push deferred")
            continue
        with SessionLocal() as db:
            current = db.get(MuseSubscriber, sub.chat_id)
            if current and ensure_utc(current.notified_at) == ensure_utc(sub.notified_at):
                if delivered:
                    current.notified_at = until
                else:
                    db.delete(current)
                db.commit()
        await asyncio.sleep(0.06)


async def serve(token: str) -> None:
    # Telegram embeds its credential in the request URL. Do not log HTTP errors or URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    offset = 0
    next_check = 0.0
    async with httpx.AsyncClient(base_url=f"https://api.telegram.org/bot{token}/", timeout=40,
                                 follow_redirects=False, proxy=settings.crawler_proxy or None) as client:
        while True:
            try:
                response = await client.post("getUpdates", json={
                    "offset": offset, "timeout": 25, "allowed_updates": ["message"],
                })
                response.raise_for_status()
                for update in response.json()["result"]:
                    message = update.get("message") or {}
                    with SessionLocal() as db:
                        text = reply(db, message)
                    if text:
                        await _send(client, str(message["chat"]["id"]), text)
                    offset = update["update_id"] + 1
                if time.monotonic() >= next_check:
                    await notify(client)
                    next_check = time.monotonic() + 120
            except (httpx.HTTPError, KeyError, ValueError):
                log.warning("Telegram unavailable, retrying")
                await asyncio.sleep(10)


if __name__ == "__main__":
    bot_token = os.environ.get("MUSE_BOT_TOKEN", "").strip()
    if not bot_token or not settings.aihot_public_origin.startswith("https://"):
        raise SystemExit("Configure MUSE_BOT_TOKEN and an HTTPS AIHOT_PUBLIC_ORIGIN before starting the bot.")
    init_db()
    asyncio.run(serve(bot_token))
