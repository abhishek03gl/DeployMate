"""Pytest configuration for isolated backend tests."""

import os
import secrets

import pytest


# Individual PostgreSQL tests create a disposable database using their dedicated DSN.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["GITHUB_TOKEN"] = ""
os.environ["MONITOR_ALLOWED_HOSTS"] = ""
os.environ["DATABASE_SSL_VERIFY"] = "false"


@pytest.fixture(autouse=True)
def auth_environment(monkeypatch):
    monkeypatch.setenv("AUTH_APP_ORIGIN", "https://testserver")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_RATE_LIMIT_KEY", secrets.token_urlsafe(32))
