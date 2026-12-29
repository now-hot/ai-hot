from __future__ import annotations

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt


async def fetch_lobsters_ai(source: Source) -> CrawlResult:
    """Fetch high-signal technical AI/ML opinion & discussion posts from Lobste.rs JSON feeds."""
    cfg = source.config_json or {}
    tag_urls = cfg.get("tag_urls") or [source.url, "https://lobste.rs/t/ml.json"]
    max_items = int(cfg.get("max_items", 15))

    seen: dict[str, dict] = {}
    errors: list[str] = []

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            for tag_url in tag_urls:
                try:
                    resp = await safe_http_get(client, tag_url)
                    if resp.status_code >= 400:
                        errors.append(f"{tag_url}: HTTP {resp.status_code}")
                        continue
                    data = resp.json()
                    if isinstance(data, list):
                        for story in data:
                            sid = str(story.get("short_id") or story.get("comments_url") or "")
                            if sid and sid not in seen:
                                seen[sid] = story
                except Exception as exc:
                    errors.append(f"{tag_url}: {format_crawler_error(exc)}")
    except Exception as exc:
        return CrawlResult(status="error", error=f"Lobste.rs HTTP error: {format_crawler_error(exc)}")

    if not seen and errors:
        return CrawlResult(status="error", error="; ".join(errors[:2]))

    stories = sorted(seen.values(), key=lambda s: int(s.get("score") or 0), reverse=True)[:max_items]
    entries: list[CrawledEntry] = []

    for st in stories:
        title = (st.get("title") or "").strip()
        comments_url = (st.get("comments_url") or "").strip()
        story_url = (st.get("url") or "").strip() or comments_url
        if not title or not story_url:
            continue

        score = int(st.get("score") or 0)
        comments = int(st.get("comment_count") or 0)
        desc = clean_html_to_excerpt(st.get("description_plain") or st.get("description") or "", max_chars=420)
        tags = [str(t) for t in (st.get("tags") or []) if isinstance(t, str)][:6]
        author_obj = st.get("submitter_user")
        author = author_obj.get("username") if isinstance(author_obj, dict) else (str(author_obj) if author_obj else None)

        excerpt = desc or f"Lobste.rs 极客社区讨论（{score} 赞 · {comments} 条评论 · 标签: {', '.join(tags)}）。"

        entries.append(
            CrawledEntry(
                external_id=f"lobsters:{st.get('short_id') or story_url}",
                url=story_url,
                discussion_url=comments_url or None,
                title=title[:500],
                excerpt=excerpt[:560],
                author=author,
                published_at=parse_datetime_utc(st.get("created_at")),
                language="en",
                tags=["lobsters", *tags][:8],
                raw_metrics={
                    "points": score,
                    "num_comments": comments,
                    "discussion_url": comments_url,
                    "platform": "Lobste.rs",
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)
