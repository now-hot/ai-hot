from __future__ import annotations

from datetime import timedelta
from email.utils import format_datetime
from typing import Annotated, Literal
from xml.etree import ElementTree as ET

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import ensure_utc, get_db, utc_now
from app.models import Event, MuseResource
from app.pipeline.classifier import MUSE_RE
from app.pipeline.muse import (
    INVITE, KINDS, Kind, canonical_url, invite_caption, latest, public_origin, published, resource_view,
)

router = APIRouter(prefix="/api/muse", tags=["muse"])
DB = Annotated[Session, Depends(get_db)]


@router.get("")
def catalog(db: DB, response: Response):
    now = utc_now()
    response.headers["Cache-Control"] = "no-store"
    resources = db.scalars(published(now).order_by(
        MuseResource.priority.desc(), MuseResource.published_at.desc(), MuseResource.id
    ))
    # This projection never includes personal notes, saved state or the moderation queue.
    entries = [resource_view(r) for r in resources]
    urls = {r["url"] for r in entries}
    stories = db.execute(select(
        Event.id, Event.title, Event.title_zh, Event.primary_url, Event.last_activity_at
    ).where(
        Event.last_activity_at >= now - timedelta(days=30),
        or_(Event.title.ilike("%muse%"), Event.title_zh.ilike("%muse%"), Event.primary_url.like("https://muse.ai/%")),
    ).order_by(Event.last_activity_at.desc()).limit(80))
    events = [
        {"id": e.id, "title": e.title_zh or e.title, "time": ensure_utc(e.last_activity_at)}
        for e in stories if e.primary_url not in urls and not INVITE.search(f"{e.title} {e.title_zh or ''}")
        and (MUSE_RE.search(f"{e.title} {e.title_zh or ''}") or e.primary_url.startswith("https://muse.ai/"))
    ][:12]
    return {"items": entries, "events": events, "now": now, "kinds": KINDS, "origin": public_origin()}


@router.get("/rss.xml")
def feed(db: DB, kind: Kind | None = None, q: str = Query("", max_length=80)):
    base = public_origin() + "/muse"
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "title").text = f"AI HOT · Muse {KINDS.get(kind, '生态导航')}"
    ET.SubElement(channel, "link").text = base
    ET.SubElement(channel, "description").text = "仅发布已收录且未过期的 Muse 资源。邀请名额以原帖为准。"
    for row in latest(db, kinds=[kind] if kind else None, query=q.strip()):
        entry = ET.SubElement(channel, "item")
        link = f"{base}?item={row.id}"
        ET.SubElement(entry, "title").text = row.title
        ET.SubElement(entry, "link").text = link
        ET.SubElement(entry, "guid").text = link
        ET.SubElement(entry, "description").text = row.summary
        ET.SubElement(entry, "category").text = KINDS[row.kind]
        ET.SubElement(entry, "pubDate").text = format_datetime(ensure_utc(row.published_at), usegmt=True)
    return Response(ET.tostring(root, encoding="utf-8", xml_declaration=True),
                    media_type="application/rss+xml", headers={"Cache-Control": "no-store"})


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Kind
    url: str = Field(min_length=10, max_length=640)
    title: str = Field(default="", max_length=96)
    summary: str = Field(default="", max_length=420)
    hours: Literal[6, 24, 48, 72] = 24


@router.post("/submissions", status_code=202)
def submit(payload: Submission, db: DB):
    is_invite = payload.kind == "invite"
    try:
        url = canonical_url(payload.url, invitation=is_invite)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    title, summary = invite_caption(url) if is_invite else (payload.title, payload.summary)
    if not is_invite and INVITE.search(f"{title} {summary}"):
        raise HTTPException(422, "邀请分享请使用邀请分类并填写原帖链接。")
    if len(title) < 2 or len(summary) < 5 or not (title + summary).isprintable():
        raise HTTPException(422, "请填写名称及至少五个字的单行简介。")
    now = utc_now()
    # Keep anonymous writes bounded without collecting visitor identity or IP addresses.
    count = db.scalar(select(func.count()).select_from(MuseResource).where(
        MuseResource.channel == "reader", MuseResource.created_at > now - timedelta(hours=1),
    ))
    if count >= 60:
        raise HTTPException(429, "投稿较多，请稍后再试。")
    db.add(MuseResource(
        url=url, title=title, kind=payload.kind, summary=summary,
        expires_at=now + timedelta(hours=payload.hours) if is_invite else None,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该链接已收录或已提交。") from None
    return {"accepted": True}


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64)
    reason: Literal["expired", "inaccurate", "unsafe"]


@router.post("/reports", status_code=202)
def report(payload: Report, db: DB):
    now = utc_now()
    match = published(now).where(MuseResource.id == payload.id).with_only_columns(MuseResource.id)
    if not db.scalar(match):
        raise HTTPException(404, "该条目已失效。")
    # A report requests human review. No vote count or anonymous takedown.
    db.execute(update(MuseResource).where(
        MuseResource.id.in_(match), MuseResource.report.is_(None),
    ).values(report=payload.reason, reported_at=now, version=MuseResource.version + 1))
    db.commit()
    return {"accepted": True}


@router.get("/moderation")
def queue(db: DB, state: Literal["pending", "reported", "published", "hidden"] = "pending",
          offset: int = Query(0, ge=0)):
    now = utc_now()
    stmt = select(MuseResource)
    if state == "reported":
        stmt = published(now).where(MuseResource.report.is_not(None))
    elif state == "published":
        stmt = published(now)
    elif state == "hidden":
        stmt = stmt.where(MuseResource.status.in_(("rejected", "hidden")))
    else:
        stmt = stmt.where(MuseResource.status == "pending")
    stmt = stmt.where(or_(MuseResource.expires_at.is_(None), MuseResource.expires_at > now))
    rows = db.scalars(stmt.order_by(MuseResource.created_at.desc(), MuseResource.id).offset(offset).limit(26)).all()
    return {
        "more": len(rows) > 25,
        "items": [
            dict(resource_view(row), status=row.status, version=row.version, channel=row.channel,
                 report=row.report, reported_at=ensure_utc(row.reported_at), created_at=ensure_utc(row.created_at))
            for row in rows[:25]
        ],
    }


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["publish", "reject", "hide", "dismiss"]
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=2, max_length=96)
    summary: str | None = Field(default=None, min_length=5, max_length=420)


@router.post("/moderation/{resource_id}")
def review(resource_id: str, payload: Decision, db: DB):
    row = db.get(MuseResource, resource_id)
    if not row:
        raise HTTPException(404, "未找到该资源。")
    now = utc_now()
    valid = {"publish": ("pending", "hidden", "rejected"), "reject": ("pending",),
             "hide": ("published",), "dismiss": ("published",)}
    if (row.status not in valid[payload.action] or (payload.action == "dismiss" and not row.report)
            or (row.expires_at and ensure_utc(row.expires_at) <= now)):
        raise HTTPException(409, "条目状态已变化或已过期，请刷新。")
    changes = {"version": payload.version + 1, "report": None, "reported_at": None}
    if payload.action == "publish":
        changes.update(status="published", published_at=now)
        if row.kind != "invite":
            for key in ("title", "summary"):
                value = getattr(payload, key) or getattr(row, key)
                if not value.isprintable():
                    raise HTTPException(422, "名称和简介请使用单行文本。")
                changes[key] = value
    elif payload.action != "dismiss":
        changes["status"] = "hidden" if payload.action == "hide" else "rejected"
    result = db.execute(update(MuseResource).where(
        MuseResource.id == resource_id, MuseResource.version == payload.version,
    ).values(**changes))
    if not result.rowcount:
        db.rollback()
        raise HTTPException(409, "另一位编辑已处理，请刷新。")
    db.commit()
    return {"ok": True}
