
import os
import ssl
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import declarative_base

# Load environment variables from backend/.env
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(env_path)

def create_database_engine(database_url, verify_tls="false"):
    verify_tls = verify_tls.lower()
    if verify_tls not in {"true", "false"}:
        raise ValueError("DATABASE_SSL_VERIFY must be true or false.")

    try:
        url = make_url(database_url)
    except (ArgumentError, ValueError):
        raise ValueError("DATABASE_URL is not a valid SQLAlchemy database URL.") from None
    options = {"pool_pre_ping": True, "hide_parameters": True}
    if url.get_backend_name() in {"postgres", "postgresql"}:
        options.update(pool_size=5, max_overflow=2, pool_timeout=15)

    if verify_tls == "true":
        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+pg8000")
        if url.drivername != "postgresql+pg8000" or not url.host:
            raise ValueError("Verified database TLS requires a pg8000 PostgreSQL URL with a hostname.")
        if url.query.get("sslmode", "verify-full") not in ("require", "verify-full"):
            raise ValueError("Verified database TLS permits only sslmode=require or verify-full.")
        if url.query.keys() - {"sslmode", "application_name"}:
            raise ValueError(
                "Unsupported verified pg8000 URL options. Remove libpq options such as "
                "channel_binding and use the system CA trust store."
            )
        url = url.difference_update_query(["sslmode"])
        options["connect_args"] = {"ssl_context": ssl.create_default_context()}

    return create_engine(url, **options)


def create_configured_engine():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL is missing. Check your backend/.env file.")
    return create_database_engine(database_url, os.getenv("DATABASE_SSL_VERIFY", "false"))


Base = declarative_base()
