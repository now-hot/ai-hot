# Agent 接入与帖子二创体验深度研究与改造方案

> 调研日期：2026-12-28
> 参考对照：`xbangdan.com`（`/mcp/`、`/posts/`）、`xpaiming.com`（`/tweets`）、`Thysrael/Horizon`、`kevinho/clawfeed`、社区 `x-baowen` 爆文架构，以及 `aihot.toolscc.xyz` 现网实测。

## 一、参考站与现网实测对照结论

| 维度 | `xbangdan.com` / `Horizon` / `ClawFeed` 的长处 | `aihot.toolscc.xyz` 现网现状与断点 | 本次改造动作 |
|---|---|---|---|
| **Agent 接入引导** | `xbangdan.com/mcp/` 以「结果先行」开篇：明确 3 步引导、按客户端分标签（Claude Code / Cursor / Codex / 其他）、4 张可在线改词的场景提示词卡、提供「先测连接再干活」的验收指令与追问指令；`Horizon` 提供 CLI/Skill 一键装与 `profile` 读者视角切换。 | `/agent` 直接进入开发者式参数调试器，缺少客户端切换标签、场景提示词与验收追问闭环；后端已实现的 `/express`、`profile=creator\|research`、`lang=zh\|en\|bi` 未在 `/agent` 页面暴露；`MCP 仅限私有接入` 缺少自托管配置说明。 | 将 `/agent` 升级为「3 步接入台 + 4 张可改参场景提示词卡 + 验收/追问一键复制 + 含 `AI 速递 / 视角 / 双语 / 爆款` 的实时调试台」，并保留 100% 免费免卡密匿名直连优势。 |
| **Feed → Agent 发现链路** | `xbangdan.com/posts/` 在热帖流上方嵌入轻量可折叠横幅，直接提供「复制低粉爆款指令」与深链 `/mcp/?scene=...`。 | `/express` 与 `/agent` 彼此孤立，浏览速递时不知道可以直接让外部 Agent 拉取同源爆款数据。 | 在 `/express` 顶部增加轻量可折叠「AI Agent 快捷接入条」，一键复制「查今日爆款并二创」指令或直达 `/agent?scene=express_remix`。 |
| **帖子二创流畅度** | `xbangdan/xpaiming` 网页本身无帖子内二创（只跳 X 原帖），依赖社区 `x-baowen` 四段式爆文提示词在外部 Agent 中改写。 | `aihot.toolscc.xyz/express` 已有「写推文 / 写串帖 / 写文章 / 选题库」直达 `/studio`，**但存在两个关键断点**：1) 点击即离开速递流，丢失浏览位置；2) 未配置个人 AI Key 的访客在 `/studio` 底部只看到「配置个人 AI」与「仅整理原文」，「复制指令与素材」藏在折叠面板里，导致第一次体验被配置墙卡住。 | 1) 在 `/express` 新增站内不跳页的「一键二创抽屉（QuickRemixDrawer）」：支持单帖与选题库合集，选 5 平台 × 4 种爆文二创角度 + 一句个人观点，提供 **一键复制完整二创提示词（零配置即用） / 站内 AI 立即生成 / 带角度与观点进发帖工坊精修** 三出口；2) 在 `/studio` 底部直接露出「复制提示词」按钮，并承接从二创抽屉带入的观点与角度要求。 |
| **Agent 爆款接口与 Skill 规范** | `xbangdan` MCP 允许按互动/爆款筛帖，配合爆文结构直接输出二创稿。 | `/api/v1/agent/express` 尚不支持 `viral_only` / `sort=hot\|latest`，Markdown 输出未附带赞/浏览/串推条数，Skill 文档未给出标准二创工作流。 | 为 `/api/v1/agent/express` 新增 `viral_only` 与 `sort` 参数并输出互动指标；同步更新 `/api/v1/agent`、`skill.zip` 与 `skills/ai-hot/SKILL.md` 中的帖子二创工作流。 |

## 二、安全、兼容与零停机约束

1. **零 Nginx 变更**：所有改动复用已放行的 `/agent`、`/express`、`/studio`、`/api/v1/agent/*` 路由，不暴露私有 `/mcp` 或管理接口。
2. **向后兼容**：`/api/v1/agent/express` 新增的 `viral_only`（默认 `false`）和 `sort`（默认 `hot`）均为可选参数，不破坏既有调用与测试。
3. **不增加上游采集压力**：所有二创与 Agent 查询均完全读取站内已有数据库，不触发额外的 FxTwitter 上游请求。
4. **双构建隔离**：严格区分 `PUBLIC_SITE`（公开只读 + 个人 AI / 零配置复制提示词）与 `ADMIN_MODE`（平台 AI + 服务端草稿），验证两套 Next.js 生产构建与全量后端测试。
