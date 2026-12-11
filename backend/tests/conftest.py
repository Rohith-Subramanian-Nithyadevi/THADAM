import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # makes `tools` importable

from tools import scratch_db  # noqa: E402


@pytest.fixture()
def empty_db():
    """A brand-new, empty scratch database (no migrations). Dropped afterwards."""
    name = f"thadam_test_{uuid.uuid4().hex[:8]}"
    scratch_db.create(name)
    try:
        yield name
    finally:
        scratch_db.drop(name)


@pytest.fixture()
def db(empty_db):
    """A scratch database migrated to head."""
    scratch_db.upgrade(empty_db)
    return empty_db


@pytest.fixture()
def app_conn(db):
    with scratch_db.connect("thadam_app", db) as c:
        yield c


@pytest.fixture()
def owner_conn(db):
    with scratch_db.connect("thadam_owner", db) as c:
        yield c


# ---------------------------------------------------------------- F02: API client on a scratch database
@pytest.fixture()
def settings(db):
    from app.config import Settings

    return Settings(postgres_db=db)


@pytest.fixture()
def clock(monkeypatch):
    """Controls the time used for TOTP codes (sessions use the database clock)."""
    import time

    from app import auth

    class Clock:
        t = time.time()

        def __call__(self) -> float:
            return self.t

        def advance(self, seconds: float) -> None:
            self.t += seconds

    c = Clock()
    monkeypatch.setattr(auth, "clock", c)
    return c


@pytest.fixture()
def make_app(settings):
    """Build an app bound to the scratch database. Tests may add routes before making a client."""
    from app.config import get_settings
    from app.main import create_app

    def build():
        application = create_app(None)
        application.dependency_overrides[get_settings] = lambda: settings
        return application

    return build


@pytest.fixture()
def client(make_app):
    from fastapi.testclient import TestClient

    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as c:
        yield c
