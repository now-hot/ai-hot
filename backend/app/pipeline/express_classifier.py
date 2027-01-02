from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.database import ensure_utc, utc_now
from app.models import Event, EventItem, ExpressPost, ExpressPropagation, MonitoredAccount, RawItem, Source
from app.pipeline.classifier import MAJOR_ENTITIES, classify_category, extract_entities, is_ai_relevant
from app.pipeline.clustering import cluster_item_into_event, compute_event_similarity, recompute_event_aggregates
from app.pipeline.deep_reader import is_foreign_non_zh_en
from app.pipeline.editorial import _PROMO
from app.pipeline.extractor import canonicalize_url, compute_content_hash, detect_language
from app.pipeline.translator import translate_texts_en_to_zh

# 10 primary categories aligned with real-world AI express taxonomy
EXPRESS_CATEGORY_LABELS: dict[str, str] = {
    "opinion": "观点访谈",
    "research_eval": "研究评测",
    "product_launch": "产品发布",
    "tutorial": "实操教程",
    "safety_policy": "安全监管",
    "new_model": "新模型",
    "business": "商业动态",
    "enterprise": "企业落地",
    "funding": "创业投资",
    "compute_chip": "算力芯片",
}

EXPRESS_CATEGORY_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "new_model",
        re.compile(
            r"\b(new\s+model|open[- ]?weight|weights?\s+(?:released|available)|checkpoint|foundation\s+model|"
            r"gpt-?[456](?:\.\d+)?|o[134]-(?:mini|pro|preview)|claude[\s-]?[345](?:\.\d+)?|"
            r"gemini[\s-]?[23](?:\.\d+)?|grok[\s-]?[234]|deepseek-?[rv]\d*|qwen-?[234](?:\.\d+)?|"
            r"llama[\s-]?[34]|glm-?[45]|kimi-?k\d|minimax-?m\d)\b|"
            r"新模型|开源模型|开放权重|模型发布|发布.*模型|权重开源|上线.*模型",
            re.I,
        ),
    ),
    (
        "compute_chip",
        re.compile(
            r"\b(blackwell|rubin|h100|h200|b200|gb200|nvlink|cuda|tensorrt|tpu|trainium|asic|"
            r"wafer|tsmc|hbm[34]?|datacenter|gigawatt|cluster|vram|fp8|fp4|nvfp4|inference\s+chip)\b|"
            r"算力|芯片|显卡|数据中心|半导体|集群|万卡|晶圆|光模块|功耗",
            re.I,
        ),
    ),
    (
        "funding",
        re.compile(
            r"\b(raises?|raised|funding|seed\s+round|series\s+[a-f]|valuation|acquir(?:es|ed|ing)|"
            r"acquisition|ipo|venture|backed\s+by|y\s+combinator|yc\s+[wsf]\d{2})\b|"
            r"融资|估值|领投|种子轮|天使轮|收购|并购|创投|募资",
            re.I,
        ),
    ),
    (
        "safety_policy",
        re.compile(
            r"\b(safety|alignment|regulation|policy|lawsuit|copyright|governance|eu\s+ai\s+act|"
            r"export\s+control|antitrust|senate|congress|white\s+house|red[- ]?teaming|jailbreak|"
            r"guardrail|constitutional\s+ai|asl-\d)\b|"
            r"安全|监管|法案|合规|版权|诉讼|对齐|治理|审查|禁令|伦理",
            re.I,
        ),
    ),
    (
        "tutorial",
        re.compile(
            r"\b(how\s+to|tutorial|step[- ]by[- ]step|guide|cookbook|walkthrough|tips?\s+for|"
            r"prompt\s+template|cheat\s*sheet|hands[- ]on|setup|build\s+a|built\s+with|demo\s+code|"
            r"claude\.md|cursorrules|skill\.md)\b|"
            r"教程|实操|手把手|指南|技巧|提示词模板|工作流搭建|配置方法|最佳实践|保姆级",
            re.I,
        ),
    ),
    (
        "research_eval",
        re.compile(
            r"\b(arxiv|paper|preprint|benchmark|eval(?:s|uation)?|leaderboard|swe-?bench|gpqa|aime|"
            r"mmlu|livecodebench|arena|ablation|rlhf|grpo|post-?training|scaling\s+law|theorem|"
            r"attention\s+mechanism|distillation)\b|"
            r"论文|研究|评测|基准|跑分|榜单|盲测|消融实验|强化学习|微调实验|技术报告",
            re.I,
        ),
    ),
    (
        "product_launch",
        re.compile(
            r"\b(introducing|announcing|launched|launching|now\s+available|rolling\s+out|changelog|"
            r"release\s+notes?|new\s+feature|desktop\s+app|mobile\s+app|api\s+update|sdk|plugin|"
            r"integration|v\d+\.\d+)\b|"
            r"正式上线|重磅发布|发布.*功能|新功能|更新日志|版本更新|公测|内测开放|客户端|插件",
            re.I,
        ),
    ),
    (
        "enterprise",
        re.compile(
            r"\b(enterprise|production\s+deployment|customer\s+story|case\s+study|fortune\s+500|"
            r"b2b|on-?prem(?:ise)?|sla|soc2|hipaa|workplace|internal\s+agents?|team\s+adoption)\b|"
            r"企业落地|私有化部署|客户案例|生产环境|政企|行业落地|内部提效|规模化应用",
            re.I,
        ),
    ),
    (
        "business",
        re.compile(
            r"\b(arr|revenue|pricing|price\s+cut|subscription|pro\s+plan|max\s+plan|market\s+share|"
            r"partnership|deal|commercial|monetization|churn|gross\s+margin)\b|"
            r"商业动态|营收|降价|定价|订阅制|商业化|合作伙伴|市场份额|财报|毛利",
            re.I,
        ),
    ),
]


def classify_express_category(text: str, *, author_role: str = "blogger", is_official: bool = False) -> str:
    """Assign exactly 1 primary category out of the 10 express categories."""
    clean = (text or "").strip()
    if not clean:
        return "product_launch" if is_official else "opinion"

    # Check headline / first 220 chars first for stronger topical precision
    head = clean[:220]
    for cat, pattern in EXPRESS_CATEGORY_RULES:
        if pattern.search(head):
            # Avoid tagging third-party commentary on a new model as an official new_model launch if it's pure eval
            if cat == "new_model" and re.search(r"\b(benchmark|eval|tested|vs\.?|compared)\b|实测|测评|对比", head, re.I):
                if not is_official:
                    return "research_eval"
            return cat

    for cat, pattern in EXPRESS_CATEGORY_RULES:
        if pattern.search(clean[:700]):
            return cat

    if is_official or author_role == "company":
        return "product_launch"
    if author_role == "investor":
        return "business"
    return "opinion"


def compute_express_scores(
    *,
    is_official: bool,
    author_priority: int,
    express_category: str,
    entities: list[str],
    metrics: dict[str, Any],
    repost_accounts_count: int,
    published_at: datetime,
    now: datetime | None = None,
) -> tuple[float, float]:
    """Return (importance_score, velocity_score) on a 0..100 scale."""
    ref_now = ensure_utc(now) or utc_now()
    pub = ensure_utc(published_at) or ref_now
    age_hours = max(0.25, (ref_now - pub).total_seconds() / 3600.0)

    likes = int(metrics.get("likes") or metrics.get("points") or 0)
    reposts = int(metrics.get("reposts") or 0)
    replies = int(metrics.get("replies") or metrics.get("num_comments") or 0)
    views = int(metrics.get("views") or metrics.get("impressions") or 0)

    cat_bonus = {
        "new_model": 18.0,
        "product_launch": 15.0,
        "research_eval": 13.0,
        "compute_chip": 12.0,
        "funding": 11.0,
        "safety_policy": 10.0,
        "tutorial": 10.0,
        "enterprise": 9.0,
        "business": 9.0,
        "opinion": 8.0,
    }.get(express_category, 8.0)

    official_pts = 20.0 if is_official else 8.0
    priority_pts = (max(40, min(100, author_priority)) / 100.0) * 18.0
    major_hits = len(set(entities) & MAJOR_ENTITIES)
    entity_pts = min(16.0, major_hits * 6.5)

    raw_eng = likes + reposts * 2.5 + replies * 2.0 + math.sqrt(max(0, views) / 50.0)
    eng_pts = min(18.0, math.log1p(max(0.0, raw_eng)) * 2.4)
    # Multi-account watched repost signal is one of the strongest insider attention indicators!
    propagation_pts = min(22.0, max(0, repost_accounts_count - 1) * 8.5)

    importance = min(
        100.0,
        round(official_pts + priority_pts + cat_bonus + entity_pts + eng_pts + propagation_pts, 1),
    )

    eng_per_hour = raw_eng / pow(age_hours + 0.5, 0.85)
    vph = float(metrics.get("velocity_per_hour") or metrics.get("impressions_per_hour") or 0.0)
    freshness = math.exp(-age_hours / 18.0)
    velocity = min(
        100.0,
        round(
            (math.log1p(eng_per_hour) * 14.0 + math.log1p(max(0.0, vph) / 100.0) * 8.0 + propagation_pts * 1.4 + (14.0 if is_official else 0.0))
            * freshness,
            1,
        ),
    )
    return importance, velocity


def viral_verdict(
    *,
    platform: str,
    author_role: str,
    is_official: bool,
    express_category: str,
    metrics: dict[str, Any],
    repost_accounts_count: int,
    published_at: datetime,
    now: datetime | None = None,
) -> tuple[bool, str]:
    """Display-time check for a high-engagement post. Never used to drop data at ingest.

    Base bar by role: English accounts 500 likes or 50k views, Chinese creators 100 likes,
    official launch/model posts 200 likes. Fresh posts get a lower bar so a post can show up
    while it is still climbing; the bar returns to full after 24 hours.
    """
    if platform not in ("x", "bluesky"):
        # Releases and blog posts from official sources carry no like counts.
        return (bool(is_official), "官方发布" if is_official else "")
    ref_now = ensure_utc(now) or utc_now()
    pub = ensure_utc(published_at) or ref_now
    age_h = max(0.0, (ref_now - pub).total_seconds() / 3600.0)

    likes = int(metrics.get("likes") or 0)
    views = int(metrics.get("views") or 0)

    if author_role == "cn_creator":
        base_likes, base_views = 100, 20000
    elif is_official and express_category in ("product_launch", "new_model"):
        base_likes, base_views = 200, 50000
    else:
        base_likes, base_views = 500, 50000
    if platform == "bluesky":
        base_likes, base_views = max(20, base_likes // 5), 10**12

    if age_h < 1:
        scale = 0.2
    elif age_h < 3:
        scale = 0.4
    elif age_h < 6:
        scale = 0.6
    elif age_h < 24:
        scale = 0.8
    else:
        scale = 1.0
    need_likes = max(1, int(base_likes * scale))
    need_views = int(base_views * scale)

    if likes >= need_likes:
        return True, f"{likes} 赞"
    if views >= need_views:
        return True, f"{views} 浏览"
    if repost_accounts_count >= 2:
        return True, f"{repost_accounts_count} 个监测账号转发"
    return False, ""


def match_express_to_event(
    db: Session,
    *,
    text: str,
    entities: list[str],
    canonical_url: str,
    published_at: datetime,
    recent_events: list[Event] | None = None,
) -> str | None:
    """Link an ExpressPost to an existing Event when sharing canonical URL or strong entity+lexical overlap."""
    if not text:
        return None
    pub = ensure_utc(published_at) or utc_now()
    candidates = recent_events
    if candidates is None:
        cutoff = pub - timedelta(hours=72)
        upper = pub + timedelta(hours=48)
        candidates = db.scalars(
            select(Event)
            .where(Event.last_activity_at >= cutoff, Event.first_seen_at <= upper)
            .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
            .limit(120)
        ).all()

    best_id: str | None = None
    best_score = 0.0
    first_line = next((ln.strip() for ln in text.splitlines() if ln.strip()), text[:140])[:180]
    for ev in candidates:
        if canonical_url and ev.primary_url and canonical_url == ev.primary_url:
            return ev.id
        ev_ents = list(ev.entities_json or [])
        shared = set(entities) & set(ev_ents)
        sim = compute_event_similarity(
            item_title=first_line,
            item_excerpt=text[:360],
            item_entities=entities,
            event_title=ev.title,
            event_summary=ev.summary or "",
            event_entities=ev_ents,
        )
        combined = sim + (0.08 * len(shared))
        if (sim >= 0.34 or (shared and sim >= 0.24)) and combined > best_score:
            best_score = combined
            best_id = ev.id
    return best_id


_MONOTONIC_METRIC_KEYS = ("likes", "reposts", "replies", "quotes", "views")


def _parse_metric_iso(val: Any) -> datetime | None:
    if isinstance(val, str) and val.strip():
        try:
            return ensure_utc(datetime.fromisoformat(val.strip()))
        except ValueError:
            return None
    return None


def _merge_express_metrics(
    old_m: dict[str, Any],
    incoming_metrics: dict[str, Any],
    *,
    prev_ref_ts: datetime,
    now: datetime,
) -> dict[str, Any]:
    """Merge engagement metrics monotonically so partial secondary feeds never clobber live X metrics."""
    merged_m = dict(old_m)
    saw_counter = False
    for k, v in incoming_metrics.items():
        if k in _MONOTONIC_METRIC_KEYS:
            saw_counter = True
            try:
                old_num = int(old_m.get(k) or 0)
                new_num = int(v or 0)
                merged_m[k] = max(old_num, new_num)
            except (TypeError, ValueError):
                merged_m[k] = v
        else:
            merged_m[k] = v

    likes_delta = 0
    views_delta = 0
    if old_m.get("likes") is not None and incoming_metrics.get("likes") is not None:
        try:
            diff_likes = int(merged_m["likes"]) - int(old_m["likes"])
            if diff_likes > 0:
                likes_delta = diff_likes
                merged_m["likes_delta"] = likes_delta
        except (TypeError, ValueError):
            pass
    if old_m.get("views") is not None and incoming_metrics.get("views") is not None:
        try:
            diff_views = int(merged_m["views"]) - int(old_m["views"])
            if diff_views > 0:
                views_delta = diff_views
                merged_m["views_delta"] = views_delta
        except (TypeError, ValueError):
            pass

    prev_obs = _parse_metric_iso(old_m.get("metrics_updated_at")) or prev_ref_ts
    dt_hours = max(0.0, (now - prev_obs).total_seconds() / 3600.0)
    if dt_hours >= 0.05 and (views_delta > 0 or likes_delta > 0):
        eff_hours = min(dt_hours, 24.0)
        obs_vph = round((views_delta / eff_hours) if views_delta > 0 else ((likes_delta * 30.0) / eff_hours), 1)
        inc_vph = float(incoming_metrics.get("velocity_per_hour") or 0.0)
        merged_m["velocity_per_hour"] = max(inc_vph, obs_vph)

    if saw_counter:
        merged_m["metrics_updated_at"] = now.isoformat()
    return merged_m


def upsert_express_post_and_propagation(
    db: Session,
    *,
    platform: str,
    external_post_id: str,
    canonical_url: str,
    original_text: str,
    author_handle: str,
    author_name: str = "",
    author_role: str = "blogger",
    author_org: str = "",
    author_avatar: str = "",
    is_official: bool = False,
    primary_account: MonitoredAccount | None = None,
    acting_account: MonitoredAccount | None = None,
    action_type: str = "post",
    acted_at: datetime | None = None,
    comment_text: str = "",
    action_url: str = "",
    translated_text: str | None = None,
    media: list[dict[str, Any]] | None = None,
    quoted_post: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    tags: list[str] | None = None,
    default_entities: list[str] | None = None,
    published_at: datetime | None = None,
    raw_item_id: str | None = None,
    event_id: str | None = None,
    recent_events: list[Event] | None = None,
) -> tuple[ExpressPost, bool]:
    """Insert or merge an ExpressPost by (platform, external_post_id) and record account propagation.

    Returns (post, is_new_post).
    """
    now = utc_now()
    pub_ts = ensure_utc(published_at) or now
    act_ts = ensure_utc(acted_at) or pub_ts
    clean_text = (original_text or "").strip()
    clean_handle = (author_handle or "unknown").strip().lstrip("@")
    clean_name = (author_name or clean_handle).strip()

    existing = db.scalar(
        select(ExpressPost).where(
            ExpressPost.platform == platform,
            ExpressPost.external_post_id == external_post_id,
        )
    )

    incoming_metrics = {k: v for k, v in (metrics or {}).items() if v is not None}
    is_new = existing is None

    if existing is None:
        lang = detect_language(clean_text)
        default_ents = list(default_entities or (primary_account.entity_aliases if primary_account else []) or [])
        quoted_txt = str((quoted_post or {}).get("text") or "")
        entities = extract_entities(clean_text[:200], f"{clean_text[200:600]} {quoted_txt}", default_entities=default_ents)
        ai_rel = is_ai_relevant(clean_text[:220], f"{clean_text[220:600]} {quoted_txt}") or bool(entities)
        cat = classify_express_category(clean_text, author_role=author_role, is_official=is_official)

        t_text = translated_text.strip() if translated_text and translated_text.strip() else None
        t_status = "pending"
        if lang == "zh":
            t_text = t_text or clean_text
            t_status = "native_zh"
        elif t_text:
            t_status = "free_translated"

        resolved_event_id = event_id or (
            match_express_to_event(
                db,
                text=clean_text,
                entities=entities,
                canonical_url=canonical_url,
                published_at=pub_ts,
                recent_events=recent_events,
            )
            if ai_rel
            else None
        )

        prio = primary_account.priority if primary_account else (acting_account.priority if acting_account else 80)
        imp, vel = compute_express_scores(
            is_official=is_official,
            author_priority=prio,
            express_category=cat,
            entities=entities,
            metrics=incoming_metrics,
            repost_accounts_count=1 if acting_account else 0,
            published_at=pub_ts,
            now=now,
        )

        if incoming_metrics:
            incoming_metrics = _merge_express_metrics(
                {},
                incoming_metrics,
                prev_ref_ts=pub_ts,
                now=now,
            )

        post = ExpressPost(
            platform=platform,
            external_post_id=external_post_id,
            canonical_url=canonical_url[:1024],
            primary_account_id=primary_account.id if primary_account else None,
            author_handle=clean_handle[:120],
            author_name=clean_name[:160],
            author_role=author_role,
            author_org=(author_org or (primary_account.organization if primary_account else ""))[:120],
            author_avatar=(author_avatar or (primary_account.avatar_url if primary_account else ""))[:640],
            is_official=is_official,
            original_text=clean_text,
            translated_text=t_text,
            language=lang,
            translation_status=t_status,
            is_ai_relevant=ai_rel,
            express_category=cat,
            entities_json=entities,
            tags_json=list(dict.fromkeys((tags or []) + (primary_account.domain_tags if primary_account else [])))[:8],
            media_json=list(media or [])[:6],
            quoted_post_json=quoted_post,
            metrics_json=incoming_metrics,
            repost_accounts_count=0,
            importance_score=imp,
            velocity_score=vel,
            event_id=resolved_event_id,
            raw_item_id=raw_item_id,
            published_at=pub_ts,
            first_seen_at=now,
            last_activity_at=max(pub_ts, act_ts),
        )
        db.add(post)
        db.flush()
    else:
        post = existing
        # Heal anonymous/stub records (e.g. from x_rankings) once a first-party connector identifies the author
        if post.primary_account_id is None and primary_account is not None:
            post.primary_account_id = primary_account.id
            post.author_handle = clean_handle[:120]
            post.author_name = clean_name[:160]
            post.author_role = author_role
            post.author_org = (author_org or primary_account.organization or "")[:120]
            post.is_official = bool(is_official or primary_account.is_official)
            if "/i/status/" in (post.canonical_url or "") and canonical_url and "/i/status/" not in canonical_url:
                post.canonical_url = canonical_url[:1024]
        if not post.author_avatar and (author_avatar or (primary_account and primary_account.avatar_url)):
            post.author_avatar = (author_avatar or (primary_account.avatar_url if primary_account else ""))[:640]
        if len(clean_text) > len(post.original_text or "") + 20:
            post.original_text = clean_text
            default_ents = list(default_entities or (primary_account.entity_aliases if primary_account else []) or post.entities_json or [])
            q_txt = str(((quoted_post or post.quoted_post_json) or {}).get("text") or "")
            new_ents = extract_entities(clean_text[:200], f"{clean_text[200:600]} {q_txt}", default_entities=default_ents)
            if new_ents:
                post.entities_json = new_ents
            post.is_ai_relevant = bool(
                post.is_ai_relevant
                or is_ai_relevant(clean_text[:220], f"{clean_text[220:600]} {q_txt}")
                or bool(post.entities_json)
            )
            post.express_category = classify_express_category(
                clean_text,
                author_role=post.author_role,
                is_official=bool(post.is_official),
            )
            if detect_language(clean_text) == "zh":
                post.translated_text = clean_text
                post.translation_status = "native_zh"
            else:
                # Keep previous translated_text visible until batch translator overwrites it
                post.translation_status = "pending"
        old_m = dict(post.metrics_json or {})
        post.metrics_json = _merge_express_metrics(
            old_m,
            incoming_metrics,
            prev_ref_ts=ensure_utc(post.first_seen_at) or pub_ts,
            now=now,
        )
        if media and (not post.media_json or len(media) > len(post.media_json)):
            post.media_json = list(media)[:6]
        if not post.quoted_post_json and quoted_post:
            post.quoted_post_json = quoted_post
        if not post.translated_text and translated_text:
            post.translated_text = translated_text.strip()
            post.translation_status = "free_translated"
        if not post.event_id:
            if event_id:
                post.event_id = event_id
            elif post.is_ai_relevant:
                post.event_id = match_express_to_event(
                    db,
                    text=post.original_text,
                    entities=list(post.entities_json or []),
                    canonical_url=post.canonical_url,
                    published_at=post.published_at,
                    recent_events=recent_events,
                )
        if act_ts > (ensure_utc(post.last_activity_at) or pub_ts):
            post.last_activity_at = act_ts

    # Record propagation action for the acting monitored account (or primary account)
    actor = acting_account or primary_account
    if actor is not None:
        existing_prop = db.scalar(
            select(ExpressPropagation).where(
                ExpressPropagation.post_id == post.id,
                ExpressPropagation.account_id == actor.id,
                ExpressPropagation.action_type == action_type,
            )
        )
        if existing_prop is None:
            c_clean = (comment_text or "").strip()
            c_zh = c_clean if (c_clean and detect_language(c_clean) == "zh") else None
            prop = ExpressPropagation(
                post_id=post.id,
                account_id=actor.id,
                action_type=action_type,
                acted_at=act_ts,
                comment_text=c_clean,
                comment_text_zh=c_zh,
                action_url=(action_url or canonical_url)[:1024],
            )
            db.add(prop)
            db.flush()
            actor.total_posts = (actor.total_posts or 0) + 1
            if actor.last_post_at is None or act_ts > (ensure_utc(actor.last_post_at) or act_ts):
                actor.last_post_at = act_ts

        # Update distinct propagation count (including original author + reposting/quoting accounts)
        distinct_actors = (
            db.scalar(
                select(func.count(func.distinct(ExpressPropagation.account_id))).where(
                    ExpressPropagation.post_id == post.id
                )
            )
            or 0
        )
        repost_filters = [
            ExpressPropagation.post_id == post.id,
            ExpressPropagation.action_type.in_(("repost", "quote")),
        ]
        if post.primary_account_id:
            repost_filters.append(ExpressPropagation.account_id != post.primary_account_id)
        repost_actors = (
            db.scalar(
                select(func.count(func.distinct(ExpressPropagation.account_id))).where(*repost_filters)
            )
            or 0
        )
        post.repost_accounts_count = repost_actors
        prio = primary_account.priority if primary_account else actor.priority
        imp, vel = compute_express_scores(
            is_official=post.is_official,
            author_priority=prio,
            express_category=post.express_category,
            entities=list(post.entities_json or []),
            metrics=dict(post.metrics_json or {}),
            repost_accounts_count=max(distinct_actors, repost_actors + 1),
            published_at=post.published_at,
            now=now,
        )
        post.importance_score = imp
        post.velocity_score = vel

    else:
        # Even for community/unmonitored posts (actor is None), always keep scores fresh when metrics update
        imp, vel = compute_express_scores(
            is_official=bool(post.is_official),
            author_priority=80,
            express_category=post.express_category,
            entities=list(post.entities_json or []),
            metrics=dict(post.metrics_json or {}),
            repost_accounts_count=max(1, int(post.repost_accounts_count or 0) + 1) if post.repost_accounts_count else 0,
            published_at=post.published_at,
            now=now,
        )
        post.importance_score = imp
        post.velocity_score = vel

    return post, is_new


async def translate_pending_express_posts(db: Session, *, limit: int = 80) -> int:
    """Batch-translate untranslated or expanded ExpressPost bodies and quoted posts with zero API cost."""
    pending = db.scalars(
        select(ExpressPost)
        .where(
            or_(ExpressPost.translated_text.is_(None), ExpressPost.translation_status == "pending"),
            ExpressPost.original_text != "",
        )
        .order_by(ExpressPost.published_at.desc())
        .limit(limit)
    ).all()
    if not pending:
        return 0

    to_translate: list[ExpressPost] = []
    for p in pending:
        if detect_language(p.original_text) == "zh":
            p.translated_text = p.original_text
            p.translation_status = "native_zh"
        else:
            to_translate.append(p)
    # Flush & release transaction before external translation HTTP I/O so no PG row lock is held across await.
    db.commit()

    translated_count = 0
    if to_translate:
        srcs = [p.original_text[:6000] for p in to_translate]
        zh_list = await translate_texts_en_to_zh(srcs)
        for p, zh in zip(to_translate, zh_list):
            if zh and zh.strip():
                p.translated_text = zh.strip()
                p.translation_status = "free_translated"
                if zh.strip() != p.original_text.strip():
                    translated_count += 1
            else:
                p.translation_status = "pending"
        db.commit()

        # Translate quoted posts if present
        quote_posts = [
            p for p in to_translate
            if isinstance(p.quoted_post_json, dict)
            and p.quoted_post_json.get("text")
            and not p.quoted_post_json.get("text_zh")
        ]
        if quote_posts:
            q_srcs = [str(p.quoted_post_json["text"])[:1500] for p in quote_posts]
            q_zhs = await translate_texts_en_to_zh(q_srcs)
            for p, qzh in zip(quote_posts, q_zhs):
                if qzh:
                    qp = dict(p.quoted_post_json or {})
                    qp["text_zh"] = qzh
                    p.quoted_post_json = qp
            db.commit()

    return translated_count


def backlink_orphan_express_posts(
    db: Session,
    *,
    lookback_hours: int = 72,
    limit: int = 120,
    recent_events: list[Event] | None = None,
) -> int:
    """Retroactively link unlinked AI-relevant ExpressPosts to Events created after the post arrived."""
    now = utc_now()
    cutoff = now - timedelta(hours=max(6, lookback_hours))
    orphans = db.scalars(
        select(ExpressPost)
        .where(
            ExpressPost.event_id.is_(None),
            ExpressPost.is_ai_relevant.is_(True),
            ExpressPost.published_at >= cutoff,
        )
        .order_by(ExpressPost.importance_score.desc(), ExpressPost.published_at.desc())
        .limit(limit)
    ).all()
    if not orphans:
        return 0

    candidates = recent_events
    if candidates is None:
        candidates = list(
            db.scalars(
                select(Event)
                .where(Event.content_kind == "news", Event.last_activity_at >= cutoff)
                .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
                .limit(180)
            ).all()
        )
    if not candidates:
        return 0

    linked = 0
    for post in orphans:
        ev_id = match_express_to_event(
            db,
            text=post.original_text,
            entities=list(post.entities_json or []),
            canonical_url=post.canonical_url,
            published_at=post.published_at,
            recent_events=candidates,
        )
        if ev_id:
            post.event_id = ev_id
            linked += 1

    if linked:
        db.commit()
    return linked


EXPRESS_BRIDGE_SOURCE_SLUG = "express-x-firstparty"

_EXPRESS_TO_EVENT_CATEGORY: dict[str, str] = {
    "new_model": "model_release",
    "product_launch": "product",
    "research_eval": "research",
    "funding": "funding",
    "safety_policy": "policy",
    "compute_chip": "industry",
    "tutorial": "ai_coding",
    "enterprise": "product",
    "business": "industry",
    "opinion": "industry",
}
_URL_STRIP_RE = re.compile(r"https?://\S+")
_EXPRESS_FLUFF_RE = re.compile(
    r"^\s*(?:congrats(?:ulations)?\s+to\b|happy\s+new\s+year\b|merry\s+christmas\b|happy\s+holidays\b|"
    r"good\s+morning\b|thank\s+you\s+to\b|shout\s*out\s+to\b|祝.{0,24}(?:新年快乐|元旦快乐|节日快乐)|新年快乐|元旦快乐)|"
    r"\b(?:bringing\s+this\s+energy\s+into\s+20\d{2}|we['’]?re\s+hiring|join\s+our\s+team|apply\s+now\b|"
    r"register\s+now\s+for\s+our\s+webinar)\b",
    re.I,
)
_EXPRESS_NEWS_SIGNAL_CATEGORIES = frozenset({
    "new_model",
    "product_launch",
    "research_eval",
    "compute_chip",
    "funding",
    "safety_policy",
})
_EXPRESS_CONCRETE_SIGNAL_RE = re.compile(
    r"\b(introduc(?:ing|es)|announc(?:ing|es|ed)|launch(?:ing|ed|es)|releas(?:ing|ed|es)|"
    r"shipp(?:ing|ed)|open[- ]?sourc(?:ed|ing|e)|open[- ]?weight|now\s+available|rolling\s+out|"
    r"available\s+(?:today|now|in\s+beta|on)|api|sdk|v\d+\.\d+|benchmark|leaderboard|ranks?\s+#?\d|"
    r"\d+(?:\.\d+)?%|arxiv|paper|technical\s+report|raises?|raised|acquir(?:es|ed)|"
    r"gpt-?\d|claude|gemini|grok|deepseek|qwen|llama|mistral|glm|kimi|minimax|blackwell|rubin|gb\d{3})\b|"
    r"正式发布|正式上线|重磅发布|现已上线|正式开源|开放权重|新模型|技术报告|论文|融资|收购|排名第",
    re.I,
)


def _has_concrete_express_news_signal(text: str) -> bool:
    if _EXPRESS_CONCRETE_SIGNAL_RE.search(text):
        return True
    return any(
        pattern.search(text)
        for cat, pattern in EXPRESS_CATEGORY_RULES
        if cat in _EXPRESS_NEWS_SIGNAL_CATEGORIES
    )


def _ensure_express_bridge_source(db: Session) -> Source:
    src = db.scalar(select(Source).where(Source.slug == EXPRESS_BRIDGE_SOURCE_SLUG))
    if src is not None:
        return src
    src = Source(
        slug=EXPRESS_BRIDGE_SOURCE_SLUG,
        name="X 官方一手快讯",
        source_type="x_express",
        url="https://x.com/",
        group_name="official",
        content_kind="news",
        pack_slug="official-labs",
        credibility_tier="official",
        default_category="product",
        language="en",
        priority=96,
        poll_interval_minutes=1440,
        # Populated directly by the Express -> Events bridge, not polled by the generic crawler lane
        enabled=False,
        config_json={"internal_bridge": True},
    )
    db.add(src)
    db.flush()
    return src


def _is_promotable_express_post(post: ExpressPost) -> bool:
    """Strict quality gate for promoting breaking first-party X/Bluesky posts into homepage Events."""
    if not post.is_ai_relevant or post.platform not in ("x", "bluesky"):
        return False
    text = (post.original_text or "").strip()
    if not text or text.startswith("@"):
        return False
    if _PROMO.search(text) or _PROMO.search(post.translated_text or ""):
        return False
    if is_foreign_non_zh_en(text):
        return False

    body_no_url = _URL_STRIP_RE.sub("", text).strip()
    min_len = 38 if post.quoted_post_json else 40
    if len(body_no_url) < min_len:
        return False
    if _EXPRESS_FLUFF_RE.search(body_no_url):
        return False

    quoted_text = ""
    if isinstance(post.quoted_post_json, dict):
        quoted_text = _URL_STRIP_RE.sub("", str(post.quoted_post_json.get("text") or "")).strip()
    signal_text = f"{body_no_url}\n{quoted_text}".strip()
    if not is_ai_relevant(signal_text, title_only=True):
        return False
    # Non-official personal posts must discuss AI directly in their own body, not just react vaguely to a quote
    if not post.is_official and not is_ai_relevant(body_no_url, title_only=True):
        return False

    has_news_signal = _has_concrete_express_news_signal(signal_text)
    imp = float(post.importance_score or 0.0)
    metrics = post.metrics_json if isinstance(post.metrics_json, dict) else {}
    likes = int(metrics.get("likes") or 0)
    views = int(metrics.get("views") or 0)
    peer_reposts = int(post.repost_accounts_count or 0)

    # Path A: Official lab / founder breaking release or major official statement
    if post.is_official and post.author_role in ("company", "founder"):
        if has_news_signal and post.express_category in _EXPRESS_NEWS_SIGNAL_CATEGORIES and imp >= 72.0:
            return True
        if imp >= 72.0 and (peer_reposts >= 2 or likes >= 3_000 or views >= 300_000):
            return True
    if post.author_role == "founder" and has_news_signal:
        has_traction = peer_reposts >= 1 or likes >= 500 or views >= 50_000
        if post.express_category in _EXPRESS_NEWS_SIGNAL_CATEGORIES and imp >= 76.0 and has_traction:
            return True

    # Path B: High-heat viral AI posts from tracked people on X (founders, researchers, developers, bloggers, CN creators)
    if (
        post.author_role in ("founder", "researcher", "developer", "blogger", "investor", "cn_creator")
        and len(body_no_url) >= 45
        and imp >= 55.0
    ):
        if peer_reposts >= 2 and (likes >= 2_500 or views >= 250_000):
            return True
        if (likes >= 4_500 or views >= 450_000) and (imp >= 57.0 or peer_reposts >= 1 or has_news_signal):
            return True

    return False


def _build_express_event_title(
    text: str,
    author_name: str,
    author_org: str,
    *,
    author_role: str = "company",
) -> str:
    clean = (text or "").strip()
    if not clean:
        return (author_name or author_org or "AI Update")[:140]
    first_line = next((ln.strip() for ln in clean.splitlines() if ln.strip()), clean)
    first_line = _URL_STRIP_RE.sub("", first_line).strip()
    if not first_line:
        first_line = _URL_STRIP_RE.sub("", clean).strip()
    if len(first_line) > 130:
        cut = first_line[:130]
        for sep in ("。", "！", "？", ". ", "! ", "? "):
            idx = cut.rfind(sep)
            if idx >= 40:
                cut = cut[: idx + len(sep)].strip()
                break
        else:
            cut = cut.rstrip(" ,;:-") + "…"
        first_line = cut

    primary_label = (
        (author_org or author_name).strip()
        if author_role == "company"
        else (author_name or author_org).strip()
    )
    if primary_label:
        short_label = primary_label.split("(", 1)[0].strip() or primary_label
        lower_line = first_line.lower()
        tokens = [t.strip().lower() for t in (short_label, author_name, author_org) if t and len(t.strip()) >= 2]
        if tokens and not any(tok in lower_line for tok in tokens):
            first_line = f"{short_label}: {first_line}"
    return first_line[:512]


def _express_promotion_rank_key(post: ExpressPost) -> float:
    metrics = post.metrics_json if isinstance(post.metrics_json, dict) else {}
    likes = max(0, int(metrics.get("likes") or 0))
    views = max(0, int(metrics.get("views") or 0))
    peer_reposts = max(0, int(post.repost_accounts_count or 0))
    return (
        float(post.importance_score or 0.0)
        + min(30.0, math.log1p(likes) * 2.4 + math.log1p(views / 100.0) * 0.9 + peer_reposts * 4.0)
    )


def promote_breaking_express_posts_to_events(
    db: Session,
    *,
    lookback_hours: int = 48,
    limit: int = 24,
) -> int:
    """Promote unpromoted breaking first-party & high-heat X/Bluesky ExpressPosts into homepage Events."""
    now = utc_now()
    cutoff = now - timedelta(hours=max(1, lookback_hours))
    candidates = list(
        db.scalars(
            select(ExpressPost)
            .where(
                ExpressPost.raw_item_id.is_(None),
                ExpressPost.is_ai_relevant.is_(True),
                ExpressPost.platform.in_(("x", "bluesky")),
                ExpressPost.published_at >= cutoff,
                ExpressPost.published_at <= now + timedelta(minutes=5),
            )
            .order_by(ExpressPost.published_at.desc())
            .limit(max(limit * 10, 200))
        ).all()
    )
    candidates.sort(key=_express_promotion_rank_key, reverse=True)

    eligible = [p for p in candidates if _is_promotable_express_post(p)][:limit]
    if not eligible:
        return 0

    bridge_source = _ensure_express_bridge_source(db)
    promoted = 0

    for post in eligible:
        canon_url = canonicalize_url(post.canonical_url)
        if not canon_url:
            continue

        existing_ri = db.scalar(
            select(RawItem)
            .where(RawItem.canonical_url == canon_url)
            .options(selectinload(RawItem.event_links))
        )
        if existing_ri is not None:
            if existing_ri.event_links:
                post.event_id = existing_ri.event_links[0].event_id
                post.raw_item_id = existing_ri.id
                continue
            ev = cluster_item_into_event(db, existing_ri, bridge_source)
            post.event_id = ev.id
            post.raw_item_id = existing_ri.id
            promoted += 1
            continue

        title = _build_express_event_title(
            post.original_text,
            post.author_name,
            post.author_org,
            author_role=post.author_role,
        )
        title_zh = (
            _build_express_event_title(
                post.translated_text,
                post.author_name,
                post.author_org,
                author_role=post.author_role,
            )
            if post.translated_text and post.translated_text.strip()
            else (title if post.language == "zh" else None)
        )
        excerpt = (post.original_text or "").strip()[:600]
        excerpt_zh = (
            post.translated_text.strip()[:600]
            if post.translated_text and post.translated_text.strip()
            else (excerpt if post.language == "zh" else None)
        )
        lang = post.language or detect_language(post.original_text)
        category = _EXPRESS_TO_EVENT_CATEGORY.get(post.express_category) or classify_category(title, excerpt)
        metrics = post.metrics_json if isinstance(post.metrics_json, dict) else {}
        pub_ts = ensure_utc(post.published_at) or now
        seen_ts = ensure_utc(post.first_seen_at) or now

        raw_item = RawItem(
            source_id=bridge_source.id,
            external_id=f"express:{post.platform}:{post.external_post_id}"[:512],
            canonical_url=canon_url,
            title=title,
            title_zh=title_zh,
            excerpt=excerpt,
            excerpt_zh=excerpt_zh,
            author=f"@{post.author_handle}"[:160] if post.author_handle else None,
            language=lang,
            content_kind="news",
            discussion_url=canon_url,
            category=category,
            entities_json=list(post.entities_json or []),
            tags_json=list(dict.fromkeys([post.platform, post.express_category, *(post.tags_json or [])]))[:10],
            raw_metrics_json={
                "platform": "X" if post.platform == "x" else "Bluesky",
                "express_post_id": post.id,
                "author_handle": post.author_handle or "",
                "author_name": post.author_name or "",
                "author_role": post.author_role or "",
                "repost_accounts_count": int(post.repost_accounts_count or 0),
                "points": int(metrics.get("likes") or 0),
                "impressions": int(metrics.get("views") or 0),
                "reposts": int(metrics.get("reposts") or 0),
                "num_comments": int(metrics.get("replies") or 0),
            },
            content_hash=compute_content_hash(title, canon_url),
            published_at=pub_ts,
            first_seen_at=seen_ts,
        )
        db.add(raw_item)
        db.flush()

        ev = cluster_item_into_event(db, raw_item, bridge_source)
        if not post.is_official:
            link = db.scalar(
                select(EventItem).where(EventItem.event_id == ev.id, EventItem.raw_item_id == raw_item.id)
            )
            if link is not None:
                link.role = "community"
                db.flush()
                recompute_event_aggregates(db, ev)

        if title_zh and not ev.title_zh:
            ev.title_zh = title_zh
        if excerpt_zh and not ev.summary_zh:
            ev.summary_zh = excerpt_zh

        post.event_id = ev.id
        post.raw_item_id = raw_item.id
        promoted += 1

    if promoted:
        bridge_source.total_items = (bridge_source.total_items or 0) + promoted
        db.commit()
    return promoted
