from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.crypto import decrypt_secret, encrypt_secret, mask_secret
from app.config import settings
from app.database import utc_now
from app.models import GleanArchive, SystemSetting

SETTING_KEY_GLEAN = "glean_integration"
MCP_PROTOCOL_VERSION = "2025-11-25"


@dataclass
class GleanConfig:
    enabled: bool
    base_url: str
    write_token: str

    @property
    def write_endpoint(self) -> str:
        clean = self.base_url.strip().rstrip("/")
        if clean.endswith("/api/mcp/write"):
            return clean
        return f"{clean}/api/mcp/write"

    @property
    def is_ready(self) -> bool:
        return bool(self.enabled and self.base_url.strip() and self.write_token.strip())


def load_glean_config(db: Session) -> GleanConfig:
    row = db.get(SystemSetting, SETTING_KEY_GLEAN)
    if row is None:
        return GleanConfig(
            enabled=bool(settings.glean_base_url and settings.glean_mcp_write_token),
            base_url=settings.glean_base_url,
            write_token=settings.glean_mcp_write_token,
        )
    data = row.value_json or {}
    return GleanConfig(
        enabled=bool(data.get("enabled", False)),
        base_url=str(data.get("base_url") or ""),
        write_token=decrypt_secret(data.get("write_token_encrypted")),
    )


def save_glean_config(
    db: Session,
    *,
    enabled: bool,
    base_url: str,
    write_token: str | None = None,
    clear_write_token: bool = False,
) -> GleanConfig:
    current = load_glean_config(db)
    if clear_write_token:
        final_token = ""
    elif write_token is not None and write_token.strip():
        final_token = write_token.strip()
    else:
        final_token = current.write_token

    payload = {
        "enabled": bool(enabled),
        "base_url": base_url.strip().rstrip("/"),
        "write_token_encrypted": encrypt_secret(final_token) if final_token else "",
    }
    row = db.get(SystemSetting, SETTING_KEY_GLEAN)
    if row is None:
        row = SystemSetting(key=SETTING_KEY_GLEAN, value_json=payload, updated_at=utc_now())
        db.add(row)
    else:
        row.value_json = payload
        row.updated_at = utc_now()
    db.commit()
    return load_glean_config(db)


def glean_config_public_dict(cfg: GleanConfig) -> dict[str, Any]:
    return {
        "enabled": cfg.enabled,
        "base_url": cfg.base_url,
        "has_write_token": bool(cfg.write_token),
        "token_preview": mask_secret(cfg.write_token),
        "mcp_server_url_hint": "http://127.0.0.1:8000/mcp",
        "mcp_requires_token": bool(settings.aihot_mcp_token.strip()),
    }


def _parse_mcp_http_response(resp: httpx.Response) -> dict[str, Any]:
    ctype = (resp.headers.get("content-type") or "").lower()
    if "text/event-stream" in ctype:
        last_data = None
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw:
                    last_data = json.loads(raw)
        if isinstance(last_data, dict):
            return last_data
        raise RuntimeError("Empty SSE response from files-glean MCP endpoint")
    return resp.json()


async def _mcp_post(
    endpoint: str,
    token: str,
    payload: dict[str, Any],
    client: httpx.AsyncClient,
) -> dict[str, Any]:
    resp = await client.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
        },
        json=payload,
    )
    if resp.status_code == 401:
        raise RuntimeError("知拾 MCP 写入令牌无效或已到期 (HTTP 401)")
    if resp.status_code >= 400:
        raise RuntimeError(f"知拾接口返回 HTTP {resp.status_code}: {resp.text[:240]}")
    if resp.status_code == 202 or not resp.text.strip():
        return {}
    return _parse_mcp_http_response(resp)


async def test_glean_connection(cfg: GleanConfig) -> dict[str, Any]:
    if not cfg.base_url.strip() or not cfg.write_token.strip():
        return {"ok": False, "error": "请填写知拾站点地址和 MCP 写入令牌（fgmcp_...）"}

    endpoint = cfg.write_endpoint
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            init_res = await _mcp_post(
                endpoint,
                cfg.write_token,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "aihot-archiver", "version": settings.app_version},
                    },
                },
                client,
            )
            tools_res = await _mcp_post(
                endpoint,
                cfg.write_token,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                client,
            )
        tools = [t.get("name") for t in ((tools_res.get("result") or {}).get("tools") or []) if isinstance(t, dict)]
        return {
            "ok": True,
            "endpoint": endpoint,
            "server_info": (init_res.get("result") or {}).get("serverInfo"),
            "tools": tools,
        }
    except Exception as exc:
        return {"ok": False, "endpoint": endpoint, "error": str(exc)}


def _extract_receipt(rpc_resp: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    if "error" in rpc_resp:
        err = rpc_resp["error"]
        return False, {"error": err.get("message", str(err)), "code": str(err.get("code", "RPC_ERROR"))}
    result = rpc_resp.get("result") or {}
    is_error = bool(result.get("isError", False))
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return (not is_error), structured
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            try:
                parsed = json.loads(block["text"])
                if isinstance(parsed, dict):
                    return (not is_error), parsed
            except Exception:
                return (not is_error), {"error": block.get("text", "")}
    return (not is_error), {}


async def archive_markdown_to_glean(
    db: Session,
    *,
    target_type: str,
    target_key: str,
    title: str,
    markdown_content: str,
    cfg: GleanConfig | None = None,
) -> GleanArchive:
    """Idempotently create or update a Markdown document in files-glean via /api/mcp/write."""
    glean_cfg = cfg or load_glean_config(db)
    if not glean_cfg.is_ready:
        raise RuntimeError("尚未配置或启用知拾 (files-glean) 归档通道，请先在 /settings 填写站点地址与 MCP 写入令牌。")

    existing = db.scalar(
        select(GleanArchive).where(GleanArchive.target_type == target_type, GleanArchive.target_key == target_key)
    )

    is_update = bool(existing and existing.document_id and existing.document_updated_at)
    request_id = str(uuid.uuid4())
    tool_name = "update_requirement_document" if is_update else "create_requirement_document"
    arguments: dict[str, Any] = {
        "title": title[:160],
        "content": markdown_content,
        "requestId": request_id,
    }
    if is_update and existing is not None:
        arguments["documentId"] = existing.document_id
        arguments["baseUpdatedAt"] = existing.document_updated_at

    endpoint = glean_cfg.write_endpoint
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0)) as client:
            rpc_resp = await _mcp_post(
                endpoint,
                glean_cfg.write_token,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments},
                },
                client,
            )
    except Exception as exc:
        if existing is None:
            existing = GleanArchive(
                target_type=target_type,
                target_key=target_key,
                title=title[:256],
                request_id=request_id,
                action="failed",
                status="failed",
                error_message=str(exc),
            )
            db.add(existing)
        else:
            existing.status = "failed"
            existing.error_message = str(exc)
            existing.updated_at = utc_now()
        db.commit()
        db.refresh(existing)
        raise RuntimeError(f"推送到知拾失败: {exc}") from exc

    ok, receipt = _extract_receipt(rpc_resp)
    if not ok:
        err_msg = receipt.get("error") or f"知拾写入失败 ({receipt.get('code', 'UNKNOWN')})"
        if existing is None:
            existing = GleanArchive(
                target_type=target_type,
                target_key=target_key,
                title=title[:256],
                request_id=request_id,
                action="failed",
                status="failed",
                error_message=err_msg,
            )
            db.add(existing)
        else:
            existing.status = "failed"
            existing.error_message = err_msg
            existing.updated_at = utc_now()
        db.commit()
        db.refresh(existing)
        raise RuntimeError(err_msg)

    if existing is None:
        existing = GleanArchive(
            target_type=target_type,
            target_key=target_key,
            title=title[:256],
            request_id=str(receipt.get("requestId") or request_id),
            document_id=str(receipt.get("documentId") or ""),
            document_updated_at=str(receipt.get("updatedAt") or ""),
            action=str(receipt.get("action") or "created"),
            status="succeeded",
            error_message=None,
        )
        db.add(existing)
    else:
        existing.title = title[:256]
        existing.request_id = str(receipt.get("requestId") or request_id)
        existing.document_id = str(receipt.get("documentId") or existing.document_id or "")
        existing.document_updated_at = str(receipt.get("updatedAt") or existing.document_updated_at or "")
        existing.action = str(receipt.get("action") or "updated")
        existing.status = "succeeded"
        existing.error_message = None
        existing.updated_at = utc_now()

    db.commit()
    db.refresh(existing)
    return existing
