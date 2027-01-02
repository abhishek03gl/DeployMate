"""Fictional portfolio fixtures and explicit database initialization."""

import argparse
import os
import re
import sys
import warnings
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

import models
from database import Base, create_configured_engine, create_database_engine

STARTED = datetime(2026, 6, 12, 15, tzinfo=timezone.utc)
FINISHED = datetime(2026, 6, 12, 15, 3, tzinfo=timezone.utc)
SAMPLES = {
    models.Deployment: [
        dict(id="demo-deploy-1", project_name="Moonlit Orchard", environment="Production",
             version="v2.4.0", status="Success", created_at=STARTED,
             started_at=STARTED, completed_at=FINISHED),
        dict(id="demo-deploy-2", project_name="Paper Kite", environment="Staging",
             version="v1.8.2", status="Failed", created_at=STARTED,
             started_at=STARTED, completed_at=FINISHED),
        dict(id="demo-deploy-3", project_name="Cedar Observatory", environment="Development",
             version="v0.9.0", status="Queued", created_at=FINISHED),
    ],
    models.DeploymentAnalysis: [
        dict(id="demo-analysis-1", deployment_id="demo-deploy-2",
             failure_reason="A simulated test fixture returned an unexpected value.",
             root_cause="The fictional search fixture used an outdated sample.",
             severity="HIGH", recommendation="Update the sample and rerun the test suite.",
             analysis_type="Rule-Based", created_at=FINISHED),
    ],
    models.Monitor: [
        dict(id="demo-monitor-1", name="Moonlit Orchard", url="https://orchard.example.invalid/health",
             status="Online", response_time_ms=132, status_code=200, last_checked=FINISHED,
             history=[dict(status="Online", response_time_ms=132, status_code=200,
                           checked_at=FINISHED.isoformat(), error=None)]),
        dict(id="demo-monitor-2", name="Paper Kite", url="https://kite.example.invalid/health",
             status="Offline", response_time_ms=287, status_code=503, last_checked=FINISHED,
             history=[dict(status="Offline", response_time_ms=287, status_code=503,
                           checked_at=FINISHED.isoformat(), error="Simulated maintenance")]),
    ],
    models.Log: [
        dict(id="demo-log-1", application="Moonlit Orchard", level="INFO",
             message="Sample release completed successfully.", timestamp=STARTED),
        dict(id="demo-log-2", application="Paper Kite", level="WARNING",
             message="Fictional staging check returned a maintenance response.", timestamp=FINISHED),
        dict(id="demo-log-3", application="Paper Kite", level="ERROR",
             message="Simulated search fixture validation failed.", timestamp=FINISHED),
    ],
    models.Alert: [
        dict(id="demo-alert-1", title="Sample staging service offline",
             message="Paper Kite is in a simulated maintenance window.", severity="CRITICAL",
             source="Monitor", source_id="demo-monitor-2", status="Active", created_at=FINISHED),
    ],
    models.GitHubWorkflowRun: [
        dict(id="demo-run-1", name="Sample Build and Test", run_number=42,
             head_branch="sample-release", event="push", status="completed",
             conclusion="success", created_at=STARTED, updated_at=FINISHED,
             run_started_at=STARTED, fetched_at=FINISHED),
        dict(id="demo-run-2", name="Sample Staging Checks", run_number=43,
             head_branch="sample-staging", event="push", status="completed",
             conclusion="failure", created_at=STARTED, updated_at=FINISHED,
             run_started_at=STARTED, fetched_at=FINISHED),
    ],
}


def _normal(value):
    # SQLite omits the offset on round-trip. The generated timestamps are UTC.
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _fixture_state(session):
    """Return whether all tables are empty and whether all data matches."""
    empty = True
    matches = True
    for model, records in SAMPLES.items():
        columns = model.__table__.columns.keys()
        expected = {
            record["id"]: {key: record.get(key) for key in columns} for record in records
        }
        actual = {
            row.id: {key: _normal(getattr(row, key)) for key in columns}
            for row in session.scalars(select(model))
        }
        empty &= not actual
        matches &= actual == expected
    return empty, matches


def require_demo_fixture(session):
    if set(inspect(session.connection()).get_table_names()) != set(Base.metadata.tables):
        raise RuntimeError("Demo mode requires the dedicated database initialized with demo_data.")
    if not _fixture_state(session)[1]:
        raise RuntimeError("Demo mode requires the untouched fictional demo fixture.")


def initialize_demo(engine):
    """Seed an empty database; preserve an exact seed and refuse other contents."""
    with Session(engine) as session, session.begin():
        connection = session.connection()
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(81246401)"))
        existing = set(inspect(connection).get_table_names())
        if not existing:
            Base.metadata.create_all(connection)
        elif existing != set(Base.metadata.tables):
            raise RuntimeError("Refusing to initialize a database with unrelated or partial tables.")
        empty, matches = _fixture_state(session)
        if matches:
            return False
        if not empty:
            raise RuntimeError("Refusing to initialize a database containing existing records.")
        for model, records in SAMPLES.items():
            session.add_all(model(**record) for record in records)
            session.flush()
        return True


def _prompt_neon_engine():
    if not sys.stdin.isatty():
        raise RuntimeError("A private interactive terminal is required.")
    host = input("Direct AWS Singapore Neon hostname for the production branch: ").strip()
    if not re.fullmatch(r"ep-[a-z0-9-]+\.ap-southeast-1\.aws\.neon\.tech", host) or "-pooler." in host:
        raise RuntimeError("Expected a direct Neon AWS Singapore hostname.")
    if input("Verify the branch in Neon Console, then type INITIALIZE SYNTHETIC: ") != "INITIALIZE SYNTHETIC":
        raise RuntimeError("Initialization cancelled.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        password = getpass("Neon administrator password: ")
    if not password:
        raise RuntimeError("Password required.")
    url = URL.create("postgresql+pg8000", username="neondb_owner", password=password,
                     host=host, port=5432, database="neondb")
    return create_database_engine(url, "true")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--neon", action="store_true", help="Prompt privately for the Neon administrator credentials.")
    args = parser.parse_args()
    engine = _prompt_neon_engine() if args.neon else create_configured_engine()
    try:
        if not args.neon and engine.dialect.name != "sqlite":
            if engine.dialect.name != "postgresql" or engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
                raise RuntimeError("Use a local database, or the explicit --neon option for the demo target.")
            if os.getenv("DATABASE_SSL_VERIFY", "false").lower() != "true":
                raise RuntimeError("PostgreSQL demo initialization requires verified TLS.")
        if engine.dialect.name == "postgresql":
            with engine.connect() as connection:
                version = int(connection.scalar(text("SHOW server_version_num")))
                if version // 10000 != 18:
                    raise RuntimeError("The demo initializer requires PostgreSQL major version 18.")
        print("Fictional demo records initialized." if initialize_demo(engine) else "Fictional demo records already match.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        message = str(error) if type(error) is RuntimeError else type(error).__name__
        raise SystemExit(f"Demo initialization stopped: {message}") from None

