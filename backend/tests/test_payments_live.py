"""F17 acceptance, live: the capture service visits every SYNTHETIC lab payment page, the analysis reads the saved files,
payment links get one visit of their landing page, and the rules raise the right flags. scripts/test.ps1 starts the lab."""

import os
import sys
import time
from pathlib import Path

import pytest

from app import capture, payflow, score
from app.blobstore import BlobStore
from tests.test_intake import q
from tools import scratch_db

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import catalog  # noqa: E402

pytestmark = pytest.mark.lab

# site -> (modes that must be found, rules that must be TRUE)
EXPECT = {
    "pay-bank.test": ({"bank_transfer", "imps_neft_rtgs"}, {"P02", "P03", "P16"}),
    "pay-qr.test": ({"upi", "upi_qr", "qr"}, {"P03", "P16"}),
    "pay-qr-noname.test": ({"upi_qr", "qr"}, {"P13", "P16"}),
    "pay-picture.test": (set(), {"P16"}),
    "pay-okay.test": ({"card", "net_banking", "wallet", "gateway"}, set()),
    "pay-unknown.test": ({"card", "gateway"}, {"P07", "P09"}),
    "pay-shadow.test": ({"gateway"}, {"P08"}),
    "pay-crypto.test": ({"crypto"}, {"P01", "P11", "P16"}),
    "pay-gift.test": ({"gift_card"}, {"P01", "P11", "P12", "P14"}),
    "pay-link.test": ({"payment_link"}, {"P06"}),
    "pay-abroad.test": ({"international", "other"}, set()),
}


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    from app.config import Settings

    name = f"thadam_test_pay_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        settings = Settings(postgres_db=name, network_mode="lab", capture_host_gap_seconds=0, capture_max_in_flight=4,
                            capture_result_seconds=150, blob_root=str(tmp_path_factory.mktemp("blobs")))
        bus = capture.RedisBus(settings)
        bus.r.ping()
        with capture.connect(settings, "test") as conn:
            pid = capture._persona(conn)[0]
            for host in EXPECT:
                url = f"https://{host}/"
                ind = payflow._indicator(conn, "url", url, True)
                capture._create_job(conn, settings, ind, url, pid, "analyst_request", f"pay:{ind}")
            conn.commit()
        store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
        deadline = time.monotonic() + 420
        while time.monotonic() < deadline:
            capture.tick(settings, bus, store)
            payflow.tick(settings)
            if q(name, "SELECT (SELECT count(*) FROM app.capture_job WHERE state IN ('queued', 'leased')) + (SELECT count(*) "
                       "FROM app.capture c WHERE c.outcome = 'success' AND NOT EXISTS (SELECT 1 FROM app.payment_scan s "
                       "WHERE s.capture_id = c.id))")[0][0] == 0:
                break
            time.sleep(1)
        while score.tick(settings, store).get("done"):
            pass
        yield {"db": name, "settings": settings}
    finally:
        scratch_db.drop(name)


def facts(live, host):
    with score.connect(live["settings"], "test") as conn:
        ind = conn.execute("SELECT id FROM app.indicator WHERE value_norm = %s", (f"https://{host}/",)).fetchone()[0]
        return payflow.facts(conn, ind)


@pytest.mark.parametrize("host", EXPECT)
def test_each_payment_pattern_is_found_with_evidence(live, host):
    want_modes, want_flags = EXPECT[host]
    pay = facts(live, host)
    assert pay is not None, q(live["db"], "SELECT j.target_url, c.outcome::text, c.outcome_detail FROM app.capture c JOIN "
                                          "app.capture_job j ON j.id = c.job_id")
    assert want_modes <= set(pay["modes"]), pay["modes"]
    rows = q(live["db"], "SELECT f.rule_code, f.result, f.reason_en, f.evidence::text FROM app.flag_result f WHERE "
                         "f.score_run_id = (SELECT max(r.id) FROM app.score_run r JOIN app.indicator i ON i.id = "
                         "r.indicator_id WHERE i.value_norm = %s)", f"https://{host}/")
    true = {r[0] for r in rows if r[1] is True}
    assert want_flags <= true, {r[0]: r[2] for r in rows if r[0] in want_flags}
    for r in rows:
        if r[0] in want_flags:
            assert r[3] not in ("[]", "null"), r


def test_qr_gives_the_upi_fields_and_ocr_a_confidence(live):
    f = next(f for f in facts(live, "pay-qr.test")["findings"] if f["mode"] == "upi_qr")
    assert f["qr_fields"]["pa"] == "temple.gifts@labupi" and f["qr_fields"]["am"] == "499.00"
    pic = facts(live, "pay-picture.test")
    ocr = [f for f in pic["findings"] if f["extractor"] == "ocr"]
    assert pic["ocr_ran"] and ocr and all(0.6 <= float(f["confidence"]) <= 1 for f in ocr)


def test_the_payment_link_is_followed_to_its_landing_page_only(live):
    link, = facts(live, "pay-link.test")["links"]
    assert link["landed_host"] == "quick-collect.test" and link["outcome"] == "success"
    jobs = q(live["db"], "SELECT target_url, reason FROM app.capture_job WHERE reason = 'payment_link'")
    assert jobs == [("https://go.hoplink-lab.test/p", "payment_link")]


def test_nothing_was_submitted(live):
    """The visits are GET only: the unknown gateway's form action was never called."""
    urls = {u for (u,) in q(live["db"], "SELECT h.url FROM app.capture_hop h")}
    assert not any("fastpay-lab.test/charge" in u for u in urls)
    assert catalog.HOSTS["secure.fastpay-lab.test"].kind == "gateway"
