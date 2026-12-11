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


def get_db(settings: Settings = Depends(get_settings)) -> Iterator[psycopg.Connection]:
    conn = connect(settings)
    try:
        yield conn
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()
