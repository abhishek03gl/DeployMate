import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import main
import models
from demo_data import initialize_demo, require_demo_fixture


@pytest.fixture
def demo_engine():
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    try:
        yield engine
    finally:
        engine.dispose()


def test_seed_is_idempotent_and_refuses_existing_nonfixture_data(demo_engine):
    assert initialize_demo(demo_engine)
    assert not initialize_demo(demo_engine)
    with Session(demo_engine) as db:
        require_demo_fixture(db)
        assert db.scalar(select(func.count()).select_from(models.Deployment)) == 3
        db.get(models.Log, "demo-log-1").message = "must not be exposed"
        db.commit()
    with pytest.raises(RuntimeError, match="existing records"):
        initialize_demo(demo_engine)
    with Session(demo_engine) as db:
        with pytest.raises(RuntimeError, match="untouched fictional"):
            require_demo_fixture(db)
        assert db.get(models.Log, "demo-log-1").message == "must not be exposed"


def test_demo_blocks_writes_and_audited_gets_only_select(demo_engine, monkeypatch):
    initialize_demo(demo_engine)
    monkeypatch.setattr(main, "DEMO_MODE", True)
    monkeypatch.setattr(main, "SessionLocal", lambda: Session(demo_engine))

    def forbidden(*args, **kwargs):
        pytest.fail("Demo mode reached an outbound operation")

    monkeypatch.setattr(main, "fetch_github_workflow_runs", forbidden)
    monkeypatch.setattr(main, "check_destination", forbidden)
    monkeypatch.setattr(main, "verify_destination", forbidden)
    statements = []

    @event.listens_for(demo_engine, "before_cursor_execute")
    def collect(_connection, _cursor, statement, *_args):
        statements.append(statement.lstrip().split(None, 1)[0].upper())

    private_writes = (
        "/api/deployments", "/api/deployments/demo-deploy-3/start",
        "/api/deployments/demo-deploy-3/complete", "/api/monitors",
        "/api/monitors/demo-monitor-1/check", "/api/logs",
        "/api/alerts/demo-alert-1/resolve", "/api/github/sync",
    )
    demo_reads = (
        "/", "/api/health", "/api/dashboard", "/api/deployments",
        "/api/deployments/demo-deploy-2", "/api/deployments/demo-deploy-2/analysis",
        "/api/monitors", "/api/monitors/demo-monitor-1/history", "/api/logs",
        "/api/logs/demo-log-1", "/api/alerts", "/api/alerts/demo-alert-1",
        "/api/github/workflow-runs",
    )
    with TestClient(main.app) as client:
        for path in private_writes:
            response = client.post(path, json={"message": "untrusted input"})
            assert response.status_code == 405
            assert response.json() == {"detail": "The public demo is read-only."}
        assert client.delete("/api/logs/demo-log-1").status_code == 405
        assert not statements
        for path in demo_reads:
            response = client.get(path)
            assert response.status_code == 200, path
            assert "untrusted input" not in response.text
            assert "github.com/" not in response.text
        assert client.get("/api/health").json()["demo_mode"] is True
        assert all(run["url"] is None for run in client.get("/api/github/workflow-runs").json()["workflow_runs"])
    assert set(statements) == {"SELECT"}


def test_demo_startup_requires_seed_and_disables_public_schema(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'portfolio.sqlite').as_posix()}"
    settings = dict(os.environ, DATABASE_URL=db_url, DATABASE_SSL_VERIFY="false", DEPLOYMATE_DEMO_MODE="true")
    backend = Path(__file__).resolve().parent

    def python(*args):
        return subprocess.run(
            [sys.executable, *args], cwd=backend, env=settings, capture_output=True, text=True, check=False
        )

    missing = python("-c", "import main")
    assert missing.returncode != 0
    assert "dedicated database" in missing.stderr
    result = python("-m", "demo_data")
    assert result.returncode == 0, result.stderr
    running = python(
        "-c", "from main import app; assert app.openapi_url is None; "
        "from fastapi.testclient import TestClient; "
        "client = TestClient(app); assert client.get('/docs').status_code == 404",
    )
    assert running.returncode == 0, running.stderr

