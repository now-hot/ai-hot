from __future__ import annotations

import feedparser

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt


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
                errors.append(f"r/{sub} JSON: {exc}")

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
                errors.append(f"r/{sub} RSS: {exc}")

    if not entries and errors:
        return CrawlResult(status="error", error="Reddit: " + "; ".join(errors[:2]))

    ranked = sorted(entries.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
    return CrawlResult(status="ok", entries=ranked[:max_items])
