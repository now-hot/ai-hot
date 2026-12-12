# AI HOT 第一阶段免费信源清单（28 个高信噪比来源）

第一阶段全部选用**免费、免付费 API、高信噪比**的一手或权威渠道，按 5 个层级管理与分级轮询。所有信源均可在后台 `/sources` 实时开关、调频、增删与单源测试。

| 分组 | 信源名称 | 采集方式 | 默认频率 | 可信度基准 | 重点关注内容 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **AI 大厂官方** | OpenAI News | RSS | 10 分钟 | 官方 | GPT、Codex、ChatGPT、API 与政策公告 |
| **AI 大厂官方** | Google AI Blog | RSS | 15 分钟 | 官方 | Gemini、产品与研究进展 |
| **AI 大厂官方** | Google DeepMind Blog | RSS | 15 分钟 | 官方 | 基础模型、科学 AI 与前沿突破 |
| **AI 大厂官方** | Anthropic News | 网页/Sitemap 监控 | 15 分钟 | 官方 | Claude、Claude Code、安全研究与定价更新 |
| **AI 大厂官方** | DeepSeek News | 网页监控 | 15 分钟 | 官方 | DeepSeek 系列开源模型与 API 更新 |
| **AI 大厂官方** | xAI News | 网页/Sitemap 监控 | 20 分钟 | 官方 | Grok 系列模型与产品发布 |
| **AI 大厂官方** | Qwen Official Blog | RSS / 网页 | 20 分钟 | 官方 | 通义千问系列开源模型与技术报告 |
| **AI 大厂官方** | Hugging Face Blog | RSS | 20 分钟 | 官方 | 开源生态、模型发布与工具链更新 |
| **开源 Release** | Anthropic Claude Code | GitHub Releases API | 15 分钟 | 代码实锤 | Claude Code 版本更新与功能变化 |
| **开源 Release** | OpenAI Codex CLI | GitHub Releases API | 15 分钟 | 代码实锤 | Codex 命令行工具与 Agent 能力更新 |
| **开源 Release** | OpenAI Python SDK | GitHub Releases API | 30 分钟 | 代码实锤 | API 新字段、新模型能力早期信号 |
| **开源 Release** | Anthropic Python SDK | GitHub Releases API | 30 分钟 | 代码实锤 | Claude API 新特性与工具协议变化 |
| **开源 Release** | Ollama | GitHub Releases API | 20 分钟 | 代码实锤 | 本地大模型推理引擎与新模型支持 |
| **开源 Release** | vLLM | GitHub Releases API | 30 分钟 | 代码实锤 | 高性能 LLM 推理引擎新架构支持 |
| **开源 Release** | llama.cpp | GitHub Releases API | 30 分钟 | 代码实锤 | 端侧推理与最新开源模型量化支持 |
| **开源 Release** | LangGraph / LangChain | GitHub Releases API | 30 分钟 | 代码实锤 | AI Agent 编排框架核心发布 |
| **开源 Release** | OpenHands | GitHub Releases API | 30 分钟 | 代码实锤 | 开源 AI 编程 Agent 动态 |
| **开源 Release** | Dify | GitHub Releases API | 30 分钟 | 代码实锤 | AI 应用与工作流开发平台动态 |
| **模型与论文** | Hugging Face Trending Models | HF Hub API | 30 分钟 | 代码实锤 | 最新热门开源大模型权重发布 |
| **模型与论文** | Hugging Face Daily Papers | HF Daily Papers API | 60 分钟 | 学术研究 | 社区每日高赞前沿 AI 论文 |
| **模型与论文** | arXiv cs.AI / cs.CL / cs.LG | arXiv API (限频>=3s) | 120 分钟 | 学术研究 | 最新大模型、推理与 Agent 论文 |
| **开发者社区** | Hacker News AI Frontpage | HN Algolia API | 15 分钟 | 社区热议 | 真实开发者对新模型/工具的实测与争议 |
| **科技媒体** | TechCrunch AI | RSS | 20 分钟 | 媒体报道 | 融资、并购、大厂动态与产品报道 |
| **科技媒体** | The Verge AI | RSS | 20 分钟 | 媒体报道 | AI 产品体验、政策与消费级动态 |
| **科技媒体** | Ars Technica AI | RSS | 30 分钟 | 媒体报道 | 偏深度技术的行业报道与剖析 |
| **科技媒体** | MIT Technology Review AI | RSS | 60 分钟 | 媒体报道 | 行业趋势、伦理安全与深度评论 |
| **科技媒体** | Simon Willison Weblog | RSS | 30 分钟 | 社区/专家 | 顶级 AI 工程师对新模型的一手实测评测 |
| **国内科技媒体** | 机器之心 / 量子位（可选 RSS） | RSS | 20 分钟 | 媒体报道 | 中文 AI 行业动态与国内大厂跟进 |

## 速率与礼貌采集策略

- **GitHub Releases API**：未配置 `GITHUB_TOKEN` 时为 60 次/小时，可填免费个人 Token 提升至 5,000 次/小时；所有请求均携带 `If-None-Match (ETag)`，304 响应不计入配额。
- **arXiv API**：严格控制单连接且每次请求间隔 >= 3 秒。
- **RSS / 网页监控**：优先发送 `ETag` 与 `If-Modified-Since` 条件请求，只保存元数据、短摘录（<= 600 字符）与原文链接，不囤积受版权保护的全文。
