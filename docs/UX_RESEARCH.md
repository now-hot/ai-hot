# AI HOT 页面调整与竞品观察

2026 年 12 月 16 日。通过公开页面比对信息层级，再用本地生产构建检查选题、阅读、选材、复制的完整路径。以下判断来自界面观察和浏览器实测，尚无用户访谈或上线转化数据。

## 本轮取舍

| 读者要做的事 | 观察到的做法 | 在 AI HOT 的处理 |
| --- | --- | --- |
| 快速看热点或追新 | [NewsNow](https://newsnow.busiyi.world/) 把最热和实时入口放在显眼位置。[Hacker News](https://news.ycombinator.com/) 将标题、来源、时间和评论紧凑排列 | 首页合并重复的榜单和列表，直接切换热度、最新、重要。频道和排序独立，保留时间与分类筛选。精选沿用编辑顺序 |
| 判断是否值得读 | [Readhub](https://www.readhub.cn/) 把话题流和热榜分区。[AIbase](https://www.aibase.com/zh/news) 的标题、简介与时间方便扫读 | 桌面左侧显示情报，右侧精读。手机先显示列表，返回时恢复位置。紧凑模式适合只看标题 |
| 核实来源，比较观点 | [Techmeme](https://www.techmeme.com/) 将多家报道与外部讨论放在同一事件下。[Hugging Face Papers](https://huggingface.co/papers/trending) 将论文、摘要和项目入口关联 | 原稿、来源、评论、笔记各有入口。重复摘录只保留正文，保留段落索引、双语和出处。AI 导读单独标明 |
| 从情报写到稿件 | [Latent Space AI News](https://latent.space/news/) 可按时间回看内容。AI HOT 的使用路径还包括选材和写稿 | 阅读时逐段勾选，能直接把材料带入工坊。开源页区分增长指标和版本动态，社区页支持原文与译文切换 |

## AI 排行榜

[AI 排行榜](https://aihot.toolscc.xyz/rankings) 默认直达 Artificial Analysis 原图。2026 年 12 月 16 日用官网图表的分享按钮核对了各入口。官网对跨站 iframe 有限制，浏览器会阻止内嵌。页面不代理官网，不从网页抓取分数，也不用其他来源填补缺项。

| 入口 | 官网图表 | 授权后可用的官方字段 |
| --- | --- | --- |
| 综合能力 | [Intelligence Index](https://artificialanalysis.ai/models#artificial-analysis-intelligence-index-chart) | `evaluations.artificial_analysis_intelligence_index`。版本号取响应中的 `intelligence_index_version`，官方 API 仅提供主版本和次版本 |
| 编程能力 | [FrontierCode-AA 2.0](https://artificialanalysis.ai/evaluations/frontiercode-2-0#frontiercode-aa-20-score-chart) | `evaluations.frontiercode_v2_0` 以百分比展示。该项需完整版数据，已停发的 Coding Index 不参与展示 |
| 输出速度 | [Output Speed](https://artificialanalysis.ai/models#speed-tabs) | `performance_v3.mean_output_tokens_per_second`，按端到端时间计算，含首个 token 等待时间 |
| 能力与成本 | [Intelligence Index vs. Cost per Task](https://artificialanalysis.ai/models#intelligence-per-task-tabs) | 横轴为 `artificial_analysis_intelligence_index_cost.cost_per_task.total_cost`（美元），纵轴为同一模型配置的智能指数。只展示两个指标均有值的条目 |

另提供[模型总榜](https://artificialanalysis.ai/leaderboards/models)、[编程智能体](https://artificialanalysis.ai/agents/coding-agents#coding-agents-performance-chart-tabs)、[任务耗时](https://artificialanalysis.ai/models#agentic-speed-tabs)和[任务成本](https://artificialanalysis.ai/models#cost-tabs)入口。不同评测、推理配置与网站筛选范围会改变顺序，原图为准。

### 服务端配置

默认 `AA_PUBLIC_RANKINGS=off`。未启用时，`GET /api/rankings` 返回 `external`，不会读取旧评测缓存或向官网请求数据。公开展示前先确认 [API 的署名与许可](https://artificialanalysis.ai/data-api/docs#attribution)及[外部使用范围](https://artificialanalysis.ai/pricing)。取得相应许可后，给 API 服务配置 `AA_API_KEY` 并把 `AA_PUBLIC_RANKINGS` 设置为 `free`（精简字段）或 `pro`（完整版字段）。密钥只通过服务端请求头发送。两种模式分别使用 [OpenAPI](https://artificialanalysis.ai/api/v2/openapi) 中的 `/api/v2/language/models/free` 和 `/api/v2/language/models`。

完整快照缓存 3 小时，访问时触发更新。只在所有分页完整、同版本且模型 ID 不重复时替换数据。启用后图表保留官方模型名和推理配置，按单项原值排序，不推算官网名次。无权限、同步中、更新失败或字段缺失时展示对应的官网入口。未取得官方展示权限时，用模拟响应验证接口契约。

### AI HOT 本站热度

独立统计最近 24 小时、7 天或 30 天的本站事件，按最近活跃时间分组。中英文标题或实体标签命中同一系列只计一次，包含常见别名及同名产品。同一事件可以关联多个系列。蓝色表示新闻、绿色表示讨论。该图衡量本站内容热度，与模型能力分开。历史不足时标明覆盖范围并隐藏无法比较的增减。可切换表格、查看近期情报、带入工坊、复制文字或导出 PNG。

## 验证范围

- 在宽 390、高 844 像素的浏览器里，旧版首条列表距顶部约 462 像素，新版为 248 像素。切到最新、近 7 天，打开展示列表的第 9 条再返回，滚动位置恢复到原来的 851 像素。
- 普通版和管理员版分别生产构建。实测排序与方向键、时间或分类筛选、搜索、分页、收藏和取消收藏、专注阅读、深色主题。管理员版使用本机接口代理，未连接生产账号。
- 在普通版中勾选一段原稿，带入工坊，整理微信公众号底稿。复制排版正文后读回纯文本和 HTML，添加标题封面再复制图文后，HTML 里包含一张内嵌图片。第三方平台可能会过滤图片或样式，可单独复制或下载配图。
- 本地预览使用公开数据快照及隔离数据库，部分列表由快照模拟。未向外部平台发帖，未调用付费模型。

## 情报简报与发帖工坊

在 24 条公开情报的本地样本中，11 条只有标题。用标题扩写很容易把猜测当作事实。因此选题优先展示有正文的情报。转写简报时保留当期内容和来源，过滤配图说明和不完整的尾句。整组选材缺少正文时提示补充，部分缺少时指出具体条目。社群评论和 AI 解读单独展示。

工坊默认从 AI 写作开始。可以留空让 AI 从近期情报中挑一条写稿，也能给出一句要求或指定材料。编辑器下方可直接输入改稿要求，结果另存新版。编辑与发布准备使用同一份文稿，切换写法不会改变已完成稿件的发布格式。文章可分别复制标题、排版正文和纯文本，短视频把口播与画面提示分开，串帖在增删后重新编号。完整操作见[写作技能说明](WRITING_SKILLS.md)。

| 渠道 | 校对依据和适用范围 |
| --- | --- |
| X | 按[官方字符规则](https://docs.x.com/fundamentals/counting-characters)估算标准帖 280 个加权字符，常见中日韩文字计 2，识别到的链接计 23，串帖包含序号。最终以 X 编辑器计数为准 |
| 微信公众号 | [新增草稿接口](https://developers.weixin.qq.com/doc/subscription/api/draftbox/draftmanage/api_draft_add)的标题限 32 字，摘要限 120 字。网页编辑器可能不同。外部图片可能被移除，提供本地图片包供重新上传 |
| 头条、小红书 | 头条标题 30 字、小红书标题 20 字与正文 1,000 字作为编辑建议。实际限制以相应投稿页面为准，工坊保留原文 |

用本地发行构建检查 320、390、768、1024 和 1440 像素宽的页面。管理端用本机接口转发和独立数据库验证保存与重开，个人 AI 用模拟响应检查解析与失败提示。测试不覆盖平台账号授权、线上审稿或实际发布。

### AI 改稿与成稿复核

在 1440、390 和 320 像素宽的浏览器里，用同一篇稿测试了改写到另外两个平台、返回初稿继续改写、只看变化和重新打开。含重复句和 emoji 的选段用例确认只有目标句子被替换。停用写作偏好后请求里没有该字段，测试范文也没有进入模型请求和发布包。

用六组虚构素材，通过管理端写作流程提取新旧指令，分别交给独立写作代理，并用工坊的解析与保存逻辑回放。两轮评审均对每组随机交换稿件位置，评审只看素材、要求、标题、正文和摘要。首轮发现假设容易写成已有决定。调整后，第二轮两名评审在六组中有五组都偏好新版，一组都偏好旧版。单独修订小红书写法后，一名新评审在同题复测中更喜欢修订稿。另取三道新题，两篇可以直接使用，一篇预约安排需要说明时间条件的两种理解。

样本小，写作和评审都由独立代理完成。结果用于发现具体错误，无法预测特定供应商、账号或平台的过审表现。
