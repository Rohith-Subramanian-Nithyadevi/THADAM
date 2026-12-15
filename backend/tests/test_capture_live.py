"""F09 acceptance, live: the real capture service and egress-proxy (lab mode) visiting the SYNTHETIC scam lab.

scripts/test.ps1 starts the lab and the capture services in lab mode. Jobs carry this test's scratch database name, so
their results come back on that database's own list and the real worker never takes them. Files go to a temporary
blob store. The isolation checks run inside the capture container itself (scripts/test.ps1, capture_svc.isolation_check).
"""

import hashlib
import os
import sys
import time
from pathlib import Path

import pytest

from app import capture
from app.blobstore import BlobStore
from tests.test_intake import q
from tools import scratch_db

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import catalog  # noqa: E402

pytestmark = pytest.mark.lab

EXPECTED = {  # PS (d) failure fixture -> outcome
    "Page unavailable": ("page_unavailable", "confirmed"),
    "Login required": ("login_required", "confirmed"),
    "Private profile": ("private_profile", "confirmed"),
    "Account suspended": ("account_suspended", "confirmed"),
    "Access denied": ("access_denied", "confirmed"),
    "CAPTCHA/bot protection": ("captcha_bot_protection", "confirmed"),
    "Geo-blocked": ("geo_blocked", "suspected"),
    "Timeout": ("timeout", "confirmed"),
    "Domain expired": ("domain_expired", "suspected"),
    "DNS resolution failure": ("dns_resolution_failure", "confirmed"),
}
SCAM = catalog.SCAM_SITES[0].name          # quickprofit-trade.test
TRAP_HOST = catalog.SCAM_SITES[-1].name    # refund-helpdesk.test


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    """Run every visit once (they take a while), then let each test read its own result."""
    from app.config import Settings

    name = f"thadam_test_cap_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        settings = Settings(postgres_db=name, network_mode="lab", capture_host_gap_seconds=0,
                            capture_max_in_flight=4, capture_result_seconds=150,
                            blob_root=str(tmp_path_factory.mktemp("blobs")))
        bus = capture.RedisBus(settings)
        bus.r.ping()
        targets = {f"https://{h.name}/": h.failure for h in catalog.FAILURE_FIXTURES}
        targets[f"https://{SCAM}/"] = "scam"
        targets[f"http://{TRAP_HOST}/trap/loopback"] = "loopback"
        targets[f"http://{TRAP_HOST}/trap/metadata"] = "metadata"
        targets[f"https://{TRAP_HOST}/trap/autopost"] = "autopost"
        with scratch_db.connect("thadam_owner", name) as c:
            for url in targets:
                c.execute("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) "
                          "VALUES ('url', %s, %s, true)", (url, url))
            c.commit()
        with capture.connect(settings, "test") as conn:
            pid = capture._persona(conn)[0]
            for ind_id, url in conn.execute("SELECT id, value_norm FROM app.indicator").fetchall():
                capture._create_job(conn, settings, ind_id, url, pid, "analyst_request", f"live:{ind_id}")
            conn.commit()
        store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            capture.tick(settings, bus, store)
            open_jobs = q(name, "SELECT count(*) FROM app.capture_job WHERE state IN ('queued', 'leased')")[0][0]
            if open_jobs == 0:
                break
            time.sleep(1)
        rows = q(name, "SELECT j.target_url, c.id, c.outcome::text, c.outcome_confidence, c.outcome_detail, "
                       "c.http_status, encode(c.screenshot_sha256, 'hex'), c.finished_at - c.started_at "
                       "FROM app.capture_job j JOIN app.capture c ON c.job_id = j.id")
        yield {"db": name, "store": store, "by_url": {r[0]: r[1:] for r in rows}, "targets": targets}
    finally:
        scratch_db.drop(name)


def result(live, url):
    assert url in live["by_url"], f"no capture for {url}: {sorted(live['by_url'])}"
    return live["by_url"][url]


@pytest.mark.parametrize("fixture", [h.name for h in catalog.FAILURE_FIXTURES])
def test_each_failure_fixture_gives_its_ps_failure_type(live, fixture):
    host = catalog.HOSTS[fixture] if fixture in catalog.HOSTS else next(h for h in catalog.FAILURE_FIXTURES
                                                                         if h.name == fixture)
    _cid, outcome, confidence, detail, *_ = result(live, f"https://{fixture}/")
    assert (outcome, confidence) == EXPECTED[host.failure], detail


def test_geo_blocked_is_recorded_as_suspected(live):
    geo = next(h.name for h in catalog.FAILURE_FIXTURES if h.failure == "Geo-blocked")
    _cid, outcome, confidence, detail, *_ = result(live, f"https://{geo}/")
    assert (outcome, confidence) == ("geo_blocked", "suspected") and "suspected" in detail.lower()


def test_a_scam_site_is_captured_with_a_screenshot_whose_hash_matches_the_file(live):
    cid, outcome, _conf, detail, status, sha, _took = result(live, f"https://{SCAM}/")
    assert (outcome, status) == ("success", 200), detail
    assert sha, "no screenshot stored"
    path = live["store"].path(sha)
    with open(path, "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == sha          # recomputed from disk == stored
    live["store"].check(sha)
    kinds = {k for (k,) in q(live["db"], "SELECT kind::text FROM app.capture_artifact WHERE capture_id = %s", cid)}
    assert kinds == {"screenshot", "dom_html", "visible_text", "har"}
    hop_ip = q(live["db"], "SELECT host(ip) FROM app.capture_hop WHERE capture_id = %s AND hop_no = 0", cid)
    assert hop_ip == [(catalog.WEB_IP,)]
    tls = q(live["db"], "SELECT tls FROM app.capture WHERE id = %s", cid)[0][0]
    assert tls["checked"] is True and tls["valid"] is True and "lab CA" in tls["trust"]
    elements = q(live["db"], "SELECT elements FROM app.capture WHERE id = %s", cid)[0][0]
    assert elements["forms"] >= 1


@pytest.mark.parametrize("trap, words", [("loopback", "127.0.0.1"), ("metadata", "169.254.169.254")])
def test_a_redirect_to_a_private_address_is_refused_by_the_proxy(live, trap, words):
    cid, outcome, _conf, detail, *_ = result(live, f"http://{TRAP_HOST}/trap/{trap}")
    assert outcome == "blocked_by_safety_guard" and words in detail, detail
    blocked = q(live["db"], "SELECT url, reason FROM app.blocked_request WHERE capture_id = %s", cid)
    assert any(words in u and "egress-proxy" in r for u, r in blocked), blocked


def test_a_page_that_sends_data_by_itself_is_stopped_and_logged(live):
    cid, outcome, _conf, detail, *_ = result(live, f"https://{TRAP_HOST}/trap/autopost")
    assert outcome == "success", detail
    blocked = q(live["db"], "SELECT method, url, reason FROM app.blocked_request WHERE capture_id = %s", cid)
    posts = [b for b in blocked if b[0] == "POST"]
    assert posts and all("/collect" in u and "read-only" in r for _, u, r in posts), blocked


def test_every_visit_finished(live):
    assert set(live["by_url"]) == set(live["targets"])
