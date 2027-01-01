from __future__ import annotations

import hashlib
import secrets
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, SecretStr, ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db, utc_now
from app.models import AdminAccount, AdminSession

router = APIRouter(prefix="/admin/auth", include_in_schema=False)
USERNAME = "admin"
COOKIE = "__Host-aihot-admin"

# Match FastAPI route templates, never URL prefixes. New routes default to private.
GUEST_ROUTES = {
    ("GET", "/api/health"),
    ("GET", "/api/v1/agent"),
    ("GET", "/api/v1/agent/latest"),
    ("GET", "/api/v1/agent/hot"),
    ("GET", "/api/v1/agent/search"),
    ("GET", "/api/v1/agent/events/{event_id}"),
    ("GET", "/api/v1/agent/daily"),
    ("GET", "/api/v1/agent/weekly"),
    ("GET", "/api/v1/agent/monthly"),
    ("GET", "/api/v1/agent/rss.xml"),
    ("GET", "/api/v1/agent/skill.zip"),
    ("GET", "/api/events"),
    ("GET", "/api/editions"),
    ("GET", "/api/v1/agent/featured"),
    ("GET", "/api/v1/agent/edition"),
    ("GET", "/api/v1/agent/express"),
    ("GET", "/api/events/entities/{entity_name}"),
    ("GET", "/api/events/{event_id}/related"),
    ("GET", "/api/events/{event_id}"),
    ("GET", "/api/express"),
    ("GET", "/api/express/accounts"),
    ("GET", "/api/express/avatar"),
    ("POST", "/api/express/ask"),
    ("POST", "/api/express/recommendations"),
    ("GET", "/api/editions/intraday"),
    ("GET", "/api/editions/weekly"),
    ("GET", "/api/insights"),
    ("GET", "/api/insights/{event_id}"),
    ("GET", "/api/discourse"),
    ("GET", "/api/graph"),
    ("GET", "/api/topics"),
    ("GET", "/api/topics/{topic_key}"),
    ("GET", "/api/muse"),
    ("GET", "/api/muse/rss.xml"),
    ("POST", "/api/muse/submissions"),
    ("POST", "/api/muse/reports"),
    ("GET", "/api/rankings"),
    ("GET", "/api/rankings/heat"),
    ("GET", "/api/repos"),
    ("GET", "/api/search/command"),
    ("GET", "/api/studio/public-skills"),
    ("POST", "/api/studio/preview"),
    ("POST", "/api/studio/relay"),
    ("GET", "/api/digests/profiles"),
    ("POST", "/api/digests/preview"),
}


class Credentials(BaseModel):
    username: str
    password: SecretStr
    remember: bool = False
    token: SecretStr | None = None


def _require_origin(request: Request) -> None:
    origin = settings.aihot_admin_origin
    if not origin.startswith("https://") or request.headers.getlist("origin") != [origin]:
        raise HTTPException(403, "Invalid origin")


async def _credentials(request: Request) -> Credentials:
    _require_origin(request)
    # FastAPI's default validation errors echo invalid inputs, including passwords.
    try:
        return Credentials.model_validate_json(await request.body(), strict=True)
    except ValidationError:
        raise HTTPException(422, "Invalid credentials format") from None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _password_hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000).hex()


def _start_session(db: Session, remember: bool) -> Response:
    now = utc_now()
    duration = timedelta(days=30) if remember else timedelta(hours=12)
    token = secrets.token_urlsafe(32)
    db.execute(delete(AdminSession).where(AdminSession.expires_at <= now))
    db.add(AdminSession(token_hash=_digest(token), username=USERNAME, expires_at=now + duration))
    db.commit()
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        COOKIE, token, secure=True, httponly=True, samesite="lax", path="/",
        max_age=int(duration.total_seconds()) if remember else None,
    )
    return response


@router.post("/activate")
def activate(payload: Credentials = Depends(_credentials), db: Session = Depends(get_db)):
    token = payload.token.get_secret_value() if payload.token else ""
    expected = settings.aihot_admin_activation_sha256
    if (
        payload.username != USERNAME or not token
        or settings.aihot_admin_activation_expires <= time.time()
        or not secrets.compare_digest(_digest(token).encode(), expected.lower().encode())
    ):
        raise HTTPException(403, "Invalid or expired activation")
    password = payload.password.get_secret_value()
    if not 12 <= len(password) <= 128 or not password.strip():
        raise HTTPException(422, "Invalid password length")
    salt = secrets.token_hex(16)
    db.add(AdminAccount(username=USERNAME, password_salt=salt, password_hash=_password_hash(password, salt)))
    # The unique username makes activation atomic even for simultaneous requests.
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Already activated") from None
    return _start_session(db, payload.remember)


@router.post("/login")
def login(payload: Credentials = Depends(_credentials), db: Session = Depends(get_db)):
    account = db.get(AdminAccount, USERNAME)
    password = payload.password.get_secret_value()
    if (
        not account or payload.username != USERNAME or len(password) > 128
        or not secrets.compare_digest(_password_hash(password, account.password_salt), account.password_hash)
    ):
        raise HTTPException(401, "Invalid credentials")
    return _start_session(db, payload.remember)


def _valid_session(request: Request, db: Session) -> bool:
    token = request.cookies.get(COOKIE)
    if not settings.aihot_admin_origin.startswith("https://") or not token:
        return False
    return db.scalar(select(AdminSession.username).where(
        AdminSession.token_hash == _digest(token),
        AdminSession.username == USERNAME,
        AdminSession.expires_at > utc_now(),
    )) is not None


def guest_access(request: Request, response: Response, db: Session = Depends(get_db)) -> bool:
    """Authorize workspace requests and identify reads that need public projections."""
    if not (settings.aihot_public_mode or settings.aihot_admin_origin):
        return False
    route = request.scope["route"].path
    # Authentication endpoints and MCP apply their own authentication protocols.
    if route in {"/mcp", "/admin/auth/activate", "/admin/auth/login", "/admin/auth/check", "/admin/auth/logout"}:
        return False
    if not _valid_session(request, db):
        method = "GET" if request.method == "HEAD" else request.method
        if (method, route) in GUEST_ROUTES:
            return True
        raise HTTPException(401, "Authentication required")
    if request.method not in {"GET", "HEAD"} and (request.method, route) not in GUEST_ROUTES:
        _require_origin(request)
    response.headers["Cache-Control"] = "private, no-store"
    return False


@router.get("/check")
def check(request: Request, db: Session = Depends(get_db)):
    if not _valid_session(request, db):
        raise HTTPException(401, "Authentication required")
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    _require_origin(request)
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(AdminSession).where(AdminSession.token_hash == _digest(token)))
        db.commit()
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax", path="/")
    return response
