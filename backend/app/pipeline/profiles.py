"""Processing Profiles (news / creator / research) loader, ranker, and AI/rule renderer."""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.models import Event, Source
from app.pipeline.deep_reader import clean_summary_text, extract_hard_signals
from app.pipeline.quota import QuotaPolicy, apply_quota, event_platform_key, event_source_key

logger = logging.getLogger("aihot.profiles")

PROFILES_DIR = Path(__file__).resolve().parents[2] / "profiles"
VALID_PROFILES = ("news", "creator", "research")

_URL_KIND_RULES: tuple[tuple[str, str], ...] = (
    ("arxiv.org", "paper"),
    ("github.com", "repo"),
    ("huggingface.co", "model_or_dataset"),
)

_CREATOR_ANGLE_TEMPLATES: dict[str, list[str]] = {
    "model_release": [
        "能力与定价横评：对比同类旗舰模型在推理速度、API 成本和真实任务上的差异",
        "开发者迁移清单：哪些场景值得立刻切换，哪些场景还需观望稳定性",
    ],
    "ai_coding": [
        "工程效率实测：把该更新放入真实代码库重构/修 Bug 工作流里跑一遍前后对比",
        "工具格局拆解：对 Cursor / Claude Code / Codex 生态位和付费意愿的影响",
    ],
    "agent": [
        "落地边界拆解：这项 Agent 能力解决了哪个真实卡点，权限与容错护栏怎么设计",
        "工作流模板化：总结成普通开发者 10 分钟可复刻的实操步骤",
    ],
    "opensource": [
        "本地部署门槛算账：显存需求、推理吞吐与云端 API 成本临界点",
        "闭源替代度评估：开源生态距离一线商业模型的真实差距缩小了多少",
    ],
    "research": [
        "白话拆解论文核心：用 3 张图/3 个类比讲清方法创新与局限",
        "工程转化预期：该技术距离进入下一代商业模型或开源框架还有多远",
    ],
    "product": [
        "产品体验拆解：对比传统工作流省掉哪几步，是否真的高频刚需",
        "商业模式观察：免费额度、订阅定价与留存护城河分析",
    ],
    "funding": [
        "估值与赛道信号：资本重注背后代表哪条细分路线开始收敛",
        "竞争格局映射：拿到弹药后对现有头部玩家的直接冲击面",
    ],
    "policy": [
        "合规红线速查：对出海团队、企业采购和模型商用授权的具体影响",
        "行业博弈视角：监管节奏与技术迭代速度之间的张力",
    ],
    "industry": [
        "趋势串联：结合近 30 天同类动态，提炼一条清晰的大主线",
        "反共识视角：多数人只看表层消息，真正值得留意的二阶变化是什么",
    ],
}

_CREATOR_CONTROVERSY_FALLBACK: dict[str, str] = {
    "model_release": "基准跑分提升是否能转化为真实复杂任务体验，定价与速率限制仍是争议焦点。",
    "ai_coding": "代码生成提速与代码可维护性、审查负担之间的平衡仍是开发者争论核心。",
    "agent": "自主执行权限扩大带来的安全可控性、成本不可预测与失败回滚成本备受关注。",
    "opensource": "“开放权重”与真正开源（含训练数据/代码）的边界及商用许可条款常引发讨论。",
    "research": "论文评测集表现与真实生产环境泛化能力之间是否存在过拟合分歧。",
    "product": "功能护城河是否容易被基础模型下一代原生能力直接吞噬。",
    "funding": "高估值与当前实际 ARR / 商业变现效率是否匹配。",
    "policy": "安全合规门槛提高是否会拉大巨头与中小团队/开源社区之间的不对称优势。",
    "industry": "短期叙事热度与企业真实落地 ROI 之间的落差值得持续验证。",
}


@dataclass(frozen=True)
class ProfileSpec:
    id: str
    name: str
    label_zh: str
    description: str
    target_audience: str
    prompt_markdown: str
    max_per_source: int = 3
    max_per_category: int = 4
    max_platform_share: float = 0.35
    min_importance: float = 0.0
    category_weights: dict[str, float] = field(default_factory=dict)
    output_fields: tuple[str, ...] = ()

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "label_zh": self.label_zh,
            "description": self.description,
            "target_audience": self.target_audience,
            "quota": {
                "max_per_source": self.max_per_source,
                "max_per_category": self.max_per_category,
                "max_platform_share": self.max_platform_share,
                "min_importance": self.min_importance,
            },
            "output_fields": list(self.output_fields),
        }


def _load_profile_from_disk(profile_id: str) -> ProfileSpec:
    folder = PROFILES_DIR / profile_id
    cfg_path = folder / "profile.json"
    md_path = folder / "profile.md"
    cfg: dict[str, Any] = {}
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    else:
        logger.warning("Processing profile config missing on disk: %s", cfg_path)
    if md_path.exists():
        prompt_md = md_path.read_text(encoding="utf-8").strip()
    else:
        logger.warning("Processing profile prompt missing on disk: %s", md_path)
        prompt_md = ""
    quota = cfg.get("quota") or {}
    return ProfileSpec(
        id=str(cfg.get("id") or profile_id),
        name=str(cfg.get("name") or profile_id.title()),
        label_zh=str(cfg.get("label_zh") or profile_id),
        description=str(cfg.get("description") or ""),
        target_audience=str(cfg.get("target_audience") or ""),
        prompt_markdown=prompt_md,
        max_per_source=max(1, int(quota.get("max_per_source") or 3)),
        max_per_category=max(1, int(quota.get("max_per_category") or 4)),
        max_platform_share=float(quota.get("max_platform_share") or 0.35),
        min_importance=float(quota.get("min_importance") or 0.0),
        category_weights={str(k): float(v) for k, v in (cfg.get("category_weights") or {}).items()},
        output_fields=tuple(str(x) for x in (cfg.get("output_fields") or [])),
    )


@lru_cache(maxsize=8)
def get_profile(name: str | None = None) -> ProfileSpec:
    key = (name or "news").strip().lower()
    if key not in VALID_PROFILES:
        key = "news"
    return _load_profile_from_disk(key)


def list_profiles() -> list[dict[str, Any]]:
    return [get_profile(pid).to_public_dict() for pid in VALID_PROFILES]


def resolve_source_profile(source: Source | None) -> str:
    if source and isinstance(source.config_json, dict):
        cand = str(source.config_json.get("profile") or "").strip().lower()
        if cand in VALID_PROFILES:
            return cand
    return "news"


def rank_events_for_profile(
    events: Sequence[Event],
    profile_name: str | None,
    *,
    limit: int,
    strict_quota: bool = False,
    quota_overrides: dict[str, Any] | None = None,
) -> list[Event]:
    """Re-rank and quota-balance events according to the selected Processing Profile."""
    spec = get_profile(profile_name)
    if not events or limit <= 0:
        return []

    filtered = [ev for ev in events if float(ev.importance_score or 0.0) >= spec.min_importance]
    if not filtered:
        filtered = list(events)

    if spec.id != "news" and spec.category_weights:
        def _profile_score(ev: Event) -> tuple[float, float]:
            base = float(ev.importance_score or 0.0)
            boost = float(spec.category_weights.get(ev.category or "", 0.0))
            source_affinity = 0.0
            for link in ev.item_links or []:
                if link.raw_item and link.raw_item.source:
                    if resolve_source_profile(link.raw_item.source) == spec.id:
                        source_affinity = 6.0
                        break
            return (base + boost + source_affinity, float(ev.heat_score or 0.0))

        ordered = sorted(filtered, key=_profile_score, reverse=True)
    else:
        ordered = list(filtered)

    ov = quota_overrides or {}
    max_per_source = int(ov.get("max_per_source") or spec.max_per_source)
    max_per_category = int(ov.get("max_per_category") or spec.max_per_category)
    max_platform_share = float(
        ov["max_x_share"] if "max_x_share" in ov and ov["max_x_share"] is not None else spec.max_platform_share
    )
    if spec.id != "news":
        # Respect profile-specific stricter caps when tighter than global defaults
        max_per_source = min(max_per_source, spec.max_per_source)

    policy = QuotaPolicy(
        limit=limit,
        max_per_source=max_per_source,
        max_per_category=max_per_category,
        max_platform_share=max_platform_share,
        strict=strict_quota,
    )
    return apply_quota(
        ordered,
        policy,
        source_key=event_source_key,
        category_key=lambda ev: ev.category or "industry",
        platform_key=event_platform_key,
    )


def _extract_papers_and_repos(ev: Event) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(url: str, label: str, kind: str) -> None:
        clean = (url or "").strip()
        if not clean or clean in seen:
            return
        seen.add(clean)
        found.append({"kind": kind, "label": label[:120], "url": clean})

    brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else {}
    repo_intel = brief.get("repo_intel") if isinstance(brief.get("repo_intel"), dict) else {}
    if repo_intel.get("repo"):
        slug = str(repo_intel["repo"]).strip()
        _add(f"https://github.com/{slug}", slug, "repo")

    urls_to_scan: list[tuple[str, str]] = []
    if ev.primary_url:
        urls_to_scan.append((ev.primary_url, ev.title_zh or ev.title))
    for link in ev.item_links or []:
        ri = link.raw_item
        if ri and ri.canonical_url:
            urls_to_scan.append((ri.canonical_url, ri.title_zh or ri.title))

    for url, title in urls_to_scan:
        low = url.lower()
        for host, kind in _URL_KIND_RULES:
            if host in low:
                _add(url, title, kind)
                break

    blob = f"{ev.title} {ev.summary or ''}"
    for m in re.finditer(r"https?://(?:arxiv\.org|github\.com|huggingface\.co)/[^\s)\]>\"']+", blob):
        u = m.group(0).rstrip(".,;:")
        low = u.lower()
        kind = next((k for h, k in _URL_KIND_RULES if h in low), "reference")
        _add(u, u.split("//", 1)[-1][:80], kind)

    return found[:6]


def build_event_profile_view(
    event: Event,
    profile_name: str | None = "news",
    *,
    prior_context: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build profile-specific lens for an Event, preferring LLM profile output with zero-key fallback."""
    spec = get_profile(profile_name)
    title = event.title_zh or event.title
    summary = clean_summary_text(title, event.summary_zh or event.summary or "")
    entities = list(event.entities_json or [])[:5]
    brief = event.deep_brief_json if isinstance(event.deep_brief_json, dict) else {}
    ai = event.ai_analysis_json if isinstance(event.ai_analysis_json, dict) else {}
    ai_profiles = ai.get("profiles") if isinstance(ai.get("profiles"), dict) else {}
    ai_lens = ai_profiles.get(spec.id) if isinstance(ai_profiles.get(spec.id), dict) else None
    signals = extract_hard_signals(f"{event.title} {event.summary or ''} {summary}")[:5]
    prior = list(prior_context or [])

    mode = "ai_profile" if ai_lens else ("ai_assisted" if ai else "rule_fallback")
    base: dict[str, Any] = {
        "profile": spec.id,
        "label_zh": spec.label_zh,
        "target_audience": spec.target_audience,
        "mode": mode,
        "summary": str((ai_lens or {}).get("summary") or summary or title),
        "prior_context": prior,
    }

    if spec.id == "creator":
        lead_ent = entities[0] if entities else "AI 行业"
        signal_bit = f"（关键指标：{signals[0]}）" if signals else ""
        cred_prefix = (
            "官方刚落锤"
            if event.credibility_status == "official_confirmed"
            else "代码/模型实锤"
            if event.credibility_status == "code_verified"
            else "多方信源同步跟进"
        )
        topic_hook = str(
            (ai_lens or {}).get("topic_hook")
            or f"{cred_prefix}：{lead_ent} 有新动作——{title}{signal_bit}，这对开发者和创作者意味着什么？"
        ).strip()

        angles: list[str] = []
        if ai_lens and isinstance(ai_lens.get("angles"), list):
            angles.extend(str(a).strip()[:180] for a in ai_lens["angles"] if str(a).strip())
        if not angles and isinstance(ai.get("recommended_post_angles"), list):
            angles.extend(str(a).strip()[:180] for a in ai["recommended_post_angles"] if str(a).strip())
        if len(angles) < 2:
            if ai.get("developer_impact"):
                angles.append(f"实操影响：{str(ai['developer_impact'])[:120]}")
            for tpl in _CREATOR_ANGLE_TEMPLATES.get(event.category, _CREATOR_ANGLE_TEMPLATES["industry"]):
                if tpl not in angles:
                    angles.append(tpl)
        if prior and len(angles) < 3:
            angles.append(f"时间线串联：结合 {prior[-1]['date']} 的前序动态「{prior[-1]['title'][:36]}」，讲清这一步的演进逻辑")

        controversies: list[str] = []
        if ai_lens and isinstance(ai_lens.get("controversy_points"), list):
            controversies.extend(str(c).strip()[:180] for c in ai_lens["controversy_points"] if str(c).strip())
        if not controversies:
            for field_name in ("alternative_perspectives", "omissions"):
                for item in (ai.get(field_name) or [])[:2]:
                    s_item = str(item).strip()
                    if s_item and s_item not in controversies:
                        controversies.append(s_item[:180])
        if not controversies:
            for op in (brief.get("opinion_synthesis") or [])[:2]:
                if isinstance(op, dict) and (op.get("summary") or op.get("point")):
                    controversies.append(str(op.get("summary") or op.get("point"))[:160])
                elif isinstance(op, str) and op.strip():
                    controversies.append(op.strip()[:160])
        if not controversies:
            controversies.append(
                _CREATOR_CONTROVERSY_FALLBACK.get(event.category, _CREATOR_CONTROVERSY_FALLBACK["industry"])
            )

        studio_seed_lines = [
            f"【选题钩子】{topic_hook}",
            f"【事实摘要】{base['summary']}",
            "【切入角度】" + "；".join(angles[:3]),
            "【争议/讨论点】" + "；".join(controversies[:2]),
        ]
        if prior:
            studio_seed_lines.append(
                "【近30天前情】" + "；".join(f"{p['date']} {p['title']}" for p in prior[:2])
            )

        base.update(
            {
                "topic_hook": topic_hook,
                "angles": angles[:3],
                "controversy_points": controversies[:3],
                "studio_seed": "\n".join(studio_seed_lines),
            }
        )
        return base

    if spec.id == "research":
        papers_and_repos = _extract_papers_and_repos(event)
        tech_details: list[str] = []
        if ai_lens and isinstance(ai_lens.get("technical_details"), list):
            tech_details.extend(str(t).strip()[:220] for t in ai_lens["technical_details"] if str(t).strip())
        if signals and not any(signals[0] in d for d in tech_details):
            tech_details.insert(0, f"硬指标信号：{' · '.join(signals)}")
        if len(tech_details) < 3:
            for para in (brief.get("detailed_paragraphs_zh") or [])[:2]:
                cleaned = clean_summary_text(title, str(para or ""))
                if cleaned and cleaned != summary and cleaned not in tech_details:
                    tech_details.append(cleaned[:220])
            if ai.get("core_change"):
                cc = f"核心变化：{str(ai['core_change'])[:180]}"
                if cc not in tech_details:
                    tech_details.append(cc)
        if not tech_details:
            tech_details.append(summary or "当前仅收录简要发布说明，建议查阅原始技术文档或仓库提交记录。")

        ent_text = "、".join(entities[:4]) or "通用 AI 系统"
        default_bg = f"归属 `{event.category}` 赛道，涉及主体：{ent_text}；已聚合 {event.source_count} 个独立信源、{event.item_count} 条追踪记录。"
        if prior:
            default_bg += f" 近 30 天已有 {len(prior)} 条关联前置进展可供横向对照。"
        background = str((ai_lens or {}).get("background") or default_bg).strip()
        open_q = str(
            (ai_lens or {}).get("open_question")
            or ai.get("watch_next")
            or "关注后续第三方复现评测、API 延迟稳定性与生产案例。"
        ).strip()

        base.update(
            {
                "background": background,
                "technical_details": tech_details[:4],
                "hard_signals": signals,
                "papers_and_repos": papers_and_repos,
                "verification_status": {
                    "credibility_status": event.credibility_status,
                    "source_count": int(event.source_count or 1),
                    "item_count": int(event.item_count or 1),
                    "open_question": open_q,
                },
            }
        )
        return base

    # Default 'news' profile
    base.update(
        {
            "hard_signals": signals[:3],
            "watch_next": str((ai_lens or {}).get("watch_next") or ai.get("watch_next") or ""),
        }
    )
    return base


def render_profile_markdown_lines(
    event: Event,
    profile_name: str | None,
    *,
    prior_context: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Render profile-specific Markdown bullets appended to an event entry in digests."""
    spec = get_profile(profile_name)
    view = build_event_profile_view(event, spec.id, prior_context=prior_context)
    lines: list[str] = []

    if spec.id == "creator":
        lines.append(f"- **选题钩子**：{view['topic_hook']}")
        if view.get("angles"):
            lines.append(f"- **切入角度**：{' ｜ '.join(view['angles'][:2])}")
        if view.get("controversy_points"):
            lines.append(f"- **争议讨论点**：{view['controversy_points'][0]}")
    elif spec.id == "research":
        lines.append(f"- **技术背景**：{view['background']}")
        if view.get("technical_details"):
            lines.append(f"- **技术细节**：{view['technical_details'][0]}")
        if view.get("papers_and_repos"):
            refs = " · ".join(f"[{r['label']}]({r['url']})" for r in view["papers_and_repos"][:3])
            lines.append(f"- **关联论文/仓库**：{refs}")

    if prior_context:
        recap_parts = []
        for p in prior_context[:2]:
            kind_tag = "社区讨论" if p.get("kind") == "discourse" else ("一手速递" if p.get("kind") == "express" else "")
            prefix = f"[{kind_tag}] " if kind_tag else ""
            recap_parts.append(f"{p['date']} {prefix}《{p['title'][:40]}》")
        lines.append(f"- **近 30 天前情**：{'；'.join(recap_parts)}")

    return lines
