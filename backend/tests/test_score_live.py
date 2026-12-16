"""F11 acceptance, live: score the SYNTHETIC lab websites after real lookups (F10) and one real capture (F09), through
the egress-proxy. scripts/test.ps1 starts the lab and the egress-proxy in lab mode.

The lookups and the capture queue the scores themselves (no batch here), every stored run must replay exactly from
its input file, and the facts the lab is built with must show up as the expected rule outcomes.
"""

import os
import time
from datetime import date

import pytest

from app import capture, enrich, score
from app.blobstore import BlobStore
from tests.test_enrich_live import NO_SUCH, SERVING, TLS_HOST, CDN_HOST, _domains, _settings
from tests.test_intake import q
from tools import scratch_db
from labkit import catalog  # noqa: E402 (path set by test_enrich_live)

pytestmark = pytest.mark.lab


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    name = f"thadam_test_score_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        settings = _settings(name, tmp_path_factory.mktemp("blobs"))
        settings.score_batch_size = 100
        store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
        _domains(name, SERVING + [NO_SUCH])
        with capture.connect(settings, "test") as conn:
            d = conn.execute("SELECT id FROM app.indicator WHERE value_norm = %s", (TLS_HOST,)).fetchone()[0]
            capture._create_job(conn, settings, d, f"https://{TLS_HOST}/", capture._persona(conn)[0],
                                "analyst_request", "live-score-tls")
            for i, in conn.execute("SELECT id FROM app.indicator ORDER BY id").fetchall():
                enrich.create_job(conn, i, "first_seen", f"live-score:{i}")
            conn.commit()
        enrich.tick(settings, store, lambda job_id: enrich.Lookups(settings, job_id))
        bus = capture.RedisBus(settings)
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            capture.tick(settings, bus, store)
            if not q(name, "SELECT 1 FROM app.capture_job WHERE state IN ('queued', 'leased')"):
                break
            time.sleep(1)
        queued = q(name, "SELECT count(*) FROM app.score_job WHERE state = 'queued'")[0][0]
        started = time.monotonic()
        counts = score.tick(settings, store)
        took = time.monotonic() - started
        yield {"db": name, "settings": settings, "store": store, "counts": counts, "took": took, "queued": queued}
    finally:
        scratch_db.drop(name)


def flags(db, value):
    run = q(db, "SELECT r.id FROM app.score_run r JOIN app.indicator i ON i.id = r.indicator_id "
                "WHERE i.value_norm = %s ORDER BY r.id DESC LIMIT 1", value)[0][0]
    return {r[0]: r[1:] for r in q(db, "SELECT rule_code, result, reason_en FROM app.flag_result "
                                       "WHERE score_run_id = %s", run)}


def test_lookups_and_the_capture_queued_one_score_per_website(live):
    assert live["queued"] == len(SERVING) + 1
    assert live["counts"]["done"] == len(SERVING) + 1, live["counts"]
    print(f"\n{len(SERVING) + 1} lab websites scored in {live['took']:.2f} s (MEASURED)")


def test_every_run_replays_exactly(live):
    with score.connect(live["settings"], "test") as conn:
        for (run_id,) in conn.execute("SELECT id FROM app.score_run").fetchall():
            assert score.verify_run(conn, live["store"], run_id)["ok"], run_id


@pytest.mark.parametrize("host", SERVING)
def test_lab_facts_become_the_expected_outcomes(live, host):
    f = flags(live["db"], host)
    assert len(f) == 44
    created = catalog.registration(host)["created"]
    assert f["D01"][0] is ((date.today() - created).days < 90), f["D01"]
    assert f["D02"][0] is True                         # lab registrant is a privacy service
    assert f["D09"][0] is None and "two" in f["D09"][1]  # one lookup so far
    assert f["P08"][0] is None and "not analysed for payments" in f["P08"][1]  # only looked up here, no page analysed
    if host == CDN_HOST:
        assert f["D05"][0] is None and "CDN" in f["D05"][1]
    else:
        assert f["D05"][0] is False                    # shares the lab address, nobody suspicious


def test_the_captured_site_has_certificate_and_redirect_outcomes(live):
    f = flags(live["db"], TLS_HOST)
    assert f["D08"][0] is False                        # lab CA certificate checked and valid
    assert f["C09"][0] is not None
    other = flags(live["db"], SERVING[1])
    assert other["D08"][0] is None and other["C09"][0] is None


def test_a_name_that_does_not_exist_is_unknown_not_safe(live):
    f = flags(live["db"], NO_SUCH)
    assert f["D01"][0] is None and f["D02"][0] is None
    row = q(live["db"], "SELECT r.red_flag_pct, r.coverage_pct FROM app.score_run r JOIN app.indicator i "
                        "ON i.id = r.indicator_id WHERE i.value_norm = %s", NO_SUCH)[0]
    assert row[1] is not None and row[1] < 50
