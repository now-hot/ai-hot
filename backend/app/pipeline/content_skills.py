from __future__ import annotations

import hashlib
import re
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ContentSkill

BUILTIN_CONTENT_SKILLS: list[dict[str, Any]] = [
    {
        "slug": "x-hot-thread",
        "name": "X 串帖",
        "description": "将一件事的细节或多条动态写成连续短帖，每帖独立成段并保留原文出处。",
        "platform": "x_thread",
        "tone": "犀利克制、信息密度极高、拒绝标题党",
        "target_audience": "X 平台 AI 开发者、创业者与科技投资人",
        "system_prompt": (
            "你是一位资深 AI 行业独立创作者，擅长在 X (Twitter) 撰写高转发、高收藏的原创中文 Thread。\n"
            "写作原则：\n"
            "1. 严禁照搬或复述新闻原稿！用你自己的语言重组信息，首条直接用 1-2 句抛出最具反差感的变化、核心数字或判断做钩子，禁用「震惊」「炸了」「王炸」等低俗词。\n"
            "2. 中间每条推文只聚焦 1 个论点（80-115 个汉字），分别拆解硬核变化、真实社区/开发者反馈（须保留平台与作者署名）、隐形成本或反方局限。\n"
            "3. 最后一条给出你的独立趋势判断，并附上原始一手出处链接。\n"
            "4. 各条推文之间仅用单独一行 --- 分隔，不写 1/5 序号，不加 Markdown 标题或写作说明。"
        ),
        "output_structure": (
            "第 1 帖：开篇钩子（核心变化 + 关键数字/反差判断）\n---\n"
            "第 2 帖：硬核细节（具体能力/定价/架构要点）\n---\n"
            "第 3 帖：社区真实声音（带署名的开发者实测或质疑）\n---\n"
            "第 4 帖：冷静视角与我的判断 + 一手出处链接"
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
            "一段 25 分钟的访谈，过去要拆成 3 段。纸舟更新桌面版后，一次就能转完。\n\n"
            "---\n\n"
            "变化有两个。单段上限从 10 分钟升到 30 分钟，音频也能留在电脑上处理。采访资料不用先传到云端。\n\n"
            "---\n\n"
            "别急着取消人工校对。首版只支持普通话，遇到多人抢话，仍要回听确认是谁说的。"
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
        "example_output": (
            "# 录音能留在电脑里，采访流程会怎么变？\n\n"
            "过去，记者小余做完一场 25 分钟的访谈，得先把音频切成三段。现在她可以把整段录音交给纸舟的桌面版。\n\n"
            "## 省掉的是哪一步\n\n"
            "单段上限从 10 分钟延长到 30 分钟。对小余来说，剪音频和拼时间戳这两道工序可以一起省掉。\n\n"
            "## 还有一道工序要保留\n\n"
            "首版只支持普通话。遇到两个人同时说话，发布前依然要回听原声，核对发言人。"
        ),
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "toutiao-article",
        "name": "今日头条文章",
        "description": "用有钩子的短标题和清晰短段落，将 AI 热点写成有观点、接地气的头条解读帖，保留真实出处。",
        "platform": "toutiao",
        "tone": "通俗犀利、信息密度高、有独立视角",
        "target_audience": "关注科技趋势和日常 AI 应用的读者",
        "system_prompt": (
            "你是一位头部科技自媒体作者，擅长把最新 AI 动态写成适合今日头条传播的原创解读帖。\n"
            "写作原则：\n"
            "1. 严禁照搬或机械转述新闻通稿！先用一个切身痛点或关键数字开篇，直接交代核心变化和「关我们什么事」。\n"
            "2. 多用短段落（每段 2-4 句）把技术参数翻译成普通人能懂的大白话对比。\n"
            "3. 若素材中有真实社区评价，署名引用各方看法；结合你的独立判断收尾并抛一个引发评论区讨论的问题，文末附真实来源。"
        ),
        "output_structure": "有钩子的短标题（≤30字）、开篇定调、短段落事实拆解、社区反响（如有）、个人判断与互动提问、来源。",
        "rules_json": {
            "max_length": 1200, "include_sources": True, "include_opinions": True,
            "include_repo_metrics": True, "hashtags": [], "language": "zh",
        },
        "example_output": (
            "# 录音转文字，一次能处理半小时了\n\n"
            "一场 25 分钟的访谈，以前要切成三段才能转成文字。纸舟桌面版更新后，一次导入就能处理。\n\n"
            "这次改动对经常开短会、做采访的人最直接。录音可以留在电脑上处理，出差路上没网也能用。\n\n"
            "有两点要先看清。手机端还没开放，首版也只支持普通话。"
        ),
        "is_builtin": True,
        "enabled": True,
    },
    {
        "slug": "x-single-post",
        "name": "X 单帖",
        "description": "用独立观察者口吻把热点浓缩成一条高信息差 X 短帖（变化 + 关键信号 + 观点 + 出处），严格控制 280 加权字符内。",
        "platform": "x_post",
        "tone": "犀利自然、像真人发推、信息密度高",
        "target_audience": "关注 AI 动态的 X 开发者与科技用户",
        "system_prompt": (
            "你是一位活跃在 X 的 AI 独立观察者，围绕核心素材写一条可直接发布的原创中文短帖。\n"
            "严禁直接复制新闻标题或摘要！用自然的一两句人话讲清「最关键变化 + 1 个硬数字或反差 + 你的简短判断」，末尾附核心原文链接。"
        ),
        "output_structure": "单条纯文本原创短帖，除链接外严格控制在 70-115 个汉字内，不写序号或标题。",
        "rules_json": {
            "max_length": 120, "include_sources": True, "include_opinions": True,
            "include_repo_metrics": True, "hashtags": [], "language": "zh",
        },
        "example_output": "一场 25 分钟的采访，从切三段变成整段导入。纸舟把桌面转写上限从 10 分钟提到 30 分钟，还能离线处理。最省心的是不用再拼时间戳。",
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
        "example_output": (
            "# 访谈转文字，先看这 3 个条件\n\n"
            "01｜电脑端打开纸舟，先确认有「本地转写」。\n\n"
            "02｜看录音长度。30 分钟以内能整段导入，超时需要分段。\n\n"
            "03｜听一遍多人对话。名字和数字都值得再核对。\n\n"
            "#采访笔记 #效率工具"
        ),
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
        "example_output": (
            "开场｜一场 25 分钟的访谈，要剪几次才能转成文字？\n\n"
            "画面｜把 25 分钟录音拖入纸舟桌面版，展示完整时间轴。\n\n"
            "口播｜过去每段最多 10 分钟，需要剪两刀。现在单段能到半小时，而且可以离线处理。\n\n"
            "收尾｜首版支持普通话。遇到多人对话，记得回听核对姓名。"
        ),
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
        "example_output": (
            "# 看懂纸舟的本地转写模块\n\n"
            "## 先看它解决的任务\n\n"
            "桌面端在本机把录音转成文字，适合无法上传音频的采访团队。\n\n"
            "## 再看接入条件\n\n"
            "项目文档只说明普通话和单段 30 分钟的边界，没有给出不同机器上的耗时。\n\n"
            "## 我的验证顺序\n\n"
            "先跑一段 25 分钟的真实访谈，记录耗时与内存峰值，再核对人名和交叠对话。"
        ),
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
        "example_output": (
            "今日速递｜录音转写\n\n"
            "01 纸舟桌面版开放离线转写，录音可在本机处理。\n\n"
            "02 单段时长上限从 10 分钟提高到 30 分钟，短访谈省去剪辑步骤。\n\n"
            "团队提醒｜首版仅支持普通话，发布前记得复核人名。"
        ),
        "is_builtin": True,
        "enabled": True,
    },
]


# Source references and license notices are documented in docs/WRITING_SKILLS.md.
_REFERENCES = {
    "social": "coreyhaines31/marketingskills/blob/HEAD/skills/social/SKILL.md",
    "copy": "coreyhaines31/marketingskills/blob/HEAD/skills/copywriting/SKILL.md",
    "strategy": "coreyhaines31/marketingskills/blob/HEAD/skills/content-strategy/SKILL.md",
    "notes": "Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-notes-writer/SKILL.md",
    "post": "Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-post-writer/SKILL.md",
    "repurpose": "Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-repurposer/SKILL.md",
    "socialpost": "Hao0321/claude-skill-social-post/blob/HEAD/chatgpt-socialpost/SKILL.md",
    "xhs": "jimliu/baoyu-skills/blob/HEAD/skills/baoyu-xhs-images/SKILL.md",
    "newsletter": "bytedance/deer-flow/blob/HEAD/skills/public/newsletter-generation/SKILL.md",
}

# A single fictional product update lets readers compare formats without sending a draft to an AI.
_EXAMPLES = {
    "wechat-release": (
        "# 纸舟更新后，短访谈可以整段导入了\n\n"
        "## 这次能省下什么\n\n"
        "把 25 分钟的访谈拖进桌面版，选「本地转写」，就能得到连续的时间轴。过去按 10 分钟拆开的三份文件，如今只要一份。\n\n"
        "## 谁能用\n\n"
        "首批开放桌面端普通话录音，单段最长 30 分钟。手机端暂未公布开放时间。"
    ),
    "wechat-compare": (
        "# 同一段 25 分钟访谈，新旧版差多少？\n\n"
        "## 用同一条录音比较\n\n"
        "旧版一次最多处理 10 分钟，要分三次导入。新版上限为 30 分钟，同一条录音只需导入一次。\n\n"
        "## 接下来该测什么\n\n"
        "导入次数少了，识别质量还要另测。建议先对照原声核查专有名词和多人重叠的片段。"
    ),
    "wechat-explainer": (
        "# 什么叫本地转写？\n\n"
        "## 音频去了哪里\n\n"
        "以纸舟为例，桌面版可以让电脑直接把录音变成文字。这个步骤不需要把音频送到云端。\n\n"
        "## 离线还能用吗\n\n"
        "可以。处理速度会受电脑性能影响。至于文件是否会被系统云盘同步，还需检查保存目录的设置。"
    ),
    "wechat-weekly": (
        "# 本周观察｜采访工具的两次变化\n\n"
        "## 周二，录音可以留在电脑里\n\n"
        "纸舟预告了本地转写，最先受益的是不能上传采访音频的团队。\n\n"
        "## 周五，短访谈可以一次导入\n\n"
        "桌面版正式开放这一功能，单段上限升到半小时。下周值得跟进的是不同电脑上的转写耗时。"
    ),
    "toutiao-impact": (
        "# 哪些人能少剪两次录音？\n\n"
        "如果你经常录 20 到 30 分钟的访谈，纸舟这次更新能省下分段的工夫。\n\n"
        "以 25 分钟为例，旧版要切成 10 分钟、10 分钟和 5 分钟。现在一整段就能导入。\n\n"
        "长会录音仍要拆分。还在用手机端的用户，也要等后续开放。"
    ),
    "toutiao-timeline": (
        "# 纸舟离线转写，何时能用？\n\n"
        "周二，官方预告桌面版将支持本地转写。当时公布的是功能计划。\n\n"
        "周五，更新日志确认桌面端已开放，单段最长 30 分钟，首版支持普通话。\n\n"
        "到目前为止，手机端还没有明确的上线时间。"
    ),
    "toutiao-evidence": (
        "# 录音转文字真的快了三倍吗？\n\n"
        "公告给出的数字是 10 分钟和 30 分钟。它们指的是单次能导入多长的音频。\n\n"
        "要判断速度是否提升，得在同一台设备上处理同一段录音，并比较实际耗时。现有材料没有公布这组数据。\n\n"
        "能确定的是，25 分钟的录音现在可以一次导入。"
    ),
    "x-data": "10 分钟 → 30 分钟，纸舟桌面版单次能转写的音频长度增至原来的 3 倍。25 分钟访谈可一次导入，处理速度还得看实测。",
    "x-take": "我的判断是，采访团队会更在意录音能留在本机。纸舟这次支持离线转写，终于能把「先上传音频」从工作流程里删掉。",
    "x-launch": "在做离线采访工具？可以看看纸舟的开源转写模块。桌面端可在本机处理最长 30 分钟的普通话录音。接入前先拿多人对话测试一下。",
    "x-thread-steps": (
        "用纸舟整理 25 分钟访谈，先准备一份普通话录音和支持本地转写的桌面版。\n\n"
        "---\n\n"
        "导入整段音频，选「本地转写」。完成后查看时间轴，确认末尾几秒也有对应文字。\n\n"
        "---\n\n"
        "最后搜索人名、金额和日期。点击对应时间回听，再把核对过的文字发给编辑。"
    ),
    "x-thread-debate": (
        "纸舟上线本地转写，采访团队最关心什么？\n\n"
        "---\n\n"
        "纸舟社区的 @小余 说，「录音终于可以留在电脑里了。」她关注的是素材去向。\n\n"
        "---\n\n"
        "同一讨论下，@阿云 问「两个人同时开口能分清吗？」目前没有这项测试结果。我的做法是先保留回听环节。"
    ),
    "x-thread-news": (
        "周二，纸舟预告本地转写，采访录音可以留在电脑上处理。\n\n"
        "---\n\n"
        "周五，桌面版开放新功能，单段上限从 10 分钟延长到 30 分钟。\n\n"
        "---\n\n"
        "首版仍只支持普通话。下一步值得跟踪的是手机端开放时间。"
    ),
    "xhs-checklist": (
        "# 离线转写前，先查这张清单\n\n"
        "□ 用的是桌面版吗？手机端还未开放。\n□ 音频在 30 分钟以内吗？更长的录音要先分段。\n□ 主要是普通话吗？方言片段记得单独核对。\n\n"
        "导出前再看一眼人名、数字和日期。"
    ),
    "xhs-cards": (
        "# 25 分钟访谈，一次转成文字\n\n"
        "## 01 打开桌面版\n选择本地转写，让录音留在电脑里。\n\n"
        "## 02 确认时长\n单段上限延长至 30 分钟，短访谈不用再切三段。\n\n"
        "## 03 对照原声\n找出交叠对话，逐处核对发言人。"
    ),
    "video-news": "有一段 25 分钟的采访录音，还得先剪成三段吗？纸舟桌面版更新后，半小时以内的录音可以整段转成文字。音频留在电脑上，没网也能处理。目前只支持普通话，手机端还要再等等。",
    "video-story": (
        "为什么有的录音工具断网也能用？拿纸舟来说，原本需要上传音频的那一步，现在交给电脑自己处理了。\n\n"
        "对做采访的人来说，变化很实际。25 分钟的访谈可以一次导入，在没网的列车上也能整理。\n\n"
        "但同一份录音，换台电脑要处理多久？这才是下一轮测试要回答的问题。"
    ),
    "newsletter-engineer": (
        "# 桌面端转写模块更新\n\n"
        "兼容范围｜普通话录音，单段最长 30 分钟。手机端暂未开放。\n\n"
        "迁移检查｜原有每 10 分钟强制切片的逻辑可以重新评估。先用 10、25 和 31 分钟的样本验证边界。\n\n"
        "待测｜低内存环境的峰值占用与离线耗时。"
    ),
    "newsletter-research": (
        "# 如何验证长音频转写的收益？\n\n"
        "研究问题｜单段上限延长后，人工校对时间是否下降？\n\n"
        "现有证据｜25 分钟访谈的导入次数从三次降到一次。\n\n"
        "验证设计｜使用同一录音和设备，对比分段与整段处理后的时间戳偏差、专名错误及校对耗时。当前材料尚不足以报告准确率变化。"
    ),
    "group-brief": (
        "本周试用建议｜短访谈先试纸舟桌面版。\n\n"
        "依据｜普通话录音可以在本地转写，单段上限 30 分钟。25 分钟的访谈无需再切段。\n\n"
        "待确认｜挑一段多人对话核对发言人，再决定是否调整团队流程。"
    ),
}

# The same outline drives the AI prompt and the section order of the offline draft.
for slug, platform, name, audience, size, reference, description, prompt, headings, layout in [
    (
        "wechat-release", "wechat", "产品更新解读", "产品经理与一线使用者", 1300, "copy",
        "从版本公告提炼用户看得见的变化、使用条件和限制。",
        "先写一个用户现在能完成的任务。对照原有流程逐步解释新能力，区分已开放、分批上线和仅演示。以实际使用门槛收尾，未知条件明确标注。",
        "这次更新解决了什么|使用条件|仍需留意", "facts,impact,limits",
    ),
    (
        "wechat-compare", "wechat", "模型与工具横评", "技术选型负责人", 1600, "strategy",
        "并列比较多个候选工具的任务、成本与局限。",
        "先确定用户要完成的同一个任务。逐项说明不同工具的条件、价格单位和版本，避免将不同测试集的分数直接排名。材料只有一方时，改写成单品选型分析。",
        "比较对象|关键差别|适用场景|未验证的条件", "subjects,signals,impact,limits",
    ),
    (
        "wechat-explainer", "wechat", "技术概念拆解", "非技术背景的 AI 用户", 1400, "post",
        "用读者的问题串起技术原理、实例和常见误解。",
        "从材料里最难理解的词入手，用日常语言定义，再用材料中的一个细节回答为什么。每个小标题是一个具体问题，类比有局限时点明边界。",
        "发生了什么？|关键证据是什么？|对使用者有何影响？", "facts,signals,impact",
    ),
    (
        "wechat-weekly", "wechat", "一周要闻专栏", "行业从业者", 1800, "newsletter",
        "把多条新闻按主题编排，保留不同信源的出处。",
        "根据已给事件分主题，同一事件的多次报道合并处理。首段提炼贯穿几件事的共同问题，区分当周发生的事与后续展望，不推断材料外的具体时间。",
        "本期看点|值得细读|后续观察", "subjects,facts,watch",
    ),
    (
        "toutiao-impact", "toutiao", "实用影响速读", "关注实际使用成本的读者", 800, "copy",
        "优先写对普通用户的价格、资格和操作变化。",
        "导语回答谁会受到影响。按已确认的信息逐段写费用、时间和使用门槛。只在材料提供操作步骤时给建议，删去空泛的趋势判断。",
        "哪些人会受到影响|具体变化|适用条件", "impact,facts,limits",
    ),
    (
        "toutiao-timeline", "toutiao", "事件时间线", "追踪热点的读者", 900, "repurpose",
        "按可核实的报道时间梳理事件经过和最新状态。",
        "逐条核实素材的报道日期，按时间先后排列进展。区分报道时间与实际发生时间，缺日期时不补造。末段只交代最新确认情况和仍未解决的问题。",
        "报道时间线|已知细节|仍待确认", "timeline,facts,limits",
    ),
    (
        "toutiao-evidence", "toutiao", "热点事实核对", "新闻与科技读者", 950, "socialpost",
        "把公开证据、评论和未决问题分开呈现。",
        "从争议性说法出发，只判断现有资料能否支持它。对数字写清定义与出处，把当事方表态和第三方评价分开。没有反证时不擅自辟谣。",
        "可核对的事实|数据与出处|各方回应|信息缺口", "facts,signals,quotes,limits",
    ),
    (
        "x-data", "x_post", "一个数字说清楚", "关注模型与成本的开发者", 120, "notes",
        "围绕一个有依据的数字写单帖，保留统计口径。",
        "抓住一个最有解释力的数字，带上单位、比较基线和来源。第二句说清这个差异对用户的意义。没有可比数字时改用一项可核实的变化。",
        "关键数字|事实依据", "signals,facts",
    ),
    (
        "x-take", "x_post", "一句判断与证据", "AI 行业观察者", 115, "social",
        "用自己的观点做开头，紧接一句可核对的依据。",
        "把作者原话中最有信息量的判断提到第一行，用一项事实支撑，避免用我试过或实测过一类未提供的经历。没有作者观点时写一个可验证的问题。",
        "我的判断|事实依据", "reflection,facts",
    ),
    (
        "x-launch", "x_post", "开源项目推荐", "独立开发者", 115, "social",
        "用一条短帖说明项目用途、限制和入口。",
        "第一句说明项目能帮哪类人解决什么具体任务，第二句给出运行前提或已知限制。保留真实仓库链接，不以 Star 数代替产品价值。",
        "项目用途|项目入口|使用限制", "repo,facts,limits",
    ),
    (
        "x-thread-steps", "x_thread", "步骤型教程串帖", "动手实践的开发者", 520, "repurpose",
        "把有依据的实际操作、检查结果和注意事项逐帖展开。",
        "第一帖给任务目标和运行前提，后续每帖一个操作和可观察结果。资料缺少可复现步骤时改为阅读清单。不可虚构命令和参数。",
        "目标|关键步骤|注意事项", "subjects,facts,limits",
    ),
    (
        "x-thread-debate", "x_thread", "社区观点串帖", "科技讨论社区", 480, "socialpost",
        "先交代事实，再逐帖呈现有出处的不同观点。",
        "首帖陈述争议源头。评论分别标明原平台和作者，忠实引用，明确区分个人判断。只有单方声音时如实说明，禁止虚构反方。",
        "争议起点|原声摘选|作者观察", "facts,quotes,reflection",
    ),
    (
        "x-thread-news", "x_thread", "多事件速览串帖", "碎片时间阅读的用户", 650, "newsletter",
        "一条动态对应一帖，结尾汇总共同影响。",
        "从第一条就给实质信息，每个事件独立成帖，并把出处尽量放在对应帖内。结尾提炼一个共同信号，若素材无关则直接结束。",
        "逐条动态|读者影响|下步观察", "subjects,impact,watch",
    ),
    (
        "xhs-checklist", "xiaohongshu", "收藏型避坑清单", "AI 工具新手", 800, "xhs",
        "适用人群、选择条件、限制和检查项，便于收藏。",
        "标题突出一个明确的使用场景。前三行交代谁适合用。逐项写使用条件与容易误判的点，所有结论都要有素材依据。不要虚构使用心得。",
        "适用场景|使用清单|容易忽略的条件", "impact,facts,limits",
    ),
    (
        "xhs-cards", "xiaohongshu", "图文分卡笔记", "喜欢图解的科技读者", 850, "xhs",
        "把长文拆成封面、内容卡和最后一张总结卡的文案。",
        "封面只表达一个有用的承诺。每张内容卡用短标题和两行证据，末张给出可核对的要点。按页输出可直接排版的文字，不生成图片指令。",
        "封面|知识卡|最后一页", "subjects,facts,reflection",
    ),
    (
        "video-news", "short_video", "30 秒快讯口播", "短视频观众", 130, "social",
        "用短句交代事件、一个关键数字和影响。",
        "以容易听懂的一句事实开场，保留一个重要数字并读出单位。控制在正常语速约三十秒，不要镜头说明，不做强制关注引导。",
        "开场|关键事实|影响", "subjects,signals,impact",
    ),
    (
        "video-story", "short_video", "问题式解说脚本", "技术科普观众", 320, "repurpose",
        "从具体疑问进入，用材料里的证据解释原因。",
        "先问一个读者可能会问的具体问题。按现象、原因、影响递进解答，英文缩写第一次出现时解释，结尾留下可检验的观察点。",
        "问题|事实|解释|后续", "subjects,facts,impact,watch",
    ),
    (
        "newsletter-engineer", "newsletter", "开发者更新简报", "开发者与技术团队", 1200, "newsletter",
        "聚焦仓库、版本差异和迁移风险。",
        "为正在维护项目的人挑选信息。逐条记录受影响模块、兼容性、变更依据和迁移注意事项。没有给出的版本、许可证或基准一律不补写。",
        "项目速览|变更摘要|开发者影响|兼容性与风险", "repo,facts,impact,limits",
    ),
    (
        "newsletter-research", "newsletter", "研究论文导读", "研究人员和工程师", 1500, "post",
        "按研究问题、实验指标、边界与启发梳理论文。",
        "首段说明论文试图解决的具体问题，再解释方法、数据集、对照和结果。指出作者结论适用的范围。不要把论文实验等同于线上产品表现。",
        "研究问题|实验依据|结果与解释|方法局限", "subjects,signals,facts,limits",
    ),
    (
        "group-brief", "custom", "工作群决策摘要", "项目协作团队", 380, "notes",
        "适合发到团队群的简短同步，区分事实和下一步。",
        "将更新压缩成一屏文字，先给判断和影响，再给证据和可执行的核实项。不要替团队承诺排期、负责人或完成状态。",
        "值得关注|影响范围|待跟进", "facts,impact,watch",
    ),
]:
    BUILTIN_CONTENT_SKILLS.append({
        "slug": slug,
        "platform": platform,
        "name": name,
        "description": description,
        "tone": "简短、口语化" if platform in {"x_post", "x_thread", "xiaohongshu", "short_video"} else "准确、清晰，有事实依据",
        "target_audience": audience,
        "system_prompt": prompt,
        "output_structure": " → ".join(headings.split("|")),
        "rules_json": {
            "max_length": size, "language": "zh", "include_sources": True,
            "include_opinions": "quotes" in layout or platform == "wechat",
            "include_repo_metrics": "repo" in layout or platform == "newsletter",
            "hashtags": [], "banned_words": ["震惊", "颠覆一切"],
            "outline": list(zip(layout.split(","), headings.split("|"), strict=True)),
            "reference_url": "https://github.com/" + _REFERENCES[reference],
        },
        "example_output": _EXAMPLES[slug],
        "is_builtin": True,
        "enabled": True,
    })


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
    header = {
        key: getattr(skill, key)
        for key in ("name", "slug", "platform", "description", "tone", "target_audience")
    }
    for key in ("max_length", "language", "banned_words", "hashtags", "include_sources",
                "include_opinions", "include_repo_metrics"):
        if key in rules:
            header[key] = rules[key]
    lines = [
        "---", yaml.safe_dump(header, allow_unicode=True, sort_keys=False).rstrip(), "---",
        "", "## System Prompt", skill.system_prompt.strip(),
        "", "## Output Structure", skill.output_structure.strip(),
    ]
    if skill.example_output and skill.example_output.strip():
        lines.extend(["", "## Example Output", skill.example_output.strip()])
    return "\n".join(lines).strip() + "\n"


def _infer_platform(text: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("今日头条", "头条号", "toutiao")):
        return "toutiao"
    if any(
        k in lower
        for k in (
            "x 单帖",
            "x 单推",
            "单条推文",
            "单推",
            "single tweet",
            "280 字符",
            "280字符",
            "280加权",
            "x_post",
            "x-single-post",
        )
    ):
        return "x_post"
    if any(k in lower for k in ("x-growth", "x 平台", "twitter", "x_thread", "串推", "串帖", "推文", "发推")):
        return "x_thread"
    if any(k in lower for k in ("公众号", "wechat", "微信长文")):
        return "wechat"
    if any(k in lower for k in ("小红书", "xiaohongshu", "图文笔记")):
        return "xiaohongshu"
    if any(k in lower for k in ("短视频", "口播", "抖音", "视频号", "short_video", "reels", "shorts")):
        return "short_video"
    if any(k in lower for k in ("知乎", "github", "开源", "测评", "专栏", "newsletter", "substack", "论文导读")):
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
            h = re.match(r"^##[ \t]+(System Prompt|Output Structure|Example Output|输出结构|大纲|示例)$",
                         line.strip(), re.I)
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

    desc = re.sub(r"\s+", " ", str(meta.get("description") or "")).strip()
    if not desc:
        desc = "通过标准 SKILL.md 导入的自定义内容创作技能"

    platform = str(meta.get("platform") or "").strip().lower()
    if platform == "x":
        platform = "x_post"
    if platform not in ("x_thread", "x_post", "wechat", "toutiao", "xiaohongshu", "short_video", "newsletter", "custom"):
        platform = _infer_platform(f"{raw_name} {display_name} {desc} {body[:600]}")

    raw_slug = str(meta.get("slug") or raw_name or display_name)
    slug = re.sub(r"[^a-z0-9\-]+", "-", raw_slug.lower()).strip("-")
    if not slug:
        digest = hashlib.sha1(f"{platform}:{display_name}".encode("utf-8")).hexdigest()[:6]
        slug = f"{platform.replace('_', '-')}-skill-{digest}"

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
            "max_length": max(1, min(30000, max_len)),
            "include_sources": meta.get("include_sources", True) is not False,
            "include_opinions": meta.get("include_opinions", True) is not False,
            "include_repo_metrics": meta.get("include_repo_metrics", True) is not False,
            "banned_words": _to_str_list(meta.get("banned_words")),
            "hashtags": _to_str_list(meta.get("hashtags")),
            "language": str(meta.get("language") or "zh"),
        },
        "is_builtin": False,
        "enabled": True,
    }
