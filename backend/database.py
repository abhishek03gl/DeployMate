
import os
import ssl
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from dotenv import load_dotenv
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker, declarative_base

# Load environment variables from backend/.env
env_path = Path(__file__).resolve().parent / ".env"
load_dotenv(env_path)

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing. Check your backend/.env file.")

verify_database_tls = os.getenv("DATABASE_SSL_VERIFY", "false").lower()
if verify_database_tls not in {"true", "false"}:
    raise ValueError("DATABASE_SSL_VERIFY must be true or false.")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    hide_parameters=True,
    connect_args={"ssl_context": ssl.create_default_context()} if verify_database_tls == "true" else {},
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def require_migrated_schema(target_engine):
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    with target_engine.connect() as connection:
        actual = set(MigrationContext.configure(connection).get_current_heads())
        if not expected or actual != expected:
            raise RuntimeError("Database migration required. Run alembic upgrade head before starting DeployMate.")
        if not set(Base.metadata.tables).issubset(inspect(connection).get_table_names()):
            raise RuntimeError("The database schema is incomplete. Verify the migration before starting DeployMate.")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
