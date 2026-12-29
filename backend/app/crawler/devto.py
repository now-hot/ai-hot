from __future__ import annotations

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt


async def fetch_devto_ai(source: Source) -> CrawlResult:
    """Fetch hands-on developer AI posts and engineering writeups via Dev.to Forem API."""
    cfg = source.config_json or {}
    tags_to_query = cfg.get("tags") or ["ai", "llm"]
    max_items = int(cfg.get("max_items", 12))
    top_days = int(cfg.get("top_days", 3))

    seen: dict[int, dict] = {}
    errors: list[str] = []

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            for tag in tags_to_query:
                api_url = f"https://dev.to/api/articles?tag={tag}&top={top_days}&per_page={max_items}"
                try:
                    resp = await safe_http_get(client, api_url)
                    if resp.status_code >= 400:
                        errors.append(f"tag={tag}: HTTP {resp.status_code}")
                        continue
                    data = resp.json()
                    if isinstance(data, list):
                        for art in data:
                            aid = art.get("id")
                            if isinstance(aid, int) and aid not in seen:
                                seen[aid] = art
                except Exception as exc:
                    errors.append(f"tag={tag}: {format_crawler_error(exc)}")
    except Exception as exc:
        return CrawlResult(status="error", error=f"Dev.to HTTP error: {format_crawler_error(exc)}")

    if not seen and errors:
        return CrawlResult(status="error", error="; ".join(errors[:2]))

    ranked = sorted(
        seen.values(),
        key=lambda a: int(a.get("positive_reactions_count") or 0) + int(a.get("comments_count") or 0) * 2,
        reverse=True,
    )[:max_items]

    entries: list[CrawledEntry] = []
    for art in ranked:
        title = (art.get("title") or "").strip()
        url = (art.get("url") or "").strip()
        if not title or not url:
            continue

        reactions = int(art.get("positive_reactions_count") or 0)
        comments = int(art.get("comments_count") or 0)
        read_mins = int(art.get("reading_time_minutes") or 0)
        user_obj = art.get("user") or {}
        author = user_obj.get("name") or user_obj.get("username")
        tag_list = [str(t) for t in (art.get("tag_list") or []) if isinstance(t, str)][:6]
        desc = clean_html_to_excerpt(art.get("description") or "", max_chars=480)
        if not desc:
            desc = f"Dev.to 开发者实战帖（{reactions} 赞 · {comments} 评论 · 约 {read_mins} 分钟阅读）。"

        entries.append(
            CrawledEntry(
                external_id=f"devto:{art.get('id')}",
                url=url,
                discussion_url=f"{url}#comments",
                title=title[:500],
                excerpt=desc[:560],
                author=author,
                published_at=parse_datetime_utc(art.get("published_at") or art.get("created_at")),
                language="en",
                tags=["devto", *tag_list][:8],
                raw_metrics={
                    "points": reactions,
                    "num_comments": comments,
                    "reading_time_minutes": read_mins,
                    "platform": "Dev.to",
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)
