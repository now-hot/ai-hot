from __future__ import annotations

from datetime import timedelta
from urllib.parse import quote, urlsplit

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

# Unauthenticated Bluesky AppView hosts: searchPosts is only open on api.bsky.app,
# author feeds work on the cached public.api.bsky.app host.
BSKY_SEARCH_HOST = "https://api.bsky.app"
BSKY_PUBLIC_HOST = "https://public.api.bsky.app"


def _post_title(text: str, max_chars: int = 140) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if len(first) > max_chars:
        return first[: max_chars - 1].rstrip() + "…"
    return first


def _bsky_entry(post: dict, *, ai_filter: bool, min_likes: int) -> CrawledEntry | None:
    record = post.get("record") or {}
    text = (record.get("text") or "").strip()
    author = post.get("author") or {}
    handle = (author.get("handle") or "").strip()
    uri = (post.get("uri") or "").strip()
    if not text or not handle or not uri:
        return None
    if record.get("reply"):
        return None  # top-level posts only; replies lack context

    likes = int(post.get("likeCount") or 0)
    reposts = int(post.get("repostCount") or 0)
    replies = int(post.get("replyCount") or 0)
    quotes = int(post.get("quoteCount") or 0)
    if likes < min_likes:
        return None

    external = ((post.get("embed") or {}).get("external") or {}) if isinstance(post.get("embed"), dict) else {}
    ext_title = (external.get("title") or "").strip()
    ext_desc = (external.get("description") or "").strip()
    if ai_filter and not is_ai_relevant(text, f"{ext_title} {ext_desc}"):
        return None

    rkey = uri.rstrip("/").split("/")[-1]
    post_url = f"https://bsky.app/profile/{handle}/post/{rkey}"
    langs = record.get("langs") or []
    lang = "zh" if any(str(l).startswith("zh") for l in langs) else "en"
    excerpt = text
    if ext_title:
        excerpt = f"{text}\n\n🔗 {ext_title}: {ext_desc}".strip()

    return CrawledEntry(
        external_id=f"bsky:{uri}"[:512],
        url=post_url,
        discussion_url=post_url,
        title=_post_title(text),
        excerpt=clean_html_to_excerpt(excerpt, max_chars=560),
        author=author.get("displayName") or handle,
        published_at=parse_datetime_utc(record.get("createdAt") or post.get("indexedAt")),
        language=lang,
        tags=["bluesky", "social"],
        raw_metrics={
            "points": likes + reposts * 2 + quotes * 2,
            "num_comments": replies,
            "likes": likes,
            "reposts": reposts,
            "quotes": quotes,
            "author_handle": handle,
            "external_url": external.get("uri") or "",
            "platform": "Bluesky",
        },
    )


async def fetch_bluesky(source: Source) -> CrawlResult:
    """Popular AI posts from Bluesky via the public AppView (keyword search + watched author feeds)."""
    cfg = source.config_json or {}
    queries = [q for q in (cfg.get("queries") or ["LLM", "AI model"]) if str(q).strip()]
    actors = [a for a in (cfg.get("actors") or []) if str(a).strip()]
    max_items = int(cfg.get("max_items", 15))
    min_likes = int(cfg.get("min_likes", 20))
    actor_min_likes = int(cfg.get("actor_min_likes", 3))
    since = (utc_now() - timedelta(hours=int(cfg.get("lookback_hours", 48)))).strftime("%Y-%m-%dT%H:%M:%SZ")

    collected: dict[str, CrawledEntry] = {}
    errors: list[str] = []

    async with build_http_client({"Accept": "application/json"}) as client:
        for q in queries:
            url = (
                f"{BSKY_SEARCH_HOST}/xrpc/app.bsky.feed.searchPosts"
                f"?q={quote(str(q))}&sort=top&limit=50&since={since}"
            )
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code >= 400:
                    errors.append(f"search '{q}': HTTP {resp.status_code}")
                    continue
                for post in (resp.json() or {}).get("posts") or []:
                    entry = _bsky_entry(post, ai_filter=True, min_likes=min_likes)
                    if entry and entry.external_id not in collected:
                        collected[entry.external_id] = entry
            except Exception as exc:
                errors.append(f"search '{q}': {exc}")

        for actor in actors:
            url = f"{BSKY_PUBLIC_HOST}/xrpc/app.bsky.feed.getAuthorFeed?actor={quote(str(actor))}&limit=30&filter=posts_no_replies"
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code >= 400:
                    errors.append(f"actor {actor}: HTTP {resp.status_code}")
                    continue
                for row in (resp.json() or {}).get("feed") or []:
                    if row.get("reason"):  # skip reposts
                        continue
                    entry = _bsky_entry(row.get("post") or {}, ai_filter=True, min_likes=actor_min_likes)
                    if entry and entry.external_id not in collected:
                        collected[entry.external_id] = entry
            except Exception as exc:
                errors.append(f"actor {actor}: {exc}")

    if not collected and errors:
        return CrawlResult(status="error", error="Bluesky: " + "; ".join(errors[:2]))

    ranked = sorted(collected.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
    return CrawlResult(status="ok", entries=ranked[:max_items])


def _mastodon_entry(status: dict, *, min_engagement: int, ai_filter: bool) -> CrawledEntry | None:
    if status.get("reblog") or status.get("sensitive") or status.get("in_reply_to_id"):
        return None
    url = (status.get("url") or status.get("uri") or "").strip()
    text = clean_html_to_excerpt(status.get("content") or "", max_chars=560)
    if not url or not text:
        return None
    favs = int(status.get("favourites_count") or 0)
    boosts = int(status.get("reblogs_count") or 0)
    replies = int(status.get("replies_count") or 0)
    if favs + boosts < min_engagement:
        return None
    card = status.get("card") or {}
    card_title = (card.get("title") or "").strip() if isinstance(card, dict) else ""
    if ai_filter and not is_ai_relevant(text, card_title):
        return None

    account = status.get("account") or {}
    lang = (status.get("language") or "en").lower()
    tags = [str(t.get("name")) for t in (status.get("tags") or []) if isinstance(t, dict) and t.get("name")][:5]
    return CrawledEntry(
        external_id=f"mastodon:{url}"[:512],
        url=url,
        discussion_url=url,
        title=_post_title(text),
        excerpt=f"{text}\n\n🔗 {card_title}".strip() if card_title else text,
        author=account.get("display_name") or account.get("acct"),
        published_at=parse_datetime_utc(status.get("created_at")),
        language="zh" if lang.startswith("zh") else "en",
        tags=["mastodon", "social", *tags][:8],
        raw_metrics={
            "points": favs + boosts * 2,
            "num_comments": replies,
            "favourites": favs,
            "boosts": boosts,
            "author_handle": account.get("acct") or "",
            "external_url": card.get("url") if isinstance(card, dict) else "",
            "platform": "Mastodon",
        },
    )


async def fetch_mastodon(source: Source) -> CrawlResult:
    """AI posts from a Mastodon instance's public hashtag timelines plus its trending statuses."""
    cfg = source.config_json or {}
    parts = urlsplit(source.url)
    instance = (cfg.get("instance") or f"{parts.scheme or 'https'}://{parts.netloc}").rstrip("/")
    hashtags = [t for t in (cfg.get("tags") or ["LLM", "AI", "MachineLearning"]) if str(t).strip()]
    include_trends = bool(cfg.get("include_trends", True))
    max_items = int(cfg.get("max_items", 12))
    min_engagement = int(cfg.get("min_engagement", 3))
    trend_min_engagement = int(cfg.get("trend_min_engagement", 20))

    collected: dict[str, CrawledEntry] = {}
    errors: list[str] = []

    async with build_http_client({"Accept": "application/json"}) as client:
        targets: list[tuple[str, int]] = [
            (f"{instance}/api/v1/timelines/tag/{quote(str(tag))}?limit=40", min_engagement) for tag in hashtags
        ]
        if include_trends:
            targets.append((f"{instance}/api/v1/trends/statuses?limit=40", trend_min_engagement))
        for url, threshold in targets:
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code >= 400:
                    errors.append(f"{url}: HTTP {resp.status_code}")
                    continue
                data = resp.json()
                if not isinstance(data, list):
                    continue
                for status in data:
                    entry = _mastodon_entry(status, min_engagement=threshold, ai_filter=True)
                    if entry and entry.external_id not in collected:
                        collected[entry.external_id] = entry
            except Exception as exc:
                errors.append(f"{url}: {exc}")

    if not collected and errors:
        return CrawlResult(status="error", error="Mastodon: " + "; ".join(errors[:2]))

    ranked = sorted(collected.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
    return CrawlResult(status="ok", entries=ranked[:max_items])
