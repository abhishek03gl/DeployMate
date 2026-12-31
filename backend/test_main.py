import json
import secrets
from datetime import timedelta

import pytest
from urllib.error import HTTPError
from urllib.request import Request
from unittest.mock import Mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import models
from database import Base
from auth import digest, now_utc


TEST_DATABASE_URL = "sqlite://"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)


@pytest.fixture
def client():
    Base.metadata.create_all(bind=test_engine)
    cookie = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    now = now_utc()

    with TestingSessionLocal() as db:
        owner = models.User(name="Test owner", email="owner@example.org", password_hash="unusable",
                            active=True, created_at=now)
        db.add(owner)
        db.flush()
        db.add(models.DashboardOwner(slot=1, user_id=owner.id))
        db.add(models.AuthSession(digest=digest(cookie), user_id=owner.id, csrf_token=csrf,
                                  created_at=now, expires_at=now + timedelta(hours=8)))
        db.commit()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[main.get_db] = override_get_db

    with TestClient(main.app, base_url="https://testserver", headers={
        "Origin": "https://testserver", "X-DeployMate-Request": "1", "X-CSRF-Token": csrf,
    }) as test_client:
        test_client.cookies.set("__Host-deploymate_session", cookie)
        yield test_client

    main.app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)


def test_public_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}
    assert client.get("/").status_code == 404


def test_dashboard_endpoint(client):
    response = client.get("/api/dashboard")
    assert response.status_code == 200


def test_get_deployments(client):
    response = client.get("/api/deployments")
    assert response.status_code == 200
    assert "deployments" in response.json()


def test_get_monitors(client):
    response = client.get("/api/monitors")
    assert response.status_code == 200
    assert "monitors" in response.json()


def test_get_logs(client):
    response = client.get("/api/logs")
    assert response.status_code == 200
    assert "logs" in response.json()


def test_get_alerts(client):
    response = client.get("/api/alerts")
    assert response.status_code == 200
    assert "alerts" in response.json()


def test_github_workflow_runs(client):
    response = client.get("/api/github/workflow-runs")
    assert response.status_code == 200
    assert "workflow_runs" in response.json()


def test_github_request_uses_configured_token(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "unit-test-token")
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = b'{"workflow_runs": []}'
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(main, "github_opener", opener)

    assert main.fetch_github_workflow_runs() == []
    request = opener.open.call_args.args[0]
    assert request.get_header("Authorization") == "Bearer unit-test-token"


def test_github_request_is_unauthenticated_without_token(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    response = Mock()
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = b'{"workflow_runs": []}'
    opener = Mock()
    opener.open.return_value = response
    monkeypatch.setattr(main, "github_opener", opener)

    assert main.fetch_github_workflow_runs() == []
    request = opener.open.call_args.args[0]
    assert request.get_header("Authorization") is None


def test_github_rate_limit_error_is_actionable(monkeypatch):
    error = HTTPError(
        main.GITHUB_API_URL,
        403,
        "Forbidden",
        {"X-RateLimit-Remaining": "0", "Retry-After": "60"},
        Mock(read=Mock(return_value=b'{"message":"API rate limit exceeded"}')),
    )
    opener = Mock()
    opener.open.side_effect = error
    monkeypatch.setattr(main, "github_opener", opener)

    with pytest.raises(main.HTTPException) as raised:
        main.fetch_github_workflow_runs()

    assert raised.value.status_code == 429
    assert "rate limit" in raised.value.detail.lower()
    assert raised.value.headers["Retry-After"] == "60"


def test_github_authentication_error_does_not_expose_token(monkeypatch):
    token = "unit-test-token"
    monkeypatch.setenv("GITHUB_TOKEN", token)
    error = HTTPError(
        main.GITHUB_API_URL,
        401,
        "Unauthorized",
        {},
        Mock(read=Mock(return_value=b'{"message":"Bad credentials"}')),
    )
    opener = Mock()
    opener.open.side_effect = error
    monkeypatch.setattr(main, "github_opener", opener)

    with pytest.raises(main.HTTPException) as raised:
        main.fetch_github_workflow_runs()

    assert raised.value.status_code == 502
    assert token not in raised.value.detail
    assert "authentication failed" in raised.value.detail.lower()


def github_http_error(status, headers=None, message="", body=None):
    response_body = (
        body
        if isinstance(body, bytes)
        else json.dumps(body or {"message": message}).encode("utf-8")
    )
    return HTTPError(
        main.GITHUB_API_URL,
        status,
        "Forbidden",
        headers or {},
        Mock(read=Mock(return_value=response_body)),
    )


@pytest.mark.parametrize(
    ("headers", "message"),
    [
        ({}, "API rate limit exceeded"),
        ({"X-RateLimit-Remaining": "0"}, "API rate limit exceeded"),
        ({"Retry-After": "30", "X-RateLimit-Remaining": "10"}, "You have exceeded a secondary rate limit"),
    ],
)
def test_github_primary_and_secondary_rate_limits_are_429(
    monkeypatch, headers, message
):
    opener = Mock()
    opener.open.side_effect = github_http_error(403, headers, message)
    monkeypatch.setattr(main, "github_opener", opener)

    with pytest.raises(main.HTTPException) as raised:
        main.fetch_github_workflow_runs()

    assert raised.value.status_code == 429
    assert "rate limit" in raised.value.detail.lower()


def test_github_insufficient_permissions_are_actionable_without_leaking_token(
    monkeypatch,
):
    token = "secret-permission-token"
    monkeypatch.setenv("GITHUB_TOKEN", token)
    opener = Mock()
    opener.open.side_effect = github_http_error(
        403, message="Resource not accessible by personal access token"
    )
    monkeypatch.setattr(main, "github_opener", opener)

    with pytest.raises(main.HTTPException) as raised:
        main.fetch_github_workflow_runs()

    assert raised.value.status_code == 502
    assert "permission" in raised.value.detail.lower()
    assert token not in repr(raised.value)


def test_github_ordinary_403_is_not_misclassified_as_rate_limit(monkeypatch):
    opener = Mock()
    opener.open.side_effect = github_http_error(
        403, headers={"X-RateLimit-Remaining": "12"}, message="Forbidden"
    )
    monkeypatch.setattr(main, "github_opener", opener)

    with pytest.raises(main.HTTPException) as raised:
        main.fetch_github_workflow_runs()

    assert raised.value.status_code == 502
    assert raised.value.detail == "GitHub denied access to workflow runs."


def test_github_cross_host_redirect_is_rejected_before_forwarding_token():
    token = "secret-redirect-token"
    request = Request(
        main.GITHUB_API_URL,
        headers={"Authorization": f"Bearer {token}"},
    )
    handler = main._TrustedGitHubRedirectHandler()

    with pytest.raises(HTTPError) as raised:
        handler.redirect_request(
            request,
            Mock(),
            302,
            "Found",
            {},
            "https://attacker.example/collect",
        )

    assert token not in str(raised.value)
    assert token not in repr(raised.value)


def test_github_api_error_response_does_not_expose_token(client, monkeypatch):
    token = "secret-api-response-token"
    monkeypatch.setenv("GITHUB_TOKEN", token)
    opener = Mock()
    opener.open.side_effect = github_http_error(401, message="Bad credentials")
    monkeypatch.setattr(main, "github_opener", opener)

    response = client.post("/api/github/sync")

    assert response.status_code == 502
    assert token not in response.text
# ==========================================
# STAGE 10 - FAILURE ANALYSIS TESTS
# ==========================================

def test_database_failure_analysis():
    result = main.analyze_deployment_failure(
        "PostgreSQL database connection refused",
        "Development"
    )

    assert result["severity"] == "HIGH"
    assert result["analysis_type"] == "Rule-Based"
    assert "database" in result["root_cause"].lower()


def test_dependency_failure_analysis():
    result = main.analyze_deployment_failure(
        "Module not found: requests",
        "Development"
    )

    assert "dependency" in result["root_cause"].lower()
    assert result["severity"] == "HIGH"


def test_network_failure_analysis():
    result = main.analyze_deployment_failure(
        "Network connection timeout",
        "Development"
    )

    assert "network" in result["root_cause"].lower()


def test_build_failure_analysis():
    result = main.analyze_deployment_failure(
        "Build failed due to syntax error",
        "Development"
    )

    assert "build" in result["root_cause"].lower()


def test_configuration_failure_analysis():
    result = main.analyze_deployment_failure(
        "Missing environment variable",
        "Development"
    )

    assert "environment variable" in result["root_cause"].lower()


def test_unknown_failure_analysis():
    result = main.analyze_deployment_failure(
        "Something unexpected happened",
        "Development"
    )

    assert "could not be identified" in result["root_cause"].lower()


def test_production_failure_is_critical():
    result = main.analyze_deployment_failure(
        "PostgreSQL connection refused",
        "Production"
    )

    assert result["severity"] == "CRITICAL"
    
# ==========================================
# DEPLOYMENT LIFECYCLE API TESTS
# ==========================================

def create_test_deployment(client, environment="Development"):
    response = client.post(
        "/api/deployments",
        json={
            "project_name": "Automated Test Project",
            "environment": environment,
            "version": "1.0.0"
        }
    )

    assert response.status_code == 201
    return response.json()["deployment"]["id"]


def test_deployment_creation(client):
    response = client.post(
        "/api/deployments",
        json={
            "project_name": "Lifecycle Test",
            "environment": "Development",
            "version": "1.0.0"
        }
    )

    assert response.status_code == 201
    assert response.json()["deployment"]["status"] == "Queued"


def test_deployment_start(client):
    deployment_id = create_test_deployment(client)

    response = client.post(
        f"/api/deployments/{deployment_id}/start"
    )

    assert response.status_code == 200
    assert response.json()["deployment"]["status"] == "Running"


def test_successful_deployment_completion(client):
    deployment_id = create_test_deployment(client)

    client.post(f"/api/deployments/{deployment_id}/start")

    response = client.post(
        f"/api/deployments/{deployment_id}/complete",
        json={"status": "Success"}
    )

    assert response.status_code == 200
    assert response.json()["deployment"]["status"] == "Success"


def test_failed_deployment_creates_analysis(client):
    deployment_id = create_test_deployment(client, "Development")

    client.post(f"/api/deployments/{deployment_id}/start")

    response = client.post(
        f"/api/deployments/{deployment_id}/complete",
        json={
            "status": "Failed",
            "failure_reason": "PostgreSQL database connection refused"
        }
    )

    assert response.status_code == 200
    assert response.json()["deployment"]["status"] == "Failed"

    analysis_response = client.get(
        f"/api/deployments/{deployment_id}/analysis"
    )

    assert analysis_response.status_code == 200

    analysis = analysis_response.json()

    assert analysis["severity"] == "HIGH"
    assert analysis["analysis_type"] == "Rule-Based"
    assert "database" in analysis["root_cause"].lower()


def test_production_failure_creates_critical_analysis(client):
    deployment_id = create_test_deployment(client, "Production")

    client.post(f"/api/deployments/{deployment_id}/start")

    client.post(
        f"/api/deployments/{deployment_id}/complete",
        json={
            "status": "Failed",
            "failure_reason": "Database connection refused"
        }
    )

    response = client.get(
        f"/api/deployments/{deployment_id}/analysis"
    )

    assert response.status_code == 200
    assert response.json()["severity"] == "CRITICAL"


def test_invalid_deployment_returns_404(client):
    response = client.get(
        "/api/deployments/invalid-deployment-id"
    )

    assert response.status_code == 404


def test_queued_deployment_cannot_be_completed(client):
    deployment_id = create_test_deployment(client)

    response = client.post(
        f"/api/deployments/{deployment_id}/complete",
        json={"status": "Success"}
    )

    assert response.status_code == 409


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1"])
@pytest.mark.parametrize("port", [4173, 5173, 5174])
def test_direct_cross_origin_preflight_does_not_grant_credentials(client, host, port):
    origin = f"http://{host}:{port}"
    response = client.options("/api/deployments", headers={
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == 405
    assert "access-control-allow-origin" not in response.headers


def test_unlisted_origin(client):
    response = client.get("/api/health", headers={"Origin": "https://example.org"})
    assert "access-control-allow-origin" not in response.headers
