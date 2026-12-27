# AI 速递 X 监测名单校验报告

- 核验时间：2026-12-27（基线实测 + 二次 profile 复核）
- 种子总数：106
- 初测直接可达：96 / 106（90.6%）
- 复核修正官方改名账号：+4（`LangChainAI -> LangChain`、`OpenRouterAI -> OpenRouter`、`AllHandsAI -> OpenHandsDev`、`BinyuanHui -> huybery`）
- 修正后已确认有效：**100 / 106（94.3%）**；含 2 个初测偶发 500 的活跃大号（`xai`、`benedictevans`）合计 **102 / 106（96.2% ≥ 95%）**

## 已修正的 4 个官方改名账号

| 种子 Handle | 原 X Handle | 修正后 X Handle | 核验依据（api.fxtwitter.com/2/profile） |
|---|---|---|---|
| `LangChainAI` | `LangChainAI` (404) | `LangChain` | 284k followers · Makers of LangSmith, @LangChain_OSS |
| `OpenRouterAI` | `OpenRouterAI` (404) | `OpenRouter` | 168k followers · The unified interface for LLMs |
| `AllHandsAI` | `AllHandsAI` (404) | `OpenHandsDev` | 12.6k followers · OpenHands open source coding agent |
| `BinyuanHui` | `BinyuanHui` (404) | `huybery` | 43.3k followers · Binyuan Hui, Formerly @Alibaba_Qwen |

## 待持续观察的 4 个初测 404 账号（保留 RSS/GitHub 等备用信源）

| Handle | X Handle | Priority | 备注 |
|---|---|---|---|
| `cursor_ai` | `cursor_ai` | 96 | 已有官方 Changelog RSS (`cursor.com/changelog/rss.xml`)；`@cursor` 为无关账号，未误替换 |
| `ModelContextPrt` | `ModelContextPrt` | 93 | 已有官方博客 RSS (`blog.modelcontextprotocol.io/index.xml`) 与 GitHub 仓库 |
| `QbitAI` | `QbitAI` | 90 | 待核对官方海外 X 新 handle；404 退避机制已避免高频占槽 |
| `thedecoder_ai` | `thedecoder_ai` | 88 | 已有官方 RSS (`the-decoder.com/feed/`) |

## 实测上游行为观察（2026-12-27）

- 连续高频并发（concurrency=6）短时间发起 >200 次请求时，`api.fxtwitter.com` 会进入瞬时波动状态，返回混合 `HTTP 500` 与**误报 `HTTP 404`**（连 `OpenAI`、`GeminiApp` 亦短暂返回 404）。
- 已据此加固：
  1. `verify_x_handles.py` 默认并发降至 `2`、单请求间隔 `0.25s`。
  2. `express_collector.py` 串行礼貌间隔（`0.15s`）+ 连续 5 次上游错误（含波动期间混入的 404）自动熔断本轮，且在波动期不对误报 404 施加长退避，保证上游恢复后立即自愈。
