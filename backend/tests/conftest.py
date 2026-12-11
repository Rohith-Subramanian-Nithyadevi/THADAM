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
