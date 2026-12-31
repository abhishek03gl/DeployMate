"""Start an isolated backend for the browser suite."""

import os
from pathlib import Path
import secrets
import sys
import tempfile
from datetime import timedelta

backend = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(backend))


def main():
    with tempfile.TemporaryDirectory(prefix="deploymate-browser-") as directory:
        database = (Path(directory) / "browser.sqlite").as_posix()
        os.environ.update(DATABASE_URL=f"sqlite:///{database}", AUTH_APP_ORIGIN="http://localhost:4177",
                          AUTH_COOKIE_SECURE="true", AUTH_RATE_LIMIT_KEY=secrets.token_urlsafe(32))
        os.environ["GITHUB_TOKEN"] = ""
        os.environ["MONITOR_ALLOWED_HOSTS"] = ""
        os.environ["DATABASE_SSL_VERIFY"] = "false"

        import uvicorn
        from alembic import command
        from alembic.config import Config
        from auth import digest, now_utc
        from database import SessionLocal
        from models import AuthInvitation

        command.upgrade(Config(str(backend / "alembic.ini")), "head")
        with SessionLocal.begin() as db:
            db.add(AuthInvitation(email="owner@example.org", digest=digest(os.environ.pop("DEPLOYMATE_E2E_INVITE")),
                                  expires_at=now_utc() + timedelta(minutes=30)))
        uvicorn.run("main:app", host="127.0.0.1", port=8177, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
