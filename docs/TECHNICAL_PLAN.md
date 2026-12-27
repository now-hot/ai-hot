# AI HOT 技术方案（v2）

> 基于：AI HOT 现有代码（github.com/now-hot/ai-hot，FastAPI + Next.js + worker）
> 借鉴：Horizon（Thysrael/Horizon）的编辑层与产品化
> 核心新增：fxtwitter 免费连接器实现 X 准实时采集
> 日期：2026-12-27

---

## 一、目标与指标

| 指标 | 目标 |
|---|---|
| X 时效 | 高优先级账号发帖后 ≤2 分钟上站；普通账号 ≤5 分钟；低优先级 ≤25 分钟 |
| 采集成本 | 零 API 费用；fxtwitter 用量 ≤50 请求/分钟（官方限额 1000/分钟/IP） |
| 覆盖 | 监测名单约 106 个账号有效率 ≥95%，失效有清单 |
| 质量 | 简报单来源 ≤配额；可信度标注完整；去重无重复帖 |
| 产出 | creator 档案简报可直接转 X 选题 |
| 稳定 | worker 连续 7 天无人工干预；失败有日志、有告警、旧数据不丢 |

非目标：秒级推送（需官方 filtered stream，付费，二期评估）；全领域新闻（保持 AI 垂直）；
用个人账号 cookie 抓取（封号风险，永不采用）。

---

## 二、现状架构（保留不动的部分）

```
backend/app/
  crawler/     各来源采集器，统一返回 CrawledEntry / CrawlResult
    express_collector.py   监测账号采集：Bluesky + X(官方/RSSHub/provider/fxtwitter 四连接器)
    x_rankings.py          xbangdan / xpaiming 榜单抓取（滞后，保留作热帖补充）
    social.py              Bluesky / Mastodon
    manager.py             采集调度、入库、去重、指标刷新
  pipeline/    分类、聚类、可信度、打分、简报、翻译、发帖工坊
  routers/     items / events / express / digest / agent / mcp 等 API
  seed_express_accounts.py  监测名单种子（约106账号，带 x_handle、priority、poll_interval）
  worker.py    单实例调度所有者，按来源频率轮询
web/           Next.js 前端（express / digest / events / entities / studio 等页面）
```

关键事实：X 三个现有连接器（官方 Bearer Token / 自建 RSSHub / 第三方 provider）
均需配置才启用，未配置时 X 一手内容为空，只剩榜单抓取。这是本次要补的洞。

---

## 三、P0：fxtwitter 连接器（X 准实时）

### 3.1 接口事实（2026-12-27 实测）

- `GET https://api.fxtwitter.com/2/profile/{handle}/statuses`：200，每号返回 13–21 条
- 字段：id、text、author（screen_name/name/avatar/followers）、likes、reposts、
  replies、quotes、bookmarks、views、media、created_timestamp、url、lang、article
- 结果混有转发与回复，需按 author 过滤；时间线可能含早期置顶旧帖，需按 7 天窗口过滤
- 限额：1000 请求/分钟/IP（官方文档）；无 key、无登录；必须带自定义 User-Agent
- 波动记录：2026-12-24 时间线接口 404，12-27 恢复；`/2/search` 至今 503（不用搜索）
- 无 SLA，社区服务；连接器必须可插拔、可降级

### 3.2 轮询预算（限额不是瓶颈）

| 层级 | 账号数（种子实测） | 间隔 | 请求/分钟 |
|---|---|---|---|
| 高优先级（priority ≥94：官方号、sama、karpathy 等） | 30 | 2 分钟 | 15.0 |
| 普通（86–93） | 74 | 5 分钟 | 14.8 |
| 低优先级（<86） | 2 | 15 分钟 | 0.13 |
| 合计 | 106 | — | **约 30/分钟（每 2 分钟约 60 账号）** |

每轮上限默认 `X_FXTWITTER_MAX_ACCOUNTS_PER_CYCLE=60`，配合按「过期倍率 + 优先级」排序，确保三层账号均不被饿死；即使扩名单到 300 账号仍远低于 1000 请求/分钟限额。

延迟构成：轮询间隔 + 单请求耗时（实测约 0.3–1 秒）+ 入库。准实时成立。

### 3.3 代码设计

新增函数 `fetch_x_fxtwitter_accounts` 于 `backend/app/crawler/express_collector.py`，
与现有 `fetch_x_rsshub_accounts` 同构，复用：
- `_build_account_lookup`（账号匹配）
- `upsert_express_post_and_propagation`（入库、去重、传播链）
- `build_http_client` + `safe_http_get`（SSRF 安全、受限重试退避）

核心保障：
- **连接器独立轮询时间戳**：`Bluesky`、`RSSHub`、`fxtwitter` 各自维护独立拉取时间，避免共用 `MonitoredAccount.last_fetched_at` 导致双平台账号（21 个同时有 `bsky_actor` 与 `x_handle`）互相饿死。
- **公平防饿死排序**：按 `overdue_ratio`（距上次拉取时长 / 目标间隔，按 0.5 分桶）+ `priority` 降序选号。
- **发布时间与 7 天窗口**：优先解析 `created_timestamp`，缺失或无效时真正回退 `_snowflake_to_utc(post_id)`；跳过早于 7 天的置顶/历史旧帖。
- **分级容错与熔断**：400/404/410 账号级指数退避（15m → 30m → 60m → 120m）；遇到 429 或连续 5 次上游 5xx/网络异常立即熔断本轮，避免阻塞 2 分钟调度周期。

轮询间隔函数 `_fx_interval_minutes(acct)`：priority ≥94 → 2 分钟；≥86 → 5 分钟；其余 15 分钟。
不改种子数据里的 `poll_interval_minutes`，连接器内部映射，避免影响 Bluesky/RSSHub 现有节奏。

### 3.4 字段映射

| fxtwitter | ExpressPost / upsert 参数 |
|---|---|
| id | external_post_id |
| url（或拼 x.com/{handle}/status/{id}） | canonical_url |
| text | original_text |
| author.screen_name / name / avatar_url | author_handle / author_name / author_avatar（并回填账号空头像） |
| 监测名单 role / organization / is_official | author_role / author_org / is_official |
| likes / reposts / replies / quotes / views | metrics |
| media.photos / media.videos | media（type/url/preview_url） |
| created_timestamp（缺失回退 Snowflake） | published_at |
| article 非空 | 标题拼接正文，后续走内容整理 |

引用帖：结果含 `quote` / `quoted_post` 字段时填 `quoted_post`，`action_type="quote"`；否则 `"post"`。

### 3.5 容错与降级

- 单账号 404/410：跳过、计 `failed`、不更新 `last_fetched_at`，同时按账号退避（15–120 分钟）避免反复占槽
- 上游 5xx / 网络异常：软失败、不更新 `last_fetched_at`（下轮重试）；连续 5 次触发本轮熔断
- 429 限流：`safe_http_get(..., max_retries=1)` 退避重试后仍 429 则熔断本轮，剩余账号顺延
- 整轮失败（接口全挂）：返回统计，旧数据保留，站上无感知
- 让位逻辑：配置了官方 Bearer Token 或第三方 provider 时，fxtwitter 自动让位（设 `X_FXTWITTER_FORCE=true` 可强制并行）
- 名单校准：上线前逐个验 106 个 handle，404 的修正或停用，清单留档

### 3.6 配置项（config.py + .env.example + docker-compose.yml）

```dotenv
X_FXTWITTER_ENABLED=true
X_FXTWITTER_FORCE=false
X_FXTWITTER_MAX_ACCOUNTS_PER_CYCLE=60
```

### 3.7 接入采集周期

`run_express_collection_cycle` 中在 `rsshub` 之后调用，统计加 `x_fxtwitter_new` 与 `x_fxtwitter_failed`。
`scheduler.py` 将 `express_accounts_poll` 提频至 2 分钟粒度，同时通过 `_last_heavy_x_cycle` 保持官方 API / 第三方 provider / RSSHub 的 5 分钟节奏。

### 3.8 测试

新增 `backend/tests/test_x_fxtwitter.py`，mock HTTP 响应覆盖：
原创帖入库、引用帖/长文/视频、转发与回复过滤、7 天旧帖过滤与 Snowflake 回退、单账号 404 退避、整轮 503 软失败、429/连续失败熔断、去重、开关与让位、分层间隔与防饿死排序、双平台账号与 Bluesky 共存不饿死。

---

## 四、P1：编辑层（借鉴 Horizon Profiles）

### 4.1 配额平衡（先做）

- 落点：`pipeline/editorial.py`（精选）、`pipeline/digest.py`（简报）、
  `routers/items.py`（首页列表）
- 规则：总量上限、单来源上限（默认 3）、单类目上限、单平台上限（X 帖占比封顶）
- 实现：排序后贪心选取，超配额跳过并顺延下一条；配置化，管理员可调

### 4.2 Processing Profiles

目录结构：

```
backend/profiles/
  news/     profile.md（评分标准+输出要求） profile.json（字段/门槛/配额）
  creator/  同上：摘要+选题钩子+切入角度+争议点
  research/ 同上：背景+技术细节+相关论文/仓库
```

- 来源可绑定档案（Source.config_json.profile），未绑定走 news
- 简报与事件详情按档案渲染；前端档案切换记 localStorage
- 有大模型 Key：按 profile.md 生成；无 Key：规则版降级输出（零费用底线）
- creator 档案输出直接对接发帖工坊（studio），一键转选题

### 4.3 历史上下文

- 简报生成前按实体/主题检索近 30 天事件与往期简报，注入「前情」段
- 一期规则检索（实体匹配 + 时间窗），复用 topic_tracker 数据；向量检索二期

---

## 五、P2：交付与增长

### 5.1 Webhook 推送
- 日报/速递生成后推飞书、Telegram；配置走环境变量；失败重试 3 次并记录
- 同通道复用为采集异常告警

### 5.2 SEO
- 事件/实体/日报页：title、description、canonical、Open Graph、Twitter Card
- JSON-LD：NewsArticle / ItemList
- sitemap.xml 自动生成 + robots.txt 校准；日报页 SSR/预渲染核查
- 内链：事件 ↔ 实体 ↔ 话题 ↔ 日报

### 5.3 社交分享
- 事件卡片一键复制分享文案（站链接 + @nowXono 引流位）
- 分享图自动生成：标题 + 来源 + 热度

### 5.4 邮件订阅（二期）
- 双重确认、退订、每日一封，SMTP 配置化

---

## 六、P3：开源产品化

- README 重写：定位一句话 + 截图 + 快速开始 + 与 Horizon 对比 + Sources Welcome
- Agent 安装 Skill：`skills/ai-hot/`，npx skills add 一键装
- 配置向导 CLI：交互生成 .env 与信源选择
- 社区：群、Issue 模板、贡献指南、信源投稿
- 语义化版本 + CHANGELOG

---

## 七、优化专项

- **来源健康面板**：成功率、延迟、连续失败、最近新条目（数据已有，补展示与 API）
- **性能**：精选/首页接口短 TTL 缓存 + ETag；索引核查
  （published_at、importance_score、canonical_url、external_post_id）
- **可观测**：每轮采集结构化日志（来源/耗时/新增/失败）；健康接口汇总各连接器状态
- **数据治理**：RawItem/ExpressPost 冷热保留策略与清理脚本；去重回归测试
- **安全合规**：密钥只进环境变量；只抓公开接口、克制频率、标来源；
  不用个人 cookie；管理入口鉴权保持

---

## 八、排期、验收与回滚

| 阶段 | 内容 | 预估 | 验收 |
|---|---|---|---|
| P0 | fxtwitter 连接器+名单校准+测试 | 1–2 天 | 高优先级 X 帖 ≤2 分钟上站；日志有统计；接口挂旧数据不丢 |
| P1 | 配额+Profiles 三档案+历史上下文 | 3–5 天 | 简报分读者版；单来源不超配额；有前情段 |
| P2 | Webhook+SEO+分享卡片 | 3–5 天 | 推送到达；分享大图卡；sitemap 无报错 |
| P3 | README/Skill/向导/社区 | 持续 | 新用户 10 分钟跑起 |

每期：全量测试通过 → 文档/CHANGELOG 更新 → 部署 → 线上核查 → 汇报。
回滚：每期独立开关（X_FXTWITTER_ENABLED 等），关开关即回退；
news 档案 = 现状行为，编辑层改动不回退现有输出。

## 九、风险

| 风险 | 对策 |
|---|---|
| fxtwitter 波动/停服 | 容错跳过+熔断+旧数据保留；可插拔切官方/RSSHub/provider；可自托管 FxEmbed 到 Cloudflare Workers（免费 10 万请求/天） |
| X 帖量冲垮简报 | P1 配额紧跟 P0；Express 与新闻精选分开排序 |
| 模型费用 | 档案/翻译可降级规则版；BYOK；用量上限 |
| 合规 | 公开接口、克制频率、标来源、不用个人 cookie |

---

## 十、多维架构审计与生产加固记录（v2.1，2026-12-27）

在部署前通过多维度深度代码审计，发现并修复了以下关键架构与生产部署隐患：

1. **多容器状态同步（`api` 与 `worker` 隔离问题）**：
   - 将账号级分连接器轮询时间与 404 退避持久化至 `MonitoredAccount.connector_state_json`，将 `x_fxtwitter` 与 `core_sources` 运行态写入 `SystemSetting`，解决独立容器部署下 `/api/health` 恒报 `idle` 及重启失忆问题，并增加 >8 分钟无心跳的 `stale` 探活状态。
2. **FxEmbed 自托管容灾与安全**：
   - 新增 `X_FXTWITTER_BASE_URL` 与 `X_FXTWITTER_FALLBACK_BASE_URL` 自动故障转移；显式拦截 `UnsafeUrlError` 立即中止而非重试掩盖；`safe_http_get` 的 DNS 校验下沉至 `asyncio.to_thread` 避免阻塞事件循环。
3. **无污染转发传播与 Express ↔ Event 双向回链**：
   - 仅针对监测名单内账号或库内已有帖子记录 X 转发/引用传播（修复 `repost_accounts_count` 归零与自引用虚增）；新增 `x_rankings` 匿名存根自动修复与 `backlink_orphan_express_posts` 事后自动回链。
4. **编辑层配额精度与真实 LLM 档案驱动**：
   - 修复 `quota.py` 域名子串误判（`dropbox.com`/`box.com`）、改按 canonical anchor 解析来源与平台、在精选/日报/周报强制 `strict=True`，新增 `GET/PUT /api/settings/editorial` 运行时可配接口及 `PATCH /api/sources/{id}` 浅合并 `config_json` 防配置丢失。
   - 将 `profiles/*/profile.md` 真实接入 `analyzer.py` 的单事件分析与简报总览生成，保留零 Key 规则降级；升级 `history_context.py` 为双语 + 大厂宽泛实体防误判 + `topic_tracker` 赛道 + 社区讨论/速递联合检索。
   - MCP Server 扩展为 9 工具分阶段调用（新增 `list_topic_tracks` / `get_topic_dossier`），公共 Agent API 与 MCP 全面支持 `profile`、`lang`（双语）与 `prior_context`。
5. **推送可靠度、真实 OG 大图卡与容器打包修复**：
   - `notifier.py` 改为飞书直连优先（避免代理挂掉导致告警发不出）、Telegram 代理优先直连兜底、全日志密钥脱敏、新增速递限频推送；`scheduler.py` 改为异步事件循环发布日报 + 3 轮高速车道全挂告警与恢复通知。
   - 新增服务端 1200×630 PNG 动态 OG 图路由（`/opengraph-image`、`/events/[id]/opengraph-image`）使 X `summary_large_image` 生效；修复 `IntradayBriefPanel` 技能名 `x-post → x-single-post`；修复 `backend/Dockerfile`、`deploy-local/package.cmd`、`serverApi.ts` 及生产 Nginx 白名单覆盖。

