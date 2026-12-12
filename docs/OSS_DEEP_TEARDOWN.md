# 开源项目源码级深度拆解与 AI HOT 融合方案

> 审计日期：2026-12-11（全部基于真实源码检出与逐文件阅读，非二手摘要）

## 1. 被审查仓库版本与许可登记

| 仓库 | 审查 Commit | 许可证 | 代码规模 | 核心定位 | 融合决策 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `duanyytop/agents-radar` | `c847fc5` | MIT | TypeScript，4,914 文件（含大量历史静态简报） | AI CLI/开源/社区定时日报 + Cloudflare MCP | **深度吸收**：社区采集器（Lobste.rs/Dev.to/GitHub Trending）、核心 CLI & 推理引擎仓清单 |
| `Jimmuji/ai-daily-digest` | `8dd5ad8` | MIT | Python，1,215 文件（含历史日报/音频） | 免费 RSS/API + DeepSeek 每日中英简报 | **深度吸收**：AI 圈热议聚合源（smol.ai/TLDR/Reddit/The Decoder/MarkTechPost）、严禁标题党的 DeepSeek Prompt 纪律 |
| `kevinho/clawfeed` | `38b43f0` | MIT | Node.js + SQLite，67 文件 | 多周期 Digest + Source Packs + Mark 深读 | **吸收产品模型**：Source Packs 主题信源包、4h/24h/7d 多周期简报、收藏/深读标记 |
| `lihor-hub/news-dashboard` | `511511e` | MIT | FastAPI + React/Vite + PG/pgvector/Neo4j，1,328 文件 | 全功能个人技术新闻收件箱 | **不整体 Fork，定点吸收**：`perspectives.py` 三维多视角分析框架、已读/收藏 Triage 工作流 |

---

## 2. 源码级核心发现（实证清单）

### 2.1 `duanyytop/agents-radar` (`c847fc5`)
- **`config.yml`**：覆盖了最新一代 AI CLI 与基础设施仓库，补齐我们原清单空白：
  - AI CLI：`anomalyco/opencode`、`QwenLM/qwen-code`、`anthropics/claude-code`、`openai/codex`
  - AI Infra：`sgl-project/sglang`、`BerriAI/litellm`、`unslothai/unsloth`、`vllm-project/vllm`、`ggml-org/llama.cpp`、`ollama/ollama`
- **免费高质量开发者社区/观点采集器**：
  - `src/lobsters.ts`：直接读取 `https://lobste.rs/t/ai.json` 和 `https://lobste.rs/t/ml.json`，免 Key、信噪比极高，自带 `score`、`comment_count` 与评论区直链。
  - `src/devto.ts`：调用 Forem 公开 API `https://dev.to/api/articles?tag=ai&top=3`，包含开发者实战文章、点赞数、评论数与阅读时长。
  - `src/trending.ts`：抓取 `https://github.com/trending?since=daily`，实时捕获当日暴涨星标的 AI 开源项目。
- **`mcp/src/index.ts`**：其 MCP 读取的是 GitHub Pages 静态 `manifest.json` 和 Markdown 文件；相比之下，AI HOT 直接基于实时数据库暴露结构化事件、时间线与实体查询，且严格适配 `files-glean` 的 Schema 白名单，实时性和可查询度更强。

### 2.2 `Jimmuji/ai-daily-digest` (`8dd5ad8`)
- **`scripts/sources.py`**：解决了“零成本无付费 X API 如何看 AI 圈观点热议”的核心痛点：
  - **AI 圈讨论聚合**：`https://news.smol.ai/rss.xml`（smol.ai AINews 每日消化 Twitter/X、Reddit、Discord 工程圈核心讨论）、`https://tldr.tech/api/rss/ai`。
  - **高敏 AI 垂直与中文媒体**：`The Decoder`、`MarkTechPost`、`Wired AI`、`IEEE Spectrum AI`、`InfoQ 中文`、`量子位`。
  - **硬核开源社区**：`Reddit r/LocalLLaMA` 与 `r/MachineLearning` 公开 top RSS（best-effort，遇限流自动降级不影响其他源）。
- **`scripts/summarize.py`**：实战打磨的 DeepSeek Prompt 原则非常值得直接移植：
  - **反标题党纪律**：严禁「震惊 / 炸了 / 杀疯了 / 重磅 / 王炸 / 彻底改变」，强制克制客观；
  - **单源保护**：重大模型/研究发布即使只有单一官方/论文来源，也绝不因热度低而丢弃；
  - **保留“AI 圈热议”板块**：专门提炼开发者社区的争论与大牛观点，而不是只报冷冰冰的通稿；
  - **头条备选 + 输出截断保护**：提供 1 条主标题 + 2 条不同风格备选标题，便于直接用于内容传播。

### 2.3 `lihor-hub/news-dashboard` (`511511e`)
- **`backend/news_dashboard/perspectives.py`**：最有价值的差异化模块——结合主新闻与同主题关联文章，要求模型输出严格的 3 维结构化多视角 JSON：
  1. `verified_facts`（多方交叉核实的核心事实）
  2. `omissions`（原文忽略的重要前提、限制或背景）
  3. `alternative_perspectives`（不同立场、社区质疑或竞争对手视角）
- **为什么仍不直接 Fork 它**：源码树确认其包含 `graph_store.py` (Neo4j)、`embeddings.py` (pgvector)、`keycloak_admin.py`、`tts.py`、`selenium_client.py`、`agent_actions.py`、`dify.py`、`greader.py` 等超过 55 个耦合后端模块；将其裁剪并改造成以「事件+观点帖」为中心、且无缝对接 `files-glean` 的系统，远不如将它的精华能力原生融合进我们干净的 `now-AIHOT` 引擎。

### 2.4 `kevinho/clawfeed` (`38b43f0`)
- **`migrations/005_source_packs.sql`**：将零散信息源打包为可一键启停的 **Source Packs（主题信源包）**，极大降低用户管理 40 个信源的认知负担。
- **`templates/curation-rules.md` & `templates/digest-prompt.md`**：
  - 将简报拆为 **4 小时快报 / 每日简报 / 每周回顾** 多周期节奏；
  - 引入 **Mark（收藏/深读标记）** 工作流，对感兴趣的新闻或观点帖一键标记并触发深度拆解。

---

## 3. AI HOT 高标准融合升级清单（本次全量实施）

1. **双轨内容引擎（新闻 + 观点帖）**：
   - 新增 `content_kind` (`news` | `discourse`) 与 `pack_slug` 主题包归属；
   - 新增 **Lobste.rs**、**Dev.to**、**GitHub Trending AI** 三个免费采集器，并在 **Hacker News** 采集器中自动抓取高赞帖子的 **Top 2 真实开发者高赞评论摘录**；
   - 扩充至 **40 个高信噪比免费信源**，编入 5 大 **Source Packs**（`official-labs`、`community-discourse`、`ai-coding-agents`、`infra-models`、`media-research`），支持后台一键启停整包。
2. **「新闻 + 相关观点帖」自动关联与独立观点广场**：
   - 事件详情页自动召回最相关的社区观点帖、开发者实测与 HN 高赞评论（`related_discussions`），实现“看新闻的同时直接看圈内人怎么评”；
   - 新增 `/discourse` **观点热议广场**，集中浏览社区观点、独立评测与高赞评论，每条帖子自动关联对应的新闻事件。
3. **融合版 DeepSeek 多视角提示词（`v2.0`）**：
   - 结合 `news-dashboard/perspectives.py` 与 `ai-daily-digest/summarize.py`：输出严禁标题党的中文标题与摘要、四维行业/开发者影响分析、以及**已核实事实 / 遗漏背景 / 反方与社区视角**三栏卡片；
   - 简报支持 **4 小时快报 / 24 小时日报 / 7 天周报**，强制包含「今日重点事件」与「AI 圈观点热议」两大板块。
4. **阅读 Triage 与明暗双主题高标准 UI**：
   - 新增事件**收藏（Mark/Bookmark）**与**已读/未读**状态持久化及筛选；
   - 全站基于语义化 CSS Design Tokens 重构为**浅色（Editorial Light）+ 暗色（Obsidian Dark）+ 跟随系统**三态无闪烁切换，顶栏一键切换主题，兼顾白天通透阅读与夜晚沉浸监控。
