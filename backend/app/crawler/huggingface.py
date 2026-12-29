from __future__ import annotations

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt


async def fetch_huggingface_models(source: Source) -> CrawlResult:
    cfg = source.config_json or {}
    limit = int(cfg.get("limit", 12))

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            resp = await safe_http_get(client, source.url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"HF Models HTTP error: {format_crawler_error(exc)}")

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"HF Models HTTP {resp.status_code}")

    data = resp.json()
    if not isinstance(data, list):
        return CrawlResult(status="error", error="Unexpected HF models response")

    entries: list[CrawledEntry] = []
    for item in data[:limit]:
        model_id = (item.get("id") or item.get("modelId") or "").strip()
        if not model_id:
            continue
        likes = int(item.get("likes") or 0)
        downloads = int(item.get("downloads") or 0)
        pipeline_tag = item.get("pipeline_tag") or "model"
        tags = [t for t in (item.get("tags") or []) if isinstance(t, str) and not t.startswith("region:")][:6]

        url = f"https://huggingface.co/{model_id}"
        title = f"Hugging Face Trending Model: {model_id}"
        excerpt = (
            f"Open model {model_id} (task: {pipeline_tag}) trending on Hugging Face Hub "
            f"with {likes} likes and {downloads:,} downloads."
        )
        if tags:
            excerpt += f" Tags: {', '.join(tags[:5])}."

        entries.append(
            CrawledEntry(
                external_id=f"hf-model:{model_id}",
                url=url,
                title=title[:500],
                excerpt=excerpt[:560],
                author=model_id.split("/")[0] if "/" in model_id else None,
                published_at=parse_datetime_utc(item.get("createdAt") or item.get("lastModified")),
                language="en",
                tags=tags,
                raw_metrics={
                    "model_id": model_id,
                    "likes": likes,
                    "downloads": downloads,
                    "pipeline_tag": pipeline_tag,
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)


async def fetch_huggingface_papers(source: Source) -> CrawlResult:
    cfg = source.config_json or {}
    limit = int(cfg.get("limit", 12))

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            resp = await safe_http_get(client, source.url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"HF Papers HTTP error: {format_crawler_error(exc)}")

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"HF Papers HTTP {resp.status_code}")

    data = resp.json()
    if not isinstance(data, list):
        return CrawlResult(status="error", error="Unexpected HF daily papers response")

    entries: list[CrawledEntry] = []
    for row in data[:limit]:
        paper = row.get("paper") or {}
        paper_id = (paper.get("id") or "").strip()
        title = (paper.get("title") or row.get("title") or "").strip()
        if not paper_id or not title:
            continue

        summary = paper.get("summary") or row.get("summary") or ""
        upvotes = int(paper.get("upvotes") or 0)
        authors = [a.get("name", "") for a in (paper.get("authors") or []) if isinstance(a, dict) and a.get("name")]
        url = f"https://huggingface.co/papers/{paper_id}"

        entries.append(
            CrawledEntry(
                external_id=f"hf-paper:{paper_id}",
                url=url,
                title=title[:500],
                excerpt=clean_html_to_excerpt(summary, max_chars=560),
                author=", ".join(authors[:3]) or None,
                published_at=parse_datetime_utc(row.get("publishedAt") or paper.get("publishedAt")),
                language="en",
                tags=["paper", "hf-daily-papers"],
                raw_metrics={
                    "arxiv_id": paper_id,
                    "upvotes": upvotes,
                    "arxiv_url": f"https://arxiv.org/abs/{paper_id}",
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)
