from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.config import settings
from app.database import utc_now
from app.integrations.glean_archiver import GleanConfig, archive_markdown_to_glean
from app.integrations.mcp_server import MCP_TOOLS
from app.models import RawItem, Source
from app.pipeline.clustering import cluster_item_into_event
from app.pipeline.extractor import compute_content_hash

# Mirror files-glean src/lib/mcp-client.ts forbidden JSON Schema keywords
FORBIDDEN_GLEAN_SCHEMA_KEYS = {
    "$id",
    "$dynamicRef",
    "$recursiveRef",
    "$dynamicAnchor",
    "$recursiveAnchor",
    "$vocabulary",
    "$async",
    "pattern",
    "patternProperties",
}


def _assert_glean_safe_schema(node, depth=0):
    assert depth <= 12
    if isinstance(node, dict):
        for k, v in node.items():
            assert k not in FORBIDDEN_GLEAN_SCHEMA_KEYS, f"Forbidden files-glean schema key: {k}"
            _assert_glean_safe_schema(v, depth + 1)
    elif isinstance(node, list):
        for item in node:
            _assert_glean_safe_schema(item, depth + 1)


def test_mcp_tool_schemas_strictly_compatible_with_files_glean():
    assert len(MCP_TOOLS) == 6
    for tool in MCP_TOOLS:
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False
        encoded = json.dumps(tool["inputSchema"]).encode("utf-8")
        assert len(encoded) <= 16 * 1024
        _assert_glean_safe_schema(tool["inputSchema"])


def test_mcp_streamable_http_protocol(client, db_session, monkeypatch):
    # GET and DELETE must return 405 Allow: POST (expected by files-glean StreamableHTTPClientTransport)
    assert client.get("/mcp").status_code == 405
    assert client.delete("/mcp").status_code == 405

    # Seed one event
    src = db_session.scalar(select(Source).where(Source.slug == "openai-news"))
    url = "https://openai.com/news/gpt-next-test"
    ri = RawItem(
        source_id=src.id,
        canonical_url=url,
        title="OpenAI unveils GPT-Next reasoning model",
        excerpt="OpenAI announced GPT-Next with stronger coding and reasoning benchmarks.",
        language="en",
        category="model_release",
        entities_json=["OpenAI", "GPT"],
        content_hash=compute_content_hash("OpenAI unveils GPT-Next", url),
        published_at=utc_now(),
        first_seen_at=utc_now(),
    )
    db_session.add(ri)
    db_session.flush()
    ev = cluster_item_into_event(db_session, ri, src)
    db_session.commit()

    # 1. initialize
    r_init = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "files-glean", "version": "0.4.0"}},
        },
    )
    assert r_init.status_code == 200
    assert r_init.json()["result"]["protocolVersion"] == "2025-11-25"

    # 2. notifications/initialized -> 202
    r_notif = client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert r_notif.status_code == 202

    # 3. tools/list
    r_list = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert r_list.status_code == 200
    tool_names = [t["name"] for t in r_list.json()["result"]["tools"]]
    assert "get_today_brief" in tool_names
    assert "search_events" in tool_names

    # 4. tools/call get_today_brief
    r_call = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_today_brief", "arguments": {"hours": 24, "limit": 5}}},
    )
    assert r_call.status_code == 200
    res = r_call.json()["result"]
    assert res["isError"] is False
    assert res["structuredContent"]["count"] >= 1
    assert any(b.get("type") == "resource_link" and b.get("uri") == url for b in res["content"])

    # 5. tools/call get_event_detail
    r_detail = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_event_detail", "arguments": {"event_id": ev.id}}},
    )
    assert r_detail.status_code == 200
    assert r_detail.json()["result"]["structuredContent"]["id"] == ev.id

    # 6. Bearer token enforcement
    monkeypatch.setattr(settings, "aihot_mcp_token", "secret-token-123")
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "ping"}).status_code == 401
    r_auth = client.post(
        "/mcp",
        headers={"Authorization": "Bearer secret-token-123"},
        json={"jsonrpc": "2.0", "id": 5, "method": "ping"},
    )
    assert r_auth.status_code == 200


@pytest.mark.asyncio
async def test_glean_archiver_create_then_idempotent_update(db_session, monkeypatch):
    calls: list[dict] = []

    def fake_handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://files.example.com/api/mcp/write")
        assert request.headers["authorization"] == "Bearer fgmcp_testtoken1234567890"
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        tool = body["params"]["name"]
        args = body["params"]["arguments"]
        if tool == "create_requirement_document":
            receipt = {
                "documentId": "11111111-1111-4111-8111-111111111111",
                "updatedAt": "2026-12-11T05:00:00.000Z",
                "action": "created",
                "requestId": args["requestId"],
            }
        else:
            assert args["documentId"] == "11111111-1111-4111-8111-111111111111"
            assert args["baseUpdatedAt"] == "2026-12-11T05:00:00.000Z"
            receipt = {
                "documentId": args["documentId"],
                "updatedAt": "2026-12-11T06:00:00.000Z",
                "action": "updated",
                "requestId": args["requestId"],
            }
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": body["id"],
                "result": {
                    "content": [{"type": "text", "text": json.dumps(receipt)}],
                    "structuredContent": receipt,
                },
            },
        )

    transport = httpx.MockTransport(fake_handler)
    orig_client = httpx.AsyncClient

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_client)

    cfg = GleanConfig(enabled=True, base_url="https://files.example.com", write_token="fgmcp_testtoken1234567890")

    # First archive -> create_requirement_document
    arc1 = await archive_markdown_to_glean(
        db_session,
        target_type="digest",
        target_key="2026-12-11",
        title="AI HOT 行业情报简报 · 2026-12-11",
        markdown_content="# v1",
        cfg=cfg,
    )
    assert arc1.action == "created"
    assert arc1.document_id == "11111111-1111-4111-8111-111111111111"

    # Second archive for same date -> update_requirement_document using saved revision
    arc2 = await archive_markdown_to_glean(
        db_session,
        target_type="digest",
        target_key="2026-12-11",
        title="AI HOT 行业情报简报 · 2026-12-11",
        markdown_content="# v2",
        cfg=cfg,
    )
    assert arc2.action == "updated"
    assert arc2.document_updated_at == "2026-12-11T06:00:00.000Z"
    assert [c["params"]["name"] for c in calls] == ["create_requirement_document", "update_requirement_document"]
