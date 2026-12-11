"""Alembic environment. Migrations always run as the owner role `thadam_owner`, never as the app role.

The database name comes from the Alembic config (tests use scratch databases) or defaults to `thadam`.
"""

import os

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import URL


def database_url() -> URL:
    dbname = context.config.attributes.get("dbname") or os.environ.get("THADAM_DB_NAME", "thadam")
    return URL.create(
        "postgresql+psycopg",
        username="thadam_owner",
        password=os.environ["THADAM_OWNER_DB_PASSWORD"],
        host=os.environ.get("POSTGRES_HOST", "db"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=dbname,
    )


def run_migrations_online() -> None:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        # Each migration in its own transaction: a failing migration leaves the earlier ones applied.
        context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not used in THADAM; run against the database.")
run_migrations_online()
