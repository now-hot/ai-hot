"""Deterministic news selection and conservative, source-backed progress labels."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any, Literal, NamedTuple

from sqlalchemy import String, cast, inspect as sa_inspect, or_, select
from sqlalchemy.orm import Session, defer, selectinload

from app.crawler.github import is_prerelease_tag
from app.database import ensure_utc
from app.models import Event, EventItem, RawItem
from app.pipeline.quota import QuotaPolicy, apply_quota, event_platform_key

_REPO_TITLE_PREFIX_RE = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)\s+")


def _unloaded_event_attrs(obj: Any) -> set[str] | frozenset[str]:
    try:
        return sa_inspect(obj).unloaded
    except Exception:
        return frozenset()


def event_repo_key(ev: Event) -> str:
    """Return canonical lowercase repo slug when an Event is a GitHub release/build update."""
    unloaded = _unloaded_event_attrs(ev)
    brief = (
        ev.deep_brief_json
        if "deep_brief_json" not in unloaded and isinstance(ev.deep_brief_json, dict)
        else {}
    )
    repo_intel = brief.get("repo_intel") if isinstance(brief.get("repo_intel"), dict) else {}
    if repo_intel.get("repo"):
        return str(repo_intel["repo"]).strip().lower()
    if "item_links" not in unloaded:
        for lk in ev.item_links or ():
            ri = lk.raw_item
            if ri is not None and isinstance(ri.raw_metrics_json, dict) and ri.raw_metrics_json.get("repo"):
                return str(ri.raw_metrics_json["repo"]).strip().lower()
    if ev.primary_url and "github.com/" in ev.primary_url.lower() and "/releases/" in ev.primary_url.lower():
        parts = ev.primary_url.split("github.com/", 1)[1].split("/")
        if len(parts) >= 2:
            return f"{parts[0]}/{parts[1]}".lower()
    m = _REPO_TITLE_PREFIX_RE.match(ev.title or "")
    if m:
        return m.group(1).lower()
    return ""


def is_prerelease_repo_event(ev: Event) -> bool:
    """Return True when an Event is backed only by a pre-release/nightly/preview GitHub release."""
    if not event_repo_key(ev):
        return False
    unloaded = _unloaded_event_attrs(ev)
    tag_candidates: list[str] = []
    marked_prerelease = False
    if "item_links" not in unloaded and ev.item_links:
        for lk in ev.item_links:
            ri = lk.raw_item
            if ri is None:
                continue
            if ri.source is not None and ri.source.source_type != "github_release":
                return False
            metrics = ri.raw_metrics_json if isinstance(ri.raw_metrics_json, dict) else {}
            if metrics.get("prerelease") is True:
                marked_prerelease = True
            if metrics.get("tag"):
                tag_candidates.append(str(metrics["tag"]))
    if marked_prerelease:
        return True
    url = (ev.primary_url or "").strip()
    if "/releases/tag/" in url:
        tag_candidates.append(url.split("/releases/tag/", 1)[1].split("?", 1)[0].split("#", 1)[0])
    m = _REPO_TITLE_PREFIX_RE.match(ev.title or "")
    if m:
        rest = (ev.title or "")[m.end():].strip()
        if rest.lower().startswith("release "):
            rest = rest[8:].strip()
        first_tok = rest.split()[0] if rest else ""
        if first_tok:
            tag_candidates.append(first_tok)
    return any(is_prerelease_tag(t) for t in tag_candidates if t)


def collapse_same_repo_releases(events: list[Event]) -> list[Event]:
    """Keep at most 1 highest-ranked/latest release per GitHub repository so build spam never floods feeds."""
    seen_repos: set[str] = set()
    out: list[Event] = []
    for ev in events:
        rk = event_repo_key(ev)
        if rk:
            if rk in seen_repos:
                continue
            seen_repos.add(rk)
        out.append(ev)
    return out


class Progress(NamedTuple):
    kind: Literal["first", "update", "coverage"]
    reason: str


_ACTIONS = {
    "开放 API": r"(开放|上线|推出|发布|opens?|launch(?:es|ed)?).{0,22}api(?![a-z])|api.{0,12}(上线|开放|now available)",
    "公开权重或源码": r"正式开源|宣布开源|已开源|开放权重|open[- ]sourc(?:es|ed)|releases? .{0,15}weights",
    "降价": r"降价|下调.{0,8}(价格|费用)|cuts? .{0,20}pric|price cut",
    "修复问题": r"已修复|修复了|发布补丁|\b(?:fixes|fixed|patched)\b",
    "暂停服务": r"暂停服务|停止服务|下线|shuts? down|suspends? access",
    "恢复服务": r"恢复服务|服务恢复|service restored|resumes? service",
    "撤回或澄清": r"撤回|撤销|辟谣|澄清|retracts?|withdraws?|clarifies",
}
_UNCERTAIN = re.compile(
    r"[?？]|或将|将于|即将|拟于|有望|计划|可能|尚未|并未|未曾|不会|未开放|未修复|据传|传闻|爆料|"
    r"\b(may|might|could|plans?|will|rumou?rs?|not|never|reportedly)\b", re.I
)
_PROMO = re.compile(r"限时抢购|扫码领取|点击领取|专属优惠码|优惠券|sponsored post|promo code", re.I)
_TRUST = {"official": 35, "code": 30, "paper": 22, "media": 15}


def _key(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def is_highlight_material(item: RawItem) -> bool:
    """A high importance score cannot rescue a title-only article or a promotion."""
    return (
        item.content_kind == "news"
        and not _PROMO.search(f"{item.title} {item.title_zh or ''} {item.excerpt or ''}")
        and len(_key(item.excerpt or "").replace(_key(item.title), "")) >= 18
    )


def classify_progress(items: Iterable[RawItem]) -> dict[str, Progress]:
    news = sorted(
        (item for item in items if item.content_kind == "news"),
        key=lambda item: (ensure_utc(item.published_at), item.id),
    )
    result = {}
    seen = set()
    evidence = defaultdict(set)
    for item in news:
        title = item.title
        action = None if _UNCERTAIN.search(title) else next(
            (name for name, pattern in _ACTIONS.items() if re.search(pattern, title, re.I)), None
        )
        if item == news[0]:
            label = Progress("first", "当前收录的最早报道")
            if action:
                seen.add(action)
        elif not action or action in seen:
            label = Progress("coverage", "未发现可确认的新动作")
        elif item.published_at == news[0].published_at:
            label = Progress("coverage", "与最早报道同时发布")
            seen.add(action)
        elif item.source and item.source.credibility_tier in {"official", "code"}:
            label = Progress("update", f"一手信源新增报道 · {action}")
            seen.add(action)
        elif any(src != item.source_id and key != _key(title) for src, key in evidence[action]):
            label = Progress("update", f"不同信源分别报道 · {action}")
            seen.add(action)
        else:
            evidence[action].add((item.source_id, _key(title)))
            label = Progress("coverage", "新动作尚待更多证据")
        result[item.id] = label
    return result


def selection_reason(event: Event) -> str:
    labels = {"official_confirmed": "官方一手发布", "code_verified": "有代码或模型发布记录"}
    if event.credibility_status in labels:
        return labels[event.credibility_status]
    if len({link.raw_item.source_id for link in event.item_links if link.raw_item.content_kind == "news"}) >= 2:
        return "多个新闻信源跟进"
    return "重要度较高，有报道摘要可核对"


def select_highlights(
    db: Session,
    start: datetime,
    end: datetime,
    limit: int = 12,
    *,
    category: str | None = None,
    q: str | None = None,
    entity: str | None = None,
    historical: bool = False,
    max_per_source: int = 2,
    max_per_category: int | None = None,
    max_platform_share: float | None = None,
    strict_quota: bool = False,
) -> list[Event]:
    """Select news with a report in [start, end). Never fall back to older events."""
    start, end = ensure_utc(start), ensure_utc(end)
    eligible = (
        select(EventItem.event_id)
        .join(RawItem, EventItem.raw_item_id == RawItem.id)
        .where(RawItem.content_kind == "news", RawItem.published_at >= start, RawItem.published_at < end)
    )
    stmt = (
        select(Event)
        .where(Event.content_kind == "news", Event.id.in_(eligible), Event.importance_score >= 25)
        .options(
            defer(Event.deep_article_json),
            selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source),
        )
        .order_by(Event.importance_score.desc(), Event.last_activity_at.desc(), Event.id)
    )
    if category:
        stmt = stmt.where(Event.category == category)
    if not historical:
        stmt = stmt.where(Event.last_activity_at < end)
    if entity:
        names = cast(Event.entities_json, String)
        stmt = stmt.where(or_(*(
            names.contains(json.dumps(entity, ensure_ascii=ascii_only), autoescape=True)
            for ascii_only in (True, False)
        )))
    if q:
        fields = (Event.title, Event.title_zh, Event.summary, Event.summary_zh, cast(Event.entities_json, String))
        stmt = stmt.where(or_(*(field.icontains(q, autoescape=True) for field in fields)))

    candidates = []
    for event in db.scalars(stmt.limit(400)):
        if entity and entity not in event.entities_json:
            continue
        if _PROMO.search(event.title) or _PROMO.search(event.title_zh or ""):
            continue
        if is_prerelease_repo_event(event):
            continue
        reports = [
            link.raw_item for link in event.item_links
            if link.raw_item.content_kind == "news" and start <= ensure_utc(link.raw_item.published_at) < end
        ]
        materials = [r for r in reports if is_highlight_material(r)]
        if not materials:
            continue
        lead = max(materials, key=lambda r: (_TRUST.get(r.source.credibility_tier, 5), len(r.excerpt)))
        evidence = _TRUST.get(lead.source.credibility_tier, 5) + min(len(lead.excerpt) // 8, 20)
        evidence += min(20, 10 * (len({r.source_id for r in materials}) - 1))
        score = event.importance_score + evidence
        if evidence >= 25 and score >= 80:
            candidates.append((score, event, lead))

    deduped: list[tuple[Event, RawItem]] = []
    seen_titles, seen_hashes, seen_repos = set(), set(), set()
    for _, event, lead in sorted(candidates, key=lambda candidate: -candidate[0]):
        titles = {_key(t) for t in (event.title, event.title_zh, lead.title) if t}
        repo_key = event_repo_key(event)
        if seen_titles & titles or (lead.content_hash and lead.content_hash in seen_hashes):
            continue
        if repo_key and repo_key in seen_repos:
            continue
        seen_titles.update(titles)
        seen_hashes.add(lead.content_hash)
        if repo_key:
            seen_repos.add(repo_key)
        deduped.append((event, lead))

    policy = QuotaPolicy(
        limit=limit,
        max_per_source=max_per_source,
        max_per_category=max_per_category,
        max_platform_share=max_platform_share,
        strict=strict_quota,
    )
    balanced = apply_quota(
        deduped,
        policy,
        source_key=lambda pair: (
            f"x_express:{pair[1].author.strip().lower()}"
            if pair[1].source and pair[1].source.source_type == "x_express" and pair[1].author
            else pair[1].source_id
        ),
        category_key=lambda pair: pair[0].category or "industry",
        platform_key=lambda pair: event_platform_key(pair[0]),
    )
    return [pair[0] for pair in balanced]
