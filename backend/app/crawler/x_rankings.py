from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from bs4 import BeautifulSoup, Tag

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant

TOPICS = "https://xbangdan.com/words/"
POSTS = "https://xbangdan.com/posts/"
GLOBAL_POSTS = "https://xpaiming.com/tweets"
BOARDS = {
    "xbangdan-topics": TOPICS,
    "xbangdan-posts": POSTS,
    "xpaiming-posts": GLOBAL_POSTS,
}
_STATUS = re.compile(r"https://(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/([0-9]{17,19})/?(?:[?#].*)?")
_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*([万亿]?)")
_LINK_OR_HANDLE = re.compile(r"https?://\S+|(?<![a-z0-9_])@[a-z0-9_]{1,15}(?![a-z0-9_])", re.I)


def x_subject(text: str) -> str:
    # A t.co link, a .ai domain or a mention of @grok alone is not evidence of an AI discussion.
    return " ".join(_LINK_OR_HANDLE.sub(" ", text).split())

def _text(row: Tag, selector: str) -> str:
    node = row.select_one(selector)
    return " ".join(node.stripped_strings) if node else ""


def _count(text: str) -> int | None:
    match = _NUMBER.match(text.strip().replace(",", ""))
    if not match:
        return None
    return round(float(match[1]) * {"": 1, "万": 10_000, "亿": 100_000_000}[match[2]])


def _topic(row: Tag) -> CrawledEntry | None:
    title = _text(row, ".hwe-t")[:100]
    if not title:
        return None
    summary = _text(row, ".hwe-s")[:480]
    meta = _text(row, ".hwe-m").split("·")
    sample = row.select_one("a.hwe-sam[href]")
    status = _STATUS.fullmatch(sample["href"]) if sample else None
    now = utc_now()
    first = re.search(r"(\d{2}-\d{2} \d{2}:\d{2})", _text(row, ".hwe-trail"))
    if not first:
        return None
    # The board uses Beijing local time without a year, including on Jan 1.
    local = now.astimezone(timezone(timedelta(hours=8)))
    year = local.year - int(first[1][:5] > local.strftime("%m-%d"))
    try:
        published = datetime.strptime(f"{year}-{first[1]} +0800", "%Y-%m-%d %H:%M %z").astimezone(timezone.utc)
    except ValueError:
        return None
    if published > now + timedelta(minutes=5):
        return None
    return CrawledEntry(
        external_id=f"xbangdan:topic:{title}",
        # A rank fragment such as #hw-1 identifies a different story on every refresh.
        url=TOPICS + "?" + urlencode({"q": title}),
        discussion_url=f"https://x.com/i/status/{status[2]}" if status else None,
        title=title,
        excerpt=summary,
        language="zh",
        published_at=published,
        tags=["X", "热门话题", *str(row.get("data-hwk", "")).split()[:5]],
        raw_metrics={
            "platform": "X",
            "impressions": _count(_text(row, ".hwe-r b")),
            "post_count": _count(meta[1]) if len(meta) > 1 else None,
            "participants": _count(meta[2]) if len(meta) > 2 else None,
        },
    )


def _post(row: Tag, global_board: bool) -> CrawledEntry | None:
    link = row if global_board else row.select_one("a.prow-link[href]")
    status = _STATUS.fullmatch(link["href"]) if link else None
    text = _text(row, ".t" if global_board else ".prow-link")
    if not status or not text:
        return None
    handle, post_id = status.groups()
    # X Snowflake IDs encode the original timestamp, independent of board refreshes.
    timestamp = ((int(post_id) >> 22) + 1288834974657) / 1000
    published = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    if published > utc_now() + timedelta(minutes=5):
        return None
    metrics = {"platform": "X"}
    if global_board:
        metrics["impressions"] = _count(_text(row, ".imp"))
        for field in _text(row, ".m").split("·"):
            label, _, value = field.strip().partition(" ")
            if label == "赞":
                metrics["points"] = _count(value)
            elif label == "曝光/时":
                metrics["impressions_per_hour"] = _count(value)
    else:
        metrics["points"] = _count(_text(row, ".prow-lk"))
        label = _text(row, ".prow-stat i")
        if label in ("曝光/时", "曝光"):
            key = "impressions_per_hour" if label == "曝光/时" else "impressions"
            metrics[key] = _count(_text(row, ".prow-stat b"))
    return CrawledEntry(
        external_id=f"x:{post_id}",
        url=f"https://x.com/i/status/{post_id}",
        title=text[:500],
        author=handle if handle != "i" else None,
        published_at=published,
        tags=["X", "热门推文"],
        raw_metrics={k: v for k, v in metrics.items() if v is not None},
    )


async def fetch_x_rankings(source: Source) -> CrawlResult:
    # Only public rendered rankings, never the sites' private JSON or API paths.
    selector = {
        TOPICS: "details.hwe-row",
        POSTS: "article.prow-card",
        GLOBAL_POSTS: "a.hot-row.tweet-link[href]",
    }.get(source.url)
    if not selector:
        return CrawlResult(status="error", error="Unsupported X ranking page")
    headers = {"Accept": "text/html,application/xhtml+xml"}
    if source.etag:
        headers["If-None-Match"] = source.etag
    if source.last_modified:
        headers["If-Modified-Since"] = source.last_modified
    try:
        async with build_http_client(headers) as client:
            resp = await safe_http_get(client, source.url, max_redirects=0, max_retries=0)
        if resp.status_code == 304:
            return CrawlResult(status="not_modified", etag=resp.headers.get("etag") or source.etag,
                               last_modified=resp.headers.get("last-modified") or source.last_modified)
        if resp.status_code in (401, 403, 429) or resp.headers.get("cf-mitigated") == "challenge":
            return CrawlResult(status="error", error=f"X ranking: access restricted (HTTP {resp.status_code})")
        if resp.status_code != 200:
            return CrawlResult(status="error", error=f"X ranking: HTTP {resp.status_code}")
        rows = BeautifulSoup(resp.text, "html.parser").select(selector)
        cfg = source.config_json or {}
        entries: dict[str, CrawledEntry] = {}
        parsed = 0
        for row in rows:
            topic = source.url == TOPICS
            entry = _topic(row) if topic else _post(row, source.url == GLOBAL_POSTS)
            if not entry:
                continue
            parsed += 1
            if cfg.get("ai_filter_only", True) and not (
                (topic and row.get("data-c") == "ai")
                or is_ai_relevant(x_subject(f"{entry.title} {entry.excerpt}"), title_only=True)
            ):
                continue
            # A post can appear in both the hourly velocity and 24h exposure lists.
            if entry.url in entries:
                entries[entry.url].raw_metrics.update(entry.raw_metrics)
            else:
                entries[entry.url] = entry
        if not parsed:
            return CrawlResult(status="error", error="X ranking: no recognizable rows in public HTML")
        limit = max(1, min(int(cfg.get("max_items", 20)), 100))
        return CrawlResult(
            status="ok", entries=list(entries.values())[:limit],
            etag=resp.headers.get("etag"), last_modified=resp.headers.get("last-modified"),
        )
    except Exception as exc:
        return CrawlResult(status="error", error=f"X ranking: {format_crawler_error(exc)}")
