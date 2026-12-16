"""Small, reviewed starting catalog. Never re-enable entries disabled by an editor."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import MuseResource
from app.pipeline.muse import canonical_url

# Public GitHub REST observations, superseded by each successful worker refresh.
_OBSERVED = datetime(2026, 12, 16, 5, 54, tzinfo=timezone.utc)
_REPOS = {
    "muse-connect": (73, "2026-12-16T05:27:44Z"),
    "tg-bridge": (8, "2026-12-16T05:35:07Z"),
    "muse-cases": (4, "2026-12-16T00:56:20Z"),
    "muse-learn": (10, "2026-12-03T13:25:07Z"),
    "awesome-connectors": (59, "2026-11-25T06:11:01Z"),
    "muse-hub": (41, "2026-12-16T05:15:14Z"),
    "muse-telegram": (2, "2026-12-09T09:43:01Z"),
    "muse-manual": (64, "2026-12-10T13:07:24Z"),
    "muse-mobile": (0, "2026-12-15T23:44:07Z"),
    "muse-film": (337, "2026-10-31T05:45:38Z"),
    "muse-skills": (14, "2026-12-07T05:41:29Z"),
    "poppy-repo": (221, "2026-12-15T02:35:00Z"),
}


def _entry(slug, kind, title, url, summary, tags, guidance, *, origin="community", date="2026-12-16", prompt=""):
    return dict(
        id=slug, kind=kind, title=title, url=canonical_url(url) if url.startswith("https:") else url,
        summary=summary, tags=tags.split(" "),
        guidance=guidance, origin=origin, prompt=prompt,
        published_at=datetime.fromisoformat(date).replace(tzinfo=timezone.utc),
    )


CATALOG = [
    _entry("muse-connect", "bot", "MuseConnect", "https://github.com/znc15/MuseConnect",
           "将 Muse 接入 Telegram、QQ、飞书、钉钉和企业微信等 11 个聊天平台。",
           "自托管 中文 Telegram 多平台 Docker",
           "先选择一个私聊渠道试用，限制可访问的账号。网关会处理消息和附件，部署前请核对日志保留方式。"),
    _entry("connector-platform", "connector", "Muse Connector Platform", "https://platform.muse.ai/",
           "Meta 的连接器开发者入口，提交 API 或 MCP 服务并查看审核进度。",
           "MCP API 开发者",
           "准备好可演示的完整任务，列明每个工具的读写权限。官方审核通过后才会在 Muse 目录中出现。", origin="official"),
    _entry("tg-bridge", "bot", "Telegram Muse Bridge", "https://github.com/z1010223zero-pixel/telegram-muse-bridge",
           "用自己的 Telegram Bot 与 Muse 对话，提供云端轮询与独立网关两种部署方式。",
           "Telegram 自托管 中文",
           "本项目提供桥接代码，需自行部署。核实当前版本兼容性，勿将机器人凭据交给陌生人或公共测试站。"),
    _entry("muse-chrome", "tool", "Muse for Chrome", "https://chromewebstore.google.com/detail/muse-from-meta/jnakhhjmpmoohbjgfccbccfoifnmbdjd",
           "在 Chrome 侧边栏使用 Muse，结合当前网页整理信息和推进任务。",
           "Chrome 浏览器 扩展",
           "在 Chrome 应用商店核对发布者 muse.ai。安装前阅读数据收集声明，只授权需要处理的网页。", origin="official"),
    _entry("muse-cases", "community", "Muse 案例日报", "https://github.com/cwybruce/awesome-muse-use-cases",
           "按日期整理社区用户的实际用法和演示，附原始分享链接。",
           "中文 案例 教程",
           "打开仓库中的在线索引，按任务搜索，再到原帖核对实际效果、地区和订阅要求。"),
    _entry("awesome-connectors", "connector", "Awesome Muse Connectors", "https://github.com/Anil-matcha/awesome-muse-connectors",
           "集中查找社区连接器技能，区分 Meta 内置服务与第三方集成。",
           "Skills 目录 英文",
           "项目收录不等于官方认证。先核对具体技能的来源、许可证及权限，再决定是否使用。"),
    _entry("muse-hub", "tool", "Muse 协作工作台", "https://github.com/Mengv0320/muse-hub",
           "在群聊和任务看板中协调多个 Muse，跟进任务分派、进度与交付。",
           "中文 自托管 Docker",
           "面向需要管理多个工作环境的用户。部署前检查工作区访问范围、身份隔离和操作确认设置。"),
    _entry("muse-business", "connector", "Muse 商业应用连接器", "https://muse.ai/business",
           "查看 Adobe、HubSpot、Hootsuite、Xero 和 Meta 旗下应用的使用场景。",
           "HubSpot Adobe Hootsuite Xero Instagram",
           "进入 Muse 设置查看当前账号可用的连接器。功能受地区、账号和已授权的权限影响。", origin="official"),
    _entry("muse-spotify", "connector", "Spotify × Muse", "https://newsroom.spotify.com/2026-09-23/spotify-meta-muse-agent/",
           "了解如何通过 Muse 搜索音乐、整理歌单和安排播放时间。",
           "Spotify 音乐",
           "来自 Spotify 的合作公告。请在 Muse 设置中核实当前地区和账户可用的功能。", origin="partner"),
    _entry("muse-settings", "guide", "管理已连接的应用", "https://www.meta.com/help/artificial-intelligence/1687253048996149/",
           "从 Meta 帮助中心查阅连接器的工作方式、权限管理和断开连接的方法。",
           "授权 Facebook Instagram Threads",
           "根据所用设备在 Muse 或设备设置中管理权限。涉及发送、购买等操作时，请先核对将要执行的内容。", origin="official"),
    _entry("muse-learn", "skill", "LearnMuse", "https://github.com/reblox01/LearnMuse",
           "从已完成任务中归纳可复用的做法，并整理个人工作记忆。",
           "记忆 任务复盘 英文",
           "技能会读取工作上下文。先用不含个人信息的独立任务评估记录、保留和清理方式。"),
    _entry("muse-telegram", "bot", "Muse–Telegram Bridge", "https://github.com/SPARKY-CR/muse-telegram-bridge",
           "通过 Telegram 转发文字、照片、文档和语音消息，适合 Linux 用户。",
           "Telegram Linux 自托管 语音",
           "需要自备机器人和 Linux 环境。启用语音前核对转写服务的数据处理方式和可能的费用。"),
    _entry("muse-start", "guide", "Muse 注册与客户端下载", "https://muse.ai/join",
           "官方入口可前往 iOS、Android 或网页版，查看所在地区的实际注册流程。",
           "注册 邀请码 新手",
           "选择平台后，按官方页面提示注册。若页面要求邀请，请只在官方页面使用。本站不承诺发码。", origin="official"),
    _entry("muse-manual", "guide", "Everything Muse", "https://github.com/iamaanahmad/everything-muse",
           "从日常任务到自定义连接器，按主题整理使用方法和参考出处。",
           "入门 英文 MCP",
           "优先阅读与你使用的平台相符的章节。界面或套餐与指南不同时，以 Muse 当前设置为准。"),
    _entry("muse-mobile", "tool", "Muse Extensions", "https://github.com/haruvv/muse-extensions",
           "面向手机的扩展包，包含快捷操作、用量记录页面和个人简报工具。",
           "移动端 日文 自托管",
           "先查看所需模块的说明。个人项目中部分功能依赖自行部署的服务。"),
    _entry("muse-film", "skill", "Muse Animated Short Film", "https://github.com/sonlovinbot-team/Muse-animated-short-film",
           "把原创短片的剧本、分镜、配音和剪辑步骤组织成一套技能。",
           "创作 视频 英文",
           "检查各步骤依赖的生成服务和用量。只使用自己有权处理的素材。"),
    _entry("muse-skills", "skill", "Awesome Muse AI Skills", "https://github.com/AdityaRaj2434/awesome-muse-ai-skills",
           "按研究、开发、音视频与三维创作等用途整理社区技能。",
           "目录 英文 创作",
           "各技能由不同维护者提供，安装前分别核对所需的外部服务、权限和费用。"),
    _entry("poppy", "connector", "Poppy 接入工具包", "https://personalagentprotocol.org/kit/company",
           "为网站、API 或 MCP 服务实现个人智能体协议，附接入指南和验证器。",
           "协议 MCP 开发者",
           "从一个只读任务开始，在隔离的测试环境中验证。验证器会建立真实的测试会话。", origin="protocol"),
    _entry("poppy-repo", "community", "Personal Agent Protocol", "https://github.com/personal-agent-protocol/personal-agent-protocol",
           "跟踪 Poppy 的开源规范、示例、提案和开发者讨论。",
           "GitHub 协议 开发者",
           "在 Issues 中查找实现问题或协议讨论，分享日志前移除个人信息。", origin="protocol"),
    _entry("muse-guidelines", "guide", "连接器提审指南", "https://platform.muse.ai/docs",
           "查阅官方审核要求，区分只读、写入与敏感操作，并了解如何提交连接器。",
           "开发者 API 权限",
           "先确认连接器能提供超出简单链接列表的信息价值，再按指南检查任务完整性和用户授权。", origin="official"),
    _entry("muse-privacy", "guide", "隐私和操作确认", "https://muse.ai/security-and-privacy",
           "了解 Muse 如何处理连接的应用、工作环境和需要用户确认的操作。",
           "权限 隐私 新手",
           "添加连接器前核对数据范围，定期检查已连接的应用并移除不再使用的授权。", origin="official"),
    _entry("daily-brief", "workflow", "每日 AI 早报", "/api/v1/agent/daily",
           "每天选出值得关注的 AI 事件，合并重复报道并保留原始出处。",
           "定时 简报 中文",
           "将任务复制到 Muse，按需修改时间和关注对象。请使用 Muse 能访问的公开站点。",
           origin="editorial", prompt="每天北京时间 8 点查看 {url}，选出过去 24 小时最值得关注的 5 条 AI 事件。合并重复报道，写明变化、受影响的人和原文链接。分开标注官方消息和未确认的说法。没有重要更新时简短说明。"),
    _entry("weekly-review", "workflow", "竞品一周观察", "/api/v1/agent/weekly",
           "把一周的产品变化按厂商归类，整理成供团队复核的对比清单。",
           "监控 周报 中文",
           "替换关注的公司名称后再交给 Muse，先检查第一次整理的结果。",
           origin="editorial", prompt="每周五下午 5 点查看 {url}，按 Meta、OpenAI 和 Google 汇总产品变化。逐项列出发布时间、适用地区、价格、受影响的用户和来源链接。没有可靠信息的字段标记未知，只生成草稿。"),
    _entry("muse-watch", "workflow", "Muse 更新提醒", "/api/v1/agent/search?q=Muse&window=7d",
           "定期筛选与 Meta Muse 有关的新增情报，过滤同名产品和重复报道。",
           "定时 监控 中文",
           "先试运行一次，确认站点可访问。只查看公开报道即可，无需授权个人账户。",
           origin="editorial", prompt="每天查看 {url} 和 https://muse.ai/blog ，只追踪 Meta 的个人智能体 Muse。对比上次结果，仅在出现新连接器、地区开放、注册规则或功能变化时通知我，附发布时间和原始链接，不转发私人邀请码。"),
    _entry("poppy-news", "news", "Muse 支持 Poppy 1.0", "https://muse.ai/blog/poppy-personal-agent-protocol",
           "Meta 介绍个人智能体如何通过网站、API 和 MCP 与商家协作。",
           "官方博客 协议", "来源为 Muse 官方博客。", origin="official", date="2026-11-13"),
    _entry("muse-design", "news", "Meta 介绍 Muse 的产品设计", "https://muse.ai/blog/how-we-designed-muse",
           "介绍长期目标、定时任务、通知机制与多任务对话的设计。",
           "官方博客 任务", "来源为 Muse 官方博客。", origin="official", date="2026-09-08"),
    *[
        _entry("connector-" + slug, "connector", title,
               f"https://github.com/Anil-matcha/awesome-muse-connectors/blob/main/connectors/{slug}/SKILL.md",
               description, "社区技能 " + tag,
               "链接指向独立社区项目的技能说明。请先检查请求的权限和外部服务费用，涉及修改数据时逐项确认。")
        for slug, title, tag, description in [
            ("notion", "Notion", "知识库", "检索页面与数据库，也可创建页面、追加内容或修改属性。"),
            ("figma", "Figma", "设计", "查询设计文件信息，在指定文件下添加团队评论。"),
            ("github", "GitHub", "开发", "查看仓库列表、整理待办 Issue，按需创建新 Issue。"),
            ("linear", "Linear", "项目管理", "查看分配给自己的问题，整理或创建新的工作项。"),
            ("airtable", "Airtable", "数据表", "列出可访问的数据集、读取表格记录或新增记录。"),
            ("asana", "Asana", "协作", "查看分配给自己的任务，并在项目中创建新任务。"),
            ("calendly", "Calendly", "日历", "查询可用时段和预约安排，核对受邀人或取消预约。"),
            ("brave-search", "Brave Search", "搜索", "通过 Brave 提供的搜索服务查询公开网页。"),
            ("clickup", "ClickUp", "任务", "列出工作区、查询现有工作项或新建任务。"),
        ]
    ],
]


def seed_muse(db: Session) -> None:
    ids = set(db.scalars(select(MuseResource.id).where(MuseResource.channel == "catalog")))
    for position, item in enumerate(CATALOG):
        if item["id"] in ids:
            continue
        try:
            with db.begin_nested():
                row = MuseResource(**item, channel="catalog", status="published", priority=1000 - position)
                if item["id"] in _REPOS:
                    row.stars, pushed = _REPOS[item["id"]]
                    row.checked_at = _OBSERVED
                    row.pushed_at = datetime.fromisoformat(pushed)
                    row.star_history = {str(_OBSERVED.date()): row.stars}
                db.add(row)
        except IntegrityError:
            # The API and the dedicated worker can start together.
            if not db.scalar(select(MuseResource.id).where(
                (MuseResource.url == item["url"]) | (MuseResource.id == item["id"])
            )):
                raise
    db.commit()
