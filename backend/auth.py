"""Browser authentication for the private DeployMate dashboard."""

import hashlib
import hmac
import os
import secrets
import unicodedata
from asyncio import timeout
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse

from database import get_db
from models import AuthInvitation, AuthRateLimit, AuthSession, DashboardOwner, User

router = APIRouter(prefix="/api/auth")
PASSWORD_HASHER = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
HASH_SLOTS = BoundedSemaphore(2)
INVALID_LOGIN = "Invalid email or password."
INVITATION_UNAVAILABLE = "This invitation cannot be used."
SESSION_REQUIRED = "Sign in to continue."
AUTH_BODY_MAX_BYTES = 8192


class AuthBodyLimit:
    """Bound both chunked and fixed-length credential submissions before parsing."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope["type"] != "http" or scope["method"] != "POST" or
                scope["path"] not in {"/api/auth/login", "/api/auth/register", "/api/auth/logout"}):
            return await self.app(scope, receive, send)
        body = bytearray()
        try:
            async with timeout(5):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    if len(body) + len(chunk) > AUTH_BODY_MAX_BYTES:
                        response = JSONResponse({"detail": "Authentication request is too large."}, status_code=413)
                        return await response(scope, receive, send)
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            response = JSONResponse({"detail": "Authentication request timed out."}, status_code=408)
            return await response(scope, receive, send)

        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


class Credentials(BaseModel):
    email: str = Field(max_length=320)
    password: SecretStr = Field(max_length=128)


class Registration(Credentials):
    name: str = Field(max_length=100)
    invitation_code: SecretStr = Field(max_length=64)


def now_utc():
    return datetime.now(timezone.utc)


def digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def normalize_email(value: str) -> str:
    return validate_email(value.strip(), check_deliverability=False).normalized.casefold()


def password_text(value: str) -> str:
    return unicodedata.normalize("NFC", value)


@lru_cache
def blocked_passwords():
    path = Path(__file__).with_name("password_blocklist.txt")
    return frozenset(path.read_text(encoding="ascii").split())


def validate_password(value: str) -> str:
    value = password_text(value)
    if not 15 <= len(value) <= 128:
        raise ValueError("Choose a password between 15 and 128 characters.")
    if digest(value.casefold()).hex() in blocked_passwords():
        raise ValueError("Choose a less common password.")
    return value


def limited_hash(action, *args):
    if not HASH_SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Too many authentication attempts.", headers={"Retry-After": "5"})
    try:
        return action(*args)
    finally:
        HASH_SLOTS.release()


@lru_cache
def dummy_hash():
    return PASSWORD_HASHER.hash(secrets.token_urlsafe(32))


def _config():
    origin = os.getenv("AUTH_APP_ORIGIN", "")
    secure = os.getenv("AUTH_COOKIE_SECURE", "true").lower()
    try:
        parts = urlsplit(origin)
        if parts.port == 0:
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Authentication is temporarily unavailable.") from None
    loopback = parts.hostname in {"127.0.0.1", "localhost", "::1"}
    if (not parts.hostname or parts.path or parts.username is not None or
            parts.query or parts.fragment or secure not in {"false", "true"} or
            (parts.scheme != "https" and not (parts.scheme == "http" and loopback)) or
            (secure == "false" and not loopback) or
            (os.getenv("RENDER") == "true" and (parts.scheme != "https" or secure != "true" or loopback))):
        raise HTTPException(503, "Authentication is temporarily unavailable.")
    return origin, secure == "true"


def require_auth_configuration():
    try:
        _config()
        if len(os.getenv("AUTH_RATE_LIMIT_KEY", "")) < 32:
            raise ValueError
    except (HTTPException, ValueError):
        raise RuntimeError("Configure the authentication origin, cookie mode, and rate-limit key before starting.") from None


def _cookie(secure: bool) -> str:
    return "__Host-deploymate_session" if secure else "deploymate_local_session"


def require_browser_write(request: Request):
    origin, _ = _config()
    if (request.headers.getlist("origin") != [origin] or
            request.headers.getlist("x-deploymate-request") != ["1"]):
        raise HTTPException(403, {"code": "invalid_origin", "message": "Request origin was not accepted."})


def _require_json(request: Request):
    require_browser_write(request)
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send an application/json request.")


def _rate_limit(db: Session, operation: str, email: str):
    secret = os.getenv("AUTH_RATE_LIMIT_KEY", "")
    if len(secret) < 32:
        raise HTTPException(503, "Authentication is temporarily unavailable.")
    tag = hmac.new(secret.encode(), email.encode(), hashlib.sha256).hexdigest()
    now = now_utc()
    dialect = db.get_bind().dialect.name
    if dialect not in {"postgresql", "sqlite"}:
        raise HTTPException(503, "Authentication is temporarily unavailable.")
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    # Reserve the shared limit first, so arbitrary emails cannot fill the table.
    for key, seconds, limit in (
        (f"{operation}:global", 60, 60),
        (f"{operation}:{tag}", 900, 8 if operation == "login" else 5),
    ):
        ends = now + timedelta(seconds=seconds)
        statement = insert(AuthRateLimit).values(key=key, count=1, expires_at=ends)
        statement = statement.on_conflict_do_update(
            index_elements=[AuthRateLimit.key],
            set_={"count": AuthRateLimit.count + 1},
            where=(AuthRateLimit.count < limit),
        ).returning(AuthRateLimit.count)
        db.execute(delete(AuthRateLimit).where(AuthRateLimit.key == key, AuthRateLimit.expires_at <= now))
        if db.execute(statement).scalar_one_or_none() is None:
            db.commit()
            raise HTTPException(429, "Too many authentication attempts.", headers={"Retry-After": str(seconds)})
    expired = select(AuthRateLimit.key).where(AuthRateLimit.expires_at <= now).limit(128)
    if dialect == "postgresql":
        expired = expired.with_for_update(skip_locked=True)
    db.execute(delete(AuthRateLimit).where(AuthRateLimit.key.in_(expired)))
    db.commit()


def prune_expired_auth(db: Session):
    now = now_utc()
    for model in (AuthRateLimit, AuthInvitation, AuthSession):
        db.execute(delete(model).where(model.expires_at <= now))


def lock_owner_bootstrap(db: Session):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(14001)))


def public_user(user: User):
    return {"id": user.id, "name": user.name, "email": user.email}


def session_payload(session: AuthSession, user: User):
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return {
        "user": public_user(user),
        "expires_at": expires_at,
        "csrf_token": session.csrf_token,
    }


def find_session(request: Request, db: Session):
    _, secure = _config()
    token = request.cookies.get(_cookie(secure), "")
    if len(token) != 43 or not token.isascii():
        return None
    return db.execute(
        select(AuthSession, User)
        .join(User)
        .where(AuthSession.digest == digest(token), AuthSession.revoked_at.is_(None),
               AuthSession.expires_at > now_utc(), User.active.is_(True))
    ).one_or_none()


def require_owner(request: Request, db: Session = Depends(get_db)):
    result = find_session(request, db)
    if result is None:
        raise HTTPException(401, SESSION_REQUIRED)
    session, user = result
    if db.scalar(select(DashboardOwner.slot).where(DashboardOwner.user_id == user.id)) is None:
        raise HTTPException(403, {"code": "access_denied", "message": "Dashboard access is unavailable."})
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        verify_csrf(request, session)
    return session, user


def verify_csrf(request: Request, session: AuthSession):
    require_browser_write(request)
    provided = request.headers.get("x-csrf-token", "").encode()
    if not hmac.compare_digest(provided, session.csrf_token.encode()):
        raise HTTPException(403, {"code": "invalid_csrf", "message": "Refresh your session and try again."})


@router.post("/register", status_code=201, dependencies=[Depends(_require_json)])
def register(data: Registration, db: Session = Depends(get_db)):
    try:
        email = normalize_email(data.email)
    except EmailNotValidError:
        _rate_limit(db, "register", "")
        raise HTTPException(422, {"field": "email", "message": "Enter a valid email address."}) from None
    _rate_limit(db, "register", email)
    code = data.invitation_code.get_secret_value()
    invite_id = digest(code)
    now = now_utc()
    valid_invite = [AuthInvitation.digest == invite_id, AuthInvitation.email == email,
                    AuthInvitation.consumed_at.is_(None), AuthInvitation.expires_at > now]
    if db.scalar(select(AuthInvitation.email).where(*valid_invite)) is None:
        raise HTTPException(403, INVITATION_UNAVAILABLE)
    name = data.name.strip()
    if not name:
        raise HTTPException(422, {"field": "name", "message": "Enter your name."})
    try:
        password = validate_password(data.password.get_secret_value())
    except ValueError as error:
        raise HTTPException(422, {"field": "password", "message": str(error)}) from None
    password_hash = limited_hash(PASSWORD_HASHER.hash, password)
    lock_owner_bootstrap(db)
    claimed_at = now_utc()
    claimed = db.execute(
        update(AuthInvitation).where(*valid_invite, AuthInvitation.expires_at > claimed_at)
        .values(consumed_at=claimed_at).returning(AuthInvitation.digest)
    ).scalar_one_or_none()
    if claimed is None:
        raise HTTPException(403, INVITATION_UNAVAILABLE)
    user = User(name=name, email=email, password_hash=password_hash, created_at=claimed_at, active=True)
    try:
        db.add(user)
        db.flush()
        db.add(DashboardOwner(slot=1, user_id=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "The account could not be created.") from None
    return {"user": public_user(user)}


@router.post("/login", dependencies=[Depends(_require_json)])
def login(request: Request, data: Credentials, response: Response, db: Session = Depends(get_db)):
    _, secure = _config()
    try:
        email = normalize_email(data.email)
    except EmailNotValidError:
        email = ""
    _rate_limit(db, "login", email)
    user = db.scalar(select(User).where(User.email == email))
    password = password_text(data.password.get_secret_value())
    current_hash = user.password_hash if user else limited_hash(dummy_hash)
    try:
        limited_hash(PASSWORD_HASHER.verify, current_hash, password)
    except (InvalidHashError, VerificationError):
        raise HTTPException(401, INVALID_LOGIN) from None
    if user is None or not user.active:
        raise HTTPException(401, INVALID_LOGIN)

    # Serialize issuing a session with an operator reset or revocation.
    locked_user = db.scalar(select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True))
    if (locked_user is None or not locked_user.active or locked_user.password_hash != current_hash or
            db.scalar(select(DashboardOwner.slot).where(DashboardOwner.user_id == user.id)) is None):
        raise HTTPException(401, INVALID_LOGIN)
    if PASSWORD_HASHER.check_needs_rehash(current_hash):
        locked_user.password_hash = limited_hash(PASSWORD_HASHER.hash, password)
    prior = find_session(request, db)
    now = now_utc()
    if prior:
        prior[0].revoked_at = now
    expired = delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at <= now)
    db.execute(expired.execution_options(synchronize_session=False))
    token = secrets.token_urlsafe(32)
    session = AuthSession(digest=digest(token), user_id=user.id, csrf_token=secrets.token_urlsafe(32),
                          created_at=now, expires_at=now + timedelta(hours=8))
    db.add(session)
    payload = session_payload(session, user)
    db.commit()
    response.set_cookie(_cookie(secure), token, max_age=8 * 3600,
                        secure=secure, httponly=True, samesite="lax", path="/")
    return payload


@router.get("/me")
def me(account=Depends(require_owner)):
    return session_payload(*account)


@router.post("/logout", status_code=204, dependencies=[Depends(require_browser_write)])
def logout(request: Request, db: Session = Depends(get_db)):
    _, secure = _config()
    existing = find_session(request, db)
    if existing:
        session, _ = existing
        verify_csrf(request, session)
        session.revoked_at = now_utc()
        db.commit()
    response = Response(status_code=204)
    response.delete_cookie(_cookie(secure), secure=secure, httponly=True, samesite="lax", path="/")
    return response
