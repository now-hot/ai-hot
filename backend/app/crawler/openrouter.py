from __future__ import annotations

from datetime import timedelta
from typing import Any

from app.crawler.base import CrawledEntry, CrawlResult, build_http_client, format_crawler_error, parse_datetime_utc
from app.crawler.security import safe_http_get
from app.database import utc_now
from app.models import Source
from app.pipeline.extractor import clean_html_to_excerpt

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"


def _parse_price_per_m(raw_value: Any) -> float | None:
    """Convert OpenRouter per-token USD string/number into USD per 1M tokens."""
    if raw_value is None or raw_value == "":
        return None
    try:
        per_token = float(raw_value)
    except (TypeError, ValueError):
        return None
    if per_token < 0:
        return None
    return round(per_token * 1_000_000, 4)


def _format_price(price_per_m: float) -> str:
    if price_per_m == 0:
        return "$0/1M"
    if price_per_m >= 1:
        formatted = f"{price_per_m:.2f}".rstrip("0").rstrip(".")
    else:
        formatted = f"{price_per_m:.4f}".rstrip("0").rstrip(".")
    return f"${formatted}/1M"


def _format_context_length(context_length: int | None) -> str:
    if not context_length or context_length <= 0:
        return ""
    if context_length >= 1_000_000:
        val = context_length / 1_000_000
        label = f"{val:.1f}".rstrip("0").rstrip(".")
        return f"{label}M"
    if context_length >= 1_000:
        val = context_length / 1_000
        label = f"{val:.1f}".rstrip("0").rstrip(".")
        return f"{label}K"
    return str(context_length)


def _parse_created_ts(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    return ts


async def fetch_openrouter_models(source: Source) -> CrawlResult:
    """Fetch newly listed AI models and token pricing from OpenRouter's public catalog API."""
    cfg = source.config_json or {}
    lookback_days = max(1, int(cfg.get("lookback_days", 14)))
    max_items = max(1, int(cfg.get("max_items", 20)))
    target_url = (source.url or OPENROUTER_MODELS_URL).strip() or OPENROUTER_MODELS_URL

    try:
        async with build_http_client({"Accept": "application/json"}) as client:
            resp = await safe_http_get(client, target_url)
    except Exception as exc:
        return CrawlResult(status="error", error=f"OpenRouter HTTP error: {format_crawler_error(exc)}")

    if resp.status_code >= 400:
        return CrawlResult(status="error", error=f"OpenRouter HTTP {resp.status_code}")

    try:
        payload = resp.json()
    except Exception:
        return CrawlResult(status="error", error="OpenRouter returned non-JSON payload")

    models = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return CrawlResult(status="error", error="Unexpected OpenRouter models payload")

    cutoff_ts = (utc_now() - timedelta(days=lookback_days)).timestamp()

    recent_models: list[tuple[float, dict[str, Any]]] = []
    seen_ids: set[str] = set()
    for item in models:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id or model_id in seen_ids:
            continue
        created_ts = _parse_created_ts(item.get("created"))
        if created_ts is None or created_ts < cutoff_ts:
            continue
        seen_ids.add(model_id)
        recent_models.append((created_ts, item))

    recent_models.sort(key=lambda pair: pair[0], reverse=True)

    entries: list[CrawledEntry] = []
    for created_ts, item in recent_models[:max_items]:
        model_id = str(item.get("id") or "").strip()
        name = str(item.get("name") or model_id).strip()
        provider = model_id.split("/", 1)[0] if "/" in model_id else None

        raw_ctx = item.get("context_length")
        try:
            context_length = int(raw_ctx) if raw_ctx is not None else None
        except (TypeError, ValueError):
            context_length = None

        pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
        prompt_price_per_m = _parse_price_per_m(pricing.get("prompt"))
        completion_price_per_m = _parse_price_per_m(pricing.get("completion"))

        meta_parts: list[str] = []
        ctx_label = _format_context_length(context_length)
        if ctx_label:
            meta_parts.append(f"上下文 {ctx_label}")
        if prompt_price_per_m is not None and completion_price_per_m is not None:
            if prompt_price_per_m == 0 and completion_price_per_m == 0:
                meta_parts.append("定价：免费 ($0/1M)")
            else:
                meta_parts.append(
                    f"定价：输入 {_format_price(prompt_price_per_m)} · 输出 {_format_price(completion_price_per_m)}"
                )
        elif prompt_price_per_m is not None:
            meta_parts.append(f"输入 {_format_price(prompt_price_per_m)}")

        meta_prefix = " | ".join(meta_parts)
        desc = clean_html_to_excerpt(str(item.get("description") or ""), max_chars=420)
        if meta_prefix and desc:
            excerpt = f"{meta_prefix}。{desc}"
        elif meta_prefix:
            excerpt = f"{meta_prefix}。"
        else:
            excerpt = desc or f"OpenRouter 新上线模型 {model_id}。"
        if len(excerpt) > 560:
            excerpt = excerpt[:559].rstrip() + "…"

        tags = ["openrouter", "model_release"]
        if provider:
            tags.append(provider)

        entries.append(
            CrawledEntry(
                external_id=f"openrouter:{model_id}"[:512],
                url=f"https://openrouter.ai/{model_id}",
                title=f"OpenRouter 上线新模型：{name}"[:500],
                excerpt=excerpt[:560],
                author=provider,
                published_at=parse_datetime_utc(created_ts),
                language="zh",
                tags=tags[:8],
                raw_metrics={
                    "platform": "OpenRouter",
                    "model_id": model_id,
                    "context_length": context_length,
                    "prompt_price_per_m": prompt_price_per_m,
                    "completion_price_per_m": completion_price_per_m,
                },
            )
        )

    return CrawlResult(status="ok", entries=entries)
