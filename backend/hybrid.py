"""Hybrid database fencing and the separately authenticated owner ASGI app."""

from os import getenv

from fastapi import APIRouter, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from auth import AuthBodyLimit, get_owner_db, require_auth_configuration, require_owner
from auth import router as auth_router
from auth_models import Base as AuthBase
from database import Base, create_database_engine


def flag(name):
    value = getenv(name, "false").lower()
    if value not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false.")
    return value == "true"


def require_isolation(engine, other_database):
    """Check live PostgreSQL privileges, including PUBLIC, inherited and SET roles."""
    try:
        with engine.connect() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            database, role, peer_exists, peer_connect, elevated = db.execute(text("""
                SELECT current_database(), current_user,
                       EXISTS (SELECT FROM pg_database WHERE datname = :peer),
                       has_database_privilege(current_user,
                           (SELECT oid FROM pg_database WHERE datname = :peer), 'CONNECT'),
                       EXISTS (
                           SELECT FROM pg_roles
                           WHERE (rolname = current_user AND
                                  (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls))
                              OR (rolname <> current_user AND
                                  (pg_has_role(oid, 'USAGE') OR pg_has_role(oid, 'SET')))
                       ) OR has_database_privilege(current_database(), 'CREATE,TEMP')
                         OR has_schema_privilege('public', 'CREATE')
                         OR EXISTS (
                             SELECT FROM pg_tables
                             WHERE schemaname = 'public' AND tableowner = current_user
                         )
            """), {"peer": other_database}).one()
    except SQLAlchemyError:
        raise RuntimeError("Could not verify the database isolation settings.") from None
    if (database != engine.url.database or role != engine.url.username
            or not peer_exists or peer_connect is not False or elevated):
        raise RuntimeError("Runtime database roles must be isolated and have no ownership, elevated grants, or role memberships.")


def configure_owner_engine(demo_engine):
    require_auth_configuration()
    owner_url = getenv("OWNER_DATABASE_URL")
    if not owner_url or not flag("DATABASE_SSL_VERIFY"):
        raise RuntimeError("Hybrid mode requires two PostgreSQL URLs and verified TLS.")
    owner = create_database_engine(owner_url, "true")
    demo = demo_engine.url
    private = owner.url
    if (demo.drivername != "postgresql+pg8000" or not demo.host or not private.host
            or demo.host.lower() != private.host.lower()
            or (demo.port or 5432) != (private.port or 5432)
            or not demo.database or not private.database or demo.database == private.database
            or not demo.username or not private.username or demo.username == private.username
            or "-pooler." in demo.host.lower()):
        raise RuntimeError("Hybrid mode requires distinct databases and roles on the same direct PostgreSQL endpoint.")
    require_isolation(demo_engine, private.database)
    require_isolation(owner, demo.database)
    try:
        with owner.connect() as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            if set(inspect(db).get_table_names(schema="public")) != set(Base.metadata.tables) | set(AuthBase.metadata.tables):
                raise RuntimeError("Initialize the private owner database before starting hybrid mode.")
            if db.scalar(text("SELECT count(*) FROM public.users WHERE id = 'owner' AND active")) != 1:
                raise RuntimeError("Bootstrap the owner account before starting hybrid mode.")
    except SQLAlchemyError:
        raise RuntimeError("Could not verify the private owner database.") from None
    return owner


async def validation_error(_request, _error):
    return JSONResponse({"detail": "Check the submitted fields."}, status_code=422)


class SafeResponses:
    """Keep credentials and request data out of generated errors and caches."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False
        cache_headers = {b"cache-control", b"cdn-cache-control", b"vercel-cdn-cache-control"}

        async def respond(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                message["headers"] = [(key, value) for key, value in message.get("headers", [])
                                      if key.lower() not in cache_headers]
                message["headers"].extend((key, b"no-store") for key in sorted(cache_headers))
            await send(message)

        try:
            await self.app(scope, receive, respond)
        except Exception:
            # The app only serves buffered JSON; do not log exceptions that can
            # carry input, SQL, or endpoint metadata.
            if not started:
                await JSONResponse({"detail": "Request could not be completed."}, status_code=500)(scope, receive, respond)


def create_owner_app(engine, workspace, workspace_db):
    owner = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    owner.state.owner_sessions = sessionmaker(bind=engine, autoflush=False)
    # Only this sub-application can substitute the workspace database dependency.
    owner.dependency_overrides[workspace_db] = get_owner_db
    owner.add_middleware(AuthBodyLimit)
    owner.add_middleware(SafeResponses)
    owner.add_exception_handler(RequestValidationError, validation_error)
    owner.include_router(auth_router)
    protected = APIRouter(dependencies=[Depends(require_owner)])
    protected.include_router(workspace)

    @protected.get("/health")
    def owner_health():
        return {"status": "healthy", "demo_mode": False, "refresh_on_demand": True}

    owner.include_router(protected)
    return owner
