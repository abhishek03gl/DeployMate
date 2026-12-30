"""Pytest configuration for isolated backend tests."""

import os


# The application creates its SQLAlchemy engine while importing ``main``.
# Keep test collection independent of a developer's production database URL.
os.environ.setdefault("DATABASE_URL", "sqlite://")
