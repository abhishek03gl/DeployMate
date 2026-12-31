from alembic import context
from sqlalchemy import func, select

from database import Base, engine
import models  # noqa: F401


def run_migrations(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        if connection.dialect.name == "postgresql":
            connection.execute(select(func.pg_advisory_xact_lock(14002)))
        context.run_migrations()


if context.is_offline_mode():
    raise RuntimeError("DeployMate migrations require a connection for legacy schema verification.")

provided = context.config.attributes.get("connection")
if provided is not None:
    run_migrations(provided)
else:
    with engine.connect() as connection:
        run_migrations(connection)
