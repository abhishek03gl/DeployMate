import secrets
from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from auth import AUTH_BODY_MAX_BYTES, PASSWORD_HASHER, _rate_limit, digest, now_utc
from auth_admin import update_owner
from database import Base, get_db
from main import app
from models import AuthInvitation, AuthRateLimit, AuthSession, DashboardOwner, User

ORIGIN = "https://testserver"
WRITE_HEADERS = {"Origin": ORIGIN, "X-DeployMate-Request": "1"}


@contextmanager
def auth_client(factory):
    def override():
        with factory() as db:
            yield db

    original = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app, base_url=ORIGIN, headers=WRITE_HEADERS) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)


@pytest.fixture
def auth_app():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    try:
        with auth_client(factory) as client:
            yield client, factory
    finally:
        engine.dispose()


def make_invitation(factory, email="owner@example.org", expired=False):
    code = secrets.token_urlsafe(32)
    with factory.begin() as db:
        db.add(AuthInvitation(digest=digest(code), email=email,
                              expires_at=now_utc() + timedelta(minutes=-1 if expired else 30)))
    return code


def register(client, factory):
    password = secrets.token_urlsafe(32)
    invite = make_invitation(factory)
    result = client.post("/api/auth/register", json={
        "email": " Owner@Example.ORG ", "name": "Owner",
        "password": password, "invitation_code": invite,
    })
    assert result.status_code == 201
    assert result.json()["user"]["email"] == "owner@example.org"
    assert client.get("/api/auth/me").status_code == 401
    return password


def login(client, password, email="owner@example.org"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_registration_hashing_login_and_session_restore(auth_app):
    client, factory = auth_app
    password = register(client, factory)
    assert login(client, secrets.token_urlsafe(32)).status_code == 401
    login_result = login(client, password)
    assert login_result.status_code == 200
    attrs = login_result.headers["set-cookie"].lower().split("; ")
    assert {"secure", "httponly", "samesite=lax", "path=/", "max-age=28800"}.issubset(set(attrs[1:]))
    assert not any(attr.startswith("domain=") for attr in attrs[1:])
    profile = client.get("/api/auth/me")
    assert profile.status_code == 200
    assert profile.headers["Cache-Control"] == "no-store"
    assert profile.json()["user"]["name"] == "Owner"
    assert client.get("/api/dashboard").status_code == 200
    with factory() as db:
        user = db.scalar(select(User))
        assert user.password_hash.startswith("$argon2id$")
        assert PASSWORD_HASHER.verify(user.password_hash, password)
        assert db.scalar(select(AuthInvitation.consumed_at)) is not None


def test_registration_is_closed_and_validates_email_password_and_duplicates(auth_app):
    client, factory = auth_app
    password = secrets.token_urlsafe(32)
    code = make_invitation(factory)
    data = {"email": "owner@example.org", "name": "Owner", "password": password, "invitation_code": code}
    assert client.post("/api/auth/register", json={**data, "email": "invalid"}).status_code == 422
    assert client.post("/api/auth/register", json={**data, "email": "other@example.org"}).status_code == 403
    assert client.post("/api/auth/register", json={**data, "password": secrets.token_urlsafe(4)}).status_code == 422
    expired = make_invitation(factory, expired=True)
    assert client.post("/api/auth/register", json={**data, "invitation_code": expired}).status_code == 403
    assert client.post("/api/auth/register", json=data).status_code == 201
    assert client.post("/api/auth/register", json=data).status_code == 403
    another = make_invitation(factory)
    assert client.post("/api/auth/register", json={**data, "invitation_code": another}).status_code == 409
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(DashboardOwner)) == 1


def test_rejects_invalid_origin_and_csrf_and_revokes_logout(auth_app):
    client, factory = auth_app
    password = register(client, factory)
    foreign = {"Origin": "https://untrusted.example"}
    assert client.post("/api/auth/login", headers=foreign,
                       json={"email": "owner@example.org", "password": password}).status_code == 403
    assert client.post("/api/auth/login", content=urlencode({"email": "owner@example.org"}),
                       headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 415
    response = login(client, password)
    assert response.status_code == 200
    assert client.post("/api/github/sync").status_code == 403
    csrf = response.json()["csrf_token"]
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf, **foreign}).status_code == 403
    assert client.get("/api/auth/me").status_code == 200
    cookie = client.cookies.get("__Host-deploymate_session")
    logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert logout.status_code == 204
    assert "Max-Age=0" in logout.headers["set-cookie"]
    client.cookies.set("__Host-deploymate_session", cookie)
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/logout").status_code == 204


def test_expiration_invalid_token_disabled_account_and_owner_access(auth_app):
    client, factory = auth_app
    password = register(client, factory)
    client.cookies.set("__Host-deploymate_session", secrets.token_urlsafe(32))
    assert client.get("/api/dashboard").status_code == 401
    client.cookies.clear()
    assert login(client, password).status_code == 200
    with factory.begin() as db:
        db.execute(update(AuthSession).values(expires_at=now_utc() - timedelta(seconds=1)))
    assert client.get("/api/dashboard").status_code == 401
    assert login(client, password).status_code == 200
    with factory.begin() as db:
        owner = db.get(DashboardOwner, 1)
        db.delete(owner)
    assert client.get("/api/dashboard").status_code == 403
    with factory.begin() as db:
        db.execute(update(User).values(active=False))
    assert client.get("/api/dashboard").status_code == 401
    disabled = login(client, password)
    missing = login(client, password, "missing@example.org")
    assert disabled.status_code == missing.status_code == 401
    assert disabled.json() == missing.json()


def test_login_and_registration_rates_and_validation_redaction(auth_app):
    client, _ = auth_app
    invalid = secrets.token_urlsafe(110)
    response = login(client, invalid)
    assert response.status_code == 422
    assert not response.text.count(invalid)
    for _ in range(8):
        assert login(client, secrets.token_urlsafe(32)).status_code == 401
    assert login(client, secrets.token_urlsafe(32)).status_code == 429
    data = {"email": "unused@example.org", "name": "Owner", "password": secrets.token_urlsafe(32),
            "invitation_code": secrets.token_urlsafe(32)}
    for _ in range(5):
        assert client.post("/api/auth/register", json=data).status_code == 403
    response = client.post("/api/auth/register", json=data)
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_every_private_endpoint_requires_a_session(auth_app):
    client, _ = auth_app
    def endpoints(router):
        for route in router.routes:
            # New FastAPI versions retain included routers as nested route objects.
            nested = getattr(route, "original_router", None)
            if nested is not None:
                yield from endpoints(nested)
            else:
                assert hasattr(route, "methods"), "Review authentication for a new mounted route."
                yield route

    routes = list(endpoints(app))
    assert {"/api/health", "/api/dashboard", "/api/monitors/{monitor_id}/check"} <= {r.path for r in routes}
    assert len(routes) >= 20
    public = {("/api/health", "GET"), ("/api/auth/login", "POST"),
              ("/api/auth/register", "POST"), ("/api/auth/logout", "POST")}
    for route in routes:
        for method in route.methods:
            if (route.path, method) in public:
                continue
            concrete = route.path_format.format(**{key: "missing" for key in route.param_convertors})
            response = client.request(method, concrete, json={} if method == "POST" else None)
            assert response.status_code == 401, f"{method} {route.path} was not protected"
    for path in ("/docs", "/redoc", "/openapi.json", "/"):
        assert client.get(path).status_code == 404


def test_operator_reset_revokes_existing_sessions_and_changes_password(auth_app, monkeypatch):
    client, factory = auth_app
    old = register(client, factory)
    assert login(client, old).status_code == 200
    new = secrets.token_urlsafe(32)
    monkeypatch.setattr("auth_admin.getpass", lambda _prompt: new)
    with factory() as db:
        update_owner(db, reset_password=True)
    assert client.get("/api/auth/me").status_code == 401
    assert login(client, old).status_code == 401
    assert login(client, new).status_code == 200


def test_blocklist_rejects_a_long_password_without_echoing_it(auth_app, monkeypatch):
    client, factory = auth_app
    password = secrets.token_urlsafe(32)
    monkeypatch.setattr("auth.blocked_passwords", lambda: {digest(password.casefold()).hex()})
    response = client.post("/api/auth/register", json={
        "name": "Owner", "email": "owner@example.org", "password": password,
        "invitation_code": make_invitation(factory),
    })
    assert response.status_code == 422
    assert response.json()["detail"]["field"] == "password"
    assert not response.text.count(password)


def test_credential_requests_bound_body_and_reject_duplicate_origin(auth_app):
    client, _ = auth_app
    content = (b" " * AUTH_BODY_MAX_BYTES for _ in range(2))
    oversized = client.post("/api/auth/login", content=content, headers={"Content-Type": "application/json"})
    assert oversized.status_code == 413
    assert oversized.headers["cache-control"] == "no-store"
    headers = [("Origin", ORIGIN), ("Origin", "https://preview.example"), ("X-DeployMate-Request", "1")]
    response = client.post("/api/auth/login", headers=headers, json={
        "email": "owner@example.org", "password": secrets.token_urlsafe(32),
    })
    assert response.status_code == 403


def test_login_rotates_cookie_and_revokes_previous_session(auth_app):
    client, factory = auth_app
    password = register(client, factory)
    assert login(client, password).status_code == 200
    previous = client.cookies.get("__Host-deploymate_session")
    assert login(client, password).status_code == 200
    assert bool(client.cookies.get("__Host-deploymate_session") != previous)
    with factory() as db:
        assert db.get(AuthSession, digest(previous)).revoked_at is not None
    # Replace the cookie jar entry before replaying. A domainless cookie can
    # coexist with the new host-only cookie, making the request ambiguous.
    client.cookies.clear()
    client.cookies.set("__Host-deploymate_session", previous)
    assert client.get("/api/auth/me").status_code == 401


def test_rate_limit_table_prunes_expired_identifiers(auth_app, monkeypatch):
    _, factory = auth_app
    starting = now_utc()
    with factory() as db:
        for round_number in range(3):
            clock = starting + timedelta(minutes=16 * round_number)
            monkeypatch.setattr("auth.now_utc", lambda: clock)
            for index in range(60):
                _rate_limit(db, "login", f"owner-{round_number}-{index}@example.org")
            assert db.scalar(select(func.count()).select_from(AuthRateLimit)) == 61
