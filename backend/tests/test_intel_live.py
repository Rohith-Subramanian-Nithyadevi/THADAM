"""F16 acceptance, live: the blacklist feed is fetched from the SYNTHETIC lab through the egress-proxy."""

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import intel
from app.blobstore import BlobStore
from app.config import Settings
from tests.test_enrich_live import _domains
from tests.test_intake import q
from tools import scratch_db

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import catalog  # noqa: E402

pytestmark = pytest.mark.lab
LISTED = [v for v, _, _ in catalog.BLACKLIST if "/" not in v]


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    name = f"thadam_test_int_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        settings = Settings(postgres_db=name, network_mode="lab", blob_root=str(tmp_path_factory.mktemp("blobs")))
        _domains(name, [h.name for h in catalog.SCAM_SITES])
        yield settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes), name
    finally:
        scratch_db.drop(name)


def test_the_lab_feed_gives_every_state_it_should(live):
    settings, store, db = live
    out = intel.tick(settings, store)
    assert out["refreshed"] == 1, q(db, "SELECT status::text, detail FROM app.intel_source_refresh")
    got = dict(q(db, "SELECT i.value_norm, c.state::text FROM app.intel_check c JOIN app.indicator i ON i.id = c.indicator_id"))
    assert {k for k, v in got.items() if v == "confirmed_blacklisted"} == {h.name for h in catalog.SCAM_SITES} & set(LISTED)
    assert got["instaloan-cash.test"] == got["gov-scheme-subsidy.test"] == "suspected"
    assert got["green-garden-tips.test"] == "not_found"
    status, entries = q(db, "SELECT status::text, entry_count FROM app.intel_source_refresh")[0]
    assert (status, entries) == ("ok", len(catalog.BLACKLIST))


def test_a_day_later_without_a_new_copy_the_answer_is_unknown(live):
    settings, _, db = live
    ind = q(db, "SELECT id FROM app.indicator WHERE value_norm = 'green-garden-tips.test'")[0][0]
    with scratch_db.connect("thadam_app", db) as c:
        v = intel.view(c, settings, ind, datetime.now(timezone.utc) + timedelta(hours=25))
    assert (v["state"], v["blacklist_status"]) == ("unknown", "Unknown")


def test_the_proxy_refuses_a_feed_outside_the_lab(live):
    settings, _, _ = live
    status, why, raw = intel.fetch(settings, "http://example.com/feed.csv", 1)
    assert status in ("refused", "error") and raw is None, (status, why)
