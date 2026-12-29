from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.ai.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.config import settings
from app.database import utc_now
from app.models import SystemSetting

SETTING_KEY_AI = "ai_provider"
SETTING_KEY_AI_USAGE = "ai_usage_daily"

AI_PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek 官方",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "ollama": {
        "label": "本地 Ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
    },
    "custom": {
        "label": "自定义 OpenAI 兼容接口",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
    },
}


@dataclass
class AiProviderConfig:
    enabled: bool
    provider_preset: str
    base_url: str
    model: str
    api_key: str
    auto_analyze_on_fetch: bool = False
    max_events_per_cycle: int = 5
    daily_request_limit: int = 50

    @property
    def is_ready(self) -> bool:
        if not self.enabled or not self.base_url.strip() or not self.model.strip():
            return False
        # Local Ollama may run without an API key
        if self.provider_preset == "ollama" or "127.0.0.1" in self.base_url or "localhost" in self.base_url:
            return True
        return bool(self.api_key.strip())


def load_ai_config(db: Session) -> AiProviderConfig:
    row = db.get(SystemSetting, SETTING_KEY_AI)
    if row is None:
        return AiProviderConfig(
            enabled=settings.ai_enabled,
            provider_preset="deepseek",
            base_url=settings.ai_base_url,
            model=settings.ai_model,
            api_key=settings.ai_api_key,
            auto_analyze_on_fetch=False,
            max_events_per_cycle=5,
            daily_request_limit=settings.ai_daily_request_limit,
        )
    data = row.value_json or {}
    return AiProviderConfig(
        enabled=bool(data.get("enabled", False)),
        provider_preset=str(data.get("provider_preset") or "deepseek"),
        base_url=str(data.get("base_url") or "https://api.deepseek.com"),
        model=str(data.get("model") or "deepseek-chat"),
        api_key=decrypt_secret(data.get("api_key_encrypted")),
        auto_analyze_on_fetch=bool(data.get("auto_analyze_on_fetch", False)),
        max_events_per_cycle=int(data.get("max_events_per_cycle", 5)),
        daily_request_limit=int(data.get("daily_request_limit", settings.ai_daily_request_limit)),
    )


def load_ai_usage(db: Session) -> dict[str, Any]:
    today = utc_now().strftime("%Y-%m-%d")
    row = db.get(SystemSetting, SETTING_KEY_AI_USAGE)
    if row is None or not isinstance(row.value_json, dict):
        return {"date": today, "requests": 0, "failures": 0, "total_requests": 0}
    data = dict(row.value_json)
    if data.get("date") != today:
        return {
            "date": today,
            "requests": 0,
            "failures": 0,
            "total_requests": int(data.get("total_requests", 0)),
        }
    return {
        "date": today,
        "requests": int(data.get("requests", 0)),
        "failures": int(data.get("failures", 0)),
        "total_requests": int(data.get("total_requests", 0)),
    }


def assert_ai_budget_available(
    db: Session,
    cfg: AiProviderConfig,
    *,
    is_background: bool = False,
) -> dict[str, Any]:
    usage = load_ai_usage(db)
    limit = int(cfg.daily_request_limit or 0)
    if limit <= 0:
        return usage
    if is_background and limit > 1:
        bg_limit = max(1, limit // 2)
        if usage["requests"] >= bg_limit:
            raise RuntimeError(
                f"后台自动分析已达每日预算保护线 ({usage['requests']}/{bg_limit})，剩余额度保留给发帖工坊与手动操作。"
            )
    if usage["requests"] >= limit:
        raise RuntimeError(
            f"今日 AI 请求已达每日预算上限 ({usage['requests']}/{limit})，已自动拦截以防止意外扣费。"
        )
    return usage


def record_ai_usage(db: Session, *, succeeded: bool) -> dict[str, Any]:
    usage = load_ai_usage(db)
    usage["requests"] += 1
    usage["total_requests"] += 1
    if not succeeded:
        usage["failures"] += 1
    row = db.get(SystemSetting, SETTING_KEY_AI_USAGE)
    if row is None:
        db.add(SystemSetting(key=SETTING_KEY_AI_USAGE, value_json=usage, updated_at=utc_now()))
    else:
        row.value_json = usage
        row.updated_at = utc_now()
    db.commit()
    return usage


def save_ai_config(
    db: Session,
    *,
    enabled: bool,
    provider_preset: str,
    base_url: str,
    model: str,
    api_key: str | None = None,
    clear_api_key: bool = False,
    auto_analyze_on_fetch: bool = False,
    max_events_per_cycle: int = 5,
    daily_request_limit: int = 50,
) -> AiProviderConfig:
    current = load_ai_config(db)
    if clear_api_key:
        final_key = ""
    elif api_key is not None and api_key.strip():
        final_key = api_key.strip()
    else:
        final_key = current.api_key

    payload = {
        "enabled": bool(enabled),
        "provider_preset": provider_preset.strip() or "deepseek",
        "base_url": base_url.strip().rstrip("/"),
        "model": model.strip(),
        "api_key_encrypted": encrypt_secret(final_key) if final_key else "",
        "auto_analyze_on_fetch": bool(auto_analyze_on_fetch),
        "max_events_per_cycle": max(1, min(50, int(max_events_per_cycle))),
        "daily_request_limit": max(0, min(1_000_000, int(daily_request_limit))),
    }

    row = db.get(SystemSetting, SETTING_KEY_AI)
    if row is None:
        row = SystemSetting(key=SETTING_KEY_AI, value_json=payload, updated_at=utc_now())
        db.add(row)
    else:
        row.value_json = payload
        row.updated_at = utc_now()
    db.commit()
    return load_ai_config(db)


def ai_config_public_dict(cfg: AiProviderConfig, usage: dict[str, Any] | None = None) -> dict[str, Any]:
    u = usage or {"requests": 0, "failures": 0, "total_requests": 0}
    return {
        "enabled": cfg.enabled,
        "provider_preset": cfg.provider_preset,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "has_api_key": bool(cfg.api_key),
        "api_key_preview": mask_secret(cfg.api_key),
        "auto_analyze_on_fetch": cfg.auto_analyze_on_fetch,
        "max_events_per_cycle": cfg.max_events_per_cycle,
        "daily_request_limit": cfg.daily_request_limit,
        "today_requests": int(u.get("requests", 0)),
        "today_failures": int(u.get("failures", 0)),
        "total_requests": int(u.get("total_requests", 0)),
        "paid_fallback_enabled": False,
    }


def resolve_completions_url(base_url: str) -> str:
    clean = base_url.strip().rstrip("/")
    if clean.endswith("/chat/completions"):
        return clean
    if clean.endswith("/v1"):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


async def chat_completion(
    cfg: AiProviderConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    max_tokens: int = 900,
    json_mode: bool = False,
    timeout_seconds: float = 45.0,
) -> str:
    url = resolve_completions_url(cfg.base_url)
    headers = {"Content-Type": "application/json"}
    if cfg.api_key:
        headers["Authorization"] = f"Bearer {cfg.api_key}"

    body: dict[str, Any] = {
        "model": cfg.model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    # httpx timeouts apply per read, so a provider that keeps the connection alive
    # with blank lines while the request is queued (DeepSeek does this) never
    # trips them. Enforce a total deadline for the whole call.
    try:
        async with asyncio.timeout(timeout_seconds):
            async with httpx.AsyncClient(timeout=httpx.Timeout(timeout_seconds)) as client:
                resp = await client.post(url, headers=headers, json=body)
    except TimeoutError:
        raise RuntimeError(
            f"AI 服务在 {int(timeout_seconds)} 秒内没有返回结果，可能正在排队或负载较高，请稍后重试。原稿已保留。"
        ) from None

    if resp.status_code >= 400:
        detail = resp.text[:300]
        raise RuntimeError(f"AI Provider HTTP {resp.status_code}: {detail}")

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise RuntimeError("AI Provider returned empty choices")
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("AI Provider returned empty content")
    return content.strip()


async def test_ai_connection(cfg: AiProviderConfig) -> dict[str, Any]:
    if not cfg.base_url.strip() or not cfg.model.strip():
        return {"ok": False, "error": "请填写完整的 Base URL 和模型名称"}
    try:
        reply = await chat_completion(
            cfg,
            [
                {"role": "system", "content": "Reply with exactly: OK"},
                {"role": "user", "content": "ping"},
            ],
            temperature=0.0,
            max_tokens=16,
            timeout_seconds=20.0,
        )
        return {"ok": True, "reply": reply[:60], "endpoint": resolve_completions_url(cfg.base_url)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
