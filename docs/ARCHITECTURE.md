# AI HOT (`now-AIHOT`) 架构设计与技术规范

## 1. 产品定位与核心原则

**AI HOT** 是一个轻量化、零 API 费用起步的 **AI 行业事件情报引擎**，与 [知拾 (files-glean)](../files-glean) 采用**松耦合双向 MCP 联动**模式：

- **AI HOT（前半段 · 情报底座）**：负责 24×7 免费多渠道采集、清洗去重、以「事件」为中心的聚合与时间线追踪、可信度分级、热度识别、极简公开情报前台、对外只读 MCP Server。
- **知拾 files-glean（后半段 · 创作与知识库）**：负责基于 AI HOT 实时情报的深度对话、结合个人资料写稿改写、AI 配图、审阅归档与导出分享。

### 三条不可违背的工程原则

1. **采集与 AI 彻底解耦（Free-first）**：不配置任何大模型 API Key，系统仍完整支持采集、去重、分类、实体识别、事件聚类、热度评分、简报生成与 MCP 服务；填入 DeepSeek 等兼容 Key 后即插即用解锁中文翻译与深度影响分析。
2. **事实与解读严格分层**：原始官方公告 / 开源代码变更 / 媒体报道 / 社区实测反馈 / AI 分析在数据结构与界面上分开存储与展示，每条情报均可追溯原始 URL、发布时间、首次发现时间。
3. **零缝合怪、轻量可控**：单一 Python FastAPI 情报引擎 + 单一 Next.js 前端，本地默认 SQLite 零配置秒启动，生产通过 Docker Compose 无缝切换 PostgreSQL。

---

## 2. 系统总体架构

### 进程隔离部署（防多 Worker 重复调度）

生产与标准运行拆分 4 个清晰角色（见 `docker-compose.yml`）：
- **`api`**（`uvicorn app.main:app`）：无状态 REST API + 只读 MCP Server（`POST /mcp`），默认 `ENABLE_EMBEDDED_SCHEDULER=false`，可安全多进程扩展。
- **`worker`**（`python -m app.worker`）：唯一采集调度所有者，运行 `APScheduler` 按源优先级定时轮询，并通过单实例文件锁避免重复启动。
- **`web`**（Next.js 15 standalone）：极简深色科技风情报前台与后台管理界面。
- **`db`**：本地开发默认 SQLite（零配置秒启），生产使用 PostgreSQL 16。

```mermaid
flowchart LR
    subgraph Sources["免费一手信源（零 API 费用）"]
        S1["官方 RSS / Atom<br/>OpenAI · Google · DeepMind · HF"]
        S2["官网监控<br/>Anthropic · DeepSeek · xAI"]
        S3["开源生态<br/>GitHub Releases · Hugging Face"]
        S4["学术与社区<br/>arXiv · Hacker News"]
        S5["科技媒体 RSS<br/>TechCrunch · Verge · Ars · MIT TR"]
    end

    subgraph Backend["now-AIHOT Backend (Python FastAPI + uv)"]
        C["采集调度器<br/>APScheduler + ETag/增量"]
        P["无 AI 确定性流水线<br/>trafilatura · 实体识别 · 事件聚类 · 可信度定级"]
        AI["可插拔 AI Provider<br/>DeepSeek / OpenAI / Ollama (BYOK)"]
        DB[("SQLite (本地)<br/>PostgreSQL (生产)")]
        API["REST API"]
        MCPS["只读 MCP Server<br/>POST /mcp"]
        ARCH["知拾归档客户端<br/>MCP Write Client"]
    end

    subgraph Frontend["now-AIHOT Web (Next.js 15)"]
        UI["今日雷达 · 事件时间线 · 简报 · 信源监控 · 配置台"]
    end

    subgraph Glean["知拾 files-glean"]
        GMCP["站内 MCP Client<br/>AI 对话调用情报"]
        GWRITE["对外 /api/mcp/write<br/>自动归档 Markdown 简报"]
    end

    Sources --> C --> P --> DB
    DB <--> AI
    DB --> API --> UI
    DB --> MCPS --> GMCP
    DB --> ARCH --> GWRITE
```

---

## 3. 核心数据模型

SQLAlchemy 2.0 声明式模型，同时兼容 **SQLite（开发默认）** 与 **PostgreSQL（生产）**：

| 表名 | 职责 | 关键字段 |
| :--- | :--- | :--- |
| `sources` | 信息源注册表与健康监控 | `slug`, `name`, `source_type` (`rss`/`github_release`/`huggingface`/`arxiv`/`hackernews`/`webpage`), `url`, `category`, `credibility_tier`, `poll_interval_minutes`, `enabled`, `etag`, `last_modified`, `last_fetched_at`, `last_success_at`, `last_error`, `total_items`, `config_json` |
| `raw_items` | 原始采集条目（只存元数据与版权安全短摘录） | `source_id`, `external_id`, `canonical_url` (唯一索引), `title`, `excerpt` (<=600字), `author`, `language`, `category`, `entities_json`, `published_at`, `first_seen_at`, `processed_at`, `content_hash`, `raw_metrics_json` |
| `events` | 聚合后的核心事件卡片 | `slug`, `title`, `title_zh`, `summary`, `summary_zh`, `category`, `credibility_status` (`official_confirmed`/`code_verified`/`multi_source`/`community_buzz`/`unverified`), `importance_score`, `heat_score`, `source_count`, `entities_json`, `ai_analysis_json`, `ai_processed_at`, `first_seen_at`, `last_activity_at` |
| `event_items` | 事件与原始条目的关联（支撑时间线） | `event_id`, `raw_item_id`, `role` (`official`/`code`/`media`/`community`/`paper`), `similarity_score`, `added_at` |
| `digests` | 生成的每日/时段情报简报 | `digest_date`, `window_hours`, `title`, `markdown_content`, `event_count`, `ai_enhanced`, `created_at` |
| `system_settings` | 后台配置（AI Provider、知拾对接等，敏感值加密存储） | `key`, `value_json`, `is_secret`, `updated_at` |
| `glean_archives` | 推送到知拾的归档回执（支持幂等更新） | `target_type` (`digest`/`event`), `target_key`, `title`, `request_id`, `document_id`, `document_updated_at`, `status`, `error_message`, `updated_at` |
| `fetch_runs` | 采集执行日志（延迟与稳定性指标） | `source_id`, `started_at`, `finished_at`, `status`, `fetched_count`, `new_items_count`, `error_message` |

> **三个关键时间指标**：每条资讯同时记录 `published_at`（源站原始发布时间）、`first_seen_at`（系统首次发现时间）、`processed_at`（流水线完成处理时间），便于量化采集实时性与漏报率。

---

## 4. 无 AI Key 的确定性情报流水线

1. **URL 规范化与精确去重**：去除 `utm_*`/`ref` 等跟踪参数，按 `canonical_url` + `content_hash` 精确去重。
2. **规则分类与实体提取**：内置覆盖中美 AI 核心生态的实体词典（OpenAI、Anthropic、Google/DeepMind、xAI、Meta、DeepSeek、Qwen/阿里、智谱 GLM、月之暗面 Kimi、字节豆包、Cursor、Claude Code、Codex、Hugging Face 等）与主题分类器（模型发布 / AI 编程 / Agent / 开源项目 / 学术突破 / 行业资本 / 政策安全）。
3. **跨源事件聚类（零 API 费用）**：
   - 仅在近 72 小时活跃事件窗口内比对；
   - 对标题与摘要提取中英文词元 + 字符 n-gram + 共享实体权重，计算加权 TF-IDF / Jaccard 相似度；
   - 超过阈值（且无冲突公司实体）即并入同一事件卡片，自动刷新时间线、`source_count`、可信度与热度分。
4. **可信度自动定级**：
   - 含官方博客/公告来源 → `official_confirmed`（官方确认）
   - 含 GitHub Release / Hugging Face 模型仓库一手来源 → `code_verified`（代码/模型实锤）
   - 2 家以上独立媒体/研究渠道交叉报道 → `multi_source`（多源交叉）
   - 来自 Hacker News 等社区高热讨论 → `community_buzz`（社区热议）
   - 单一非官方源 → `unverified`（待验证）
5. **重要性与升温评分**：综合来源权威权重、跨源报道数、实体重要度、社区互动（HN 点赞/评论、HF 下载/点赞）以及时间衰减因子，自动选出“今日必看 Top 5”与“升温热点 Top 3”。

---

## 5. 可插拔 AI Provider（BYOK）

- 统一采用 **OpenAI Chat Completions 兼容协议**，内置常用预设：
  - **DeepSeek**：`https://api.deepseek.com` + `deepseek-chat`
  - **OpenAI**：`https://api.openai.com/v1` + `gpt-4o-mini`
  - **本地 Ollama**：`http://127.0.0.1:11434/v1` + 任意开源模型
  - **自定义兼容接口**：任意 Base URL + Key + Model
- 数据库内使用对称密钥（`AIHOT_SECRET_KEY` 派生 Fernet）加密保存 API Key，管理接口只回传脱敏前缀与 `has_api_key` 标记。
- **结构化防幻觉 Prompt**：输入只包含该事件已采集的原始事实条目，要求模型严格基于输入输出 JSON（`title_zh`、`summary_zh`、`core_change`、`industry_impact`、`developer_impact`、`watch_next`），无法确认的信息必须标注“原文未提及”。

---

## 6. 与知拾（`files-glean`）的双向 MCP 协议契约

### 方向 1：知拾 → AI HOT（只读 MCP Server：`POST /mcp`）

严格遵循 `files-glean/src/lib/mcp-client.ts` 的安全与 Schema 约束：
- **传输协议**：无状态 Streamable HTTP JSON-RPC 2.0（`POST /mcp` 返回 JSON；`notifications/initialized` 返回 `202`；`GET`/`DELETE` 返回 `405 Allow: POST`）。
- **鉴权**：可选配置 `AIHOT_MCP_TOKEN`（推荐配置），客户端通过 `Authorization: Bearer <token>` 访问。
- **Schema 规范**：JSON Schema 2020-12，**不使用** `pattern`、`patternProperties`、`$id`、`$dynamicRef` 等受限关键字；所有工具显式声明 `annotations: { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false }`。
- **输出预算**：每个工具返回精炼 Markdown 文本 + `structuredContent` + 合法 HTTPS `resource_link` 列表，严格控制在 20,000 字符以内。
- **暴露工具（5 个）**：
  1. `get_today_brief`：获取今日（或近 N 小时）Top 重要事件、升温热点及原始来源。
  2. `search_events`：按关键词、实体、分类、可信度、时间范围检索聚合事件。
  3. `get_event_detail`：获取单个事件的完整多源时间线、社区反馈与 AI 解读。
  4. `get_entity_timeline`：查看某公司/模型（如 OpenAI、Anthropic、DeepSeek、Claude）的历史事件线。
  5. `list_sources_health`：查看信源覆盖、最近采集时间与健康状态。

在知拾服务器环境变量 `MCP_ALLOWED_SERVERS` 中添加一条白名单即可直接接入：

```json
[
  {
    "name": "AI HOT 行业情报",
    "url": "http://127.0.0.1:8000/mcp",
    "tools": [
      "get_today_brief",
      "search_events",
      "get_event_detail",
      "get_entity_timeline",
      "list_sources_health"
    ],
    "allowPrivate": true
  }
]
```
> 生产部署请改为公网 HTTPS 地址并将 `allowPrivate` 设为 `false`。

### 方向 2：AI HOT → 知拾（自动归档到文档库）

调用知拾已实现的 `POST {GLEAN_BASE_URL}/api/mcp/write`：
- 携带 `Authorization: Bearer fgmcp_...`、`MCP-Protocol-Version: 2025-11-25`。
- 首次归档调用 `create_requirement_document(title, content, requestId)`，并将返回的 `documentId` 与 `updatedAt` 存入 `glean_archives`。
- 同日简报或同一事件再次更新归档时，自动携带 `documentId` 与 `baseUpdatedAt` 调用 `update_requirement_document`，避免重复生成冗余文档；网络超时重试复用同一 `requestId` 保证幂等。

---

## 7. 目录结构

- `backend/`：Python 3.14 + `uv` + FastAPI 采集与情报引擎（含 MCP Server、知拾归档客户端与测试套件）
- `web/`：Next.js 15 + React 19 + TypeScript + Tailwind 极简深色科技风情报台
- `docs/`：架构规范与信源清单
- `docker-compose.yml`：PostgreSQL + Backend + Web 一键容器化部署
