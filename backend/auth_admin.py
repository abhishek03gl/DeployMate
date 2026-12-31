"""Operator-only owner bootstrap and account recovery commands."""

import argparse
import re
import sys
from datetime import timedelta
from getpass import getpass

from sqlalchemy import delete, select, update
from sqlalchemy.exc import SQLAlchemyError

from auth import PASSWORD_HASHER, digest, lock_owner_bootstrap, normalize_email, now_utc, prune_expired_auth, validate_password
from database import SessionLocal, engine, require_migrated_schema
from models import AuthInvitation, AuthSession, DashboardOwner, User


def issue_invitation(db):
    email = normalize_email(input("Owner email: "))
    invitation = getpass("Paste a randomly generated URL-safe invitation code (43–64 characters): ")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43,64}", invitation):
        raise ValueError("Provide a valid, randomly generated invitation code.")

    lock_owner_bootstrap(db)
    if db.get(DashboardOwner, 1):
        raise ValueError("The initial owner already exists.")
    now = now_utc()
    db.execute(delete(AuthInvitation).where(AuthInvitation.consumed_at.is_(None)))
    db.add(AuthInvitation(digest=digest(invitation), email=email, expires_at=now + timedelta(minutes=30)))
    db.commit()
    print("Invitation created. It expires in 30 minutes.")


def update_owner(db, reset_password):
    new_hash = None
    if reset_password:
        password = getpass("New owner password: ")
        if password != getpass("Repeat the new password: "):
            raise ValueError("The passwords did not match.")
        new_hash = PASSWORD_HASHER.hash(validate_password(password))
    user = db.scalar(select(User).join(DashboardOwner).with_for_update(of=User))
    if user is None:
        raise ValueError("No owner account exists.")
    if new_hash:
        user.password_hash = new_hash
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
               .values(revoked_at=now_utc()))
    db.commit()
    print("All owner sessions were revoked.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["issue-invitation", "reset-owner-password", "revoke-owner-sessions", "prune-expired"])
    action = parser.parse_args().action
    if action in {"issue-invitation", "reset-owner-password"} and not (sys.stdin.isatty() and sys.stderr.isatty()):
        parser.error("This command requires an interactive terminal for hidden input.")
    try:
        require_migrated_schema(engine)
        with SessionLocal() as db:
            if action == "issue-invitation":
                issue_invitation(db)
            elif action == "prune-expired":
                prune_expired_auth(db)
                db.commit()
                print("Expired authentication records were removed.")
            else:
                update_owner(db, reset_password=action == "reset-owner-password")
    except (ValueError, SQLAlchemyError, EOFError, RuntimeError):
        print("The command could not complete. Check the input, target database, and migration status.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
