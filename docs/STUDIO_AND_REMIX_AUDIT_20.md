# 发帖工坊（`/studio`）与帖子二创链路 20 项问题审查及改造方案

围绕「AI 速递 / 今日情报 / 日报周报 → 一键二创抽屉（`QuickRemixDrawer`）→ 发帖工坊（`/studio`）→ 多平台排版与交付（`StudioDelivery`）」端到端流程进行代码级复查后，梳理出以下 **20 个真实存在的问题**、根因分析与落地改造方案。

---

## 一、快速二创抽屉（`QuickRemixDrawer`）链路（6 项）

### 1. 管理端站内 AI 直出参数错位，`angle` 切入角度被误传为 `writing_style`
- **问题定位**：`web/src/components/QuickRemixDrawer.tsx` 调用 `POST /api/studio/generate` 时，将切入角度指令传入了 `writing_style`，未传 `extra_instruction`。
- **根因分析**：后端 `content_studio.py` 将 `writing_style` 定义为“仅模仿句式节奏与用词偏好，本次写作要求优先于偏好”，且长度限制 600 字；而 `extra_instruction`（映射为 `写作要求`）才是高优先级结构与角度指令。
- **解决方案**：改为传入 `extra_instruction: "${angle.label}：${angle.instruction}"`，确保四段式爆款拆解等结构要求进入高优先级指令槽位。

### 2. 抽屉内生成 AI 初稿后点击「进工坊精修 / 配图」，已生成文稿被丢弃
- **问题定位**：`QuickRemixDrawer.tsx` 底部跳转工坊按钮与 `ExpressClient.tsx` `sendPostsToStudio`。
- **根因分析**：用户在抽屉耗费 Token 生成满意初稿后，点「进工坊精修 / 配图」只传递了原始素材，丢弃了 `generatedDraft`，进工坊后被迫重新生成一次。
- **解决方案**：在跨页快照中支持携带 `generatedDraft`（含成稿正文、目标平台与建议标题）；`StudioClient.tsx` 检测到已生成初稿时自动创建草稿并直达「文稿编辑 / 图文编排 / 发布打包」工作区，同时保留一手素材供对照与二次改稿。

### 3. 抽屉内 X 单帖 / X 串帖成稿缺少分帖预览、280 加权字符预算与一键发推入口
- **问题定位**：`QuickRemixDrawer.tsx` 成稿预览区统一使用 `<WritingPreview />` 渲染。
- **根因分析**：X 串帖使用 `---` 分隔，普通 Markdown 渲染仅显示分割线，无法查看总帖数、每帖是否超过 X `280` 加权字符上限，无法逐条编辑或单帖复制，也缺少 `在 X 起草 ↗` 快捷发推链接。
- **解决方案**：当目标平台为 `x_post` 或 `x_thread` 时，在抽屉成稿区直接接入交互式 `<XPostPreview />`，支持逐帖编辑、实时 `280` 加权字符校验、超长一键切分、单帖复制与 `https://x.com/intent/tweet` 直达起草。

### 4. 快速二创抽屉缺少「今日头条」与「知乎 / 深度专栏」渠道
- **问题定位**：`QuickRemixDrawer.tsx` `REMIX_PLATFORMS` 仅包含 5 个平台，比 `/studio` 少了 `toutiao` 与 `newsletter`。
- **根因分析**：渠道枚举未与发帖工坊主力平台对齐，导致开源项目爆帖或大众科技热点无法在抽屉内一键生成今日头条微头条/文章或知乎深度专栏回答。
- **解决方案**：在 `REMIX_PLATFORMS` 补齐 `toutiao`（今日头条，`toutiao-article`）与 `newsletter`（知乎 / 深度专栏，智能关联 `github-repo-review` / 专栏体裁），实现全渠道一致体验。

### 5. 个人 AI 直出模式下偶发混入代码围栏、开场客套话或 `1/5` 序号未转 `---`
- **问题定位**：`QuickRemixDrawer.tsx` `handleInstantGenerate` 直接执行 `setGeneratedDraft(reply.trim())`。
- **根因分析**：各类 OpenAI 兼容模型在自由文本输出时，容易包裹 ```` ```markdown ```` 围栏、附加“好的，以下是为您改写的文稿：”前导语，或在串帖中使用 `1/5` 编号而漏写 `---`。
- **解决方案**：新增 `sanitizeRemixDraft(raw, platformKey)` 清洗器，自动剥离代码围栏、AI 客套开场白，并将 `1/N` 串帖规范化为标准 `---` 分隔结构。

### 6. 多帖合集二创缺少传播轨迹（大 V 引用点评/转发背书）且无法在抽屉内剔除单条素材
- **问题定位**：`QuickRemixDrawer.tsx` `buildRemixMaterials` 与顶部素材预览列表。
- **根因分析**：
  1. `buildRemixMaterials` 仅拼接了原帖与 `quoted_post`，遗漏了 `propagations` 中监测大 V 的引用点评（`comment_text_zh`）与转发热度信号；
  2. 多选选题篮打开抽屉后，若发现某条帖子与主题不搭，无法在抽屉内单独移除。
- **解决方案**：自动将监测账号的实质引用点评与转发背书写入二创素材上下文；合集（`>1` 条）模式下在抽屉素材卡提供单条移除按钮，实时更新提示词与素材包。

---

## 二、跨页二创入口与选材流转（`Express` / `今日情报` / `日报周报` ↔ `Studio`）（5 项）

### 7. 直接进入 `/studio` 时，工坊素材库完全无法浏览或选用「AI 速递」150 位大 V 一手爆帖
- **问题定位**：`StudioClient.tsx` 选材弹窗 `sourceDialog` 与右侧选题栏仅拉取 `/api/events?content_kind=news`。
- **根因分析**：`Express → Studio` 过去是单向跳转；创作者直接进入 `/studio` 时无法从站内 150 个 X/社交监测账号的爆款推文中挑素材。
- **解决方案**：在工坊「情报素材」弹窗新增 **「一手速递（社交爆帖）」** 标签页（懒加载 `/api/express?date=7d&viral_only=true&limit=60`），支持关键词检索、双语预览、勾选 1–6 条速递一键带入工坊原稿框与来源链接。

### 8. `今日情报 (/)` 事件详情与 `日报周报 (/digest)` 缺少免跳转「一键二创」快捷抽屉
- **问题定位**：`EventReaderPane.tsx` 与 `IntradayBriefPanel.tsx`。
- **根因分析**：`QuickRemixDrawer` 入参强耦合 `ExpressPostItem`，导致阅读新闻事件或今日日报头条的用户若只想“3 秒选角度复制二创 Prompt 去 Claude/ChatGPT 生成”，必须经历整页跳转到 `/studio`。
- **解决方案**：新增 `eventDetailToRemixPost` 与 `intradayItemToRemixPost` 标准转换器（完整保留事件核心事实、硬数据信号、已勾选的第三方社区引语与个人感悟），在 `EventReaderPane` 与 `IntradayBriefPanel` 头条卡片提供「一键二创」抽屉按钮。

### 9. 跨标签页打开 `/studio?brief=...` 因 `sessionStorage` 隔离必报「未读到本期简报」
- **问题定位**：`DigestClient.tsx`、`IntradayBriefPanel.tsx`、`WeeklyBriefPanel.tsx`、`ExpressClient.tsx`、`StudioClient.tsx` 及 `lib/eventDraftBundle.ts`。
- **根因分析**：现代浏览器中带 `noopener` 或中键新开标签页不会共享原标签页的 `sessionStorage`，导致跨标签打开 `/studio?brief=...` 时读取为空并报错。
- **解决方案**：建立统一的 `saveStudioBriefSnapshot` / `readStudioBriefSnapshot`（双写 `sessionStorage` + 带 24 小时 TTL 与容量上限自动清理的 `localStorage` 后备存储），`eventDraftBundle` 同步支持短期 `localStorage` 回退，新标签页打开 100% 可靠恢复。

### 10. 从 `AI 速递` 送入工坊的帖子未携带关联 `event_id`，丢失同事件的社区热评与多源对照
- **问题定位**：`ExpressClient.tsx` `sendPostsToStudio` 与 `StudioClient.tsx` 快照恢复逻辑。
- **根因分析**：许多速递帖子已关联站内聚合事件（`post.event_id`），但快照未传递关联 `eventIds`，进入工坊后无法一键查看或对照该事件的 Hacker News / Reddit 社区讨论与多源报道。
- **解决方案**：快照同步携带非空 `relatedEventIds`；`StudioClient` 恢复速递一手原稿的同时，支持关联并读取对应事件供原文/社区评论对照，不覆盖一手推文正文。

### 11. `EventReaderPane` 下方「更多模板」漏掉短视频口播与每日社群早报
- **问题定位**：`EventReaderPane.tsx` `EXTRA_SKILLS` 常量。
- **根因分析**：仅列出小红书笔记与开源测评，缺少短视频创作者高频使用的 `short-video-script` 与社群运营高频使用的 `daily-morning-brief`。
- **解决方案**：补齐 `short-video-script`（短视频口播）与 `daily-morning-brief`（社群情报速递）快捷入口。

---

## 三、发帖工坊编辑器、提示词复制与个人 AI 体验（5 项）

### 12. 工坊「复制二创提示词」裸贴内部开发 JSON，且连接 AI 后底部复制按钮消失
- **问题定位**：`StudioClient.tsx` `handleGenerate(true, true)` 与底部操作栏。
- **根因分析**：
  1. 直接拼接内部 `JSON.stringify(materialPayload)` 及 `needs_input` / `source_index` 等机器字段，粘贴到网页版 ChatGPT / Claude 易引发返回 JSON 代码块或误解；
  2. `effectiveAiReady` 为真时底部「复制二创提示词」按钮被隐藏，不方便对比外部 Agent。
- **解决方案**：新增 `formatHumanReadablePrompt(...)` 生成结构清爽的 Markdown 二创提示词（明确平台规格、去 AI 味纪律、事实/引语/个人观点分层与“直接输出成品正文”指令），并在有素材时始终保留底部复制提示词入口。

### 13. `PersonalAI.tsx` 刷新或新开标签页即丢失配置、微调 URL 会清空刚填的 Key，且缺少国内/出海常用服务商预设
- **问题定位**：`web/src/components/PersonalAI.tsx`。
- **根因分析**：
  1. 仅存于 React 内存 `useState`，刷新 `/express` 或新开 `/studio` 标签页后配置即被清空；
  2. Base URL 输入框 `onChange` 硬编码了 `key: ""`，每改一个字符都把用户刚粘贴的 API Key 抹掉；
  3. 预设仅 DeepSeek / OpenAI / Ollama，缺少 SiliconFlow（硅基流动）、OpenRouter 等主流兼容接口。
- **解决方案**：
  1. 默认存入 `sessionStorage` 保证同标签页刷新不丢，并新增用户显式可选的「在此浏览器记住配置」（存入本机 `localStorage`，绝不上传服务器，支持一键清除）；
  2. 修复修改 Base URL 误清空 API Key 的问题（仅在切换到另一个预设服务商且非自定义微调时按需处理）；
  3. 增加 **SiliconFlow（硅基流动）** 与 **OpenRouter** 预设。

### 14. 工坊 AI 改稿栏 `Ctrl/Cmd + Enter` 快捷键在有未保存编辑时静默失效
- **问题定位**：`StudioClient.tsx` 改稿输入框 `onKeyDown`。
- **根因分析**：`onKeyDown` 多写了 `!unsavedEdits` 限制，而提交按钮「保存并改稿」及 `handlePolish()` 原生支持先自动保存再改稿，导致快捷键与按钮行为不一致。
- **解决方案**：移除 `onKeyDown` 中多余的 `!unsavedEdits` 条件，使 `Ctrl/Cmd + Enter` 在有未保存编辑时同样顺畅触发「保存并改稿」。

### 15. 长文本素材在 `X 单帖` 下点「仅整理原文」触发 280 字超长报错后缺少一键转「X 串帖」恢复动作
- **问题定位**：`StudioClient.tsx` 通知栏与自定义技能离线成稿分支。
- **根因分析**：带入 300+ 字速递原帖时若停留在 `X 单帖`，点击「仅整理原文」会因不静默截断原则返回 280 加权字符超限提示，用户需手动寻找平台按钮切换再点一次；自定义个人技能离线分支则未做 280 加权长度提示。
- **解决方案**：当检测到 X 单帖 280 字符超限错误时，在错误提示条内提供一键操作 **「改用 X 串帖整理 →」**，点击自动切至 `X 串帖` 技能并完成成稿；同时对个人自定义技能离线 `x_post` 同步做 280 加权预算校验。

### 16. `StudioDelivery.tsx` 发布准备面板缺少逐帖一键跳 X 起草及长文「附参考来源」合并复制项
- **问题定位**：`web/src/components/StudioDelivery.tsx`。
- **根因分析**：在「编辑（原稿）」视图或移动端「发布准备」视图下，右侧分帖列表只能复制文字不能直接点 `起草 ↗`；而公众号/头条/知乎专栏默认正文不混入裸 URL，需要附参考链接的作者得复制两次。
- **解决方案**：在 `StudioDelivery` 的合规 X 帖子行增加 `起草 ↗` 快捷按钮；在非 X 图文/专栏且存在真实来源 URL 时，增加可选「正文（附参考来源）」折叠复制项（不改变主按钮纯净排版复制与 ZIP 结构）。

---

## 四、后端生成引擎、技能接口与 SSR 缓存一致性（4 项）

### 17. `GET /api/studio/skills` 未填充 `editorial_guide`，导致管理端复制指令退化为旧版 `system_prompt`
- **问题定位**：`backend/app/routers/studio.py` `list_content_skills`。
- **根因分析**：`list_public_skills` 填充了 `skill.editorial_guide = default_editor(skill)`，但 `list_content_skills` 未填充，导致管理端与公开站针对同一未修改内置技能生成的外部提示词不一致。
- **解决方案**：在 `list_content_skills` 中对未修改默认规则的内置技能同步计算并返回 `editorial_guide = default_editor(row)`（若管理员已自定义修改过内置技能，`default_editor` 自动返回 `""`，严格保护私有修改）。

### 18. `serverApi.ts` SSR 缓存 TTL 键名错位，`/api/studio/public-skills` 未命中 120 秒缓存配置
- **问题定位**：`web/src/lib/serverApi.ts` `publicCacheTtlMs` 与 `_serverFetchJsonUncached`。
- **根因分析**：请求路径 `/api/studio/skills` 在 `PUBLIC_SITE` 下被重写为 `/api/studio/public-skills`，但 `publicCacheTtlMs(pathname)` 仍传入重写前的 `"/api/studio/skills"`，导致落入默认 `12_000ms` 而非预设的 `120_000ms`。
- **解决方案**：按重写后的目标路径计算 `publicCacheTtlMs`（并同时兼容两个路径名），使公开站工坊 SSR 技能目录稳定命中 120 秒缓存。

### 19. 导入纯中文标题 `SKILL.md` 时 `slug` 全部退化为 `custom-skill`，且单帖推文平台推断偏粗，前端导出文件名固定为无区分度 `SKILL.md`
- **问题定位**：`backend/app/pipeline/content_skills.py` `_infer_platform` / `parse_skill_markdown` 与 `web/src/lib/personalSkills.ts`。
- **根因分析**：纯中文名称经 ASCII 正则清洗后为空串，全部退化为 `custom-skill`；含“单条推文 / 280 字符”的技能因命中“推文”被误判为 `x_thread`；前端 `downloadWritingSkill` 下载文件名写死为 `SKILL.md`。
- **解决方案**：优先识别单条推文/280 字符特征归入 `x_post`，同步补齐前端 `知乎/GitHub/开源` 到 `newsletter` 的识别；纯中文无英文 slug 时按 `"{platform}-skill-{短哈希}"` 生成稳定唯一标识；前端导出文件名升级为 `${slug}.SKILL.md`。

### 20. 后端 `_clean_llm_content` 未剥离模型偶发包裹的 ```` ```markdown ```` 围栏，且 LLM 生成 `x_post` 末尾冗余 `#标签` 易触发无谓的 280 超长报错
- **问题定位**：`backend/app/pipeline/content_studio.py` `_clean_llm_content` 与 `_parse_model_post`。
- **根因分析**：部分大模型会在 JSON 的 `content_md` 字符串内再套一层 ```` ```markdown ... ``` ````；此外生成 `x_post` 时模型偶发在句末重复附上 `#AI #LLM`（已独立存在于 `hashtags` 数组），导致拼上 23 字符来源链接后微超 `280` 加权字符而整次请求报 400 失败。
- **解决方案**：在 `_clean_llm_content` 中剥离 `markdown/md/text` 外层代码围栏（保留对 ` ```json ` 损坏包体的严格拦截）；在 LLM 生成 `x_post` 超出 280 加权字符时，先剥离末尾冗余 `#话题` 标签再做 `_x_single` 校验（绝不删改任何事实句子、引语或作者观点）。
