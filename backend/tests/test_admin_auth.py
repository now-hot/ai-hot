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
