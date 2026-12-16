# 社区热议与公开信源

## 入口与含义

打开「社区热议」切换全部、X 热榜、论坛讨论、社交动态或观点文章。支持按来源、内容分类、时间、关键词筛选。可以直接访问 `/discourse?channel=x` 或 `/discourse?channel=forum`。最近 24 小时、3 天、7 天和 14 天从当前时间向前计算。切换至「最新」按原帖发布时间倒序。

页面在前台时每分钟检查站内数据，点击「每分钟刷新」可暂停。手动刷新只读站内缓存数据，不会要求外站立即重新生成榜单。原帖发布时间、首次收录时间、榜单观测时间分别记录。没有有效时间的榜单话题不使用抓取时刻替代。

## 两个 X 榜单

2026 年 12 月 16 日检查线上采集记录，时间均为 UTC。以下是一次检查的结果，可用性会随上游变化。

| 入口 | 本次核验 | 系统处理 |
| --- | --- | --- |
| [X榜单热门话题](https://xbangdan.com/words/) 与 [中文热帖](https://xbangdan.com/posts/) | 两个入口各连续 20 次 HTTP 403，累计入库 0 条 | 显示访问受限，保留上次成功时间。连续 3 次受限后重试间隔至少一天。 |
| [X排名全球热帖](https://xpaiming.com/tweets) | 10 时 55 分左右累计 102 条，过去 24 小时新收录 42 条，平均原帖至入库相隔 1264 分钟 | 每 30 分钟检查公开 HTML，支持条件请求，按 X 原帖 ID 推算发布时间，同 ID 合并。 |

[X 排名条款](https://xpaiming.com/terms)说明平台约每 6 小时采样并有日聚合。[站方爬取规则](https://xpaiming.com/robots.txt)限制 API 等路径。项目只使用公开榜单页。[X 榜单官方说明](https://github.com/jedeeai/xbangdan)列有[需开通的只读 MCP](https://xbangdan.com/mcp/)。未能验证可匿名访问的实时推送。若需要直接监听 X 原帖，可评估[官方过滤流](https://docs.x.com/x-api/posts/filtered-stream/introduction)与[费用](https://docs.x.com/x-api/getting-started/pricing)，本次未启用付费访问。

同一条帖子跨榜只进入社区列表一次，可以按两边的来源分别查到。各榜保留本次曝光、上一观察时刻及两次差值。上游数据可能向下修正。首次观测没有差值。曝光、每小时曝光、赞、帖数和参与人数分开呈现。正文去除链接与提及后再判断 AI 相关性，展示保留原始信息。

## 更新与归类

- 热门先按来源分别取候选，再综合时间、实际互动和来源分布。曝光量经压缩后参与计算。单源筛选时无需做跨来源平衡。
- [Hacker News](https://hn.algolia.com/api) 默认每 5 分钟更新。按评论 ID 去重，在全站最近最多 500 条评论中汇总候选主题近 15 分钟、1 小时的新增量。这是样本下限。超过 15 分钟未更新的样本不再展示或加权。
- [Bluesky](https://docs.bsky.app/docs/api/app-bsky-feed-search-posts) 默认每 10 分钟、[Mastodon](https://docs.joinmastodon.org/methods/timelines/) 每 12 分钟检查。刷新互动不改变原发布时间、首次收录时间及新增计数，临时缺少评论时保留此前结果。
- 旧库升级仅更新 URL、类型及原始间隔一致的内置源。保留启停、更改过的采集间隔及明确关闭的 HN 采样设置。实际轮询时间受调度周期、网络和上游限流影响。

## 新增的 15 个公开订阅

以下地址在采集服务器上均返回 HTTP 200，且包含有发布日期的订阅条目。新鲜度和内容筛选会进一步减少入库量。可用的订阅也可能暂时没有新文章。

| 来源 | 类型 | 默认间隔 |
| --- | --- | --- |
| [Hugging Face](https://discuss.huggingface.co/top.rss?period=weekly)、[OpenAI](https://community.openai.com/top.rss?period=weekly)、[LangChain](https://forum.langchain.com/top.rss?period=weekly)、[PyTorch](https://discuss.pytorch.org/top.rss?period=weekly) | 海外开发者论坛周榜 | 60 分钟 |
| [Emacs China](https://emacs-china.org/latest.rss)、[TiDB 中文社区](https://pingkai.cn/tidbcommunity/forum/latest.rss)、[FIT2CLOUD](https://bbs.fit2cloud.com/latest.rss) | 中文技术社区最新讨论，按 AI 标题过滤 | 20 分钟 |
| [Cursor](https://cursor.com/changelog/rss.xml) | 开发工具版本更新 | 30 分钟 |
| [Microsoft Research](https://www.microsoft.com/en-us/research/feed/)、[Google Research](https://research.google/blog/rss/)、[NVIDIA 中文](https://developer.nvidia.cn/blog/feed/) | 研究及工程资讯，按 AI 标题过滤 | 60 分钟 |
| [PyTorch 博客](https://pytorch.org/blog/feed/)、[Cloudflare AI](https://blog.cloudflare.com/tag/ai/rss/) | 开源与产品更新 | 60 分钟 |
| [Apple 机器学习研究](https://machinelearning.apple.com/rss.xml)、[MCP 官方博客](https://blog.modelcontextprotocol.io/index.xml) | 研究与协议进展 | 120 分钟 |

论坛只收录站方标明至少 2 帖且至少 2 人参与的主题，按站点和主题 ID 去重，不推算点赞或评论数。官方资讯仅收录标题、链接、署名、标签和日期等元数据，进入资讯流。
