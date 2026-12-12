import hashlib
import time
from datetime import timedelta
from http.cookies import SimpleCookie

import pytest
from sqlalchemy import select

from app.config import settings
from app.database import utc_now
from app.models import AdminSession


ORIGIN = "https://aihot.example"
AUTH = "/admin/auth"
COOKIE = "__Host-aihot-admin"
TOKEN = "test-activation-token-0123456789abcdef0123456789"
LOGIN = {"username": "admin", "password": "a-test-password-only", "remember": False}
ACTIVATE = {**LOGIN, "token": TOKEN}


@pytest.fixture()
def admin(client, monkeypatch):
    monkeypatch.setattr(settings, "aihot_admin_origin", ORIGIN)
    monkeypatch.setattr(settings, "aihot_admin_activation_sha256", hashlib.sha256(TOKEN.encode()).hexdigest())
    monkeypatch.setattr(settings, "aihot_admin_activation_expires", int(time.time()) + 300)
    client.base_url = ORIGIN
    client.headers["Origin"] = ORIGIN
    return client


def test_activation_needs_valid_unexpired_token_and_strong_password(admin, monkeypatch):
    assert admin.get(f"{AUTH}/check").status_code == 401
    assert admin.post(f"{AUTH}/login", json=LOGIN).status_code == 401
    assert admin.post(f"{AUTH}/activate", json={**ACTIVATE, "token": "a" * len(TOKEN)}).status_code == 403
    weak = admin.post(f"{AUTH}/activate", json={**ACTIVATE, "password": "too-short"})
    assert weak.status_code == 422
    assert "too-short" not in weak.text and TOKEN not in weak.text
    monkeypatch.setattr(settings, "aihot_admin_activation_expires", int(time.time()) - 1)
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE).status_code == 403
    assert admin.get(f"{AUTH}/check").status_code == 401


def test_activation_is_one_time_and_logout_revokes_the_session(admin):
    activated = admin.post(f"{AUTH}/activate", json=ACTIVATE)
    assert activated.status_code == 204
    cookie = SimpleCookie(activated.headers["set-cookie"])[COOKIE]
    assert cookie["secure"] and cookie["httponly"] and cookie["samesite"].lower() == "lax"
    assert cookie["path"] == "/" and not cookie["domain"]
    assert not cookie["max-age"] and not cookie["expires"]
    assert admin.get(f"{AUTH}/check").status_code == 204
    assert admin.post(f"{AUTH}/logout").status_code == 204
    assert COOKIE not in admin.cookies
    # Replay the pre-logout cookie to check revocation independently of browser deletion.
    replay = admin.get(f"{AUTH}/check", headers={"Cookie": f"{COOKIE}={cookie.value}"})
    assert replay.status_code == 401

    replacement = {**LOGIN, "password": "different-test-password"}
    assert admin.post(f"{AUTH}/activate", json={**replacement, "token": TOKEN}).status_code == 409
    assert admin.post(f"{AUTH}/login", json=replacement).status_code == 401
    assert admin.post(f"{AUTH}/login", json=LOGIN).status_code == 204
    assert admin.get(f"{AUTH}/check").status_code == 204


def test_remembered_session_still_expires_on_server(admin, db_session):
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE).status_code == 204
    assert admin.post(f"{AUTH}/logout").status_code == 204
    logged_in = admin.post(f"{AUTH}/login", json={**LOGIN, "remember": True})
    assert logged_in.status_code == 204
    cookie = SimpleCookie(logged_in.headers["set-cookie"])[COOKIE]
    assert int(cookie["max-age"]) == 30 * 86400
    assert admin.get(f"{AUTH}/check").status_code == 204
    session = db_session.scalar(select(AdminSession).where(AdminSession.expires_at > utc_now()))
    assert session.token_hash != cookie.value
    session.expires_at = utc_now() - timedelta(seconds=1)
    db_session.commit()
    assert admin.get(f"{AUTH}/check").status_code == 401


def test_auth_writes_require_exact_origin(admin):
    del admin.headers["Origin"]
    other = {"Origin": "https://other.example"}
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE).status_code == 403
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE, headers=other).status_code == 403
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE, headers={"Origin": ORIGIN}).status_code == 204
    assert admin.post(f"{AUTH}/logout", headers=other).status_code == 403
    assert admin.get(f"{AUTH}/check").status_code == 204
    assert admin.post(f"{AUTH}/login", json=LOGIN, headers=other).status_code == 403


def test_public_mode_without_admin_setup_is_read_only(client, monkeypatch):
    monkeypatch.setattr(settings, "aihot_public_mode", True)
    monkeypatch.setattr(settings, "aihot_admin_origin", "")
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/sources/public").status_code in (404, 405)
    for path in (
        "items", "sources", "sources/metrics?public_only=true", "sources/export", "sources/packs",
        "settings/ai", "settings/glean", "studio/posts", "studio/skills", "digests",
    ):
        assert client.get(f"/api/{path}").status_code == 401, path
    for path in (
        "sources/missing/fetch", "sources/fetch-all", "settings/ai/test", "events/demo/analyze",
        "events/demo/enrich-deep", "digests/generate", "studio/generate",
    ):
        assert client.post(f"/api/{path}").status_code == 401, path
    assert client.patch("/api/events/demo/state", json={"bookmarked": True}).status_code == 401
    assert client.delete("/api/sources/missing").status_code == 401
    payload = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}
    assert client.post("/mcp", json=payload).status_code == 401
    monkeypatch.setattr(settings, "aihot_mcp_token", "test-mcp-token")
    assert client.post("/mcp", json=payload).status_code == 401
    assert client.post("/mcp", json=payload, headers={"Authorization": "Bearer test-mcp-token"}).status_code == 200


def test_admin_origin_enforces_session_and_write_origin(admin):
    assert admin.get("/api/sources").status_code == 401
    assert admin.post(f"{AUTH}/activate", json=ACTIVATE).status_code == 204
    sources = admin.get("/api/sources")
    assert sources.status_code == 200
    assert "no-store" in sources.headers["cache-control"]
    path = "/api/sources/" + sources.json()[0]["id"]
    payload = {"enabled": False}
    assert admin.patch(path, json=payload, headers={"Origin": "https://other.example"}).status_code == 403
    assert admin.patch(path, json=payload).status_code == 200
    del admin.headers["Origin"]
    assert admin.patch(path, json=payload).status_code == 403
    assert admin.post(f"{AUTH}/logout", headers={"Origin": ORIGIN}).status_code == 204
    assert admin.get("/api/sources").status_code == 401
