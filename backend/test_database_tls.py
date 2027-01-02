import os
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import InterfaceError

import database


def test_verified_neon_url_and_pool_options(monkeypatch):
    context = ssl.create_default_context()

    def capture_engine(url, **options):
        return url, options

    monkeypatch.setattr(database, "create_engine", capture_engine)
    monkeypatch.setattr(database.ssl, "create_default_context", lambda: context)
    url, options = database.create_database_engine(
        "postgresql://example@ep-example.neon.tech/neondb"
        "?sslmode=require&application_name=deploymate",
        "TrUe",
    )
    assert url.drivername == "postgresql+pg8000"
    assert dict(url.query) == {"application_name": "deploymate"}
    assert options["connect_args"]["ssl_context"] is context
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert options["pool_pre_ping"]
    assert options["pool_size"] == 5
    assert options["max_overflow"] == 2
    assert options["pool_timeout"] == 15


@pytest.mark.parametrize(
    ("url", "setting", "error"),
    [
        ("sqlite://", "yes", "true or false"),
        ("malformed-url", "true", "not a valid SQLAlchemy database URL"),
        ("sqlite://", "true", "requires a pg8000"),
        ("postgresql+psycopg://host/db", "true", "requires a pg8000"),
        ("postgresql+pg8000:///db", "true", "with a hostname"),
        ("postgresql+pg8000://host/db?sslmode=disable", "true", "sslmode"),
        ("postgresql+pg8000://host/db?sslmode=require&sslmode=disable", "true", "sslmode"),
        ("postgresql+pg8000://host/db?ssl_context=false", "true", "Unsupported"),
        ("postgresql+pg8000://host/db?channel_binding=require", "true", "Unsupported"),
    ],
)
def test_invalid_tls_configuration(url, setting, error):
    with pytest.raises(ValueError, match=error):
        database.create_database_engine(url, setting)


def test_existing_sqlite_configuration():
    engine = database.create_database_engine("sqlite://")
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT 1")) == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize("host", ["localhost", "render-internal"])
def test_existing_pg8000_configuration(monkeypatch, host):
    def capture_engine(url, **options):
        return url, options

    monkeypatch.setattr(database, "create_engine", capture_engine)
    url, options = database.create_database_engine(
        f"postgresql+pg8000://example@{host}/deploymate_db"
    )
    assert url.host == host
    assert url.drivername == "postgresql+pg8000"
    assert "connect_args" not in options


def test_verified_connection_rejects_server_without_tls():
    def refuse_tls(listener):
        with listener.accept()[0] as client:
            client.settimeout(3)
            with client.makefile("rb") as stream:
                assert stream.read(8) == bytes.fromhex("0000000804d2162f")
                client.sendall(b"N")
                assert stream.read(1) == b""  # No plaintext PostgreSQL startup.

    with socket.create_server(("127.0.0.1", 0)) as listener, ThreadPoolExecutor() as executor:
        listener.settimeout(3)
        refusal = executor.submit(refuse_tls, listener)
        url = URL.create(
            "postgresql+pg8000", username="example", host="127.0.0.1",
            port=listener.getsockname()[1], database="example",
        )
        engine = database.create_database_engine(url, "true")
        try:
            with pytest.raises(InterfaceError, match="refuses SSL"):
                engine.connect()
            refusal.result(timeout=3)
        finally:
            engine.dispose()


@pytest.fixture
def local_tls_postgres(monkeypatch):
    port = os.getenv("DEPLOYMATE_TEST_PG18_PORT")
    ca_file = os.getenv("DEPLOYMATE_TEST_PG18_CA")
    if not port or not ca_file:
        pytest.skip("Requires a disposable loopback PostgreSQL 18 with a localhost test certificate.")
    monkeypatch.setenv("SSL_CERT_FILE", str(Path(ca_file).resolve(strict=True)))
    return URL.create(
        "postgresql+pg8000", username="deploymate_test",
        host="localhost", port=int(port), database="postgres",
    )


def test_postgres18_verified_tls(local_tls_postgres):
    engine = database.create_database_engine(local_tls_postgres, "true")
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("SHOW server_version_num")).startswith("18")
            assert connection.scalar(
                text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
            ) is True
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("host", "expected"),
    [("localhost", "certificate verify failed"), ("127.0.0.1", "IP address mismatch")],
)
def test_postgres18_rejects_bad_certificate(local_tls_postgres, monkeypatch, host, expected):
    if host == "localhost":
        monkeypatch.delenv("SSL_CERT_FILE")
    engine = database.create_database_engine(local_tls_postgres.set(host=host), "true")
    try:
        with pytest.raises(ssl.SSLCertVerificationError, match=expected):
            engine.connect()
    finally:
        engine.dispose()
