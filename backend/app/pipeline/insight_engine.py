from __future__ import annotations

import asyncio
import hashlib
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.crawler.github_deep import fetch_repo_deep_intel
from app.database import utc_now
from app.models import Event, EventItem, ExpressPost, RawItem
from app.pipeline.clustering import find_related_discussions
from app.pipeline.deep_reader import (
    extract_hard_signals,
    fetch_full_article_paragraphs,
    is_foreign_non_zh_en,
    is_low_quality_summary,
)
from app.pipeline.extractor import detect_language
from app.pipeline.translator import translate_texts_en_to_zh

_GITHUB_URL_REPO_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)

_CATEGORY_INSIGHT_FRAMES: dict[str, dict[str, str]] = {
    "model_release": {
        "tech": "模型代际与性价比曲线再次移动：关键不只看纸面榜单，更要看延迟、单位 Token 成本、工具调用稳定性与上下文退化率。",
        "industry": "底座能力快速商品化，单纯靠「对话问答」建立护城河越来越难，竞争焦点正向工作流集成、垂直数据闭环与推理成本效率转移。",
        "risk": "官方发布通常会突出优势基准，实际业务落地仍需警惕真实长上下文幻觉、速率限制、区域合规与供应商锁定成本。",
        "watch": "建议重点跟踪未来 72 小时独立开发者在真实生产任务中的盲测对比、第三方评测榜更新，以及主要竞品的价格与能力回应。",
    },
    "ai_coding": {
        "tech": "AI 编程工具正从「单文件补全」全面迈向「多文件自主代理（Agentic Coding）」，工作流中断恢复、沙箱权限边界与上下文精准召回是核心分水岭。",
        "industry": "终端 CLI Agent 与 IDE 原生代理正在重构软件工程交付链路，研发团队的效率瓶颈正从「写代码」转向「需求拆解、架构审查与自动化验证」。",
        "risk": "高频迭代伴随破坏性变更、Token 消耗不可控与生成代码隐蔽缺陷，引入团队前需要配合自动化测试与最小权限沙箱约束。",
        "watch": "关注 SWE-bench / 真实大型仓库修复率、上下文缓存折扣力度，以及开发团队在 CI/CD 中接入 Agent 的稳定性反馈。",
    },
    "agent": {
        "tech": "Agent 系统的工程难题已从「能否调用工具」演进到「长程状态记忆、失败回滚、MCP 协议互联与确定性护栏」。",
        "industry": "谁能沉淀高频、可复用的技能生态与低摩擦接入协议，谁就能把一次性 Demo 变成真正留存的生产力入口。",
        "risk": "自主执行权限放大了提示词注入、越权操作与成本失控风险，缺乏审计日志与人工确认阀值的 Agent 难以进入企业核心链路。",
        "watch": "持续观察 MCP / Skill 标准兼容性、真实多步任务完成率，以及社区二次开发插件生态的活跃度。",
    },
    "opensource": {
        "tech": "开源权重与推理引擎的演进正在把原本昂贵的云端能力下放到单卡/私有化环境，量化精度、跨后端算子支持（CUDA/Vulkan/Metal）与部署门槛决定了真实普及速度。",
        "industry": "开源生态是企业规避单一闭源厂商涨价与停服风险的关键压舱石，也直接推动了端侧 AI 与私有知识库方案的爆发。",
        "risk": "开源项目高 Star 增长不等于生产可用：需核查维护者响应速度、许可证（MIT/Apache vs AGPL/非商用限制）以及真实显存与吞吐开销。",
        "watch": "观察接下来 1-2 周 Issue 解决效率、Hugging Face 下载曲线、Ollama/vLLM/llama.cpp 等主流推理栈的官方适配速度。",
    },
    "research": {
        "tech": "前沿论文的核心价值在于揭示下一代架构或训练范式的效率上限（如推理时扩展、强化学习对齐、稀疏注意力或数据合成方法）。",
        "industry": "学术突破通常领先主流商业产品 3-9 个月，提前看懂方法论变化有助于判断哪些技术路线具备长期复利，而非短期工程堆料。",
        "risk": "论文实验往往基于受控基准与理想算力假设，未开源代码或缺少消融实验的结论需要谨慎对待，避免直接外推到生产效果。",
        "watch": "跟踪开源复现仓库、Hugging Face Daily Papers 社区讨论以及头部实验室是否将该思路吸收到下一代模型训练中。",
    },
    "policy": {
        "tech": "监管与合规要求正在直接影响模型权重发布方式、水印/溯源机制、训练数据审计以及推理端内容安全过滤架构。",
        "industry": "政策博弈的深层本质是「前沿闭源巨头」与「开源社区及中小企业」之间的生态话语权分配，任何权重管控或 KYC 门槛都会重塑全球 AI 产业格局。",
        "risk": "法案草案与最终落地往往存在巨大变数，但企业级客户会提前收紧采购合规审查，跨区域服务需预留本地化与开源替代预案。",
        "watch": "持续跟踪听证会与立法推进节点、开源基金会及行业协会的公开表态，以及云厂商合规条款调整。",
    },
    "funding": {
        "tech": "大额资本流向往往锚定算力集群、世界模型或垂直数据闭环等高壁垒方向，意味着相关基础设施与人才争夺将进一步白热化。",
        "industry": "一级市场与 IPO 预期正在重构 AI 估值坐标：投资人正从「讲通用大模型故事」转向严格拷问 ARR 留存、毛利率与推理成本结构。",
        "risk": "高估值传闻或媒体爆料在官方确认前存在口径偏差，且高额融资也可能伴随更激进的商业化变现与免费额度收缩。",
        "watch": "等待官方公告或监管披露文件核实关键条款，并关注资金到位后的算力扩张、并购或核心产品发布节奏。",
    },
    "product": {
        "tech": "产品与 API 层面的关键突破通常体现在更低的集成摩擦、更透明的定价阶梯以及更自然的多模态交互体验。",
        "industry": "当底层模型差距收窄，产品体验、生态联动与单位经济模型成为决定用户是否愿意迁移并长期付费的胜负手。",
        "risk": "新功能上线初期常存在区域限制、灰度排队或隐藏计费项，替换现有生产链路前建议先做小流量灰度压测。",
        "watch": "关注开发者社区的真实账单对比、SDK 生态跟进速度，以及竞品在同等价位段的功能补齐。",
    },
    "industry": {
        "tech": "行业拐点信号往往藏在开发者真实迁移行为、工程痛点吐槽与开源工具热度变化之中。",
        "industry": "AI 行业正在经历从「尝鲜红利期」向「ROI 兑现期」切换，真正能解决具体业务闭环而非制造焦虑的产品才会穿越周期。",
        "risk": "社区热议容易出现情绪放大与立场极化，做技术选型或商业判断时应同时核对一手官方文档与多方实测样本。",
        "watch": "结合多源报道与一线开发者后续复盘，验证该趋势是短期话题脉冲还是持续数月的结构性变化。",
    },
}


def _extract_repo_slug_from_event(event: Event) -> str | None:
    for link in event.item_links or []:
        ri = link.raw_item
        if ri and isinstance(ri.raw_metrics_json, dict) and ri.raw_metrics_json.get("repo"):
            return str(ri.raw_metrics_json["repo"])
    m = _GITHUB_URL_REPO_RE.search(event.primary_url or "")
    if m:
        slug = m.group(1).rstrip("/")
        if not slug.lower().endswith((".git",)) and "/" in slug:
            return slug
    return None


def _collect_opinion_quotes(event: Event, related_discussions: list[RawItem]) -> list[dict[str, Any]]:
    """Harvest stance-tagged deep community comments from event items and related discourse threads."""
    quotes: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add_from_raw(ri: RawItem):
        metrics = ri.raw_metrics_json or {}
        src_name = ri.source.name if ri.source else "社区热议"
        disc_url = ri.discussion_url or metrics.get("hn_url") or ri.canonical_url
        pts = metrics.get("points")
        tcs = metrics.get("top_comments") or []
        for c in tcs:
            if not isinstance(c, dict):
                continue
            author = str(c.get("author") or "").strip()
            text_zh = str(c.get("text_zh") or "").strip()
            text_en = str(c.get("text") or "").strip()
            body = text_zh or text_en
            if not author or len(body) < 18 or is_foreign_non_zh_en(body):
                continue
            dedupe_key = f"{author.lower()}:{body[:40]}"
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            platform = str(c.get("platform") or metrics.get("platform") or src_name).strip() or src_name
            stable_key = hashlib.sha1(f"{src_name}:{author}:{body[:60]}".encode("utf-8")).hexdigest()[:12]
            quotes.append(
                {
                    "key": stable_key,
                    "platform": platform,
                    "stance": str(c.get("stance") or "社区观点"),
                    "author": author,
                    "source": src_name,
                    "quote_zh": body[:480],
                    "quote_en": text_en[:480] if text_en and text_en != body else "",
                    "url": disc_url,
                    "points": pts,
                    "replies": c.get("replies", 0),
                }
            )

        # Also include high-substance Chinese/English independent essay/V2EX/Lobsters/Dev.to discourse posts
        if not tcs and (ri.content_kind == "discourse") and (ri.excerpt_zh or ri.excerpt):
            body = (ri.excerpt_zh or ri.excerpt or "").strip()
            if len(body) >= 35 and not is_foreign_non_zh_en(body) and not is_low_quality_summary(ri.title_zh or ri.title, body):
                author = (ri.author or src_name).strip()
                dedupe_key = f"{src_name.lower()}:{ri.id}"
                if dedupe_key not in seen_keys:
                    seen_keys.add(dedupe_key)
                    platform = str(metrics.get("platform") or src_name).strip() or src_name
                    stable_key = hashlib.sha1(f"{src_name}:{author}:{body[:60]}".encode("utf-8")).hexdigest()[:12]
                    raw_en = (ri.excerpt or "").strip()
                    quotes.append(
                        {
                            "key": stable_key,
                            "platform": platform,
                            "stance": "实测与专栏" if "评测" in src_name or "Willison" in src_name or "Space" in src_name else "社区讨论",
                            "author": author,
                            "source": src_name,
                            "quote_zh": body[:420],
                            "quote_en": raw_en[:420] if raw_en and raw_en != body else "",
                            "url": disc_url,
                            "points": pts,
                            "replies": metrics.get("num_comments", 0),
                        }
                    )

    for link in event.item_links or []:
        if link.raw_item:
            _add_from_raw(link.raw_item)
    for d in related_discussions:
        _add_from_raw(d)

    # Prefer stance & platform diversity in top 8
    diverse: list[dict[str, Any]] = []
    used_stances: set[str] = set()
    used_platforms: set[str] = set()
    rest: list[dict[str, Any]] = []
    for q in quotes:
        if len(diverse) < 8 and (q["stance"] not in used_stances or q["platform"] not in used_platforms):
            diverse.append(q)
            used_stances.add(q["stance"])
            used_platforms.add(q["platform"])
        else:
            rest.append(q)
    for q in rest:
        if len(diverse) >= 8:
            break
        diverse.append(q)
    return diverse


def _synthesize_takeaways(
    event: Event | None,
    paragraphs_zh: list[str],
    release_highlights_zh: list[str],
    feature_highlights_zh: list[str],
    hard_signals: list[str],
) -> list[str]:
    takeaways: list[str] = []
    seen: set[str] = set()

    def _push(txt: str):
        clean = re.sub(r"\s+", " ", (txt or "").strip())
        if len(clean) < 12:
            return
        k = clean[:32].lower()
        if k in seen:
            return
        seen.add(k)
        takeaways.append(clean[:200])

    for item in release_highlights_zh[:4]:
        _push(f"版本更新：{item}")
    for item in feature_highlights_zh[:4]:
        _push(f"核心能力：{item}")

    if len(takeaways) < 4:
        for para in paragraphs_zh:
            # Split into crisp Chinese/English sentences
            sents = [s.strip() for s in re.split(r"[。！？!?]\s+|\n+", para) if len(s.strip()) >= 22]
            for s in sents:
                _push(s)
                if len(takeaways) >= 5:
                    break
            if len(takeaways) >= 5:
                break

    if hard_signals and len(takeaways) < 5:
        _push(f"关键数据与规格信号：{' · '.join(hard_signals[:5])}")

    return takeaways[:5]


def _prepare_event_snapshot(db: Session, event: Event) -> dict[str, Any]:
    """Extract an immutable, DB-free snapshot for safe concurrent remote enrichment."""
    raw_items = [l.raw_item for l in (event.item_links or []) if l.raw_item is not None]
    related_discussions = find_related_discussions(db, event, limit=6)
    repo_slug = _extract_repo_slug_from_event(event)

    repo_intel: dict[str, Any] | None = None
    release_highlights_en: list[str] = []
    raw_excerpt_entries: list[dict[str, Any]] = []

    for ri in raw_items:
        m = ri.raw_metrics_json or {}
        if isinstance(m.get("repo_intel"), dict) and m["repo_intel"].get("repo"):
            ri_copy = dict(m["repo_intel"])
            for list_key in ("feature_highlights", "feature_highlights_zh", "release_highlights_zh", "topics"):
                if isinstance(ri_copy.get(list_key), list):
                    ri_copy[list_key] = list(ri_copy[list_key])
            repo_intel = ri_copy
        if isinstance(m.get("release_highlights"), list):
            for h in m["release_highlights"]:
                if h and str(h) not in release_highlights_en:
                    release_highlights_en.append(str(h))
        raw_excerpt_entries.append(
            {
                "canonical_url": ri.canonical_url or "",
                "excerpt": (ri.excerpt or "").strip(),
                "excerpt_zh": (ri.excerpt_zh or "").strip(),
                "metadata_only": bool(m.get("metadata_only")),
            }
        )

    opinion_synthesis = _collect_opinion_quotes(event, related_discussions)

    return {
        "id": event.id,
        "title": event.title or "",
        "title_zh": event.title_zh or "",
        "summary": event.summary or "",
        "summary_zh": event.summary_zh or "",
        "category": event.category or "industry",
        "credibility_status": event.credibility_status or "unverified",
        "source_count": int(event.source_count or 1),
        "entities_json": list(event.entities_json or []),
        "primary_url": event.primary_url or "",
        "has_ai_analysis": bool(event.ai_analysis_json),
        "repo_slug": repo_slug,
        "repo_intel": repo_intel,
        "release_highlights_en": release_highlights_en,
        "raw_excerpt_entries": raw_excerpt_entries,
        "opinion_synthesis": opinion_synthesis,
    }


async def _build_brief_from_snapshot(
    snapshot: dict[str, Any],
    *,
    fetch_remote: bool = True,
) -> dict[str, Any]:
    """Perform all remote HTTP fetches & pure brief assembly without touching any SQLAlchemy Session."""
    repo_slug: str | None = snapshot["repo_slug"]
    repo_intel: dict[str, Any] | None = dict(snapshot["repo_intel"]) if snapshot["repo_intel"] else None
    release_highlights_en: list[str] = list(snapshot["release_highlights_en"])

    # 1. Fetch GitHub repo_intel if applicable
    if repo_slug and fetch_remote and (not repo_intel or not repo_intel.get("readme_overview")):
        fetched_repo = await fetch_repo_deep_intel(
            repo_slug,
            stars_today=int((repo_intel or {}).get("stars_today") or 0),
            known_stars=int((repo_intel or {}).get("stars") or 0),
            known_forks=int((repo_intel or {}).get("forks") or 0),
            known_language=str((repo_intel or {}).get("language") or ""),
            known_desc=str((repo_intel or {}).get("about") or ""),
        )
        if fetched_repo:
            repo_intel = dict(fetched_repo)

    # 2. Gather article full text when existing excerpts are short/truncated and URL is a news/blog article
    pre_paired_zh: list[tuple[str, str]] = []
    raw_paras_en: list[str] = []
    full_text_fetched = False

    for entry in snapshot["raw_excerpt_entries"]:
        ex_zh = entry["excerpt_zh"]
        ex = entry["excerpt"]
        if ex_zh and len(ex_zh) >= 30 and not is_low_quality_summary(snapshot["title_zh"] or snapshot["title"], ex_zh) and detect_language(ex_zh) == "zh":
            orig = ex if (ex and len(ex) >= 20 and not is_low_quality_summary(snapshot["title"], ex)) else ex_zh
            pre_paired_zh.append((ex_zh, orig))
        elif ex and len(ex) >= 30 and not is_low_quality_summary(snapshot["title"], ex):
            if detect_language(ex) == "zh":
                pre_paired_zh.append((ex, ex))
            else:
                raw_paras_en.append(ex)

    existing_text_len = sum(len(zh) for zh, _ in pre_paired_zh) + sum(len(p) for p in raw_paras_en)
    looks_truncated = any(p.endswith(("...", "…")) for p in [zh for zh, _ in pre_paired_zh] + raw_paras_en)

    # Respect metadata_only per source URL, while allowing full-text extraction from non-metadata_only sibling coverage
    fetch_url = ""
    primary_is_meta = any(
        entry["canonical_url"] == snapshot["primary_url"] and entry["metadata_only"]
        for entry in snapshot["raw_excerpt_entries"]
    )
    if snapshot["primary_url"] and not primary_is_meta:
        fetch_url = snapshot["primary_url"]
    else:
        for entry in snapshot["raw_excerpt_entries"]:
            if entry["canonical_url"] and not entry["metadata_only"]:
                fetch_url = entry["canonical_url"]
                break

    article_paras_en: list[str] = []
    article_paras_zh: list[tuple[str, str]] = []
    if fetch_remote and fetch_url and not repo_slug and (existing_text_len < 420 or looks_truncated):
        article = await fetch_full_article_paragraphs(fetch_url, max_paragraphs=5)
        if article.get("ok") and article.get("paragraphs"):
            full_text_fetched = True
            for p in article["paragraphs"]:
                p_clean = str(p or "").strip()
                if not p_clean:
                    continue
                if detect_language(p_clean) == "zh":
                    if all(existing_zh != p_clean for existing_zh, _ in article_paras_zh):
                        article_paras_zh.append((p_clean, p_clean))
                else:
                    if p_clean not in article_paras_en:
                        article_paras_en.append(p_clean)

    merged_paras_en: list[str] = []
    for p in article_paras_en + raw_paras_en:
        if p not in merged_paras_en:
            merged_paras_en.append(p)

    merged_paired_zh: list[tuple[str, str]] = []
    seen_zh_exact: set[str] = set()
    for zh_p, orig_p in article_paras_zh + pre_paired_zh:
        if zh_p not in seen_zh_exact:
            seen_zh_exact.add(zh_p)
            merged_paired_zh.append((zh_p, orig_p))

    # 3. Collect English pieces to translate (skip remote translate calls when fetch_remote=False and Chinese summary exists)
    to_translate: list[str] = []
    para_en_slice = merged_paras_en[:5] if (fetch_remote or not merged_paired_zh) else []
    to_translate.extend(para_en_slice)

    readme_idx = -1
    if repo_intel and repo_intel.get("readme_overview") and not repo_intel.get("readme_overview_zh") and fetch_remote:
        readme_idx = len(to_translate)
        to_translate.append(str(repo_intel["readme_overview"])[:700])

    about_idx = -1
    if repo_intel and repo_intel.get("about") and not repo_intel.get("about_zh") and fetch_remote:
        about_idx = len(to_translate)
        to_translate.append(str(repo_intel["about"])[:360])

    feat_start = len(to_translate)
    raw_feats = [str(f) for f in ((repo_intel or {}).get("feature_highlights") or [])[:5]] if fetch_remote else []
    feat_count = len(raw_feats) if (repo_intel and not repo_intel.get("feature_highlights_zh")) else 0
    if feat_count:
        to_translate.extend(raw_feats)

    rel_start = len(to_translate)
    rel_slice = release_highlights_en[:5] if fetch_remote else []
    to_translate.extend(rel_slice)

    translated_batch = await translate_texts_en_to_zh(to_translate) if (to_translate and fetch_remote) else list(to_translate)

    translated_paras = translated_batch[: len(para_en_slice)]
    if repo_intel is not None:
        if readme_idx >= 0 and readme_idx < len(translated_batch):
            repo_intel["readme_overview_zh"] = translated_batch[readme_idx]
        if about_idx >= 0 and about_idx < len(translated_batch):
            repo_intel["about_zh"] = translated_batch[about_idx]
        if feat_count > 0:
            repo_intel["feature_highlights_zh"] = translated_batch[feat_start : feat_start + feat_count]
        if rel_slice:
            repo_intel["release_highlights_zh"] = translated_batch[rel_start : rel_start + len(rel_slice)]

    release_highlights_zh = (
        translated_batch[rel_start : rel_start + len(rel_slice)]
        if rel_slice
        else list((repo_intel or {}).get("release_highlights_zh") or [])
    )
    feature_highlights_zh = list((repo_intel or {}).get("feature_highlights_zh") or [])

    # 4. Assemble clean, non-duplicate, 1-to-1 aligned bilingual detailed paragraphs
    detailed_paragraphs_zh: list[str] = []
    detailed_paragraphs_original: list[str] = []
    seen_para: set[str] = set()

    def _add_para(zh_p: str, orig_p: str | None = None):
        c_zh = re.sub(r"\s+", " ", (zh_p or "").strip())
        if len(c_zh) < 28:
            return
        if is_low_quality_summary(snapshot["title_zh"] or snapshot["title"], c_zh):
            return
        if is_foreign_non_zh_en(c_zh):
            return
        if "完整变更日志" in c_zh and len(c_zh) < 120:
            return
        key = c_zh[:45].lower()
        if key in seen_para:
            return
        seen_para.add(key)
        c_orig = re.sub(r"\s+", " ", (orig_p or "").strip()) or c_zh
        detailed_paragraphs_zh.append(c_zh)
        detailed_paragraphs_original.append(c_orig)

    if repo_intel:
        if repo_intel.get("about_zh"):
            _add_para(
                f"项目定位：{repo_intel['about_zh']}",
                str(repo_intel.get("about") or repo_intel["about_zh"]),
            )
        if repo_intel.get("readme_overview_zh"):
            _add_para(
                str(repo_intel["readme_overview_zh"]),
                str(repo_intel.get("readme_overview") or repo_intel["readme_overview_zh"]),
            )
        if release_highlights_zh:
            rel_zh_line = "本次版本核心变动包括：" + "；".join(release_highlights_zh[:4]) + "。"
            rel_orig_line = "; ".join(release_highlights_en[:4]) if release_highlights_en else rel_zh_line
            _add_para(rel_zh_line, rel_orig_line)

    # Prefer full extracted paragraphs first, then existing Chinese pairs
    for zh_p, orig_en_p in zip(translated_paras, para_en_slice):
        _add_para(zh_p, orig_en_p)
    for zh_p, orig_p in merged_paired_zh:
        _add_para(zh_p, orig_p)
    if not detailed_paragraphs_zh and (snapshot["summary_zh"] or snapshot["summary"]):
        zh_fb = snapshot["summary_zh"] or snapshot["summary"]
        orig_fb = snapshot["summary"] or snapshot["summary_zh"]
        _add_para(zh_fb, orig_fb)

    detailed_paragraphs_zh = detailed_paragraphs_zh[:5]
    detailed_paragraphs_original = detailed_paragraphs_original[:5]

    if detailed_paragraphs_original:
        original_language = "zh" if all(detect_language(p) == "zh" for p in detailed_paragraphs_original) else "en"
    else:
        fallback_lang_src = snapshot["summary"] or snapshot["title"]
        original_language = "zh" if detect_language(fallback_lang_src) == "zh" else "en"

    # 5. Extract hard signals across raw English + Chinese corpus
    signal_corpus = " ".join(
        [snapshot["title"], snapshot["summary"], *merged_paras_en, *detailed_paragraphs_zh]
        + ([f"{repo_intel.get('stars', 0):,} stars"] if repo_intel and repo_intel.get("stars") else [])
    )
    hard_signals = extract_hard_signals(signal_corpus, limit=6)
    if repo_intel:
        if repo_intel.get("stars"):
            star_sig = f"⭐ {int(repo_intel['stars']):,} Stars"
            if star_sig not in hard_signals:
                hard_signals.insert(0, star_sig)
        if repo_intel.get("stars_today"):
            delta_sig = f"🔥 今日 +{int(repo_intel['stars_today']):,} Stars"
            if delta_sig not in hard_signals:
                hard_signals.insert(1 if hard_signals else 0, delta_sig)
        if repo_intel.get("language"):
            lang_sig = str(repo_intel["language"])
            if lang_sig not in hard_signals:
                hard_signals.append(lang_sig)
    hard_signals = hard_signals[:6]

    # 6. Collect deep multi-stance community opinions (prepared in snapshot)
    opinion_synthesis: list[dict[str, Any]] = list(snapshot["opinion_synthesis"])

    # 7. Synthesize deep takeaways & grounded Chinese editorial reflections
    key_takeaways_zh = _synthesize_takeaways(
        None,
        detailed_paragraphs_zh,
        release_highlights_zh,
        feature_highlights_zh,
        hard_signals,
    )

    frame = _CATEGORY_INSIGHT_FRAMES.get(snapshot["category"], _CATEGORY_INSIGHT_FRAMES["industry"])
    entities_str = " / ".join((snapshot["entities_json"] or [])[:4]) or "AI 行业"
    source_count = snapshot["source_count"]
    src_str = f"已由 {source_count} 个独立信息源交叉追踪" if source_count >= 2 else "目前来自单源首发追踪"
    cred_note = {
        "official_confirmed": "属于大厂官方一手确认消息，信息确定性最高",
        "code_verified": "已有公开代码仓库/版本发布实锤，可直接复现验证",
        "multi_source": "已获多家媒体与社区交叉印证",
        "community_buzz": "源自一线开发者社区高热度讨论，反映真实痛点与情绪风向",
        "unverified": "目前为早期报道信号，建议结合后续官方声明核验",
    }.get(snapshot["credibility_status"], "")

    core_value_zh = f"聚焦 {entities_str}：{cred_note}（{src_str}）。"
    if hard_signals:
        core_value_zh += f" 关键量化信号包括 {'、'.join(hard_signals[:3])}。"
    elif key_takeaways_zh:
        core_value_zh += f" 核心进展在于「{key_takeaways_zh[0][:90]}」。"

    tech_implication_zh = frame["tech"]
    if repo_intel and repo_intel.get("repo"):
        lang_hint = f"（主力技术栈：{repo_intel['language']}）" if repo_intel.get("language") else ""
        tech_implication_zh = (
            f"开源项目 {repo_intel['repo']}{lang_hint} 受到社区高度关注。{frame['tech']}"
        )

    industry_reflection_zh = frame["industry"]
    if opinion_synthesis:
        stances = sorted({o["stance"] for o in opinion_synthesis})
        industry_reflection_zh += f" 社区一线讨论已围绕「{' / '.join(stances[:3])}」展开多维碰撞，值得结合下方原声热评判断真实口碑。"

    risks_and_limits_zh = frame["risk"]
    critical_ops = [o for o in opinion_synthesis if o["stance"] == "批判质疑"]
    if critical_ops:
        risks_and_limits_zh += f" 社区质疑焦点提示（@{critical_ops[0]['author']}）：{critical_ops[0]['quote_zh'][:110]}…"

    # Build event-specific rule hints (explicitly labeled as source="rule_hint", distinct from user reflections)
    ev_title_clean = (snapshot["title_zh"] or snapshot["title"]).strip()
    one_liner_zh = (
        f"{ev_title_clean[:42]}"
        + (f"（{' · '.join(hard_signals[:2])}）" if hard_signals else "")
    )[:110]

    original_reflections: list[dict[str, str]] = []
    if repo_intel and repo_intel.get("repo"):
        stars_txt = f"累计 {int(repo_intel['stars']):,} Stars" if repo_intel.get("stars") else ""
        today_txt = f"单日新增 +{int(repo_intel['stars_today']):,}" if repo_intel.get("stars_today") else ""
        metric_join = "、".join([x for x in (stars_txt, today_txt) if x]) or "热度快速爬升"
        original_reflections.append(
            {
                "angle": "反共识/信息差",
                "text": f"看开源项目别只看 {repo_intel['repo']} {metric_join} 的表象，真正值得关注的是它切中的具体工程痛点——"
                f"{(repo_intel.get('about_zh') or key_takeaways_zh[0] if key_takeaways_zh else ev_title_clean)[:85]}。",
                "source": "rule_hint",
            }
        )
        if repo_intel.get("install_hint"):
            original_reflections.append(
                {
                    "angle": "工程/实操视角",
                    "text": f"如果你也在做 {entities_str} 相关落地，这个仓库可以直接本地跑通验证（`{repo_intel['install_hint']}`），先测稳定性和权限边界再决定是否进生产。",
                    "source": "rule_hint",
                }
            )
    else:
        sig_note = f"（核心信号：{'、'.join(hard_signals[:3])}）" if hard_signals else ""
        original_reflections.append(
            {
                "angle": "信息差提炼",
                "text": f"关于「{ev_title_clean[:36]}」{sig_note}，表面是单次动态更新，底层反映的是 {entities_str} 正在重塑成本与能力基线。",
                "source": "rule_hint",
            }
        )
        if opinion_synthesis:
            op0 = opinion_synthesis[0]
            original_reflections.append(
                {
                    "angle": "结合社区实测",
                    "text": f"翻完 {op0['source']} 社区讨论，@{op0['author']} 的「{op0['stance']}」视角很点题：官方宣传和真实工程账本之间，往往隔着延迟、锁死与隐形成本。",
                    "source": "rule_hint",
                }
            )

    original_reflections.append(
        {
            "angle": "趋势判断",
            "text": f"接下来 2 周盯紧三个信号：真实开发者复测反馈、主要竞品的对标动作，以及它能否从尝鲜流量转化成稳定留存。",
            "source": "rule_hint",
        }
    )

    recommended_post_angles = [
        f"信息差角度：拆解「{ev_title_clean[:28]}」背后的核心数字与变化",
        f"正反碰撞角度：结合一线社区实测与质疑，给开发者一份冷静避坑清单",
    ]

    return {
        "mode": "ai_enhanced" if snapshot["has_ai_analysis"] else "deep_rule_v2",
        "one_liner_zh": one_liner_zh,
        "detailed_paragraphs_zh": detailed_paragraphs_zh,
        "detailed_paragraphs_original": detailed_paragraphs_original,
        "original_language": original_language,
        "key_takeaways_zh": key_takeaways_zh,
        "hard_signals": hard_signals,
        "core_value_zh": core_value_zh,
        "tech_implication_zh": tech_implication_zh,
        "industry_reflection_zh": industry_reflection_zh,
        "risks_and_limits_zh": risks_and_limits_zh,
        "watch_next_zh": frame["watch"],
        "opinion_synthesis": opinion_synthesis,
        "original_reflections": original_reflections[:3],
        "recommended_post_angles": recommended_post_angles,
        "repo_intel": repo_intel,
        "full_text_fetched": full_text_fetched,
        "v3_clean": True,
        "enriched_at": utc_now().isoformat(),
    }


def _apply_brief_to_event(event: Event, brief: dict[str, Any], db: Session | None = None) -> None:
    """Persist computed deep_brief_json onto an attached Event ORM instance and backfill clean summaries."""
    event.deep_brief_json = brief
    detailed_paragraphs_zh = brief.get("detailed_paragraphs_zh") or []
    ev_title = event.title_zh or event.title
    if detailed_paragraphs_zh:
        rich_summary = " ".join(detailed_paragraphs_zh[:2])[:680]
        cur_low = is_low_quality_summary(ev_title, event.summary_zh or "")
        if cur_low or len(rich_summary) > len(event.summary_zh or "") + 25:
            event.summary_zh = rich_summary
            if is_low_quality_summary(event.title, event.summary or ""):
                orig_paras = brief.get("detailed_paragraphs_original") or []
                if orig_paras:
                    event.summary = " ".join(orig_paras[:2])[:680]
        # Backfill linked ExpressPost if its body was thin/title-only or junk
        if db is not None:
            linked_posts = db.scalars(select(ExpressPost).where(ExpressPost.event_id == event.id)).all()
            for ep in linked_posts:
                ep_text = (ep.translated_text or ep.original_text or "").strip()
                if is_low_quality_summary(ev_title, ep_text) or len(ep_text) < len(ev_title) + 18:
                    ep.translated_text = f"{ev_title}\n\n{rich_summary}"[:900]
                    ep.translation_status = "free_translated"
    else:
        if is_low_quality_summary(ev_title, event.summary_zh or ""):
            event.summary_zh = None
        if is_low_quality_summary(event.title, event.summary or ""):
            event.summary = ""


async def enrich_event_deep_brief(
    db: Session,
    event: Event,
    *,
    fetch_remote: bool = True,
) -> dict[str, Any]:
    """Build and persist rich zero-key deep_brief_json (full Chinese paragraphs, bilingual originals, GitHub README intel, deep opinions & insights)."""
    if not event.item_links:
        loaded = db.scalar(
            select(Event)
            .where(Event.id == event.id)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
        )
        if loaded is not None:
            event = loaded

    snapshot = _prepare_event_snapshot(db, event)
    brief = await _build_brief_from_snapshot(snapshot, fetch_remote=fetch_remote)
    _apply_brief_to_event(event, brief, db=db)
    db.commit()
    return brief


async def enrich_top_recent_events(
    db: Session,
    *,
    limit: int = 45,
    fetch_remote: bool = True,
    max_concurrency: int = 4,
) -> dict[str, int]:
    """Batch-enrich top recent events concurrently for remote HTTP I/O, then persist sequentially on DB."""
    events = list(
        db.scalars(
            select(Event)
            .where(Event.deep_brief_json.is_(None))
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            .order_by(Event.heat_score.desc(), Event.last_activity_at.desc())
            .limit(limit)
        ).all()
    )
    # Also heal recent events whose older deep_brief_json left a title-only or junk summary
    if len(events) < limit:
        from datetime import timedelta

        recent_cutoff = utc_now() - timedelta(days=7)
        already = {e.id for e in events}
        heal_pool = db.scalars(
            select(Event)
            .where(Event.deep_brief_json.is_not(None), Event.last_activity_at >= recent_cutoff)
            .options(selectinload(Event.item_links).selectinload(EventItem.raw_item).selectinload(RawItem.source))
            .order_by(Event.importance_score.desc(), Event.last_activity_at.desc())
            .limit(60)
        ).all()
        for ev in heal_pool:
            if ev.id in already:
                continue
            brief = ev.deep_brief_json if isinstance(ev.deep_brief_json, dict) else {}
            if brief.get("v3_clean"):
                continue
            if is_low_quality_summary(ev.title_zh or ev.title, ev.summary_zh or ev.summary or ""):
                events.append(ev)
                already.add(ev.id)
                if len(events) >= limit:
                    break

    if not events:
        return {"enriched": 0, "full_text_hits": 0, "repo_hits": 0}

    # Phase 1: Snapshot ORM data synchronously on the single SQLAlchemy session
    snapshots = [_prepare_event_snapshot(db, ev) for ev in events]

    # Phase 2: Execute remote fetches (full article, GitHub README, translation) concurrently
    sem = asyncio.Semaphore(max(1, max_concurrency))

    async def _worker(snap: dict[str, Any]) -> dict[str, Any]:
        async with sem:
            return await _build_brief_from_snapshot(snap, fetch_remote=fetch_remote)

    briefs = await asyncio.gather(*[_worker(snap) for snap in snapshots])

    # Phase 3: Persist computed briefs sequentially onto DB and commit once cleanly
    enriched = 0
    full_hits = 0
    repo_hits = 0
    for ev, brief in zip(events, briefs):
        _apply_brief_to_event(ev, brief, db=db)
        enriched += 1
        if brief.get("full_text_fetched"):
            full_hits += 1
        if brief.get("repo_intel"):
            repo_hits += 1

    db.commit()
    return {"enriched": enriched, "full_text_hits": full_hits, "repo_hits": repo_hits}
