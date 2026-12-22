"""Database connections for API requests.

One connection per request, as the limited role `thadam_app`. Writes are committed only where an
endpoint calls conn.commit(); anything left uncommitted when the request ends is rolled back.
"""

from collections.abc import Iterator

import psycopg
from fastapi import Depends

from app.config import Settings, get_settings


def connect(settings: Settings, application_name: str = "thadam-api") -> psycopg.Connection:
    info = settings.postgres_conninfo()
    info["application_name"] = application_name
    return psycopg.connect(**info)


def hide_lab_data(conn: psycopg.Connection, start_mode: str) -> None:
    """Outside Lab mode this connection does not see lab data (row-level security, migration 0028, DECISIONS C61). Commits, so a
    later rollback cannot bring the lab data back."""
    conn.execute("SELECT set_config('thadam.hide_lab', CASE WHEN coalesce((SELECT mode FROM app.network_switch "
                 "ORDER BY id DESC LIMIT 1), %s) = 'lab' THEN 'off' ELSE 'on' END, false)", (start_mode,))
    conn.commit()


def get_db(settings: Settings = Depends(get_settings)) -> Iterator[psycopg.Connection]:
    conn = connect(settings)
    try:
        hide_lab_data(conn, settings.network_mode)
        yield conn
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()
