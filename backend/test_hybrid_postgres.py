"""Disposable loopback PostgreSQL 18 hybrid smoke and privilege checks."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError

from database import Base, create_database_engine
from demo_data import initialize_demo
from owner_admin import initialize_owner

PASSWORD = "Local Hybrid Orchard-Synthetic-8319"


def postgres_url(user, database, port):
    return URL.create("postgresql+pg8000", username=user, host="localhost", port=port, database=database)


def provision(admin, port, prefix):
    demo_db = prefix + "_demo"
    owner_db = prefix + "_owner"
    reader = prefix + "_reader"
    manager = prefix + "_manager"
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        for role in (reader, manager):
            connection.exec_driver_sql(f"CREATE ROLE {role} LOGIN")
        for database, role in ((demo_db, reader), (owner_db, manager)):
            connection.exec_driver_sql(f"CREATE DATABASE {database}")
            connection.exec_driver_sql(f"REVOKE ALL ON DATABASE {database} FROM PUBLIC")
            connection.exec_driver_sql(f"GRANT CONNECT ON DATABASE {database} TO {role}")
    demo_admin = create_database_engine(postgres_url("deploymate_test", demo_db, port), "true")
    owner_admin = create_database_engine(postgres_url("deploymate_test", owner_db, port), "true")
    try:
        initialize_demo(demo_admin)
        initialize_owner(owner_admin, "Browser Fixture", "owner@example.org", PASSWORD)
        with demo_admin.begin() as db:
            db.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {reader}")
            db.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {reader}")
        with owner_admin.begin() as db:
            db.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {manager}")
            tables = ", ".join(f"public.{name}" for name in sorted(Base.metadata.tables))
            db.exec_driver_sql(f"GRANT SELECT, INSERT ON {tables} TO {manager}")
            db.exec_driver_sql(
                f"GRANT UPDATE ON public.deployments, public.monitors, public.alerts, public.github_workflow_runs TO {manager}"
            )
            db.exec_driver_sql(f"GRANT SELECT, UPDATE (password_hash) ON public.users TO {manager}")
            db.exec_driver_sql(f"GRANT SELECT, INSERT, DELETE, UPDATE (revoked_at) ON public.auth_sessions TO {manager}")
            db.exec_driver_sql(f"GRANT SELECT, INSERT, DELETE, UPDATE (count) ON public.auth_rate_limits TO {manager}")
            db.execute(text(
                "INSERT INTO public.logs (id,application,level,message) "
                "VALUES ('private-pg-fixture','Private Fixture','INFO','owner-only synthetic record')"
            ))
    finally:
        demo_admin.dispose()
        owner_admin.dispose()
    return demo_db, owner_db, reader, manager


def remove_fixture(admin, names):
    admin.dispose()  # Start database DDL on a fresh connection, outside a transaction.
    demo_db, owner_db, reader, manager = names
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        for database in (demo_db, owner_db):
            db.exec_driver_sql(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)")
        for role in (reader, manager):
            db.exec_driver_sql(f"DROP ROLE IF EXISTS {role}")


@pytest.fixture
def postgres_hybrid(monkeypatch):
    port = os.getenv("DEPLOYMATE_TEST_PG18_PORT")
    ca = os.getenv("DEPLOYMATE_TEST_PG18_CA")
    if not port or not ca:
        pytest.skip("Configure the disposable loopback PostgreSQL 18 test server.")
    monkeypatch.setenv("SSL_CERT_FILE", str(Path(ca).resolve(strict=True)))
    admin = create_database_engine(postgres_url("deploymate_test", "postgres", int(port)), "true")
    prefix = "hybrid_" + secrets.token_hex(5)
    names = (prefix + "_demo", prefix + "_owner", prefix + "_reader", prefix + "_manager")
    try:
        assert provision(admin, int(port), prefix) == names
        yield admin, int(port), names
    finally:
        remove_fixture(admin, names)
        admin.dispose()


def run_backend(port, names, code, **changes):
    demo_db, owner_db, reader, manager = names
    env = dict(os.environ, RENDER="true", DEPLOYMATE_DEMO_MODE="true", DEPLOYMATE_HYBRID_MODE="true",
               DATABASE_SSL_VERIFY="true", AUTH_APP_ORIGIN="https://testserver", AUTH_COOKIE_SECURE="true",
               AUTH_RATE_LIMIT_KEY=secrets.token_urlsafe(32),
               DATABASE_URL=postgres_url(reader, demo_db, port).render_as_string(),
               OWNER_DATABASE_URL=postgres_url(manager, owner_db, port).render_as_string())
    env.update(changes)
    return subprocess.run([sys.executable, "-c", code], env=env, cwd=Path(__file__).resolve().parent,
                          capture_output=True, text=True, check=False)


def test_real_hybrid_isolation_and_runtime_roles(postgres_hybrid):
    _, port, names = postgres_hybrid
    demo_db, owner_db, reader, manager = names
    for role, database in ((reader, owner_db), (manager, demo_db)):
        forbidden = create_database_engine(postgres_url(role, database, port), "true")
        try:
            with pytest.raises(DBAPIError) as error, forbidden.connect():
                pytest.fail("Cross-database connection succeeded")
            assert error.value.orig.args[0]["C"] == "42501"
        finally:
            forbidden.dispose()
    code = """
from fastapi.testclient import TestClient
from main import app
browser = {"Origin":"https://testserver", "X-DeployMate-Request":"1"}
with TestClient(app, base_url="https://testserver") as client:
    assert client.get("/api/health").json()["hybrid_mode"]
    assert client.get("/api/owner/logs").status_code == 401
    assert client.post("/api/monitors/demo-monitor-1/check").status_code == 405
    assert client.post("/api/github/sync").status_code == 405
    assert client.get("/api/logs/private-pg-fixture").status_code == 404
    login = client.post("/api/owner/auth/login", headers=browser,
        json={"email":"owner@example.org","password":"Local Hybrid Orchard-Synthetic-8319"})
    assert login.status_code == 200, login.text
    assert client.get("/api/owner/logs").json()["total"] == 1
    assert client.get("/api/logs").json()["total"] == 3
    assert client.get("/api/owner/logs/demo-log-1").status_code == 404
    assert client.post("/api/owner/auth/logout", headers={**browser,
        "X-CSRF-Token":login.json()["csrf_token"]}).status_code == 204
    assert client.get("/api/owner/logs").status_code == 401
"""
    result = run_backend(port, names, code)
    assert result.returncode == 0, result.stderr


def test_hosted_startup_refuses_missing_configuration_and_effective_cross_grants(postgres_hybrid):
    admin, port, names = postgres_hybrid
    demo_db, owner_db, reader, _ = names
    for setting, value in (("DEPLOYMATE_HYBRID_MODE", "false"), ("AUTH_RATE_LIMIT_KEY", ""), ("OWNER_DATABASE_URL", "")):
        result = run_backend(port, names, "import main", **{setting: value})
        assert result.returncode != 0
    with admin.begin() as db:
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {owner_db} TO PUBLIC")
    try:
        result = run_backend(port, names, "import main")
        assert result.returncode != 0 and "must be isolated" in result.stderr
    finally:
        with admin.begin() as db:
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {owner_db} FROM PUBLIC")

    group = demo_db + "_group"
    with admin.begin() as db:
        db.exec_driver_sql(f"CREATE ROLE {group} NOLOGIN")
        db.exec_driver_sql(f"GRANT CONNECT ON DATABASE {owner_db} TO {group}")
        db.exec_driver_sql(f"GRANT {group} TO {reader} WITH INHERIT TRUE, SET TRUE")
    try:
        result = run_backend(port, names, "import main")
        assert result.returncode != 0 and "must be isolated" in result.stderr
        with admin.begin() as db:
            db.exec_driver_sql(f"GRANT {group} TO {reader} WITH INHERIT FALSE, SET TRUE")
        result = run_backend(port, names, "import main")
        assert result.returncode != 0 and "must be isolated" in result.stderr
    finally:
        with admin.begin() as db:
            db.exec_driver_sql(f"REVOKE CONNECT ON DATABASE {owner_db} FROM {group}")
            db.exec_driver_sql(f"DROP ROLE {group}")

