from __future__ import annotations

from datetime import timedelta
import re

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.classifier import is_ai_relevant
from app.pipeline.extractor import clean_html_to_excerpt

V2EX_API = "https://www.v2ex.com/api"
# Juejin "人工智能" category id (stable public taxonomy id)
JUEJIN_AI_CATEGORY_ID = "6809637773935378440"

_ZH_PRACTICAL_RE = re.compile(
    r"实测|亲测|试用|跑了一下|部署了|体验|踩坑|本地跑|生产环境|实际使用|我这边|刚测|测下来|"
    r"用了(?:几天|一周|一阵|下来)|日常在用|已经切到",
    re.I,
)
_ZH_CRITICAL_RE = re.compile(
    r"但是|不过|质疑|问题|风险|吹过头|营销|智商税|吐槽|不行|拉胯|太贵|缺点|局限|失望|难用|噱头|担忧|隐私|倒退|翻车",
    re.I,
)
_ZH_ANALYTICAL_RE = re.compile(
    r"因为|所以|对比|架构|成本|价格|延迟|显存|吞吐|推理|量化|开源|生态|本质|逻辑|性价比|权衡|分析|原理|核心在于",
    re.I,
)


def _classify_zh_stance(text: str) -> str:
    if _ZH_PRACTICAL_RE.search(text):
        return "一线实测"
    if _ZH_CRITICAL_RE.search(text):
        return "批判质疑"
    if _ZH_ANALYTICAL_RE.search(text):
        return "理性分析"
    return "社区观点"


def _extract_v2ex_top_comments(replies_payload: object, max_comments: int = 3) -> list[dict]:
    if not isinstance(replies_payload, list):
        return []
    candidates: list[dict] = []
    seen_texts: set[str] = set()
    for reply in replies_payload:
        if not isinstance(reply, dict):
            continue
        author = str(((reply.get("member") or {}).get("username")) or "").strip()
        text = clean_html_to_excerpt(
            reply.get("content_rendered") or reply.get("content") or "",
            max_chars=480,
        )
        if not author or len(text) < 20:
            continue
        dedup_key = text[:40]
        if dedup_key in seen_texts:
            continue
        seen_texts.add(dedup_key)
        likes = int(reply.get("thanks") or 0)
        candidates.append(
            {
                "author": author,
                "text": text,
                "text_zh": text,
                "stance": _classify_zh_stance(text),
                "replies": 0,
                "likes": likes,
                "platform": "V2EX",
            }
        )
    candidates.sort(key=lambda item: (item["likes"], min(len(item["text"]), 260)), reverse=True)
    return candidates[:max_comments]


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
                errors.append(f"{url}: {format_crawler_error(exc)}")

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
        top_entries = entries[:max_items]

        # Enrich top hot topics with substantive Chinese community replies
        for entry in top_entries[: min(5, len(top_entries))]:
            if int(entry.raw_metrics.get("num_comments") or 0) < 3:
                continue
            tid = (entry.external_id or "").removeprefix("v2ex:")
            if not tid.isdigit():
                continue
            replies_url = f"{V2EX_API}/replies/show.json?topic_id={tid}"
            try:
                rresp = await safe_http_get(client, replies_url)
                if rresp.status_code == 200:
                    top_comments = _extract_v2ex_top_comments(rresp.json(), max_comments=3)
                    if top_comments:
                        entry.raw_metrics["top_comments"] = top_comments
            except Exception:
                continue

    return CrawlResult(status="ok", entries=top_entries)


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
        return CrawlResult(status="error", error=f"Juejin HTTP error: {format_crawler_error(exc)}")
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
        # ctime/mtime are often zeroed in the hot-rank payload; avoid fabricating `now` (0s age)
        ctime = int(content.get("ctime") or 0)
        mtime = int(content.get("mtime") or 0)
        raw_ts = ctime if ctime > 0 else (mtime if mtime > 0 else 0)
        if raw_ts > 0:
            published_at = parse_datetime_utc(raw_ts)
            precision = "exact"
        else:
            published_at = utc_now() - timedelta(hours=18)
            precision = "undated_rank"
        entries.append(
            CrawledEntry(
                external_id=f"juejin:{cid}",
                url=post_url,
                discussion_url=f"{post_url}#comment",
                title=title[:500],
                excerpt=excerpt[:560],
                author=author.get("name"),
                published_at=published_at,
                language="zh",
                tags=["juejin", "掘金"],
                raw_metrics={
                    "points": likes + collects,
                    "num_comments": comments,
                    "views": views,
                    "hot_rank": int(counter.get("hot_rank") or 0),
                    "platform": "掘金",
                    "published_precision": precision,
                },
            )
        )

    return CrawlResult(status="ok", entries=entries[:max_items])
