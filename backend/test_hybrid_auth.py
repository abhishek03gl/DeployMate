import secrets

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import main
import models
from auth_models import AuthSession, User
from demo_data import initialize_demo
from hybrid import SafeResponses, create_owner_app
from owner_admin import initialize_owner, recover_owner

ORIGIN = "https://testserver"
EMAIL = "owner@example.org"
PASSWORD = "Fictional Local Orchard-5834"
NEW_PASSWORD = "Fictional Local Cedar-6182"
BROWSER = {"Origin": ORIGIN, "X-DeployMate-Request": "1"}
OWNER = "/api/owner"


@pytest.fixture
def worlds(monkeypatch):
    monkeypatch.setenv("AUTH_APP_ORIGIN", ORIGIN)
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_RATE_LIMIT_KEY", secrets.token_urlsafe(32))
    monkeypatch.setenv("MONITOR_ALLOWED_HOSTS", "status.example.org")

    def memory():
        return create_engine(
            "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False},
        )

    demo, private = memory(), memory()
    initialize_demo(demo)
    initialize_owner(private, "Test Owner", EMAIL, PASSWORD)
    with Session(private) as db, db.begin():
        db.add(models.Log(id="owner-test-log", application="Owner Only", level="INFO",
                          message="local private test marker"))
    monkeypatch.setattr(main, "SessionLocal", lambda: Session(demo))
    root = FastAPI()
    root.add_middleware(SafeResponses)
    public = APIRouter()
    public.routes.extend(route for route in main.workspace.routes if route.methods == {"GET"})
    root.include_router(public, prefix="/api")
    root.mount("/api/owner", create_owner_app(private, main.workspace, main.get_db))
    try:
        with TestClient(root, base_url=ORIGIN) as client:
            yield client, private, demo
    finally:
        demo.dispose()
        private.dispose()


def login(client, password=PASSWORD):
    return client.post(OWNER + "/auth/login", headers=BROWSER, json={"email": EMAIL, "password": password})


def test_database_routing_session_and_cache_headers(worlds):
    client, private, demo = worlds
    assert client.get(OWNER + "/logs").status_code == 401
    assert client.post(OWNER + "/auth/register", headers=BROWSER, json={}).status_code == 404
    assert client.get("/api/logs").json()["total"] == 3
    response = login(client)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert all(part in cookie.lower() for part in ("__host-deploymate_session", "secure", "httponly", "samesite=lax"))
    assert "domain=" not in cookie.lower()
    token = client.cookies["__Host-deploymate_session"]
    with Session(private) as db:
        assert db.scalar(select(AuthSession)).digest != token.encode()
    checkouts = []

    @event.listens_for(private, "checkout")
    def track_checkout(*_args):
        checkouts.append(True)

    owner = client.get(OWNER + "/logs")
    assert len(checkouts) == 1
    public = client.get("/api/logs")
    assert "local private test marker" in owner.text and "demo-log-1" not in owner.text
    assert "local private test marker" not in public.text and "demo-log-1" in public.text
    assert client.get("/api/logs/owner-test-log").status_code == 404
    assert client.get(OWNER + "/logs/demo-log-1").status_code == 404
    for item in (response, owner, public):
        for header in ("Cache-Control", "CDN-Cache-Control", "Vercel-CDN-Cache-Control"):
            assert item.headers[header] == "no-store"
    with Session(demo) as db:
        assert db.get(models.Log, "owner-test-log") is None


def test_csrf_origin_logout_and_recovery(worlds):
    client, private, _ = worlds
    with pytest.raises(RuntimeError, match="empty"):
        initialize_owner(private, "Second Owner", "second@example.org", NEW_PASSWORD)
    csrf = login(client).json()["csrf_token"]
    original = client.cookies["__Host-deploymate_session"]
    request = {"project_name": "Owner project", "environment": "Staging", "version": "v1.0"}
    assert client.post(OWNER + "/deployments", headers=BROWSER, json=request).status_code == 403
    assert client.post(OWNER + "/deployments", headers={
        **BROWSER, "Origin": "https://other.example.org", "X-CSRF-Token": csrf,
    }, json=request).status_code == 403
    allowed = {**BROWSER, "X-CSRF-Token": csrf}
    created = client.post(OWNER + "/deployments", headers=allowed, json=request)
    assert created.status_code == 201
    item = created.json()["deployment"]["id"]
    assert client.post(OWNER + f"/deployments/{item}/start", headers=allowed).status_code == 200
    assert client.post(OWNER + f"/deployments/{item}/complete", headers=allowed,
                       json={"status": "Success"}).status_code == 200
    assert client.get("/api/deployments/" + item).status_code == 404
    assert client.post(OWNER + "/auth/logout", headers=BROWSER).status_code == 403
    assert client.post(OWNER + "/auth/logout", headers=allowed).status_code == 204
    client.cookies.set("__Host-deploymate_session", original)
    assert client.get(OWNER + "/auth/me").status_code == 401
    assert login(client).status_code == 200
    recover_owner(private, NEW_PASSWORD)
    assert client.get(OWNER + "/auth/me").status_code == 401
    assert login(client).status_code == 401
    assert login(client, NEW_PASSWORD).status_code == 200
    recover_owner(private)
    assert client.get(OWNER + "/auth/me").status_code == 401
    with Session(private) as db:
        assert db.scalars(select(User.id)).all() == ["owner"]


def test_credential_redaction_body_limit_and_throttling(worlds, caplog):
    client, _, _ = worlds
    marker = "Private-Test-Input-Do-Not-Echo"
    assert client.post(OWNER + "/auth/login", json={"email": EMAIL, "password": PASSWORD}).status_code == 403
    invalid = client.post(OWNER + "/auth/login", headers=BROWSER, json={"email": EMAIL, "password": marker * 20})
    assert invalid.status_code == 422 and marker not in invalid.text
    large = client.post(OWNER + "/auth/login", headers=BROWSER, json={"email": EMAIL, "password": marker * 500})
    assert large.status_code == 413 and marker not in large.text
    for _ in range(8):
        assert login(client, marker).status_code == 401
    assert login(client).status_code == 429
    assert marker not in caplog.text



def test_owner_outbound_actions_require_csrf_and_hide_unexpected_errors(worlds, monkeypatch, caplog):
    client, _, _ = worlds
    touched = []

    def approved(url):
        touched.append(url)

    def check(_url):
        raise RuntimeError("synthetic private network diagnostic")

    def sync():
        touched.append("sync")
        return []

    monkeypatch.setattr(main, "verify_destination", approved)
    monkeypatch.setattr(main, "check_destination", check)
    monkeypatch.setattr(main, "fetch_github_workflow_runs", sync)
    assert client.post(OWNER + "/github/sync", headers=BROWSER).status_code == 401
    csrf = login(client).json()["csrf_token"]
    assert client.post(OWNER + "/github/sync", headers=BROWSER).status_code == 403
    assert not touched
    headers = {**BROWSER, "X-CSRF-Token": csrf}
    monitor = client.post(OWNER + "/monitors", headers=headers, json={
        "name": "Private fixture", "url": "https://status.example.org/health",
    })
    assert monitor.status_code == 201
    item = monitor.json()["monitor"]["id"]
    failed = client.post(OWNER + f"/monitors/{item}/check", headers=headers)
    assert failed.status_code == 500
    assert failed.json() == {"detail": "Request could not be completed."}
    assert failed.headers["cache-control"] == "no-store"
    assert "synthetic private network diagnostic" not in caplog.text
    assert client.get(f"/api/monitors/{item}/history").status_code == 404
    assert client.post(OWNER + "/github/sync", headers=headers).json()["synced_count"] == 0
    assert touched == ["https://status.example.org/health", "sync"]

