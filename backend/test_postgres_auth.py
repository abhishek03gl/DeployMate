import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from main import app
from database import require_migrated_schema
from models import AuthInvitation, DashboardOwner, User
from test_auth import ORIGIN, WRITE_HEADERS, auth_client, make_invitation


@pytest.fixture
def postgres():
    dsn = os.getenv("DEPLOYMATE_TEST_POSTGRES_URL")
    if not dsn:
        pytest.skip("Disposable PostgreSQL is not configured")
    url = make_url(dsn)
    assert url.get_backend_name() == "postgresql" and url.host in {"127.0.0.1", "localhost"}
    assert url.database == "postgres" and url.username == "stage14_test" and not url.query
    admin = create_engine(url, isolation_level="AUTOCOMMIT", hide_parameters=True)
    name = f"deploymate_stage14_{uuid4().hex}"
    with admin.connect() as connection:
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
    engine = create_engine(url.set(database=name), hide_parameters=True)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.dispose()


def config():
    return Config(str(Path(__file__).with_name("alembic.ini")))


def upgrade(engine):
    settings = config()
    with engine.begin() as connection:
        settings.attributes["connection"] = connection
        command.upgrade(settings, "head")


def test_postgres_fresh_migration_is_repeatable(postgres):
    with pytest.raises(RuntimeError, match="Database migration required"):
        require_migrated_schema(postgres)
    upgrade(postgres)
    upgrade(postgres)
    require_migrated_schema(postgres)
    assert set(inspect(postgres).get_table_names()) == {
        "alembic_version", "alerts", "auth_invitations", "auth_rate_limits", "auth_sessions",
        "dashboard_owner", "deployment_analyses", "deployments", "github_workflow_runs",
        "logs", "monitors", "users",
    }


def test_postgres_adopts_legacy_with_all_records_intact(postgres):
    baseline = ScriptDirectory.from_config(config()).get_revision("0001_legacy_schema").module.metadata
    baseline.create_all(postgres)
    records = {
        "deployments": dict(id="deployment", project_name="Old project", environment="Staging", version="1", status="Failed"),
        "deployment_analyses": dict(id="analysis", deployment_id="deployment", failure_reason="Test", root_cause="Test",
                                    severity="Low", recommendation="Test", analysis_type="Rule-Based"),
        "monitors": dict(id="monitor", name="Old monitor", url="https://health.example.org", status="Online", history=[{"status": "Online"}]),
        "logs": dict(id="log", application="Old app", level="INFO", message="Existing log"),
        "alerts": dict(id="alert", title="Old alert", message="Existing alert", severity="LOW", source="Monitor", status="Active"),
        "github_workflow_runs": dict(id="run", name="Old workflow", run_number=1, status="completed"),
    }
    with postgres.begin() as db:
        for table, row in records.items():
            db.execute(baseline.tables[table].insert().values(**row))
    upgrade(postgres)
    with postgres.connect() as db:
        for table, row in records.items():
            actual = db.execute(select(baseline.tables[table])).mappings().one()
            assert all(actual[key] == value for key, value in row.items())
        assert db.scalar(select(func.count()).select_from(User)) == 0


def test_postgres_rejects_drift_without_stamping(postgres):
    baseline = ScriptDirectory.from_config(config()).get_revision("0001_legacy_schema").module.metadata
    baseline.create_all(postgres)
    with postgres.begin() as db:
        db.exec_driver_sql("ALTER TABLE monitors ADD COLUMN unexpected TEXT")
    with pytest.raises(RuntimeError, match="does not match"):
        upgrade(postgres)
    assert "alembic_version" not in inspect(postgres).get_table_names()
    assert "users" not in inspect(postgres).get_table_names()


def test_postgres_rejects_stamped_but_incomplete_schema(postgres):
    settings = config()
    with postgres.begin() as connection:
        settings.attributes["connection"] = connection
        command.stamp(settings, "head")
    with pytest.raises(RuntimeError, match="schema is incomplete"):
        require_migrated_schema(postgres)


@pytest.mark.parametrize("shared_invitation", [True, False])
def test_postgres_concurrent_registration_claims_one_owner(postgres, shared_invitation):
    upgrade(postgres)
    factory = sessionmaker(postgres)
    emails = ["first@example.org", "first@example.org" if shared_invitation else "second@example.org"]
    first = make_invitation(factory, emails[0])
    invites = [first, first if shared_invitation else make_invitation(factory, emails[1])]

    def submit(index):
        with TestClient(app, base_url=ORIGIN, headers=WRITE_HEADERS) as client:
            return client.post("/api/auth/register", json={
                "name": "Owner", "email": emails[index], "password": secrets.token_urlsafe(32),
                "invitation_code": invites[index],
            }).status_code

    with auth_client(factory), ThreadPoolExecutor(2) as workers:
        statuses = sorted(workers.map(submit, range(2)))
    assert statuses == [201, 403 if shared_invitation else 409]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(DashboardOwner)) == 1
        assert db.scalar(select(func.count()).select_from(AuthInvitation).where(
            AuthInvitation.consumed_at.is_not(None))) == 1
