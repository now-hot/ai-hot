# 发帖工坊的写作技能

打开 [发帖工坊](http://127.0.0.1:3002/studio)，普通站点「配置个人 AI」，管理站在设置里启用平台模型。选好平台即可写稿，也可以用「写法」指定风格。下表的链接使用本机开发端口。

## 让 AI 负责写作

- **还没想好选题**。原稿留空，点「AI 选题并写稿」。工坊从近期情报里提供最多五条有正文的候选。模型一次请求挑出一条并写成稿件，工坊只关联选中报道的来源。无法确认选中哪条时，会提示重试。
- **已有方向**。直接说出要求，例如「给刚开始用 AI 的产品经理写一篇选工具的指南，多给具体建议」。也能选情报、粘贴原稿或从简报转入。这时不会自动添加其他候选情报。报道具体事件时，请提供事实材料。
- **继续改稿**。在文稿下方输入「开头先说限制，把全文压到 400 字」，也可用快捷按钮预填要求。点「AI 改稿」或按 Ctrl / ⌘ + Enter 提交。未输入要求时可直接润色。手动改过正文时点「保存并改稿」，会先更新当前稿，再请模型另写一版。
- **只改一段**。进入「编辑」，用鼠标、触屏或键盘选中文字。看到选中字数后输入要求，点「只改选段」。模型会收到标题、选段和前后各最多 160 个字符作为上下文。其余文字由工坊原样保留。点击选段旁的 × 恢复全文改写。
- **换个平台**。在文稿下方选择平台，或以「改成小红书」「改成口播」「转为 X 串帖」等明确要求开头。确认目标平台后发送，一次请求生成新版。手动选定平台后以选择为准。选段模式只改原平台稿件。
- **版本对比**。每次 AI 改稿都会保留旧稿和它的配图。可以查看上版、选择不同版本、只看变化，或打开某版继续写。手动保存会更新当前版本。未发送的改稿要求仅在本页面切换文稿时保留。
- **写作偏好**。从「我的稿件」主动选择文章，或粘贴多篇范文，用独占一行的 `---` 分隔。在本机统计句长、分段、开头、称呼和行文方式，提炼成可编辑的文字。保存并应用后，最多 600 字的偏好会随 AI 写稿、改稿和复制写作指令使用。范文不会因此发给模型。停用或删除后不再附带。偏好存于本机同源浏览器，公开站和管理站分开保存，共用设备请用完后清除。
- **准备发布**。模型返回的标题、正文、摘要、话题与封面建议分开使用。备选标题在「编辑」里选用。修改正文后，旧的 AI 摘要失效，工坊从新正文提取不超过 120 字的完整句子。

模型仅在发起写稿或改稿时收到写作材料，可能产生费用。个人 AI 的配置仅在当前标签页生效，刷新后需要重新配置。AI 调用失败时不自动改用模板。需要手动整理时，提供素材后点「仅整理原文」即可。

| 手里的材料 | 推荐选择 | 可以得到 |
| --- | --- | --- |
| 同一任务的两个模型版本、费用、测试数据 | [公众号 · 模型与工具横评](http://127.0.0.1:3002/studio?skill=wechat-compare) | 按比较条件、差异、适用范围和局限组织的文章 |
| 同一事件的多篇报道 | [头条 · 事件时间线](http://127.0.0.1:3002/studio?skill=toutiao-timeline) | 按报道时间排序的进展，未提供日期时不补造时间 |
| 一条有数字和单位的公告 | [X · 一个数字说清楚](http://127.0.0.1:3002/studio?skill=x-data) | 单帖与一条原始链接 |
| 一个引发讨论的事件和几条真实评论 | [X · 社区观点串帖](http://127.0.0.1:3002/studio?skill=x-thread-debate) | 分帖呈现事实、署名评论和个人观察 |

## 快速选用和比较

[技能库](https://aihot.toolscc.xyz/studio?tab=library) 预置 28 个技能。「选题」页直接列出微信公众号、今日头条、X 单帖、X 串帖、小红书笔记、短视频脚本、深度专栏和自定义渠道。更换选题页的平台或写法不会修改已保存的文稿。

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

## 从简报到文稿

1. 在[日报](http://127.0.0.1:3002/digest)切换「多轮日报」「08:00 定版」和「我的简报」。只写一条就点「写这条」。在定版日报或我的简报里，合写几条可勾选「选作素材」。未勾选时点「带去写稿」会带入整期要闻。正文、来源、完整 Markdown 可分别复制。
2. 转稿沿用当期的标题、摘要与来源，旧日报缺少原始地址时可回到站内事件页。打开后续报道不会改变历史摘要。带入的材料在当前标签页暂存，24 小时内可读取。请用「复制本期链接」分享公开日报，工坊的临时链接不适合分享。
3. 也可以直接在「选题」里粘贴原稿，第一行写标题，后续写事实、版本、单位和限制条件。点「选情报」可摘选原文或署名评论。X 单帖一次选择一条情报，其他类型最多六条。简报转稿使用独立的原稿输入和来源链接，最多保留 12 条链接。
4. 展开「我的观点与写作要求」，把自己的判断和给 AI 的要求分开填写。可在这里「复制指令与素材」。不启用模型时，工坊按现有材料整理，缺少事实需自行补充。公开站内置写法的整理请求限 16 KiB，中文通常占多个字节，超出会提示精简。
5. 使用 AI 时，普通站调用所配置的个人模型，管理站使用平台模型。请先确认服务商、费用和素材范围。若只想整理原文，点「仅整理原文」。成稿后用「对照」复核数据、直接引语、归属和适用范围。
6. 已连接 AI 时在文稿下方直接选择目标平台。未配置模型时仍可用「改写到其他平台」把原稿带回选题区，按需整理。配图留在原稿，切换平台后按新排版重新编排。
7. 发布准备会用当前可见的素材或上一版对照稿件中的常见数字和单位。未见过的用时、百分比或金额可能是合理推算，需自行核对。提醒不会进入正文和发布包。刷新后如果没有原始材料或上版，这项比对会跳过。

## 复制与发布

「发布准备」根据当前稿件的平台和正在编辑的内容更新。手机上可在文稿与发布准备之间切换。工坊提供复制、下载和平台创作入口，登录、预览和最终发布在各平台完成。

| 稿件 | 发布时怎么用 |
| --- | --- |
| 公众号、头条、深度专栏 | 单独复制标题。用「复制排版正文」或「复制图文」粘贴正文。可另取纯文本、首段摘要、来源、封面，或导出 HTML。平台过滤图片时从发布包上传 |
| X 单帖、串帖 | 核对每帖加权长度，逐帖复制文字并上传对应图片。分帖使用独占一行的 `---`，预览时计入序号。每帖最多分配四张图 |
| 小红书 | 先准备封面和配图，再分别复制标题、笔记正文和话题。已有话题时可检查「含话题笔记」 |
| 短视频 | 复制口播词和发布描述。旧稿包含画面提示时可对照完整脚本。提供抖音、视频号、B 站的创作入口 |
| 自定义渠道 | 分别复制标题、正文和来源，按目标平台安排配图 |

「下载发布包 · ZIP」按稿件类型打包当前文稿、来源和本地配图。文章包含 Markdown 和 HTML，串帖另存为逐帖文本。解压后保留图片目录，才能在 HTML 中看到内嵌位置的图片。发布包不包含模型配置和私有写作指令。

[普通站](https://aihot.toolscc.xyz/studio) 的文稿保存在当前浏览器，[管理站](https://aihot.toolscc.xyz/admin/studio) 的正文保存到服务器。两端的配图都只保存在当前浏览器，彼此独立。换设备或清理数据前请先保存并下载发布包。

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
