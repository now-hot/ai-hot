# Changelog

All notable changes to **AI HOT (`now-AIHOT`)** are documented in this file.

## [0.2.0] - 2026-12-27

### Added
- **P0 · Zero-cost `fxtwitter` X connector (Production-Hardened)**:
  - Added `fetch_x_fxtwitter_accounts` with 2/5/15-minute priority-tiered polling, overdue-ratio fair scheduling, genuine Snowflake timestamp fallback, 7-day stale/pinned post cutoff, 404 handle exponential backoff, 429/5xx circuit breaking, and explicit `UnsafeUrlError` immediate abort.
  - Persisted per-account connector poll/backoff state in `MonitoredAccount.connector_state_json` and connector health telemetry in `SystemSetting("connector_health:express")` so separate `api` and `worker` containers share live telemetry (including automatic `"stale"` worker liveness detection) and survive restarts.
  - Added configurable `X_FXTWITTER_BASE_URL` and automatic `X_FXTWITTER_FALLBACK_BASE_URL` failover (Cloudflare Workers self-hosted FxEmbed).
  - Added safe non-polluting repost propagation (monitored-to-monitored & existing-post amplification) and quote cross-linking without self-repost inflation, `x_rankings` stub healing, and retroactive `backlink_orphan_express_posts` Express ↔ Event linking.
  - Added live watchlist calibration CLI (`backend/scripts/verify_x_handles.py`) and updated verified handles (`LangChain`, `OpenRouter`, `OpenHandsDev`, `huybery`) while clearing known-404 handles backed by RSS/GitHub.
- **P1 · Editorial Layer (Strict Quotas + AI/Rule Processing Profiles + Multi-Signal 30-Day History + MCP/Agent)**:
  - Added `backend/app/pipeline/quota.py` with exact hostname parsing (fixing `dropbox.com`/`box.com` false-positives), canonical anchor link resolution, strict quota enforcement across digests/editions/intraday/weekly briefs, and runtime admin `GET/PUT /api/settings/editorial`.
  - Added Processing Profiles (`backend/profiles/{news,creator,research}/` + `backend/app/pipeline/profiles.py`), wired `profile.md` into LLM `analyze_event_with_ai` & `generate_ai_digest_overview` with deterministic zero-API rule fallback, safe `PATCH /api/sources/{id}` shallow-merge `profile` binding, frontend switchers on Event/Intraday/Digest pages, and fixed Creator → Studio (`x-single-post`) handoff.
  - Upgraded `backend/app/pipeline/history_context.py` with bilingual matching, broad-vendor false-positive guard, `topic_tracker` curated track matching, and historical community discussion (`discourse`) + `ExpressPost` retrieval.
  - Upgraded MCP Server (`list_topic_tracks` & `get_topic_dossier` staged tools, `profile`, bilingual `lang`, `prior_context`, public-mode `last_error` redaction) and Public Agent API (`/api/v1/agent/*` with `profile`, `lang`, strict quota, `prior_context`, updated `skill.zip`).
- **P2 · Delivery & Growth (Webhook + Real OG Large Cards + SEO + Social Share)**:
  - Added hardened Feishu & Telegram Webhook notifier (`backend/app/integrations/notifier.py`) with direct-first Feishu egress (avoiding dead-proxy alert traps), non-blocking DNS SSRF check, secret token scrubbing, async daily edition push with DB retry state, rate-capped breaking Express push, and 3-cycle fast-lane core source & `fxtwitter` outage/recovery alerts.
  - Added real server-rendered 1200×630 OpenGraph / Twitter `summary_large_image` routes (`web/src/app/opengraph-image.tsx` & `web/src/app/events/[id]/opengraph-image.tsx`), dynamic `sitemap.ts` (including `/insights/[id]`), `robots.ts`, `generateMetadata`, JSON-LD, and `ShareEventControl` (`@nowXono` copy + local PNG card download).
- **P3 & Ops**:
  - Added per-source health aggregation & admin `profile` binding in `SourcesClient`, compliant `MutableHeaders` conditional `ETag`/`304` + `Vary` merging in `main.py` and Next.js `/read/[...path]/route.ts`, and `HEAD` support in `admin_auth.py`.
  - Fixed Docker/release packaging (`backend/Dockerfile` & `deploy-local/package.cmd` now include `profiles/`, `scripts/`, `skills/`).
  - Added `backend/scripts/cleanup_old_data.py` (including hollow orphan `Event` pruning), `backend/scripts/setup_wizard.py` (with `POSTGRES_PASSWORD` & Source Pack selection), `skills/ai-hot/SKILL.md`, `CONTRIBUTING.md`, `.github/ISSUE_TEMPLATE/*`, and Horizon comparison in `README.md`.

## [0.1.0] - 2026-12-18

- Initial release with built-in free AI sources, AI Express, intraday 3-layer daily brief, thematic weekly brief, longitudinal topic dossiers, deep insights, rankings, Muse directory, Content Studio, and read-only MCP / files-glean integration.
