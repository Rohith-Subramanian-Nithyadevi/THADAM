"""F10 acceptance, live: real DNS, RDAP, WHOIS and IP RDAP lookups against the SYNTHETIC lab, through the egress-proxy.

scripts/test.ps1 starts the lab and the egress-proxy in lab mode. One real F09 capture runs too, so the certificate
fields come from a real certificate check. Every PS (e) field must be filled, or say why not.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

from app import capture, enrich
from app.blobstore import BlobStore
from tests.test_intake import q
from tools import scratch_db

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import catalog  # noqa: E402

pytestmark = pytest.mark.lab

SERVING = [h.name for h in catalog.ALL_HOSTS if h.failure != "DNS resolution failure"]
NO_SUCH = next(h.name for h in catalog.FAILURE_FIXTURES if h.failure == "DNS resolution failure")
CDN_HOST = next(iter(catalog.CDN_HOSTS))
DIFFERS = next(iter(catalog.WHOIS_DIFFERS))
TLS_HOST = catalog.SCAM_SITES[0].name


def _settings(name, tmp, mode="lab"):
    from app.config import Settings

    return Settings(postgres_db=name, network_mode=mode, blob_root=str(tmp), capture_host_gap_seconds=0,
                    capture_max_in_flight=2, enrich_batch_size=50)


def _domains(name, values):
    with scratch_db.connect("thadam_owner", name) as c:
        for v in values:
            i = c.execute("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) VALUES "
                          "('domain', %s, %s, true) RETURNING id", (v, v)).fetchone()[0]
            reg = v if v.count(".") == 1 else v.split(".", 1)[1]
            c.execute("INSERT INTO app.domain (indicator_id, registrable, label, suffix, unicode_form, skeleton, "
                      "label_len, psl_version) VALUES (%s, %s, %s, 'test', %s, %s, %s, 'lab')",
                      (i, reg, reg.split(".")[0], v, reg.split(".")[0], len(reg.split(".")[0])))
        c.commit()


def _profile(name, value):
    with scratch_db.connect("thadam_owner", name) as c:
        d = c.execute("SELECT id FROM app.indicator WHERE value_norm = %s AND type = 'domain'", (value,)).fetchone()[0]
        return {f["field"]: f for f in enrich.profile_for(c, d)["fields"]}


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    name = f"thadam_test_enr_{os.getpid()}"
    scratch_db.create(name)
    try:
        scratch_db.upgrade(name)
        blobs = tmp_path_factory.mktemp("blobs")
        settings = _settings(name, blobs)
        store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
        _domains(name, SERVING + [NO_SUCH])
        # one real capture so the certificate fields come from a real check (F09)
        with capture.connect(settings, "test") as conn:
            d = conn.execute("SELECT id FROM app.indicator WHERE value_norm = %s", (TLS_HOST,)).fetchone()[0]
            pid = capture._persona(conn)[0]
            capture._create_job(conn, settings, d, f"https://{TLS_HOST}/", pid, "analyst_request", "live-tls")
            for i, in conn.execute("SELECT id FROM app.indicator ORDER BY id").fetchall():
                enrich.create_job(conn, i, "first_seen", f"live:{i}")
            conn.commit()
        bus = capture.RedisBus(settings)
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            capture.tick(settings, bus, store)
            if not q(name, "SELECT 1 FROM app.capture_job WHERE state IN ('queued', 'leased')"):
                break
            time.sleep(1)
        started = time.monotonic()
        counts = enrich.tick(settings, store, lambda job_id: enrich.Lookups(settings, job_id))
        took = time.monotonic() - started
        yield {"db": name, "settings": settings, "store": store, "counts": counts, "took": took,
               "blobs": blobs}
    finally:
        scratch_db.drop(name)


def test_every_job_finished(live):
    assert live["counts"]["done"] == len(SERVING) + 1, live["counts"]
    print(f"\n{len(SERVING) + 1} domains looked up in {live['took']:.1f} s (MEASURED)")


@pytest.mark.parametrize("host", SERVING)
def test_every_ps_field_is_filled_or_says_why(live, host):
    p = _profile(live["db"], host)
    assert list(p) == list(enrich.PS_E_FIELDS)
    for f in p.values():
        assert f["state"] == "available" or f["reason"], f
    reg = catalog.registration(host)
    assert p["Domain registrar"]["value"] == reg["registrar"] and p["Domain registrar"]["source"] == "rdap"
    assert p["Domain creation date"]["value"] == reg["created"].isoformat()
    assert p["Domain expiry date"]["value"] == reg["expires"].isoformat()
    assert p["Abuse contact email"]["value"] == reg["abuse_email"]
    assert p["Nameservers"]["value"] == list(catalog.NAMESERVERS)
    assert p["MX records"]["value"] == [f"10 {catalog.MAIL_HOST}"]
    assert p["Resolved IP address"]["value"] == [catalog.WEB_IP]
    assert p["Hosting provider/organisation"]["value"] == [f"{catalog.WEB_IP}: Lab Hosting Pvt Ltd (SYNTHETIC)"]
    assert p["ASN"]["value"] == ["AS64512 LAB-HOSTING-AS (SYNTHETIC)"]
    assert p["Registration details"]["value"]["privacy_protected"] is True
    assert p["Historical DNS/IP information, where authorised sources are available"]["value"]["lookups"] == 1
    for name in ("Domain registrar", "Resolved IP address", "ASN"):
        assert p[name]["state"] == "available", p[name]


def test_certificate_fields_come_from_the_real_capture(live):
    p = _profile(live["db"], TLS_HOST)
    for name in ("SSL/TLS certificate information", "Certificate issuer", "Certificate validity"):
        assert p[name]["state"] == "available", p[name]
    assert "SYNTHETIC" in p["Certificate issuer"]["value"]
    assert p["Certificate validity"]["value"]["valid"] is True
    other = _profile(live["db"], SERVING[1])
    assert other["Certificate issuer"]["state"] == "unknown" and other["Certificate issuer"]["reason"]


def test_rdap_and_whois_disagreement_is_flagged(live):
    p = _profile(live["db"], DIFFERS)
    assert set(p["Domain creation date"]["disagreement"]) == {"rdap", "whois"}
    assert p["Domain creation date"]["disagreement"]["whois"] == catalog.WHOIS_DIFFERS[DIFFERS]["created"].isoformat()
    assert p["Domain registrar"]["disagreement"]
    agree = _profile(live["db"], SERVING[0])
    assert not any(f.get("disagreement") for f in agree.values())


def test_cdn_site_is_recognised(live):
    p = _profile(live["db"], CDN_HOST)
    cdn = p["CDN/proxy information, where available"]
    assert cdn["state"] == "available" and cdn["value"]["cdn"] == catalog.CDN_NAME
    assert _profile(live["db"], SERVING[0])["CDN/proxy information, where available"]["state"] == "none"


def test_a_name_that_does_not_exist(live):
    p = _profile(live["db"], NO_SUCH)
    assert p["DNS information"]["state"] == "none" and "NXDOMAIN" in p["DNS information"]["reason"]
    assert p["Domain registrar"]["state"] == "none"
    assert "not found" not in json.dumps(p).lower()


def test_raw_answers_rehash_from_disk(live):
    rows = q(live["db"], "SELECT encode(raw_rdap_sha256, 'hex'), encode(raw_whois_sha256, 'hex') "
                         "FROM app.registration_snapshot WHERE rdap_status = 'ok'")
    assert len(rows) == len(SERVING)
    for rdap_sha, whois_sha in rows:
        for sha in (rdap_sha, whois_sha):
            with open(live["store"].path(sha), "rb") as f:
                assert hashlib.sha256(f.read()).hexdigest() == sha


def test_lookups_went_through_the_proxy(live):
    """The egress-proxy logs each connection against the job's tags (read once, from its control port)."""
    import urllib.request

    job = q(live["db"], "SELECT j.id FROM app.enrich_job j JOIN app.indicator i ON i.id = j.indicator_id "
                        "WHERE i.value_norm = %s", SERVING[3])[0][0]
    log = {}
    for kind in ("lookup", "whois"):
        with urllib.request.urlopen(f"http://egress-proxy:3130/log/{enrich.proxy_tag(kind, job)}", timeout=5) as r:
            log[kind] = json.load(r)
    assert any(e["host"] == "rdap.lab.test" and e["port"] == 80 and e["outcome"] == "ok" for e in log["lookup"])
    assert any(e["port"] == 43 and e["outcome"] == "ok" and e["method"] == "CONNECT" for e in log["whois"])


def test_offline_gives_unknown_never_not_found(live, tmp_path):
    settings = _settings(live["db"], tmp_path, mode="offline")
    with scratch_db.connect("thadam_owner", live["db"]) as c:
        d = c.execute("SELECT id FROM app.indicator WHERE value_norm = %s", (SERVING[2],)).fetchone()[0]
    with enrich.connect(settings, "test") as conn:
        enrich.create_job(conn, d, "analyst_request", "live-offline")
        conn.commit()
    enrich.tick(settings, BlobStore(str(tmp_path), max_bytes=settings.blob_max_bytes),
                lambda job_id: enrich.Lookups(settings, job_id))
    with scratch_db.connect("thadam_owner", live["db"]) as c:
        latest = c.execute("SELECT status::text FROM app.dns_snapshot WHERE domain_id = %s ORDER BY id DESC LIMIT 1",
                           (d,)).fetchone()[0]
    assert latest == "offline"
