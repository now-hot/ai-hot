# AI HOT (`now-AIHOT`)

**AI 行业事件情报引擎 · 零 API 费用起步 · 可插拔 DeepSeek · 原生双向联动知拾 (`files-glean`)**

> 看懂 AI 的每一次变化：不是碎片化新闻堆砌，而是以「事件」为中心的多源事实追踪、可信度分级、热度识别，以及面向人类与 AI Agent（MCP）的双端情报底座。

## 核心特性

- **零 API 费用即可完整运行**：内置 28 个免费一手 AI 信源（OpenAI、Google、DeepMind、Anthropic、DeepSeek、xAI、Qwen、GitHub Releases、Hugging Face、arXiv、Hacker News、核心科技媒体）。无需任何大模型 Key，即可完成采集、正文清洗、规则分类、中美实体识别、跨源去重与事件聚类、可信度定级、每日 Markdown 简报和 MCP 查询服务。
- **事实与解读分离**：每张事件卡片区分 `官方确认`、`代码实锤`、`多源交叉`、`社区热议`、`待验证`，完整保留原始链接、发布时间与系统首次发现时间。
- **可插拔 AI Provider（BYOK）**：在 `/settings` 页面随时填入 DeepSeek（一键预设）、OpenAI、本地 Ollama 或任意 OpenAI 兼容接口的 API Key，即刻启用中文翻译、结构化事件影响分析和增强版每日简报。
- **与知拾 (`files-glean`) 原生双向打通**：
  - **知拾 → AI HOT**：内置标准 Streamable HTTP 只读 MCP Server（`POST /mcp`），完全兼容知拾的 MCP Client 严格安全策略，可在知拾 AI 对话中实时检索今日 AI 事件并结合个人文档创作与配图。
  - **AI HOT → 知拾**：支持将每日简报或单个热点事件通过知拾 `/api/mcp/write` 一键幂等归档到个人文档库，支持同日更新不重复建档。

## 本地快速启动（无需 Docker，SQLite 开箱即跑）

### 1. 启动后端 API 引擎（Python 3.12+ / `uv`）

```powershell
cd backend
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

访问 API 文档：http://127.0.0.1:8000/docs

### 2. 启动独立单实例采集 Worker（按信源频率定时轮询）

```powershell
cd backend
# 单次全量抓取后退出（适合首次拉取或验证）
uv run python -m app.worker --once --all

# 常驻后台调度模式（唯一调度所有者，避免多 API 进程重复采集）
uv run python -m app.worker
```

### 3. 启动前端情报台（Node.js 22+）

```powershell
cd web
npm install
npm run dev
```

打开浏览器访问：http://127.0.0.1:3002

在 [Agent 接入](http://127.0.0.1:3002/agent) 预览新闻、搜索、热点与滚动简报，复制订阅地址或下载本站的 `now-aihot` Skill。解压到客户端的 skills 目录后应得到 `now-aihot/SKILL.md`。本机安装包指向本机服务，远程客户端需要可达的 HTTPS 站点。

| 公开 GET 路径 | 内容 |
|---|---|
| `/api/v1/agent` | Markdown 查询说明和分类表 |
| `/api/v1/agent/express` | AI 速递（监测的全球 AI 公司、创始人、研究员与开发者一手中文动态） |
| `/api/v1/agent/featured` | 新闻精选，按重要度、来源和材料质量筛选并合并重复标题和内容 |
| `/api/v1/agent/edition` | 最新一期公开日报。网页在 `/digest` 展示最近 30 期，与个人简报隔离 |
| `/api/v1/agent/latest`、`/hot`、`/search` | 最新、热点、关键词查询，后两项同属 `/api/v1/agent` |
| `/api/v1/agent/events/{uuid}` | 最近 30 条新闻报道及原文，按发布时间升序 |
| `/api/v1/agent/daily`、`/weekly`、`/monthly` | 过去 24 小时、7 天、30 天的重要事件，实时选取，不读取或保存个人简报 |
| `/api/v1/agent/rss.xml` | 以事件链接为稳定标识的 RSS 2.0 订阅 |
| `/api/v1/agent/skill.zip` | 绑定本站公开地址的 Skill |

最新、热点、搜索和 RSS 支持 `window=24h|7d|30d`、`category`、`limit=1..30` 与 `q`。搜索必填关键词，默认 7 天，其余默认 24 小时。按原始新闻发布时间筛选，同一事件只返回一次。热点只计每个信源最近一次报道，权重每 24 小时减半。信源数不代表独立核实次数。公开查询无需模型或 MCP 令牌。

### 4. 运行测试

```powershell
cd backend
uv run pytest -v
```

## 文档

- [Muse 生态导航](docs/MUSE.md) 汇总连接器、Telegram Bot、工具和公开邀请，支持投稿审核与分类订阅。启动后访问 [Muse 专区](http://127.0.0.1:3002/muse)。

- [发帖工坊写作技能、个人导入与开源参考](docs/WRITING_SKILLS.md)

- [生产部署与升级：公开站、管理员入口、备份与回滚](docs/DEPLOYMENT.md)
- 公开站允许免登录浏览。个人 AI 的密钥只存在当前标签页内存中，刷新后清除；模型服务需支持浏览器跨域请求。个人简报和工坊草稿保存在当前浏览器，共用设备时请使用独立浏览器配置。
- 本地开发模式保留完整权限，不要直接暴露到公网。生产 Compose 要求设置 `POSTGRES_PASSWORD` 和 `AIHOT_SECRET_KEY`，升级已有实例时须沿用原值。

- [架构选型决策记录 (ADR-001)](docs/DECISION_RECORD.md)
- [架构设计与知拾双向 MCP 契约](docs/ARCHITECTURE.md)
- [首批 28 个免费信源清单](docs/SOURCES.md)
