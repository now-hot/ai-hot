from __future__ import annotations

import asyncio
import logging
import re

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Event, RawItem
from app.pipeline.extractor import detect_language

logger = logging.getLogger("aihot.translator")

_TRANSLATE_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
_SEPARATOR = "\n<<<AIHOT_SEP>>>\n"
_SEP_SPLIT_RE = re.compile(r"\s*<<<\s*AIHOT_SEP\s*>>>\s*", re.I)
# Protect GitHub owner/repo identifiers and key AI brand/product terms from garbled machine translation
_PROTECTED_TOKEN_RE = re.compile(
    r"\b(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|Claude\s+Code|Claude\s+Desktop|Anthropic|OpenAI|DeepMind|"
    r"DeepSeek|Qwen|llama\.cpp|vLLM|SGLang|Ollama|Unsloth|LangGraph|LangChain|Cursor|Codex|Cline|OpenHands|MCP)\b"
)


def _protect_terms(text: str) -> tuple[str, list[tuple[str, str]]]:
    mapping: list[tuple[str, str]] = []

    def _sub(match: re.Match[str]) -> str:
        tok = match.group(0)
        # Skip numeric fractions like 12/17 or 24/7
        if re.fullmatch(r"\d+/\d+", tok):
            return tok
        placeholder = f"ZXTERM{len(mapping)}XZ"
        mapping.append((placeholder, tok))
        return placeholder

    return _PROTECTED_TOKEN_RE.sub(_sub, text), mapping


_CHUNK_MAX = 1400
_TEXT_MAX = 6000
_SHORT_BATCH_MAX = 400
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


def _split_for_translation(text: str) -> list[str]:
    """Split long text into <=_CHUNK_MAX pieces at paragraph, then sentence boundaries."""
    clean = (text or "").strip()[:_TEXT_MAX]
    if not clean:
        return []
    if len(clean) <= _CHUNK_MAX:
        return [clean]
    units: list[tuple[str, str]] = []
    for para in clean.split("\n"):
        sentences = [para] if len(para) <= _CHUNK_MAX else _SENT_SPLIT_RE.split(para)
        for s_idx, sent in enumerate(sentences):
            sep = "\n" if s_idx == 0 else " "
            while len(sent) > _CHUNK_MAX:
                units.append((sep, sent[:_CHUNK_MAX]))
                sent = sent[_CHUNK_MAX:]
                sep = ""
            units.append((sep, sent))
    chunks: list[str] = []
    cur = ""
    for sep, unit in units:
        cand = f"{cur}{sep}{unit}" if cur else unit
        if cur and len(cand) > _CHUNK_MAX:
            chunks.append(cur)
            cur = unit
        else:
            cur = cand
    if cur.strip():
        chunks.append(cur)
    return [c for c in chunks if c.strip()]


def _restore_terms(text: str, mapping: list[tuple[str, str]]) -> str:
    out = text
    for placeholder, original in mapping:
        out = re.sub(re.escape(placeholder), lambda _m, v=original: v, out, flags=re.I)
    return out


async def translate_texts_en_to_zh(
    texts: list[str],
    *,
    timeout_seconds: float = 12.0,
) -> list[str]:
    """Zero-API-key, best-effort batch English-to-Chinese translator using public Google Translate endpoint."""
    if not texts:
        return []

    results = list(texts)
    # Only translate non-empty strings that aren't already Chinese
    indices_to_translate = [
        i for i, t in enumerate(texts) if t and t.strip() and detect_language(t) != "zh"
    ]
    if not indices_to_translate:
        return results

    # Short texts are packed into separator batches; long texts are chunked and translated in full.
    long_indices = [i for i in indices_to_translate if len(texts[i].strip()) > _SHORT_BATCH_MAX]
    short_indices = [i for i in indices_to_translate if len(texts[i].strip()) <= _SHORT_BATCH_MAX]
    batches: list[list[int]] = []
    current_batch: list[int] = []
    current_len = 0
    for idx in short_indices:
        piece = texts[idx].strip()
        if current_batch and (current_len + len(piece) + len(_SEPARATOR) > 1550 or len(current_batch) >= 6):
            batches.append(current_batch)
            current_batch = []
            current_len = 0
        current_batch.append(idx)
        current_len += len(piece) + len(_SEPARATOR)
    if current_batch:
        batches.append(current_batch)

    sem = asyncio.Semaphore(4)

    async def _translate_one_str(client: httpx.AsyncClient, raw_str: str) -> str:
        resp = await client.get(
            _TRANSLATE_ENDPOINT,
            params={
                "client": "gtx",
                "sl": "auto",
                "tl": "zh-CN",
                "dt": "t",
                "q": raw_str,
            },
        )
        if resp.status_code != 200:
            return raw_str
        data = resp.json()
        if not isinstance(data, list) or not data or not isinstance(data[0], list):
            return raw_str
        return "".join(str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]).strip() or raw_str

    async def _run_batch(client: httpx.AsyncClient, idxs: list[int]) -> None:
        async with sem:
            protected_items = [_protect_terms(texts[i].strip()) for i in idxs]
            joined = _SEPARATOR.join(p_txt for p_txt, _ in protected_items)
            try:
                translated_joined = await _translate_one_str(client, joined)
                parts = _SEP_SPLIT_RE.split(translated_joined)
                if len(parts) == len(idxs):
                    for idx, part, (_, mapping) in zip(idxs, parts, protected_items):
                        clean = _restore_terms(part.strip(), mapping)
                        if clean:
                            results[idx] = clean
                    return
            except Exception as exc:
                logger.debug("Batch translation fallback triggered: %s", exc)

            # Fallback per-item if separator was altered by translator
            for idx, (p_txt, mapping) in zip(idxs, protected_items):
                try:
                    raw_out = await _translate_one_str(client, p_txt)
                    results[idx] = _restore_terms(raw_out, mapping)
                except Exception:
                    pass

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            async def _translate_chunk(chunk: str) -> str:
                async with sem:
                    p_txt, mapping = _protect_terms(chunk)
                    try:
                        return _restore_terms(await _translate_one_str(client, p_txt), mapping)
                    except Exception as exc:
                        logger.debug("Chunk translation failed: %s", exc)
                        return chunk

            async def _translate_long(idx: int) -> None:
                chunks = _split_for_translation(texts[idx])
                outs = await asyncio.gather(*[_translate_chunk(c) for c in chunks])
                joined = "\n".join(o.strip() for o in outs if o and o.strip()).strip()
                if joined:
                    results[idx] = joined

            await asyncio.gather(
                *[_run_batch(client, b) for b in batches],
                *[_translate_long(i) for i in long_indices],
            )
    except Exception as exc:
        logger.warning("Free translation unavailable (falling back to original text): %s", exc)

    return results


async def translate_untranslated_records(
    db: Session,
    *,
    event_limit: int = 120,
    discourse_limit: int = 80,
) -> dict[str, int]:
    """Fill title_zh / summary_zh on recent English events and title_zh / excerpt_zh / comment_zh on discourse posts."""
    if not settings.enable_free_translation:
        return {"events_translated": 0, "items_translated": 0}

    # 1. Translate untranslated recent Events (never overwrite AI-enhanced translations)
    events = (
        db.scalars(
            select(Event)
            .where(
                or_(
                    Event.title_zh.is_(None),
                    and_(Event.summary_zh.is_(None), Event.summary != ""),
                )
            )
            .order_by(Event.last_activity_at.desc(), Event.heat_score.desc())
            .limit(event_limit)
        )
        .all()
    )

    events_to_do: list[Event] = []
    for ev in events:
        title_is_zh = detect_language(ev.title) == "zh"
        summary_is_zh = (not ev.summary) or detect_language(ev.summary) == "zh"
        if title_is_zh and not ev.title_zh:
            ev.title_zh = ev.title[:500]
        if summary_is_zh and ev.summary and not ev.summary_zh:
            ev.summary_zh = ev.summary[:900]
        if (not ev.title_zh) or (ev.summary and not ev.summary_zh):
            events_to_do.append(ev)

    ev_translated = 0
    # Release read/native-zh transaction before awaiting external HTTP translation.
    db.commit()
    if events_to_do:
        titles_src = [ev.title if not ev.title_zh else "" for ev in events_to_do]
        summaries_src = [(ev.summary or "")[:620] if (ev.summary and not ev.summary_zh) else "" for ev in events_to_do]
        titles_zh, summaries_zh = await asyncio.gather(
            translate_texts_en_to_zh(titles_src),
            translate_texts_en_to_zh(summaries_src),
        )
        for ev, tzh, szh in zip(events_to_do, titles_zh, summaries_zh):
            if not ev.title_zh:
                ev.title_zh = (tzh or ev.title)[:500]
                if tzh and tzh != ev.title:
                    ev_translated += 1
            if ev.summary and not ev.summary_zh:
                ev.summary_zh = (szh or ev.summary)[:900]
        db.commit()

    # 2. Translate untranslated RawItems (prioritize discourse posts + recent items)
    raw_items = (
        db.scalars(
            select(RawItem)
            .where(
                or_(
                    RawItem.title_zh.is_(None),
                    and_(RawItem.excerpt_zh.is_(None), RawItem.excerpt != ""),
                )
            )
            .order_by(RawItem.content_kind.asc(), RawItem.published_at.desc())
            .limit(discourse_limit)
        )
        .all()
    )
    items_to_do: list[RawItem] = []
    for ri in raw_items:
        title_is_zh = detect_language(ri.title) == "zh"
        excerpt_is_zh = (not ri.excerpt) or detect_language(ri.excerpt) == "zh"
        if title_is_zh and not ri.title_zh:
            ri.title_zh = ri.title[:500]
        if excerpt_is_zh and ri.excerpt and not ri.excerpt_zh:
            ri.excerpt_zh = ri.excerpt[:600]
        if (not ri.title_zh) or (ri.excerpt and not ri.excerpt_zh):
            items_to_do.append(ri)

    item_translated = 0
    db.commit()
    if items_to_do:
        rt_src = [ri.title if not ri.title_zh else "" for ri in items_to_do]
        re_src = [(ri.excerpt or "")[:560] if (ri.excerpt and not ri.excerpt_zh) else "" for ri in items_to_do]
        rt_zh, re_zh = await asyncio.gather(
            translate_texts_en_to_zh(rt_src),
            translate_texts_en_to_zh(re_src),
        )
        for ri, tzh, ezh in zip(items_to_do, rt_zh, re_zh):
            if not ri.title_zh:
                ri.title_zh = (tzh or ri.title)[:500]
                if tzh and tzh != ri.title:
                    item_translated += 1
            if ri.excerpt and not ri.excerpt_zh:
                ri.excerpt_zh = (ezh or ri.excerpt)[:600]
        db.commit()

    # 3. Translate any untranslated HN top_comments inside recent discourse RawItems
    recent_discourse = (
        db.scalars(
            select(RawItem)
            .where(RawItem.content_kind == "discourse")
            .order_by(RawItem.published_at.desc())
            .limit(discourse_limit)
        )
        .all()
    )
    comment_refs: list[tuple[RawItem, int, str]] = []
    for ri in recent_discourse:
        metrics = ri.raw_metrics_json or {}
        top_comments = metrics.get("top_comments")
        if isinstance(top_comments, list):
            for idx, c in enumerate(top_comments):
                if isinstance(c, dict) and c.get("text") and not c.get("text_zh"):
                    comment_refs.append((ri, idx, str(c["text"])))

    if comment_refs:
        db.commit()
        ctexts = [ref[2] for ref in comment_refs]
        ctexts_zh = await translate_texts_en_to_zh(ctexts)
        touched_metrics: dict[str, dict] = {}
        for (ri, idx, _orig), czh in zip(comment_refs, ctexts_zh):
            m = touched_metrics.setdefault(ri.id, dict(ri.raw_metrics_json or {}))
            tc_list = [dict(x) for x in (m.get("top_comments") or [])]
            if idx < len(tc_list) and czh:
                tc_list[idx]["text_zh"] = czh
            m["top_comments"] = tc_list
        for ri in recent_discourse:
            if ri.id in touched_metrics:
                ri.raw_metrics_json = touched_metrics[ri.id]

    db.commit()
    return {"events_translated": ev_translated, "items_translated": item_translated}
