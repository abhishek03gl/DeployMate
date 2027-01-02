"""Initialize or recover the single private owner from a trusted operator terminal."""

import argparse
import os
import re
import sys
import warnings
from getpass import GetPassWarning, getpass

from email_validator import EmailNotValidError
from sqlalchemy import inspect, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import models  # noqa: F401
from auth import PASSWORD_HASHER, lock_owner_bootstrap, normalize_email, now_utc, prune_expired_auth, validate_password
from auth_models import AuthSession, User
from auth_models import Base as AuthBase
from database import Base, create_database_engine


def initialize_owner(engine, name, email, password):
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Enter an owner name between 1 and 100 characters.")
    email = normalize_email(email)
    password_hash = PASSWORD_HASHER.hash(validate_password(password))
    with Session(engine) as db, db.begin():
        lock_owner_bootstrap(db)
        connection = db.connection()
        if inspect(connection).get_table_names():
            raise RuntimeError("Initialization requires an empty, dedicated private database.")
        Base.metadata.create_all(connection)
        AuthBase.metadata.create_all(connection)
        db.add(User(id="owner", name=name, email=email, active=True,
                    password_hash=password_hash, created_at=now_utc()))


def recover_owner(engine, password=None):
    password_hash = PASSWORD_HASHER.hash(validate_password(password)) if password is not None else None
    with Session(engine) as db, db.begin():
        owner = db.scalar(select(User).where(User.id == "owner").with_for_update())
        if owner is None:
            raise RuntimeError("No owner account exists.")
        if password_hash is not None:
            owner.password_hash = password_hash
        db.execute(update(AuthSession).where(AuthSession.revoked_at.is_(None)).values(revoked_at=now_utc()))
        prune_expired_auth(db)


def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(prompt)


def operator_engine(neon):
    if neon:
        host = input("Direct AWS Singapore Neon hostname for the approved branch: ").strip()
        if not re.fullmatch(r"ep-[a-z0-9-]+\.ap-southeast-1\.aws\.neon\.tech", host) or "-pooler." in host:
            raise ValueError("Use the direct Neon endpoint.")
        if input("Confirm deploymate_owner is the private database on this branch. Type PRIVATE OWNER: ") != "PRIVATE OWNER":
            raise ValueError("Operator command cancelled.")
        url = URL.create("postgresql+pg8000", username="neondb_owner", password=hidden("Database administrator password: "),
                         host=host, port=5432, database="deploymate_owner")
        return create_database_engine(url, "true")
    url = os.getenv("OWNER_OPERATOR_DATABASE_URL", "")
    engine = create_database_engine(url, os.getenv("DATABASE_SSL_VERIFY", "false"))
    if engine.dialect.name != "sqlite" and engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
        engine.dispose()
        raise ValueError("Use a loopback target, or the explicit --neon option for the private database.")
    return engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["initialize", "reset-password", "revoke-sessions"])
    parser.add_argument("--neon", action="store_true")
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        parser.error("Use a private interactive terminal.")
    engine = None
    try:
        engine = operator_engine(args.neon)
        if args.action == "revoke-sessions":
            recover_owner(engine)
        else:
            password = hidden("Owner password: ")
            if password != hidden("Repeat owner password: "):
                raise ValueError("The passwords did not match.")
            if args.action == "initialize":
                initialize_owner(engine, input("Owner display name: "), input("Owner email: "), password)
            else:
                recover_owner(engine, password)
        print("Owner operation completed.")
        return 0
    except (ValueError, EmailNotValidError, SQLAlchemyError, RuntimeError, EOFError, GetPassWarning, KeyboardInterrupt):
        print("Owner operation failed. Verify the target, permissions and supplied fields.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
