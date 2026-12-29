from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import httpx

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

_PRACTICAL_RE = re.compile(
    r"\b(i\s+(?:tried|tested|used|switched|built|ran)|in\s+practice|my\s+experience|"
    r"production|workflow|daily\s+driver|hands-?on|we\s+(?:use|run|deployed|migrated))\b",
    re.I,
)
_CRITICAL_RE = re.compile(
    r"\b(however|actually|caveat|problem|risk|hype|misleading|doubt|concern|"
    r"privacy|lock-?in|monopoly|ban|overrated|limitation|skeptic|broken|worse|regulatory)\b",
    re.I,
)
_COST_ENG_RE = re.compile(
    r"\b(cost|price|pricing|latency|vram|self-?host|token|throughput|benchmark|"
    r"scale|hardware|gpu|memory|quantiz|eval|accuracy|wer|inference|api|rate|/\s*hour|/\s*1m)\b",
    re.I,
)
_SUBSTANCE_RE = re.compile(
    r"\b(because|therefore|compared|trade-?off|architecture|open-?weight|closed|"
    r"training|dataset|context|reasoning|agent|model|developer|enterprise|ecosystem)\b",
    re.I,
)


def classify_comment_stance(text: str) -> str:
    if _PRACTICAL_RE.search(text):
        return "一线实测"
    if _CRITICAL_RE.search(text):
        return "批判质疑"
    if _COST_ENG_RE.search(text):
        return "成本与工程"
    return "架构与趋势"


def score_comment_depth(text: str, reply_count: int = 0) -> float:
    """Rank developer comments by analytical substance rather than 1-line snark."""
    length = len(text)
    if length < 85:
        return -1.0
    # Sweet-spot analytical length (140-520 chars)
    length_score = min(3.0, length / 140.0)
    if length > 700:
        length_score -= 0.4
    practical_hits = len(_PRACTICAL_RE.findall(text))
    critical_hits = len(_CRITICAL_RE.findall(text))
    cost_hits = len(_COST_ENG_RE.findall(text))
    substance_hits = len(_SUBSTANCE_RE.findall(text))
    # Concrete numbers/prices/metrics signal empirical evidence
    has_numbers = 1.2 if re.search(r"\b\d+(?:\.\d+)?(?:\s?%|x|ms|gb|b|k|m|/hr|/hour)\b|\$\d+", text, re.I) else 0.0
    reply_bonus = min(2.5, reply_count * 0.65)
    # Penalize pure rhetorical question / quote-only comments
    question_penalty = 0.8 if text.endswith("?") and length < 130 else 0.0
    return round(
        length_score
        + practical_hits * 1.4
        + critical_hits * 1.2
        + cost_hits * 1.3
        + substance_hits * 0.7
        + has_numbers
        + reply_bonus
        - question_penalty,
        2,
    )


def select_deep_hn_comments(children: list[dict], max_comments: int = 4) -> list[dict[str, str]]:
    """Select the deepest, stance-diverse substantive developer comments from a HN thread."""
    candidates: list[tuple[float, dict[str, str]]] = []
    for child in children[:28]:
        if not isinstance(child, dict):
            continue
        cauthor = (child.get("author") or "").strip()
        if not cauthor:
            continue
        ctext = clean_html_to_excerpt(child.get("text") or "", max_chars=480)
        if len(ctext) < 85:
            continue
        reply_count = len(child.get("children") or [])
        depth = score_comment_depth(ctext, reply_count=reply_count)
        if depth <= 0:
            continue
        stance = classify_comment_stance(ctext)
        candidates.append(
            (
                depth,
                {
                    "author": cauthor,
                    "text": ctext,
                    "stance": stance,
                    "replies": reply_count,
                },
            )
        )

    candidates.sort(key=lambda pair: pair[0], reverse=True)

    # Prefer stance diversity in the top picks so users see both hands-on experience and critique
    picked: list[dict[str, str]] = []
    used_stances: set[str] = set()
    leftovers: list[dict[str, str]] = []
    for _score, item in candidates:
        if item["stance"] not in used_stances and len(picked) < max_comments:
            picked.append(item)
            used_stances.add(item["stance"])
        else:
            leftovers.append(item)
    for item in leftovers:
        if len(picked) >= max_comments:
            break
        picked.append(item)

    # Graceful fallback if thread only has short comments
    if not picked:
        for child in children[:10]:
            if not isinstance(child, dict):
                continue
            cauthor = (child.get("author") or "").strip()
            ctext = clean_html_to_excerpt(child.get("text") or "", max_chars=420)
            if len(ctext) >= 45 and cauthor:
                picked.append({"author": cauthor, "text": ctext, "stance": classify_comment_stance(ctext), "replies": 0})
            if len(picked) >= 2:
                break

    return picked


async def _sample_recent_activity(client: httpx.AsyncClient, entries: list[CrawledEntry]) -> None:
    """Count lower bounds from one page of the latest 500 comments across all HN stories."""
    timestamps: dict[str, list[int]] = {
        entry.external_id: [] for entry in entries if entry.external_id and entry.external_id.startswith("hn:")
    }
    if not timestamps:
        return

    sampled_at = utc_now()
    now = int(sampled_at.timestamp())
    url = (
        "https://hn.algolia.com/api/v1/search_by_date"
        f"?tags=comment&numericFilters=created_at_i>{now - 3600}&hitsPerPage=500"
        "&attributesToRetrieve=objectID,story_id,story_title,created_at_i&attributesToHighlight=none"
    )
    try:
        resp = await safe_http_get(client, url, max_retries=0, max_redirects=0)
        if resp.status_code != 200:
            return
        payload = resp.json()
    except Exception:
        return
    hits = payload.get("hits") if isinstance(payload, dict) else None
    if not isinstance(hits, list):
        return

    seen: set[str] = set()
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        story = f"hn:{hit.get('story_id')}"
        comment_id = str(hit.get("objectID") or "").strip()
        created = hit.get("created_at_i")
        if story not in timestamps or not comment_id.isdecimal() or comment_id in seen:
            continue
        if not isinstance(created, int) or not now - 3600 < created <= now:
            continue
        seen.add(comment_id)
        timestamps[story].append(created)

    for entry in entries:
        if entry.external_id not in timestamps:
            continue
        times = timestamps[entry.external_id]
        entry.raw_metrics.update(
            recent_comments_1h=len(times),
            recent_comments_15m=sum(t > now - 900 for t in times),
            last_comment_at=datetime.fromtimestamp(max(times), tz=timezone.utc).isoformat() if times else None,
            activity_sampled_at=sampled_at.isoformat(),
        )


async def fetch_hackernews_ai(source: Source) -> CrawlResult:
    """Fetch hot AI discussions from Hacker News (last 48h) and enrich top threads with deep, stance-tagged comments."""
    cfg = source.config_json or {}
    min_points = int(cfg.get("min_points", 30))
    max_items = int(cfg.get("max_items", 15))
    max_comment_fetches = int(cfg.get("max_comment_fetches", 12))
    since_ts = int((utc_now() - timedelta(hours=48)).timestamp())
    query_url = (
        f"https://hn.algolia.com/api/v1/search_by_date"
        f"?tags=story&numericFilters=created_at_i>{since_ts},points>{min_points}&hitsPerPage=60"
    )

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            resp = await safe_http_get(client, query_url)
            if resp.status_code >= 400:
                return CrawlResult(status="error", error=f"HN HTTP {resp.status_code}")

            payload = resp.json()
            hits = payload.get("hits") if isinstance(payload, dict) else None
            if not isinstance(hits, list):
                return CrawlResult(status="error", error="Unexpected HN payload")

            filtered_hits = []
            for hit in hits:
                title = (hit.get("title") or "").strip()
                points = int(hit.get("points") or 0)
                if not title or points < min_points:
                    continue
                if not is_ai_relevant(title):
                    continue
                filtered_hits.append(hit)
                if len(filtered_hits) >= max_items:
                    break

            filtered_hits.sort(key=lambda h: int(h.get("points") or 0), reverse=True)

            entries: list[CrawledEntry] = []
            comment_fetches = 0

            for hit in filtered_hits:
                title = (hit.get("title") or "").strip()
                points = int(hit.get("points") or 0)
                comments = int(hit.get("num_comments") or 0)
                object_id = str(hit.get("objectID") or "").strip()

                hn_url = f"https://news.ycombinator.com/item?id={object_id}" if object_id else ""
                story_url = (hit.get("url") or "").strip() or hn_url
                if not story_url:
                    continue

                top_comments: list[dict] = []
                if object_id and comments >= 5 and comment_fetches < max_comment_fetches:
                    comment_fetches += 1
                    try:
                        item_resp = await safe_http_get(
                            client,
                            f"https://hn.algolia.com/api/v1/items/{object_id}",
                        )
                        if item_resp.status_code == 200:
                            item_data = item_resp.json()
                            children = item_data.get("children") or []
                            top_comments = select_deep_hn_comments(children, max_comments=4)
                    except Exception:
                        pass

                # Keep excerpt purely English so translator.py translates 100% cleanly without CJK short-circuit
                if top_comments:
                    lead = top_comments[0]
                    excerpt = (
                        f"Hacker News discussion ({points} points, {comments} comments). "
                        f"Key developer insight by @{lead['author']}: {lead['text'][:420]}"
                    )
                else:
                    excerpt = f"Hacker News AI community thread with {points} upvotes and {comments} developer comments."

                entries.append(
                    CrawledEntry(
                        external_id=f"hn:{object_id}" if object_id else story_url,
                        url=story_url,
                        discussion_url=hn_url or None,
                        title=title[:500],
                        excerpt=excerpt[:560],
                        author=hit.get("author"),
                        published_at=parse_datetime_utc(hit.get("created_at") or hit.get("created_at_i")),
                        language="en",
                        tags=["hackernews", "community", "discourse"],
                        raw_metrics={
                            "points": points,
                            "num_comments": comments,
                            "hn_url": hn_url,
                            "platform": "Hacker News",
                            "top_comments": top_comments,
                        },
                    )
                )

            if cfg.get("recent_activity"):
                await _sample_recent_activity(client, entries)
            return CrawlResult(status="ok", entries=entries)
    except Exception as exc:
        return CrawlResult(status="error", error=f"HN Algolia HTTP error: {format_crawler_error(exc)}")
