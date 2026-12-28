---
name: ai-hot
description: Query AI HOT industry intelligence — latest AI events, first-hand X express posts, daily/weekly/monthly briefs, topic dossiers, and creator/research profile views. Use when the user asks for today's AI news, latest model/tool releases, X/Twitter AI founder updates, or curated AI digests.
---

# AI HOT Intelligence Skill

Query any AI HOT instance (default `https://aihot.toolscc.xyz` or local `http://127.0.0.1:8000`) with zero API keys required.

## Public Read-Only Endpoints

Set `AIHOT_BASE` (default `https://aihot.toolscc.xyz`):

| Endpoint | Purpose |
|---|---|
| `GET $AIHOT_BASE/api/v1/agent` | Markdown capability & category index |
| `GET $AIHOT_BASE/api/v1/agent/express?window=24h&viral_only=true&sort=hot&lang=zh\|en\|bi` | First-hand AI Express timeline (monitored labs, founders, researchers via X/Bluesky/RSS; supports `viral_only`, `role`, `category`, `q`) |
| `GET $AIHOT_BASE/api/v1/agent/featured?profile=news\|creator\|research&lang=zh\|en\|bi` | Quota-balanced news highlights with credibility labels and 30-day prior context |
| `GET $AIHOT_BASE/api/v1/agent/latest?window=24h&limit=15` | Latest deduplicated events |
| `GET $AIHOT_BASE/api/v1/agent/hot?window=24h&limit=15` | Time-decayed hot events |
| `GET $AIHOT_BASE/api/v1/agent/search?q=<keyword>&window=7d` | Keyword search across verified events |
| `GET $AIHOT_BASE/api/v1/agent/daily?profile=news\|creator\|research` | Rolling 24h brief (also `/weekly`, `/monthly`) |
| `GET $AIHOT_BASE/api/v1/agent/events/{uuid}?profile=news\|creator\|research&lang=zh\|en\|bi` | Event timeline with 30-day prior context |
| `GET $AIHOT_BASE/api/editions/intraday?profile=news\|creator\|research` | Multi-round 3-layer daily brief JSON with 30-day prior context |
| `GET $AIHOT_BASE/api/editions/weekly` | Thematic AI Weekly Brief JSON by industry track |
| `GET $AIHOT_BASE/api/digests/profiles` | Available Processing Profiles (`news` / `creator` / `research`) |
| `GET $AIHOT_BASE/api/events/{event_id}?profile=news\|creator\|research` | Full event JSON timeline, 30-day history context, and profile lens |
| `GET $AIHOT_BASE/api/v1/agent/rss.xml` | Stable RSS 2.0 feed |

## Usage Guidelines

1. Always preserve source attribution and credibility status (`official_confirmed`, `code_verified`, `multi_source`, `community_buzz`, `unverified`).
2. Use `profile=creator` when drafting social posts/threads (returns topic hook, writing angles, controversy points) and `profile=research` for papers/repos/benchmarks.
3. Use `lang=bi` when both Chinese summary and original English titles/quotes are needed.
4. **Post Remix Workflow (帖子二创)**:
   - Fetch viral first-hand dispatches via `GET $AIHOT_BASE/api/v1/agent/express?viral_only=true&sort=hot&window=24h` or creator highlights via `GET $AIHOT_BASE/api/v1/agent/featured?profile=creator`.
   - Structure remixes around: **concrete hook/contrast → plain-language breakdown → hard numbers/quotes → honest boundary + original source link**. Never fabricate personal benchmarks or clickbait.
5. **Self-hosted MCP**: If running your own AI HOT instance, Streamable HTTP MCP is available at `POST <SELF_HOSTED_API>/mcp` (requires `Authorization: Bearer <AIHOT_MCP_TOKEN>` when `AIHOT_PUBLIC_MODE=true`; public `aihot.toolscc.xyz` exposes anonymous read-only `/api/v1/agent/*` instead of `/mcp`).
