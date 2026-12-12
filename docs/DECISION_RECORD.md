# AI HOT 架构选型与开源复用决策记录 (ADR-001)

- **状态**：已采纳（2026-12-11）
- **背景**：综合评估《AI HOT 开源项目复用与技术实施方案 v1.0》、P0 开源尽调清单，以及团队已有生产项目 `files-glean`（知拾 v0.4.0）的真实能力与本机/部署环境。

---

## 决策 1：不 Fork `lihor-hub/news-dashboard`，采用轻量自建骨架

| 评估维度 | `lihor-hub/news-dashboard` | AI HOT 轻量自建骨架 |
| :--- | :--- | :--- |
| 运行时门槛 | README 要求 Python 3.15+、Node 26 | Python 3.12+ (`uv`)、Node 22（与 `files-glean` 完全对齐） |
| 基础设施重量 | 默认 Compose 含 PostgreSQL + pgvector + Neo4j + LangGraph | 本地零配置 SQLite；生产仅 PostgreSQL + API + Worker + Web |
| 零 AI Key 纯净度 | 公开 ADR 显示部分 ingest/enrichment 会调用 LLM 且带 OpenAI fallback | 架构级硬解耦：采集适配器不接触任何 LLM，测试硬阻断外网 AI 请求验证 |
| 前端与 SEO | React + Vite（纯 SPA） | Next.js 15 App Router（原生 SSR/SEO，与 `files-glean` 同构） |
| 核心模型匹配度 | 偏个人 RSS 阅读收件箱 | 原生面向「多源事件聚合 + 可信度定级 + 时间线 + 人工合并/拆分 + 双向 MCP」 |

**结论**：只借鉴 `agents-radar`（信源清单、双语简报思路、MCP 方向）、`clawfeed`（Digest 策展体验）和 `news-dashboard`（运行历史与健康监控字段），不引入第三方重型底座或 AGPL-3.0 依赖（RSSHub 仅作为可选外部 RSS URL，不并入代码库）。

---

## 决策 2：与知拾 (`files-glean`) 采用松耦合双向 MCP 联动，不重复造内容工厂

- **AI HOT 专注前半段**：免费多渠道采集、去重、事件雷达、可信度分层、实体演进时间线、每日简报、对外只读 MCP Server（`POST /mcp`）。
- **知拾承接后半段**：AI 深度对话（通过 MCP Client 实时查询 AI HOT 事件）、结合个人资料改写审阅（M6a/M6b）、AI 生图配图、DOCX/PDF 导出分享，以及接收 AI HOT 通过 `/api/mcp/write` 幂等归档的 Markdown 简报与事件文档。
- **优势**：零改动既有线上知拾主库，避免维护两套用户系统、两套内容编辑器和两套 AI 密钥管理。

---

## 决策 3：吸收实施方案的 6 条生产级硬约束

1. **进程隔离**：`api`（FastAPI）与 `worker`（`python -m app.worker`）分离部署；API 默认不启动内置调度器，防止多 Worker 重复抓取。
2. **防 SSRF 与响应限流**：所有外部采集与自定义信源均经过 URL 协议/内网 IP/DNS/重定向校验，限制单次响应体大小。
3. **防意外扣费**：显式禁用任何 paid fallback；AI Provider 配置每日请求上限（默认 50 次/天）并统计调用量与模型版本。
4. **新闻先展示、AI 后增强**：采集入库后立即可查，AI 翻译与四维分析按需或异步执行。
5. **人机协同纠偏**：在零 AI 自动聚类之外，提供后台「人工合并事件」与「拆分误合并条目」接口。
6. **指标驱动运营**：持续记录 `FetchRun`（耗时、状态、新增数、错误）与三时间戳（`published_at`、`first_seen_at`、`processed_at`），实时计算 `Source Success Rate` 与 `Discovery Lag`。
