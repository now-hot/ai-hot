# Contributing to AI HOT (`now-AIHOT`)

欢迎参与 **AI HOT** 共建！我们欢迎信源投稿（Sources Welcome）、X 监测名单校准、Bug 修复、Processing Profile 优化与前端体验改进。

## 核心原则

1. **零 API 费用可运行的底线不破**：任何新功能在未配置大模型 Key 时都必须有可用的规则降级路径。
2. **绝不使用个人 X 账号 Cookie**：只抓取公开接口或官方/授权 API，遵守克制轮询频率并清晰标注原始来源。
3. **事实与解读分离**：不编造数据、不夸大可信度分级，所有结论附可追溯出处。
4. **密钥不进仓库**：API Key、Webhook URL、数据库密码仅通过 `.env` / 环境变量注入。

## 本地开发环境

```powershell
# 1. 后端测试
cd backend
uv sync --extra dev
uv run pytest -v

# 2. 前端类型检查与构建
cd web
npm install
npm run typecheck
npm run build
```

## 投稿新信源或 X 监测账号（Sources Welcome）

- **RSS / 官方博客 / 开源仓库**：编辑 `backend/app/seed_sources.py`，选择对应 `pack_slug` 与可信度 `credibility_tier`（必要时可绑定 `config_json: {"profile": "research" | "creator" | "news"}`）。
- **AI 速递 X / Bluesky 监测账号**：编辑 `backend/app/seed_express_accounts.py`，然后运行 `cd backend; uv run python scripts/verify_x_handles.py` 校验可达性。
- 也可以直接通过 GitHub Issue 模板 **「Sources Welcome · 投稿新信源 / X 监测账号」** 提交，由维护者审核合并。

## Pull Request 规范

- 提交前确保 `uv run pytest -v` 与 `npm run typecheck && npm run build` 全部通过。
- 如有新增公开路由，请同步核对 `backend/app/routers/admin_auth.py` 的 `GUEST_ROUTES`、`web/src/lib/serverApi.ts` 白名单及部署文档。
- 更新 `CHANGELOG.md` 对应变更条目。
