from __future__ import annotations

import re

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

_PRACTICAL_RE = re.compile(
    r"\b(i\s+(?:tried|tested|used|switched|built|ran)|in\s+practice|my\s+experience|"
    r"production|workflow|daily\s+driver|hands-?on|we\s+(?:use|run|deployed|migrated)|"
    r"on\s+my\s+(?:machine|rig|gpu|mac|rtx)|tested\s+this|benchmarked)\b",
    re.I,
)
_CRITICAL_RE = re.compile(
    r"\b(however|actually|caveat|problem|risk|hype|misleading|doubt|concern|"
    r"privacy|lock-?in|monopoly|ban|overrated|limitation|skeptic|broken|worse|"
    r"regulatory|overhyped|regression|disappoint\w*)\b",
    re.I,
)
_ANALYTICAL_RE = re.compile(
    r"\b(because|therefore|compared|trade-?off|architecture|cost|price|pricing|"
    r"latency|vram|self-?host|token|throughput|benchmark|scale|hardware|gpu|"
    r"memory|quantiz\w*|eval|accuracy|inference|open-?weight|context|reasoning)\b",
    re.I,
)
_IGNORED_AUTHORS = {"automoderator", "[deleted]", "[removed]"}


def _classify_comment_stance(text: str) -> str:
    if _PRACTICAL_RE.search(text):
        return "一线实测"
    if _CRITICAL_RE.search(text):
        return "批判质疑"
    if _ANALYTICAL_RE.search(text):
        return "理性分析"
    return "社区观点"


def _extract_reddit_top_comments(payload: object, max_comments: int = 3) -> list[dict]:
    if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], dict):
        return []
    children = ((payload[1].get("data") or {}).get("children")) or []
    candidates: list[dict] = []
    for child in children:
        if not isinstance(child, dict) or child.get("kind") != "t1":
            continue
        comment = child.get("data") or {}
        if comment.get("stickied") or comment.get("distinguished") == "moderator":
            continue
        author = str(comment.get("author") or "").strip()
        author_low = author.lower()
        if not author or author_low in _IGNORED_AUTHORS or author_low.endswith("bot"):
            continue
        body_raw = str(comment.get("body") or "").strip()
        if body_raw in {"[deleted]", "[removed]"}:
            continue
        text = clean_html_to_excerpt(body_raw, max_chars=480)
        if len(text) < 35:
            continue
        replies_obj = comment.get("replies")
        replies_count = (
            len(((replies_obj.get("data") or {}).get("children")) or [])
            if isinstance(replies_obj, dict)
            else 0
        )
        likes = int(comment.get("score") or 0)
        candidates.append(
            {
                "author": author,
                "text": text,
                "stance": _classify_comment_stance(text),
                "replies": replies_count,
                "likes": likes,
                "platform": "Reddit",
            }
        )
    candidates.sort(key=lambda item: (item["likes"], item["replies"], len(item["text"])), reverse=True)
    return candidates[:max_comments]


def _subreddits(source: Source, cfg: dict) -> list[str]:
    subs = [str(s).strip().removeprefix("r/") for s in (cfg.get("subreddits") or []) if str(s).strip()]
    if subs:
        return subs
    # Derive from URL like https://www.reddit.com/r/LocalLLaMA/...
    parts = [p for p in source.url.split("/") if p]
    if "r" in parts:
        idx = parts.index("r")
        if idx + 1 < len(parts):
            return [parts[idx + 1]]
    return []


def _entry_from_post(post: dict, sub: str) -> CrawledEntry | None:
    if post.get("stickied") or post.get("over_18"):
        return None
    title = (post.get("title") or "").strip()
    permalink = (post.get("permalink") or "").strip()
    if not title or not permalink:
        return None
    thread_url = f"https://www.reddit.com{permalink}"
    link = (post.get("url_overridden_by_dest") or post.get("url") or "").strip()
    is_self = bool(post.get("is_self")) or not link or "reddit.com" in link or link.startswith("/")
    score = int(post.get("score") or 0)
    comments = int(post.get("num_comments") or 0)
    body = clean_html_to_excerpt(post.get("selftext") or "", max_chars=480)
    excerpt = body or f"Reddit r/{sub} discussion ({score} upvotes, {comments} comments)."
    flair = (post.get("link_flair_text") or "").strip()
    return CrawledEntry(
        external_id=f"reddit:{post.get('id') or permalink}",
        url=thread_url if is_self else link,
        discussion_url=thread_url,
        title=title[:500],
        excerpt=excerpt[:560],
        author=post.get("author"),
        published_at=parse_datetime_utc(post.get("created_utc")),
        language="en",
        tags=["reddit", f"r/{sub}", *([flair] if flair else [])][:8],
        raw_metrics={
            "points": score,
            "num_comments": comments,
            "upvote_ratio": post.get("upvote_ratio"),
            "subreddit": sub,
            "platform": "Reddit",
        },
    )


async def fetch_reddit(source: Source) -> CrawlResult:
    """Top daily posts from subreddits via Reddit's public JSON listing, falling back to the RSS listing.

    Reddit blocks many datacenter / shared IPs (HTTP 403/429). Configure CRAWLER_PROXY if that happens.
    """
    cfg = source.config_json or {}
    subs = _subreddits(source, cfg)
    if not subs:
        return CrawlResult(status="error", error="Reddit source needs config_json.subreddits or an /r/<name> URL")
    period = str(cfg.get("period", "day"))
    max_items = int(cfg.get("max_items", 12))
    min_score = int(cfg.get("min_score", 50))
    ai_filter = bool(cfg.get("ai_filter_only", False))

    entries: dict[str, CrawledEntry] = {}
    errors: list[str] = []

    async with build_http_client({"Accept": "application/json"}) as client:
        for sub in subs:
            json_url = f"https://www.reddit.com/r/{sub}/top.json?t={period}&limit=50&raw_json=1"
            try:
                resp = await safe_http_get(client, json_url)
                if resp.status_code < 400:
                    children = ((resp.json() or {}).get("data") or {}).get("children") or []
                    for child in children:
                        post = child.get("data") or {}
                        if int(post.get("score") or 0) < min_score:
                            continue
                        if ai_filter and not is_ai_relevant(post.get("title") or "", post.get("selftext") or ""):
                            continue
                        entry = _entry_from_post(post, sub)
                        if entry and entry.external_id not in entries:
                            entries[entry.external_id] = entry
                    continue
                errors.append(f"r/{sub} JSON: HTTP {resp.status_code}")
            except Exception as exc:
                errors.append(f"r/{sub} JSON: {format_crawler_error(exc)}")

            # Fallback: RSS listing carries no score, so it is trusted for "top" ordering only
            rss_url = f"https://www.reddit.com/r/{sub}/top/.rss?t={period}"
            try:
                resp = await safe_http_get(client, rss_url)
                if resp.status_code >= 400:
                    errors.append(f"r/{sub} RSS: HTTP {resp.status_code}")
                    continue
                parsed = feedparser.parse(resp.text)
                for raw in parsed.entries[:max_items]:
                    title = (raw.get("title") or "").strip()
                    link = (raw.get("link") or "").strip()
                    if not title or not link:
                        continue
                    if ai_filter and not is_ai_relevant(title):
                        continue
                    eid = f"reddit:{raw.get('id') or link}"
                    if eid in entries:
                        continue
                    entries[eid] = CrawledEntry(
                        external_id=eid[:512],
                        url=link,
                        discussion_url=link,
                        title=title[:500],
                        excerpt=clean_html_to_excerpt(raw.get("summary") or "", max_chars=480),
                        author=raw.get("author"),
                        published_at=parse_datetime_utc(raw.get("published_parsed") or raw.get("updated_parsed")),
                        language="en",
                        tags=["reddit", f"r/{sub}"],
                        raw_metrics={"subreddit": sub, "platform": "Reddit", "via": "rss"},
                    )
            except Exception as exc:
                errors.append(f"r/{sub} RSS: {format_crawler_error(exc)}")

        if not entries and errors:
            return CrawlResult(status="error", error="Reddit: " + "; ".join(errors[:2]))

        ranked = sorted(entries.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
        top_entries = ranked[:max_items]

        # Enrich top JSON-fetched threads with substantive community comments (gracefully skipping errors)
        for entry in top_entries[: min(5, len(top_entries))]:
            if entry.raw_metrics.get("via") == "rss":
                continue
            if int(entry.raw_metrics.get("num_comments") or 0) < 5:
                continue
            thread_url = (entry.discussion_url or "").strip()
            if not thread_url:
                continue
            comments_url = f"{thread_url.rstrip('/')}.json?sort=top&limit=8&raw_json=1"
            try:
                cresp = await safe_http_get(client, comments_url)
                if cresp.status_code == 200:
                    top_comments = _extract_reddit_top_comments(cresp.json(), max_comments=3)
                    if top_comments:
                        entry.raw_metrics["top_comments"] = top_comments
            except Exception:
                continue

    return CrawlResult(status="ok", entries=top_entries)
