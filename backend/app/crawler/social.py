from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import quote, urlsplit

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

# Unauthenticated Bluesky AppView hosts: searchPosts is only open on api.bsky.app,
# author feeds work on the cached public.api.bsky.app host.
BSKY_SEARCH_HOST = "https://api.bsky.app"
BSKY_PUBLIC_HOST = "https://public.api.bsky.app"

_PRACTICAL_RE = re.compile(
    r"\b(i\s+(?:tried|tested|used|switched|built|ran)|in\s+practice|my\s+experience|"
    r"production|workflow|daily\s+driver|hands-?on|we\s+(?:use|run|deployed|migrated)|"
    r"tested\s+this|benchmarked)\b|实测|亲测|试用|体验|踩坑|部署了",
    re.I,
)
_CRITICAL_RE = re.compile(
    r"\b(however|actually|caveat|problem|risk|hype|misleading|doubt|concern|"
    r"privacy|lock-?in|monopoly|ban|overrated|limitation|skeptic|broken|worse|"
    r"regulatory|overhyped|regression|disappoint\w*)\b|质疑|问题|风险|吐槽|拉胯|缺点|局限",
    re.I,
)
_ANALYTICAL_RE = re.compile(
    r"\b(because|therefore|compared|trade-?off|architecture|cost|price|pricing|"
    r"latency|vram|self-?host|token|throughput|benchmark|scale|hardware|gpu|"
    r"memory|quantiz\w*|eval|accuracy|inference|open-?weight|context|reasoning)\b|"
    r"因为|所以|对比|架构|成本|价格|延迟|推理|开源|生态|分析",
    re.I,
)


def _classify_bsky_stance(text: str) -> str:
    if _PRACTICAL_RE.search(text):
        return "一线实测"
    if _CRITICAL_RE.search(text):
        return "批判质疑"
    if _ANALYTICAL_RE.search(text):
        return "理性分析"
    return "社区观点"


def _extract_bsky_top_comments(payload: object, max_comments: int = 3) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    thread = payload.get("thread")
    if not isinstance(thread, dict):
        return []
    replies = thread.get("replies")
    if not isinstance(replies, list):
        return []

    candidates: list[dict] = []
    seen_texts: set[str] = set()
    for node in replies:
        if not isinstance(node, dict):
            continue
        post = node.get("post")
        if not isinstance(post, dict):
            continue
        record = post.get("record") or {}
        text = clean_html_to_excerpt(record.get("text") or "", max_chars=480)
        if len(text) < 25:
            continue
        author_obj = post.get("author") or {}
        author = str(author_obj.get("displayName") or author_obj.get("handle") or "").strip()
        if not author:
            continue
        dedup_key = f"{author}:{text[:40]}"
        if dedup_key in seen_texts:
            continue
        seen_texts.add(dedup_key)
        likes = int(post.get("likeCount") or 0)
        reply_count = int(post.get("replyCount") or 0)
        langs = record.get("langs") or []
        item: dict = {
            "author": author,
            "text": text,
            "stance": _classify_bsky_stance(text),
            "replies": reply_count,
            "likes": likes,
            "platform": "Bluesky",
        }
        if any(str(l).startswith("zh") for l in langs):
            item["text_zh"] = text
        candidates.append(item)

    candidates.sort(key=lambda item: (item["likes"], item["replies"], len(item["text"])), reverse=True)
    return candidates[:max_comments]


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
    uri_by_id: dict[str, str] = {}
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
                        uri_by_id[entry.external_id] = str(post.get("uri") or "").strip()
            except Exception as exc:
                errors.append(f"search '{q}': {format_crawler_error(exc)}")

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
                    post = row.get("post") or {}
                    entry = _bsky_entry(post, ai_filter=True, min_likes=actor_min_likes)
                    if entry and entry.external_id not in collected:
                        collected[entry.external_id] = entry
                        uri_by_id[entry.external_id] = str(post.get("uri") or "").strip()
            except Exception as exc:
                errors.append(f"actor {actor}: {format_crawler_error(exc)}")

        if not collected and errors:
            return CrawlResult(status="error", error="Bluesky: " + "; ".join(errors[:2]))

        ranked = sorted(collected.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
        top_entries = ranked[:max_items]

        # Enrich top threads with high-like community replies
        for entry in top_entries[: min(5, len(top_entries))]:
            if int(entry.raw_metrics.get("num_comments") or 0) < 2:
                continue
            uri = uri_by_id.get(entry.external_id) or (entry.external_id or "").removeprefix("bsky:")
            if not uri:
                continue
            thread_url = f"{BSKY_PUBLIC_HOST}/xrpc/app.bsky.feed.getPostThread?uri={quote(uri)}&depth=1"
            try:
                tresp = await safe_http_get(client, thread_url)
                if tresp.status_code == 200:
                    top_comments = _extract_bsky_top_comments(tresp.json(), max_comments=3)
                    if top_comments:
                        entry.raw_metrics["top_comments"] = top_comments
            except Exception:
                continue

    return CrawlResult(status="ok", entries=top_entries)


def _mastodon_entry(status: dict, *, min_engagement: int, ai_filter: bool) -> CrawledEntry | None:
    if (status.get("reblog") or status.get("sensitive") or status.get("in_reply_to_id")
            or (status.get("account") or {}).get("bot")):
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
                errors.append(f"{url}: {format_crawler_error(exc)}")

    if not collected and errors:
        return CrawlResult(status="error", error="Mastodon: " + "; ".join(errors[:2]))

    ranked = sorted(collected.values(), key=lambda e: int(e.raw_metrics.get("points") or 0), reverse=True)
    return CrawlResult(status="ok", entries=ranked[:max_items])
