"""F19 acceptance, live: the capture service visits the ten SYNTHETIC scam sites, the analysis reads the saved files, and the
content rules raise the flags with the words they read. scripts/test.ps1 starts the lab."""

import os
import time

import pytest

from app import capture, contentflow, payflow, riskprofile, score
from app.blobstore import BlobStore
from tests.test_intake import q
from tools import scratch_db

pytestmark = pytest.mark.lab

# site -> content rules that must be TRUE. C10 is not here: it also needs the registration date (F10 lookups, not run here).
EXPECT = {
    "quickprofit-trade.test": {"C03"}, "instaloan-cash.test": {"C01", "C03"}, "gov-scheme-subsidy.test": {"C02", "C04", "C05"},
    "echallan-settle.test": {"C02", "C04"}, "green-garden-tips.test": {"C03"}, "daily-notes-blog.test": {"C03", "X01"},
    "festival-deals-shop.test": {"C03"}, "kyc-update-labbank.test": {"C02", "C04", "C05", "C07", "C08"},
    "task-earn-daily.test": {"C03"}, "refund-helpdesk.test": {"C06"},
}


ONLY_FOR_PHONES = "green-garden-tips.test"  # a cloaked page: a desktop visitor sees a harmless garden page


def visit_lab(settings, name, hosts, *ticks, seconds=420):
    """Visit https://<host>/ for every host with the real capture service, then run the analyses until nothing is left."""
    bus = capture.RedisBus(settings)
    bus.r.ping()
    with capture.connect(settings, "test") as conn:
        pid = capture._persona(conn)[0]
        phone = conn.execute("SELECT id FROM cfg.persona WHERE name = 'android_in'").fetchone()[0]
        for host in hosts:
            ind = payflow._indicator(conn, "url", f"https://{host}/", True)
            capture._create_job(conn, settings, ind, f"https://{host}/", phone if host == ONLY_FOR_PHONES else pid, "analyst_request", f"live:{ind}")
        conn.commit()
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        capture.tick(settings, bus, store)
        for tick in ticks:
            tick(settings)
        if q(name, "SELECT (SELECT count(*) FROM app.capture_job WHERE state IN ('queued', 'leased')) + (SELECT count(*) FROM app.capture c "
                   "WHERE c.outcome = 'success' AND (NOT EXISTS (SELECT 1 FROM app.payment_scan s WHERE s.capture_id = c.id) OR NOT EXISTS "
                   "(SELECT 1 FROM app.content_scan s WHERE s.capture_id = c.id)))")[0][0] == 0:
            return store
        time.sleep(1)
    raise AssertionError("the lab visits did not finish in time")


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    from app.config import Settings

    name = f"thadam_test_content_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        settings = Settings(postgres_db=name, network_mode="lab", capture_host_gap_seconds=0, capture_max_in_flight=4,
                            capture_result_seconds=150, blob_root=str(tmp_path_factory.mktemp("blobs")))
        store = visit_lab(settings, name, EXPECT, payflow.tick, contentflow.tick)
        while score.tick(settings, store).get("done"):
            pass
        yield {"db": name, "settings": settings}
    finally:
        scratch_db.drop(name)


@pytest.mark.parametrize("host", EXPECT)
def test_each_scam_site_raises_its_content_flags(live, host):
    rows = {r[0]: r[1:] for r in q(live["db"], "SELECT f.rule_code, f.result, f.reason_en, f.evidence::text FROM app.flag_result f WHERE "
            "f.score_run_id = (SELECT max(r.id) FROM app.score_run r JOIN app.indicator i ON i.id = r.indicator_id WHERE i.value_norm = %s)",
            f"https://{host}/")}
    assert rows, q(live["db"], "SELECT c.input_url, c.outcome::text, c.outcome_detail FROM app.capture c")
    assert EXPECT[host] <= {c for c, r in rows.items() if r[0] is True}, {c: rows[c][1] for c in EXPECT[host]}
    assert all(rows[c][2] not in ("[]", "null") for c in EXPECT[host])


def test_the_37_parameters_are_answered_for_a_live_site(live):
    with score.connect(live["settings"], "test") as conn:
        ind = conn.execute("SELECT id FROM app.indicator WHERE value_norm = 'https://kyc-update-labbank.test/'").fetchone()[0]
        got = riskprofile.view(conn, ind)
    assert sum(got["counts"].values()) == 37 and got["counts"]["found"] >= 4


def test_nothing_was_submitted(live):
    assert not q(live["db"], "SELECT 1 FROM app.capture_hop WHERE url LIKE '%%register%%' OR url LIKE '%%submit%%'")
