"""Throwaway databases for tests and benchmarks.

The audit log is append-only and can never be cleaned, so tests and the throughput benchmark
never write to the real `thadam` database. They create a scratch database in the same server
(same roles, same settings), migrate it, use it, and drop it.

Needs the superuser password (POSTGRES_PASSWORD) only to create and drop the scratch database.
Only the `tests` container gets it; api and worker never do.
"""

import os
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]
REAL_DB = "thadam"


def conninfo(role: str, dbname: str) -> dict:
    password_env = {
        "postgres": "POSTGRES_PASSWORD",
        "thadam_owner": "THADAM_OWNER_DB_PASSWORD",
        "thadam_app": "THADAM_APP_DB_PASSWORD",
    }[role]
    return {
        "host": os.environ.get("POSTGRES_HOST", "db"),
        "port": int(os.environ.get("POSTGRES_PORT", "5432")),
        "dbname": dbname,
        "user": role,
        "password": os.environ[password_env],
        "connect_timeout": 5,
    }


def connect(role: str, dbname: str, autocommit: bool = True) -> psycopg.Connection:
    return psycopg.connect(**conninfo(role, dbname), autocommit=autocommit)


def create(name: str) -> None:
    """Create an empty database set up exactly like the real one (infra/postgres/init/01-roles.sh)."""
    if name == REAL_DB:
        raise ValueError("refusing to recreate the real database")
    ident = sql.Identifier(name)
    with connect("postgres", "postgres") as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(ident))
        c.execute(sql.SQL("CREATE DATABASE {} OWNER thadam_owner ENCODING 'UTF8' TEMPLATE template0").format(ident))
        c.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(ident))
        c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO thadam_app").format(ident))
    with connect("postgres", name) as c:
        c.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")


def drop(name: str) -> None:
    if name == REAL_DB:
        raise ValueError("refusing to drop the real database")
    with connect("postgres", "postgres") as c:
        c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


def alembic_config(dbname: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["dbname"] = dbname
    return cfg


def head() -> str:
    """The newest migration id (what `alembic upgrade head` brings a database to)."""
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(alembic_config(REAL_DB)).get_current_head()


def upgrade(dbname: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(dbname), revision)


def downgrade(dbname: str, revision: str) -> None:
    command.downgrade(alembic_config(dbname), revision)
