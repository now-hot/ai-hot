# 发帖工坊的写作技能

打开 [发帖工坊](http://127.0.0.1:3002/studio)，从右上角「技能库」选用。点击「写作设置」里的当前技能也能切换。使用示例见下表，链接中的端口对应本机开发环境。

| 手里的材料 | 推荐选择 | 可以得到 |
| --- | --- | --- |
| 同一任务的两个模型版本、费用、测试数据 | [公众号 · 模型与工具横评](http://127.0.0.1:3002/studio?skill=wechat-compare) | 按比较条件、差异、适用范围和局限组织的文章 |
| 同一事件的多篇报道 | [头条 · 事件时间线](http://127.0.0.1:3002/studio?skill=toutiao-timeline) | 按报道时间排序的进展，未提供日期时不补造时间 |
| 一条有数字和单位的公告 | [X · 一个数字说清楚](http://127.0.0.1:3002/studio?skill=x-data) | 单帖与一条原始链接 |
| 一个引发讨论的事件和几条真实评论 | [X · 社区观点串帖](http://127.0.0.1:3002/studio?skill=x-thread-debate) | 分帖呈现事实、署名评论和个人观察 |

## 快速选用和比较

[线上技能库](https://aihot.toolscc.xyz/studio?tab=library) 收录 28 个内置技能。写作设置默认提供公众号、头条、X 单帖和 X 串帖，展开「更多平台」可选小红书、短视频、专栏和自定义渠道。点平台下方的技能名称即可切换，未保存的正文不会随之改写。

- 「推荐」根据勾选的情报、原文、评论、数字和个人观点等条件，在本机给出最多三项建议。不会调用模型或直接替换当前选择。
- 在「技能库」点击「对比」，可并排查看两个技能的成稿节选。内置示例中的产品“纸舟”、署名及数据均为演示素材。个人技能填写示例后也可参与对比。
- 搜索框内用上下方向键预览，桌面按回车选用。手机可以直接点列表右侧的「使用」，点标题可查看示例、规则和默认设置。

## 社交插图

在发帖工坊顶部点击「社交插图」。正在查看稿件时使用标题和正文，其他情况采用已选情报和自带素材，也可手填封面。手机上的按钮显示「插图」。

| 选择 | 输出 |
| --- | --- |
| 公众号 | 2100 × 900 横图、1080 × 1080 方图，可为方图单独写短标题 |
| 小红书 | 1080 × 1440 封面与最多 17 个内页，可改文、增减、调序 |
| 全套 | 同时导出两组，按用途区分文件名 |

本机渲染支持四种主题和本机封面图。可下载当前 PNG、整组 ZIP，或导出并重新载入 `draft.json`。正文较长时先检查自动分段和超出页数的提示。导出前请复核引用、数字、断行及图片中的个人信息。导出含图片的 JSON 和 ZIP 将携带完整封面图。

- 公众号、头条和 X 的已有稿件可将当前制图结果加入封面或首帖。使用「图文编排」调整归属位置，随后保存稿件。
- 可交换 `social-illustration` 静态稿件中的封面、配色、图文页和文字。外部稿件的列表、对比会转为文本，插画样式按当前渲染工具决定。外部文件路径、带图内页、柱状图、动态卡和实况照片请交给外部工具。工坊只读取 JSON 数据，不加载外部脚本或上传压缩包。
- 静态排版由本项目独立实现。未打包外部 AGPL 工具、插画、字体或运行时。浏览器下载包是成图与稿件，不是可执行插件。

## 日常使用

1. 勾选情报，或切换到「自带素材」粘贴原稿。可以把主题放在第一行，把依据、版本、单位、限制放在后续各行。自己的判断填入「我的观点」。
2. 在技能库搜索用途或按平台筛选。选中条目，检查受众、语气、结构和指令，点「使用此技能」。X 单帖一次使用一条情报，其他类型最多六条。
3. 星标用于收藏。平台默认设置在切换平台时生效。指定技能的链接和打开的历史稿件优先使用对应技能。
4. 配置个人 AI 后生成或润色，可按所选技能执行写作指令。生成前核实模型服务商和素材范围。生成后仍需核对事实、引用、链接及字数。
5. 未配置模型时，可整理底稿或复制指令与素材到自己的写作工具。底稿按已有材料整理，缺少依据时可能省略章节，不会自动完成语义改写和核实，也不会登录社交平台或自动发布。

## 图文编排和复制

[普通站](https://aihot.toolscc.xyz/studio) 和 [管理站](https://aihot.toolscc.xyz/admin/studio) 共用创作界面。可从「新建空白稿」开始，也可以选材后整理底稿。直接打开工坊会显示最近保存的稿件，指定素材、技能或稿件的链接优先。

- 公众号和头条稿件在「图文编排」中可调整段落、插入本地图片或制作卡片。先用「复制标题」填写标题栏，再用「复制图文」粘贴正文及文内图片。独立封面需单独复制。目标平台若过滤图片，可逐张复制或下载上传。
- X 单帖和串帖的文字、图片分开复制。移动帖子时关联配图随之移动。发布串帖时逐帖粘贴，分配到同一帖的图片最多四张。
- 两端都可「复制指令与素材」，或只整理底稿。启用相应的 AI 后，先保存原稿再润色。普通站使用个人 AI，管理站使用平台 AI 并计入请求额度。润色另存为新草稿，配图保留在原稿中。
- 普通站的稿件保存在当前浏览器，管理站的正文保存在服务器。两端配图均保存在当前浏览器，互不混用。换设备或清理浏览器数据前，请用「导出 HTML」备份正文和文内图片，另行下载封面和 X 配图。

## 个人技能和管理端

- 普通用户在「技能库」新建、导入，或复制内置技能到「我的」。编辑后可直接「保存并使用」。个人技能、收藏、使用记录和默认项均保存在当前浏览器。清理站点数据或更换浏览器前请导出。
- 导入时选取一份 `SKILL.md`，可附带 Markdown 或文本参考文档。核对文件、平台和写作指令后再保存。只处理文本，工具调用、外部脚本、账号操作均不会执行。请勿在文件中填写密钥或其他机密信息。
- 普通站使用个人 AI 时，技能指令、相关参考文本和素材会由浏览器直接发送给所选服务商。普通站的内置模板预览将素材发给站内预览接口。个人技能的无模型底稿在浏览器内整理。
- 管理端的自定义技能及修改保存在服务端。公开站只接收已启用的内置定义，管理端私有指令不会同步到公开站。停用内置项也会将其从公开站目录移除。新增项按唯一标识增量初始化，保留原有修改。
- `/studio?tab=skills` 打开技能编辑页，`/studio?skill=<slug>` 直接选用指定技能。个人技能的标识只在保存它的浏览器内有效。

## 新增的 20 个写作场景

在 GitHub 和 [skills.sh](https://skills.sh/) 调研写作类技能。从下列公开项目选取有明确许可的写作方法，针对站内情报、署名评论与个人观察重新编写中文指令和底稿规则。下表列出主要方法参考。此处没有安装外部代理、浏览器脚本或代发程序。链接指向上游当前版本，运行时不依赖上游网站。

| 平台 | 技能 | 标识 | 输出结构 | 方法参考 |
| --- | --- | --- | --- | --- |
| 公众号 | 产品更新解读 | `wechat-release` | 这次更新解决了什么 → 使用条件 → 仍需留意 | [copywriting](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/copywriting/SKILL.md) |
| 公众号 | 模型与工具横评 | `wechat-compare` | 比较对象 → 关键差别 → 适用场景 → 未验证的条件 | [content-strategy](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/content-strategy/SKILL.md) |
| 公众号 | 技术概念拆解 | `wechat-explainer` | 发生了什么？ → 关键证据是什么？ → 对使用者有何影响？ | [substack-post-writer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-post-writer/SKILL.md) |
| 公众号 | 一周要闻专栏 | `wechat-weekly` | 本期看点 → 值得细读 → 后续观察 | [newsletter-generation](https://github.com/bytedance/deer-flow/blob/HEAD/skills/public/newsletter-generation/SKILL.md) |
| 今日头条 | 实用影响速读 | `toutiao-impact` | 哪些人会受到影响 → 具体变化 → 适用条件 | [copywriting](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/copywriting/SKILL.md) |
| 今日头条 | 事件时间线 | `toutiao-timeline` | 报道时间线 → 已知细节 → 仍待确认 | [substack-repurposer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-repurposer/SKILL.md) |
| 今日头条 | 热点事实核对 | `toutiao-evidence` | 可核对的事实 → 数据与出处 → 各方回应 → 信息缺口 | [chatgpt-socialpost](https://github.com/Hao0321/claude-skill-social-post/blob/HEAD/chatgpt-socialpost/SKILL.md) |
| X 单帖 | 一个数字说清楚 | `x-data` | 关键数字 → 事实依据 | [substack-notes-writer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-notes-writer/SKILL.md) |
| X 单帖 | 一句判断与证据 | `x-take` | 我的判断 → 事实依据 | [social](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/social/SKILL.md) |
| X 单帖 | 开源项目推荐 | `x-launch` | 项目用途 → 项目入口 → 使用限制 | [social](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/social/SKILL.md) |
| X 串帖 | 步骤型教程串帖 | `x-thread-steps` | 目标 → 关键步骤 → 注意事项 | [substack-repurposer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-repurposer/SKILL.md) |
| X 串帖 | 社区观点串帖 | `x-thread-debate` | 争议起点 → 原声摘选 → 作者观察 | [chatgpt-socialpost](https://github.com/Hao0321/claude-skill-social-post/blob/HEAD/chatgpt-socialpost/SKILL.md) |
| X 串帖 | 多事件速览串帖 | `x-thread-news` | 逐条动态 → 读者影响 → 下步观察 | [newsletter-generation](https://github.com/bytedance/deer-flow/blob/HEAD/skills/public/newsletter-generation/SKILL.md) |
| 小红书 | 收藏型避坑清单 | `xhs-checklist` | 适用场景 → 使用清单 → 容易忽略的条件 | [baoyu-xhs-images](https://github.com/jimliu/baoyu-skills/blob/HEAD/skills/baoyu-xhs-images/SKILL.md) |
| 小红书 | 图文分卡笔记 | `xhs-cards` | 封面 → 知识卡 → 最后一页 | [baoyu-xhs-images](https://github.com/jimliu/baoyu-skills/blob/HEAD/skills/baoyu-xhs-images/SKILL.md) |
| 短视频 | 30 秒快讯口播 | `video-news` | 开场 → 关键事实 → 影响 | [social](https://github.com/coreyhaines31/marketingskills/blob/HEAD/skills/social/SKILL.md) |
| 短视频 | 问题式解说脚本 | `video-story` | 问题 → 事实 → 解释 → 后续 | [substack-repurposer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-repurposer/SKILL.md) |
| 专栏 | 开发者更新简报 | `newsletter-engineer` | 项目速览 → 变更摘要 → 开发者影响 → 兼容性与风险 | [newsletter-generation](https://github.com/bytedance/deer-flow/blob/HEAD/skills/public/newsletter-generation/SKILL.md) |
| 专栏 | 研究论文导读 | `newsletter-research` | 研究问题 → 实验依据 → 结果与解释 → 方法局限 | [substack-post-writer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-post-writer/SKILL.md) |
| 自定义 | 工作群决策摘要 | `group-brief` | 值得关注 → 影响范围 → 待跟进 | [substack-notes-writer](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/skills/substack-notes-writer/SKILL.md) |

## 许可说明

- [coreyhaines31/marketingskills](https://github.com/coreyhaines31/marketingskills/blob/HEAD/LICENSE)
- [Arin117Kaushik/substack-skills](https://github.com/Arin117Kaushik/substack-skills/blob/HEAD/LICENSE)
- [Hao0321/claude-skill-social-post](https://github.com/Hao0321/claude-skill-social-post/blob/HEAD/LICENSE)
- [jimliu/baoyu-skills](https://github.com/jimliu/baoyu-skills/blob/HEAD/LICENSE)
- [bytedance/deer-flow](https://github.com/bytedance/deer-flow/blob/HEAD/LICENSE)

```text
MIT License

Copyright (c) 2025 Corey Haines
Copyright (c) 2026 Arin Kaushik
Copyright (c) 2026 Hao0321 contributors
Copyright (c) 2026 Jim Liu
Copyright (c) 2025 Bytedance Ltd. and/or its affiliates
Copyright (c) 2025-2026 DeerFlow Authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
