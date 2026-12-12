from __future__ import annotations

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

V2EX_API = "https://www.v2ex.com/api"
# Juejin "人工智能" category id (stable public taxonomy id)
JUEJIN_AI_CATEGORY_ID = "6809637773935378440"


async def fetch_v2ex(source: Source) -> CrawlResult:
    """V2EX topics: AI-specific nodes (kept as-is) plus the site-wide hot list (title-filtered for AI)."""
    cfg = source.config_json or {}
    nodes = [n for n in (cfg.get("nodes") or ["openai", "claude", "deepseek"]) if str(n).strip()]
    include_hot = bool(cfg.get("include_hot", True))
    max_items = int(cfg.get("max_items", 15))
    min_replies = int(cfg.get("min_replies", 3))

    topics: dict[int, tuple[dict, bool]] = {}  # id -> (topic, needs_ai_filter)
    errors: list[str] = []

    async with build_http_client({"Accept": "application/json"}) as client:
        targets: list[tuple[str, bool]] = [
            (f"{V2EX_API}/topics/show.json?node_name={node}", False) for node in nodes
        ]
        if include_hot:
            targets.append((f"{V2EX_API}/topics/hot.json", True))
        for url, needs_filter in targets:
            try:
                resp = await safe_http_get(client, url)
                if resp.status_code >= 400:
                    errors.append(f"{url}: HTTP {resp.status_code}")
                    continue
                data = resp.json()
                if not isinstance(data, list):
                    continue
                for t in data:
                    tid = t.get("id")
                    if isinstance(tid, int) and tid not in topics:
                        topics[tid] = (t, needs_filter)
            except Exception as exc:
                errors.append(f"{url}: {exc}")

    if not topics and errors:
        return CrawlResult(status="error", error="V2EX: " + "; ".join(errors[:2]))

    entries: list[CrawledEntry] = []
    for topic, needs_filter in topics.values():
        title = (topic.get("title") or "").strip()
        url = (topic.get("url") or "").strip()
        if not title or not url:
            continue
        if needs_filter and not is_ai_relevant(title, title_only=True):
            continue
        replies = int(topic.get("replies") or 0)
        if replies < min_replies:
            continue
        node = (topic.get("node") or {}).get("title") or (topic.get("node") or {}).get("name") or ""
        member = (topic.get("member") or {}).get("username")
        body = clean_html_to_excerpt(topic.get("content_rendered") or topic.get("content") or "", max_chars=480)
        excerpt = body or f"V2EX 「{node}」节点讨论（{replies} 条回复）。"
        entries.append(
            CrawledEntry(
                external_id=f"v2ex:{topic.get('id')}",
                url=url,
                discussion_url=url,
                title=title[:500],
                excerpt=excerpt[:560],
                author=member,
                published_at=parse_datetime_utc(topic.get("created")),
                language="zh",
                tags=["v2ex", node][:8] if node else ["v2ex"],
                raw_metrics={
                    "points": replies,
                    "num_comments": replies,
                    "node": node,
                    "platform": "V2EX",
                },
            )
        )

    entries.sort(key=lambda e: int(e.raw_metrics.get("num_comments") or 0), reverse=True)
    return CrawlResult(status="ok", entries=entries[:max_items])


async def fetch_juejin(source: Source) -> CrawlResult:
    """Juejin (掘金) hot article ranking for the AI category via the public content_api."""
    cfg = source.config_json or {}
    category_id = str(cfg.get("category_id") or JUEJIN_AI_CATEGORY_ID)
    max_items = int(cfg.get("max_items", 15))
    min_likes = int(cfg.get("min_likes", 0))
    url = f"https://api.juejin.cn/content_api/v1/content/article_rank?category_id={category_id}&type=hot"

    try:
        async with build_http_client({"Accept": "application/json", "Referer": "https://juejin.cn/"}) as client:
            resp = await safe_http_get(client, url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"Juejin HTTP error: {exc}")
    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"Juejin HTTP {resp.status_code}")

    try:
        payload = resp.json()
    except Exception:
        return CrawlResult(status="error", error="Juejin returned non-JSON payload")
    if not isinstance(payload, dict) or payload.get("err_no") not in (0, None):
        return CrawlResult(status="error", error=f"Juejin API error: {payload.get('err_msg') if isinstance(payload, dict) else payload}")

    entries: list[CrawledEntry] = []
    for row in payload.get("data") or []:
        content = row.get("content") or {}
        counter = row.get("content_counter") or {}
        author = row.get("author") or {}
        cid = str(content.get("content_id") or "").strip()
        title = (content.get("title") or "").strip()
        if not cid or not title:
            continue
        likes = int(counter.get("like") or 0)
        if likes < min_likes:
            continue
        views = int(counter.get("view") or 0)
        comments = int(counter.get("comment_count") or 0)
        collects = int(counter.get("collect") or 0)
        post_url = f"https://juejin.cn/post/{cid}"
        brief = clean_html_to_excerpt(content.get("brief") or "", max_chars=480)
        excerpt = brief or f"掘金 AI 热榜文章（{views} 阅读 · {likes} 赞 · {collects} 收藏 · {comments} 评论）。"
        # ctime/mtime are zeroed in the rank payload; the article is currently trending, so treat as fresh
        ctime = int(content.get("ctime") or 0)
        entries.append(
            CrawledEntry(
                external_id=f"juejin:{cid}",
                url=post_url,
                discussion_url=f"{post_url}#comment",
                title=title[:500],
                excerpt=excerpt[:560],
                author=author.get("name"),
                published_at=parse_datetime_utc(ctime if ctime > 0 else None),
                language="zh",
                tags=["juejin", "掘金"],
                raw_metrics={
                    "points": likes + collects,
                    "num_comments": comments,
                    "views": views,
                    "hot_rank": int(counter.get("hot_rank") or 0),
                    "platform": "掘金",
                },
            )
        )

    return CrawlResult(status="ok", entries=entries[:max_items])
