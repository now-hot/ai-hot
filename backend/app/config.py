from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit
from pydantic import HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI HOT Intelligence Engine"
    app_version: str = "0.2.0"

    # Database: SQLite zero-config by default; PostgreSQL via DATABASE_URL in Docker/production
    database_url: str = "sqlite:///./data/aihot.db"

    # Secret key for encrypting stored API keys and MCP tokens
    aihot_secret_key: str = "dev-aihot-secret-change-in-production"

    # Browser administration is disabled until an exact HTTPS origin is configured.
    aihot_public_mode: bool = False
    aihot_public_origin: str = ""
    aihot_admin_origin: str = ""
    aihot_admin_activation_sha256: str = ""
    aihot_admin_activation_expires: int = 0

    # Scheduler toggle inside FastAPI web process:
    # Default FALSE to prevent duplicate crawls across multiple API workers!
    # Run `python -m app.worker` as the dedicated single scheduler owner.
    enable_embedded_scheduler: bool = False

    # SSRF safety: block private/loopback/metadata IPs when fetching external sources
    allow_private_source_urls: bool = False
    max_fetch_bytes: int = 5 * 1024 * 1024

    # AI cost & safety guardrail: never silently fall back to paid providers
    ai_daily_request_limit: int = 50
    ai_allow_paid_fallback: bool = False

    # Zero-API-key automatic English -> Chinese translation for immediate Chinese readability
    enable_free_translation: bool = True

    # Strict freshness cutoffs (inspired by ai-daily-digest cutoff_days) so stale archives never pollute live feed
    max_item_age_days_default: int = 7
    max_item_age_days_official: int = 21

    # Optional free GitHub personal access token to increase Releases API quota (60 -> 5000/hr)
    github_token: str = ""

    # Opt in to AA API metrics only with public display rights. Otherwise use the source links.
    aa_api_key: SecretStr = SecretStr("")
    aa_public_rankings: str = "off"

    # Comma-separated public usernames only. Empty disables Telegram discovery.
    muse_telegram_channels: str = ""

    # Read-only MCP: a token is mandatory in public and admin deployments.
    aihot_mcp_token: str = ""

    # Optional initial AI Provider overrides (can also be configured in /settings UI)
    ai_enabled: bool = False
    ai_base_url: str = "https://api.deepseek.com"
    ai_api_key: str = ""
    ai_model: str = "deepseek-chat"

    # Optional initial files-glean archive target (can also be configured in /settings UI)
    glean_base_url: str = ""
    glean_mcp_write_token: str = ""

    # Optional private/self-hosted RSSHub & WeWe-RSS bridge base URLs (empty = disabled silently)
    rsshub_base_url: str = ""
    wewe_rss_base_url: str = ""

    # Optional X (Twitter) direct/provider account monitoring connectors (empty = zero-cost adapters only)
    x_bearer_token: SecretStr = SecretStr("")
    x_provider_base_url: str = ""
    x_provider_api_key: SecretStr = SecretStr("")
    # Free fxtwitter connector: polls monitored X accounts via api.fxtwitter.com
    # (no key, no login, 1000 req/min/IP). Auto-yields when a paid/official
    # connector above is configured, unless X_FXTWITTER_FORCE=true.
    x_fxtwitter_enabled: bool = True
    x_fxtwitter_force: bool = False
    x_fxtwitter_max_accounts_per_cycle: int = 40
    x_fxtwitter_base_url: str = "https://api.fxtwitter.com"
    x_fxtwitter_fallback_base_url: str = ""
    # Polite pacing between FxTwitter requests to avoid burst throttling / IP bans
    x_fxtwitter_request_interval_seconds: float = 0.35
    # Page size for /2/profile/{target}/statuses (smaller than 20 avoids CF Worker truncation)
    x_fxtwitter_timeline_count: int = 15
    # Fallback to /2/profile/{handle}/statuses?with_replies=1 on timeout or HTTP 500
    x_fxtwitter_with_replies_fallback: bool = True
    # Secondary fallback to /2/profile/{target}/media when statuses & with_replies both return 500
    x_fxtwitter_media_fallback: bool = True
    # Max X posts per express cycle enriched/refreshed via /2/thread/{id}
    x_fxtwitter_thread_enrich_limit: int = 8
    # Periodically refresh recent (<24h) X posts' live metrics & follow-up self-thread segments
    x_fxtwitter_metric_refresh_enabled: bool = True

    # Editorial & digest quota balancing defaults (configurable per deployment)
    quota_max_per_source: int = 3
    quota_max_per_category: int = 4
    quota_max_x_share: float = 0.35

    # Optional outbound Webhook push & alerting (Feishu / Telegram)
    feishu_webhook_url: SecretStr = SecretStr("")
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_chat_id: str = ""
    webhook_notify_daily_brief: bool = True
    webhook_notify_express: bool = False
    webhook_express_min_importance: float = 82.0
    webhook_express_max_per_hour: int = 5
    webhook_notify_alerts: bool = True

    # Networking & crawler defaults
    http_timeout_seconds: float = 20.0
    crawler_user_agent: str = "AIHOT-Bot/0.1 (+https://github.com/aihot; polite-feed-reader)"
    # Optional outbound proxy for all crawlers (e.g. http://127.0.0.1:7890); empty = direct / HTTP(S)_PROXY env
    crawler_proxy: str = ""
    # Dual-lane scheduler concurrency: fast lane (priority >= 90) vs normal lane (priority <= 89)
    crawler_fast_concurrency: int = 6
    crawler_normal_concurrency: int = 8
    # Transient failure retries (429 / 5xx / network errors) per request, with exponential backoff
    crawler_max_retries: int = 2
    # Sources failing consecutively are polled less often: interval * 2^failures, capped at this many minutes
    crawler_failure_backoff_max_minutes: int = 360
    # Server-Sent Events: how often the stream checks the database for newly ingested items
    stream_poll_seconds: float = 5.0
    # In-process public read-only response cache and DB connection pool sizing
    response_cache_enabled: bool = True
    db_pool_size: int = 10
    db_max_overflow: int = 20
    cors_origins: str = "http://127.0.0.1:3002,http://localhost:3002,http://127.0.0.1:3000,http://localhost:3000"

    @field_validator("aihot_public_origin")
    @classmethod
    def validate_public_origin(cls, value: str) -> str:
        origin = value.strip().rstrip("/")
        if not origin:
            return ""
        url = HttpUrl(origin)
        if (url.username or url.password or url.path != "/" or url.query is not None or url.fragment is not None
                or url.port == 0 or (url.scheme == "http" and url.host not in {"localhost", "127.0.0.1", "[::1]"})):
            raise ValueError("AIHOT_PUBLIC_ORIGIN must be a bare HTTPS origin or local HTTP origin")
        return str(url).rstrip("/")

    @field_validator(
        "rsshub_base_url",
        "wewe_rss_base_url",
        "x_provider_base_url",
        "x_fxtwitter_base_url",
        "x_fxtwitter_fallback_base_url",
    )
    @classmethod
    def validate_bridge_base_url(cls, value: str) -> str:
        raw = (value or "").strip().rstrip("/")
        if not raw:
            return ""
        parts = urlsplit(raw)
        scheme = (parts.scheme or "").lower()
        if scheme not in ("http", "https"):
            raise ValueError("Bridge base URL must use http or https scheme")
        if parts.username is not None or parts.password is not None:
            raise ValueError("Bridge base URL must not include credentials")
        if not parts.hostname:
            raise ValueError("Bridge base URL must include a hostname")
        if parts.query or parts.fragment:
            raise ValueError("Bridge base URL must not include query parameters or fragments")
        # Accessing parts.port validates numeric range (raises ValueError on invalid port)
        if parts.port == 0:
            raise ValueError("Bridge base URL port must be non-zero")
        return raw

    def ensure_sqlite_dir(self) -> None:
        if self.database_url.startswith("sqlite:///"):
            raw_path = self.database_url.removeprefix("sqlite:///")
            if raw_path != ":memory:":
                Path(raw_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
