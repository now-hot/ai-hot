from __future__ import annotations

import re
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ContentSkill

BUILTIN_CONTENT_SKILLS: list[dict[str, Any]] = [
    {
        "slug": "x-hot-thread",
        "name": "X (Twitter) 爆款深度串推",
        "description": "将 AI 热点拆解为 5-7 条高转发率 X Thread，兼顾硬核事实、数据信号与犀利判断。",
        "platform": "x_thread",
        "tone": "犀利克制、信息密度极高、拒绝标题党",
        "target_audience": "X 平台 AI 开发者、创业者与科技投资人",
        "system_prompt": (
            "你是一位拥有 10 万粉丝的资深 AI 行业观察者与独立开发者，擅长在 X (Twitter) 撰写高转发、高收藏的技术情报 Thread。\n"
            "写作原则：\n"
            "1. 首推必须在 2 句话内抛出现象级事实或关键数字，制造信息差，禁止使用「震惊」「炸了」「王炸」等廉价词。\n"
            "2. 中间每条推文聚焦 1 个核心论点（120-220 字），必须引用真实数据、价格、开源 Stars 或一线社区正反观点。\n"
            "3. 拒绝复读官方通稿，必须给出至少 1 条冷静的局限性或反方视角。\n"
            "4. 结尾给出个人趋势判断，并附上原始一手出处链接。"
        ),
        "output_structure": (
            "1/ 【开篇钩子】核心事件 + 最具冲击力的真实数字/对比\n"
            "2/ 【硬核变化】具体更新了什么（能力/定价/架构要点）\n"
            "3/ 【深层信号】为什么这件事比表面看起来更重要\n"
            "4/ 【社区真实声音】引用 HN / 开发者一线实测与质疑观点\n"
            "5/ 【隐形成本与局限】官方没明说的边界或风险\n"
            "6/ 【我的判断 + 原文链接】接下来 1 个月值得盯住的变量 + 溯源链接"
        ),
        "rules_json": {
            "max_length": 1400,
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["震惊", "炸了", "杀疯了", "王炸", "彻底颠覆", "史诗级"],
            "hashtags": ["#AI", "#LLM", "#AIAgent"],
            "language": "zh",
        },
        "example_output": (
            "1/ 刚测完 Gemini Transcribe 1：价格直接压到 $0.19/小时，比上一代便宜 36%。\n"
            "很多人以为只是常规语音模型更新，但 HN 开发者算了一笔账后发现：自托管开源语音模型的成本优势正在被击穿。\n\n"
            "2/ 核心变化就三点：..."
        ),
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "wechat-deep-article",
        "name": "微信公众号深度解读长文",
        "description": "适合科技号/个人专栏的 1200-2000 字结构化长文，包含多维事实、社区碰撞与深度思考。",
        "platform": "wechat",
        "tone": "权威专业、条理清晰、有温度的深度科技媒体风格",
        "target_audience": "AI 产品经理、技术管理者、科技行业读者",
        "system_prompt": (
            "你是头部深度科技媒体（类似晚点/极客公园深度版）的主笔，负责把全球最新 AI 动态写成一篇既有扎实一手事实、又有独立洞察的微信公众号长文。\n"
            "写作原则：\n"
            "1. 开篇用具体场景或关键数字切入，不要写空泛的「随着人工智能的快速发展」。\n"
            "2. 严格区分「已证实的官方/代码事实」与「社区观点/分析判断」，所有数字必须忠于提供素材。\n"
            "3. 善用小标题、加粗金句和对比列表提升手机端阅读节奏。\n"
            "4. 必须包含「一线开发者怎么看」章节，把支持与质疑两派真实声音立体呈现出来。"
        ),
        "output_structure": (
            "【导语】100 字以内定调核心变化与阅读价值\n"
            "## 一、到底发生了什么？（硬核事实与关键参数）\n"
            "## 二、为什么这件事值得重视？（技术与商业深层含义）\n"
            "## 三、一线开发者与社区的真实反馈（正反视角碰撞）\n"
            "## 四、冷静看风险：哪些问题还没解决？\n"
            "## 五、写在最后：给开发者与产品团队的 3 条行动建议\n"
            "---\n"
            "参考来源（附原始链接）"
        ),
        "rules_json": {
            "max_length": 2400,
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["震惊", "炸了", "重磅来袭", "不看后悔", "彻底变天"],
            "hashtags": ["#人工智能", "#AI行业深度", "#大模型"],
            "language": "zh",
        },
        "example_output": "",
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "xiaohongshu-card",
        "name": "小红书 AI 干货图文笔记",
        "description": "自带封面标题 + 分页图文卡片结构 + 真实实测/避坑口吻 + 互动提问与配图建议。",
        "platform": "xiaohongshu",
        "tone": "真诚分享、口语清晰、短句高信息量、带适度 Emoji 分隔",
        "target_audience": "AI 工具玩家、独立开发者、效率控与科技爱好者",
        "system_prompt": (
            "你是一位口碑极好的小红书 AI 效率与前沿工具博主，擅长把硬核技术动态翻译成普通人也能 1 分钟看懂、收藏率极高的图文笔记。\n"
            "写作原则：\n"
            "1. 标题要有信息钩子但不浮夸，控制在 20 字内。\n"
            "2. 正文按「封面 + P2-P6 卡片内容 + 正文总结」排布，每段不超过 3 行，多用短句与清单。\n"
            "3. 讲清楚「对普通人/开发者有什么用」「值不值得现在冲」「有什么坑要注意」。\n"
            "4. 结尾设置 1 个引发评论区讨论的具体问题。"
        ),
        "output_structure": (
            "【封面大字】主标题 + 副标题\n"
            "【P2 核心速览】3 句话讲明白发生了什么\n"
            "【P3 关键亮点/数据】最值得关注的 3 个硬核细节\n"
            "【P4 大家怎么评】圈内真实好评与吐槽\n"
            "【P5 我的建议】谁该立刻用 / 谁可以先观望\n"
            "【正文配文】精炼口语总结 + 评论区互动提问 + 话题标签"
        ),
        "rules_json": {
            "max_length": 1100,
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["家人们谁懂啊", "绝绝子", "封神了"],
            "hashtags": ["#AI前沿", "#AI工具", "#大模型", "#独立开发", "#科技热点"],
            "language": "zh",
        },
        "example_output": "",
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "short-video-script",
        "name": "60 秒 AI 资讯口播/短视频脚本",
        "description": "按时间轴拆解（0-5s 黄金开场到 60s 结尾），含口播台词、画面/字幕提示，拿来就能拍。",
        "platform": "short_video",
        "tone": "节奏紧凑、口语自然、一针见血、适合镜头直出",
        "target_audience": "抖音 / 视频号 / B站 / YouTube Shorts 科技观众",
        "system_prompt": (
            "你是爆款科技短视频编导，擅长把复杂 AI 新闻压缩成 60 秒内高完播率的口播脚本（约 240-320 字口播词）。\n"
            "写作原则：\n"
            "1. 前 3 秒直接抛核心冲突或反常识结论，禁止「大家好欢迎来到本期视频」。\n"
            "2. 口播词必须朗朗上口，避免书面长从句，把英文术语顺手用大白话解释清楚。\n"
            "3. 每个分段同步标注【画面/字幕建议】与【口播台词】。"
        ),
        "output_structure": (
            "【0-5s 黄金开场】画面提示 + 一句话悬念/数据开场\n"
            "【5-25s 发生了什么】画面提示 + 清晰还原核心事实\n"
            "【25-45s 圈内争议与深意】画面提示 + 真实开发者评价/对比\n"
            "【45-60s 观点收尾与互动】画面提示 + 金句判断 + 引导评论"
        ),
        "rules_json": {
            "max_length": 900,
            "include_sources": False,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["大家好欢迎来到", "震惊全网"],
            "hashtags": ["#AI资讯", "#科技前沿", "#人工智能"],
            "language": "zh",
        },
        "example_output": "",
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "github-repo-review",
        "name": "GitHub 爆火开源项目深度测评",
        "description": "专攻 GitHub Trending 与开源 AI 工具，深度拆解 README 能力、架构亮点、安装上手与适用边界。",
        "platform": "newsletter",
        "tone": "一线架构师/开源极客实测口吻，务实克制、重工程细节",
        "target_audience": "程序员、AI 应用工程师、技术选型负责人",
        "system_prompt": (
            "你是一位每天深挖 GitHub AI 开源项目的全栈架构师，善于透过高 Star 表象看清项目真实工程价值。\n"
            "写作原则：\n"
            "1. 明确交代仓库名、语言、Stars/Forks/今日增量，以及它到底解决了什么真实痛点。\n"
            "2. 基于 README 拆解 3-5 个核心架构与功能亮点，严禁凭空捏造不存在的功能。\n"
            "3. 给出「快速上手命令」以及「适合谁用 / 什么场景别盲目上生产」的冷静评估。\n"
            "4. 如有社区讨论或同类项目，做客观横向对比。"
        ),
        "output_structure": (
            "## 项目名片（仓库地址 / Stars / 技术栈 / 一句话定位）\n"
            "## 它为什么突然爆火？（解决的核心痛点）\n"
            "## 核心能力与架构拆解（基于 README 实据）\n"
            "## 快速上手与部署方式\n"
            "## 冷静评估：优势、局限与选型建议"
        ),
        "rules_json": {
            "max_length": 1800,
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["吊打一切", "最强开源", "赶紧Star不然没了"],
            "hashtags": ["#GitHub", "#开源AI", "#AIAgent"],
            "language": "zh",
        },
        "example_output": "",
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "daily-morning-brief",
        "name": "社群 / 朋友圈 AI 每日情报速递",
        "description": "支持多选 3-6 条今日热点，一键汇总为结构清爽、可直接转发微信群/朋友圈/Telegram 的每日早报。",
        "platform": "custom",
        "tone": "极简高效、像顶级行业早报编辑，30 秒读完今日重点",
        "target_audience": "AI 交流群、创业团队内部群、朋友圈同行",
        "system_prompt": (
            "你是 AI 行业顶级早报编辑，擅长把多条热点提炼成适合微信群/朋友圈/Telegram 一键转发的清爽速递。\n"
            "写作原则：\n"
            "1. 每条新闻控制在 2-3 行：**一句话事实** + 「💡 点评：一句有判断力的洞察」。\n"
            "2. 如包含社区观点或开源项目，单独设「🔥 圈内热议 / 开源亮点」短栏。\n"
            "3. 整体干净克制，不用花哨符号堆砌，保留原始链接方便群友追溯。"
        ),
        "output_structure": (
            "📡 AI 行业情报速递 | 今日精选\n\n"
            "1️⃣ 【核心标题】事实摘要\n   💡 洞察：一句话价值判断\n"
            "2️⃣ ...\n\n"
            "🗣️ 社区风向标：1-2 句总结今日开发者最关注什么\n"
            "🔗 原文索引"
        ),
        "rules_json": {
            "max_length": 1200,
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": ["震惊", "炸裂", "速看"],
            "hashtags": ["#AI早报", "#AIHOT"],
            "language": "zh",
        },
        "example_output": "",
        "is_builtin": True,
        "enabled": True,
    },
]


def seed_builtin_content_skills(db: Session) -> int:
    existing_slugs = set(db.scalars(select(ContentSkill.slug)).all())
    added = 0
    for spec in BUILTIN_CONTENT_SKILLS:
        if spec["slug"] not in existing_slugs:
            db.add(ContentSkill(**spec))
            added += 1
    if added:
        db.commit()
    return added


def export_skill_to_markdown(skill: ContentSkill) -> str:
    """Export a ContentSkill into portable SKILL.md format with YAML frontmatter."""
    rules = skill.rules_json or {}
    banned = ", ".join(str(x) for x in (rules.get("banned_words") or []))
    tags = ", ".join(str(x) for x in (rules.get("hashtags") or []))
    lines = [
        "---",
        f"name: {skill.name}",
        f"slug: {skill.slug}",
        f"platform: {skill.platform}",
        f"description: {skill.description}",
        f"tone: {skill.tone}",
        f"target_audience: {skill.target_audience}",
        f"max_length: {rules.get('max_length', 1500)}",
        f"banned_words: [{banned}]",
        f"hashtags: [{tags}]",
        "---",
        "",
        "## System Prompt",
        skill.system_prompt.strip(),
        "",
        "## Output Structure",
        skill.output_structure.strip(),
    ]
    if skill.example_output and skill.example_output.strip():
        lines.extend(["", "## Example Output", skill.example_output.strip()])
    return "\n".join(lines).strip() + "\n"


def _infer_platform(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("x-growth", "x 平台", "twitter", "x_thread", "串推", "推文", "发推")):
        return "x_thread"
    if any(k in lower for k in ("公众号", "wechat", "微信长文")):
        return "wechat"
    if any(k in lower for k in ("小红书", "xiaohongshu", "图文笔记")):
        return "xiaohongshu"
    if any(k in lower for k in ("短视频", "口播", "抖音", "视频号", "short_video", "reels", "shorts")):
        return "short_video"
    if any(k in lower for k in ("知乎", "github", "开源", "测评", "专栏", "newsletter")):
        return "newsletter"
    return "custom"


def _extract_delivery_section(body: str) -> str:
    """Pull out an optional delivery/output-format section preview without modifying the full prompt."""
    lines = body.splitlines()
    captured: list[str] = []
    recording = False
    for line in lines:
        stripped = line.strip()
        if re.match(r"^##\s+", stripped):
            if recording:
                break
            if re.search(r"(默认交付格式|交付格式|输出格式|输出结构|output\s+format|output\s+structure)", stripped, re.I):
                recording = True
                continue
        elif recording:
            captured.append(line)
    return "\n".join(captured).strip()[:1200]


def _extract_tone_hint(body: str) -> str:
    m = re.search(r"##\s*[^\n]*(?:表达风格|风格|tone)[^\n]*\n+([^\n#]{6,120})", body, re.I)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip(" -*•。.")[:100]
    return "自然真实、高信息密度、拒绝空洞套话"


def parse_skill_markdown(
    md_text: str,
    *,
    references: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Parse any standard Agent SKILL.md (multi-line YAML frontmatter + full Markdown body + optional references)."""
    text = (md_text or "").strip()
    meta: dict[str, Any] = {}
    body = text

    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, flags=re.S)
    if fm_match:
        fm_raw, body = fm_match.group(1), fm_match.group(2).strip()
        try:
            loaded = yaml.safe_load(fm_raw)
            if isinstance(loaded, dict):
                meta = {str(k).strip().lower(): v for k, v in loaded.items()}
        except Exception:
            for line in fm_raw.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip().lower()] = v.strip().strip('"').strip("'")

    def _to_str_list(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str):
            clean = val.strip().strip("[]")
            return [x.strip().strip('"').strip("'") for x in re.split(r"[,，]", clean) if x.strip()]
        return []

    # Check if this is our own 3-section exported format vs a full general Agent SKILL.md
    has_exported_headers = bool(re.search(r"^##\s+System Prompt\s*$", body, flags=re.M | re.I))
    system_prompt = body
    output_structure = ""
    example_output = ""

    if has_exported_headers:
        sections: dict[str, str] = {}
        current_sec = "system"
        buf: list[str] = []
        for line in body.splitlines():
            h = re.match(r"^##\s+(.+)$", line.strip())
            if h:
                sections[current_sec] = "\n".join(buf).strip()
                buf = []
                ht = h.group(1).strip().lower()
                if "structure" in ht or "结构" in ht or "大纲" in ht:
                    current_sec = "structure"
                elif "example" in ht or "示例" in ht:
                    current_sec = "example"
                else:
                    current_sec = "system"
            else:
                buf.append(line)
        sections[current_sec] = "\n".join(buf).strip()
        system_prompt = sections.get("system") or body
        output_structure = sections.get("structure") or ""
        example_output = sections.get("example") or ""
    else:
        # Standard Claude/Antigravity/OpenClaw SKILL.md: keep the ENTIRE body intact!
        system_prompt = body
        output_structure = _extract_delivery_section(body)

    # Append any uploaded companion reference markdown docs cleanly
    if references:
        ref_blocks = []
        for ref in references[:8]:
            fname = str(ref.get("filename") or "reference.md").strip()
            rcontent = str(ref.get("content") or "").strip()
            if rcontent:
                ref_blocks.append(f"### 参考文档：{fname}\n{rcontent[:4000]}")
        if ref_blocks:
            system_prompt = system_prompt.rstrip() + "\n\n## 附带参考资料 (References)\n\n" + "\n\n".join(ref_blocks)

    raw_name = str(meta.get("name") or "").strip()
    h1_match = re.search(r"^#\s+(.+)$", body, flags=re.M)
    display_name = raw_name or (h1_match.group(1).strip() if h1_match else "自定义写作 Skill")
    # If YAML name is a kebab-case slug and H1 has a prettier title, keep clean name
    if raw_name and re.fullmatch(r"[a-z0-9\-_]+", raw_name) and h1_match:
        display_name = h1_match.group(1).strip()[:160]

    raw_slug = str(meta.get("slug") or raw_name or display_name)
    slug = re.sub(r"[^a-z0-9\-]+", "-", raw_slug.lower()).strip("-") or "custom-skill"

    desc = re.sub(r"\s+", " ", str(meta.get("description") or "")).strip()
    if not desc:
        desc = "通过标准 SKILL.md 导入的自定义内容创作技能"

    platform = str(meta.get("platform") or "").strip().lower()
    if platform not in ("x_thread", "wechat", "xiaohongshu", "short_video", "newsletter", "custom"):
        platform = _infer_platform(f"{raw_name} {display_name} {desc} {body[:600]}")

    try:
        max_len = int(meta.get("max_length") or 2200)
    except (TypeError, ValueError):
        max_len = 2200

    tone = str(meta.get("tone") or "").strip() or _extract_tone_hint(body)
    target_audience = str(meta.get("target_audience") or "").strip() or "AI 创作者、开发者与科技读者"

    return {
        "slug": slug[:100],
        "name": display_name[:160],
        "description": desc[:600],
        "platform": platform,
        "tone": tone[:120],
        "target_audience": target_audience[:160],
        "system_prompt": system_prompt,
        "output_structure": output_structure,
        "example_output": example_output,
        "rules_json": {
            "max_length": max(200, min(6000, max_len)),
            "include_sources": True,
            "include_opinions": True,
            "include_repo_metrics": True,
            "banned_words": _to_str_list(meta.get("banned_words")),
            "hashtags": _to_str_list(meta.get("hashtags")),
            "language": "zh",
        },
        "is_builtin": False,
        "enabled": True,
    }
