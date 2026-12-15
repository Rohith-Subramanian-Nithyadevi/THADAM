"""F10 worker side (app/enrich.py) on a scratch database with a fake lookup layer (no network).

Checks queueing after correlation, the network gate (offline / switched off / lab), stored snapshots and raw
answers (hashed into the blob store), insert-only rows, the audit trail and the API. Real lookups against the
SYNTHETIC lab run in test_enrich_live.py.
"""

import hashlib
import json

import psycopg
import pytest

from app import correlate, enrich
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_enrich_rules import IP_DOC, RDAP, WHOIS
from tests.test_intake import q
from tools import scratch_db


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="lab", blob_root=str(tmp_path / "blobs"))


def rdap_for(name):
    doc = json.loads(json.dumps(RDAP))
    doc["ldhName"] = name
    return doc


class FakeLookups:
    """Answers like the lab. `fail` maps a method name to a Fetch/dict to return instead."""

    def __init__(self, fail=None, forbid=False):
        self.calls, self.fail, self.forbid = [], fail or {}, forbid

    def _call(self, what, arg):
        if self.forbid:
            raise AssertionError(f"no network call expected, got {what}({arg})")
        self.calls.append((what, arg))
        return self.fail.get(what)

    def dns(self, name):
        if (got := self._call("dns", name)) is not None:
            return got
        return {"status": "ok", "detail": None, "resolver": "lab DNS 10.231.203.53", "a": ["10.231.203.80"],
                "aaaa": [], "cname": [], "ns": ["ns1.lab-dns.test", "ns2.lab-dns.test"],
                "mx": [{"preference": 10, "host": "mx.lab-mail.test"}], "txt": [], "soa": None}

    def rdap_domain(self, name):
        if (got := self._call("rdap_domain", name)) is not None:
            return got
        raw = json.dumps(rdap_for(name)).encode()
        return enrich.Fetch("ok", None, raw, json.loads(raw))

    def whois(self, name):
        if (got := self._call("whois", name)) is not None:
            return got
        return enrich.Fetch("ok", None, WHOIS.replace("SHOP.TEST", name.upper()).encode(), None)

    def rdap_ip(self, ip):
        if (got := self._call("rdap_ip", ip)) is not None:
            return got
        raw = json.dumps(IP_DOC).encode()
        return enrich.Fetch("ok", None, raw, json.loads(raw))

    def rdap_autnum(self, asn):
        if (got := self._call("rdap_autnum", asn)) is not None:
            return got
        raw = json.dumps({"objectClassName": "autnum", "name": "LAB-HOSTING-AS (SYNTHETIC)"}).encode()
        return enrich.Fetch("ok", None, raw, json.loads(raw))


def store(settings):
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def run_tick(settings, lookups):
    return enrich.tick(settings, store(settings), lambda job_id: lookups)


TEXTS = ["They sent https://quickprofit-trade.test/join and later refund-helpdesk.test for help. "
         "Their number 9000010101 and mail SYNTHETIC.desk@quickprofit-trade.test."]


@pytest.fixture()
def queued(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def enrich_jobs(db):
    return {r[0]: r[1:] for r in q(db, "SELECT i.value_norm, j.state::text, j.reason FROM app.enrich_job j "
                                       "JOIN app.indicator i ON i.id = j.indicator_id")}


# ------------------------------------------------------------------ queueing

def test_correlation_queues_one_lookup_per_domain(queued, db):
    got = enrich_jobs(db)
    assert set(got) == {"quickprofit-trade.test", "refund-helpdesk.test"}
    assert all(v == ("queued", "first_seen") for v in got.values())
    assert events(db, "enrich.queued")[0][3]["queued"] == 2


def test_queueing_again_makes_no_second_job(queued, settings, db):
    with enrich.connect(settings, "test") as conn:
        assert enrich.queue_batch(conn, settings, queued) == 0
        conn.commit()
    assert len(q(db, "SELECT id FROM app.enrich_job")) == 2


# ------------------------------------------------------------------ lookups and storage

def test_tick_stores_every_snapshot_and_hashes_the_raw_answers(queued, settings, db):
    fake = FakeLookups()
    counts = run_tick(settings, fake)
    assert counts["done"] == 2
    assert all(v[0] == "done" for v in enrich_jobs(db).values())
    d = ind_id(db, "quickprofit-trade.test")
    dns = q(db, "SELECT status::text, ARRAY(SELECT host(x) FROM unnest(a) x), ns, mx, resolver FROM app.dns_snapshot "
                "WHERE domain_id = %s", d)
    assert dns == [("ok", ["10.231.203.80"], ["ns1.lab-dns.test", "ns2.lab-dns.test"],
                    [{"preference": 10, "host": "mx.lab-mail.test"}], "lab DNS 10.231.203.53")]
    reg = q(db, "SELECT rdap_status::text, whois_status::text, registrar, created_on::date::text, privacy_protected, "
                "encode(raw_rdap_sha256, 'hex'), encode(raw_whois_sha256, 'hex'), disagreements "
                "FROM app.registration_snapshot WHERE domain_id = %s", d)[0]
    assert reg[:5] == ("ok", "ok", "Lab Registrar One (SYNTHETIC)", "2026-11-18", True)
    assert reg[5] == hashlib.sha256(json.dumps(rdap_for("quickprofit-trade.test")).encode()).hexdigest()
    st = store(settings)
    st.check(reg[5])
    st.check(reg[6])
    assert reg[7] == {}
    ip = q(db, "SELECT host(ip), status::text, asn, as_name, org FROM app.ip_snapshot")
    assert ("10.231.203.80", "ok", 64512, "LAB-HOSTING-AS (SYNTHETIC)", "Lab Hosting (SYNTHETIC)") in ip
    # one IP lookup for the shared address, not one per domain
    assert [c for c in fake.calls if c[0] == "rdap_ip"] == [("rdap_ip", "10.231.203.80")]
    ev = events(db, "enrich.done")
    assert len(ev) == 2 and set(ev[0][3]) >= {"dns", "rdap", "whois", "ips", "network_mode"}


def test_registration_is_looked_up_for_the_registrable_name(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, ["Visit pay.quickprofit-trade.test today"], 1)
    correlate.process_batch(settings, b, "w1")
    fake = FakeLookups()
    run_tick(settings, fake)
    assert ("dns", "pay.quickprofit-trade.test") in fake.calls
    assert ("rdap_domain", "quickprofit-trade.test") in fake.calls and ("whois", "quickprofit-trade.test") in fake.calls


def test_disagreement_is_stored(queued, settings, db):
    other = WHOIS.replace("2026-11-18", "2025-09-14")
    fake = FakeLookups(fail={"whois": enrich.Fetch("ok", None, other.encode(), None)})
    run_tick(settings, fake)
    d = ind_id(db, "refund-helpdesk.test")
    assert q(db, "SELECT disagreements FROM app.registration_snapshot WHERE domain_id = %s", d)[0][0] == {
        "created": {"rdap": "2026-11-18", "whois": "2025-09-14"}}


def test_offline_makes_no_call_and_records_unknown(queued, settings, db):
    settings.network_mode = "offline"
    run_tick(settings, FakeLookups(forbid=True))
    rows = q(db, "SELECT status::text, detail FROM app.dns_snapshot")
    assert rows and all(r[0] == "offline" and "offline" in r[1] for r in rows)
    reg = q(db, "SELECT rdap_status::text, whois_status::text FROM app.registration_snapshot")
    assert set(reg) == {("offline", "offline")}
    assert q(db, "SELECT count(*) FROM app.ip_snapshot")[0][0] == 0


def test_online_with_switches_off_makes_no_call(queued, settings, db):
    settings.network_mode = "online"
    run_tick(settings, FakeLookups(forbid=True))
    dns = q(db, "SELECT DISTINCT status::text, detail FROM app.dns_snapshot")
    assert dns == [("switched_off", "DNS lookups are switched off (DNS_ONLINE)")]
    reg = q(db, "SELECT DISTINCT rdap_status::text, rdap_detail, whois_status::text, whois_detail "
                "FROM app.registration_snapshot")
    assert reg == [("switched_off", "RDAP lookups are switched off (RDAP_ONLINE)",
                    "switched_off", "WHOIS lookups are switched off (WHOIS_ONLINE)")]


def test_online_registry_lookups_are_not_built_yet(queued, settings, db):
    settings.network_mode, settings.rdap_online, settings.whois_online, settings.dns_online = "online", True, True, True
    fake = FakeLookups()
    run_tick(settings, fake)
    assert {c[0] for c in fake.calls} == {"dns"}
    reg = q(db, "SELECT DISTINCT rdap_status::text, rdap_detail FROM app.registration_snapshot")
    assert reg[0][0] == "not_built" and "bootstrap" in reg[0][1]


def test_lab_mode_only_looks_up_lab_names(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, ["See https://example.com/offer and quickprofit-trade.test"], 1)
    correlate.process_batch(settings, b, "w1")
    fake = FakeLookups()
    run_tick(settings, fake)
    assert all(not str(arg).endswith("example.com") for _, arg in fake.calls)
    d = ind_id(db, "example.com")
    assert q(db, "SELECT status::text, detail FROM app.dns_snapshot WHERE domain_id = %s", d) == [
        ("skipped", "lab mode: only .test names are looked up")]


def test_dns_failure_skips_the_ip_lookup(queued, settings, db):
    nx = {"status": "no_record", "detail": "the name does not exist (NXDOMAIN)", "resolver": "lab DNS",
          "a": [], "aaaa": [], "cname": [], "ns": [], "mx": [], "txt": [], "soa": None}
    fake = FakeLookups(fail={"dns": nx})
    run_tick(settings, fake)
    assert not [c for c in fake.calls if c[0] == "rdap_ip"]
    assert q(db, "SELECT DISTINCT status::text FROM app.dns_snapshot") == [("no_record",)]


def test_a_lookup_that_raises_is_retried_then_failed(queued, settings, db):
    class Boom(FakeLookups):
        def dns(self, name):
            raise RuntimeError("SYNTHETIC failure")

    settings.enrich_max_attempts = 2
    run_tick(settings, Boom())
    assert {v[0] for v in enrich_jobs(db).values()} == {"queued"}
    run_tick(settings, Boom())
    assert {v[0] for v in enrich_jobs(db).values()} == {"failed"}
    assert all("RuntimeError" in r[0] for r in q(db, "SELECT last_error FROM app.enrich_job"))


def test_private_answers_are_not_sent_for_ip_lookup_online(queued, settings, db):
    settings.network_mode, settings.dns_online, settings.rdap_online = "online", True, True
    run_tick(settings, FakeLookups())   # the fake answers 10.231.203.80: not a public address
    rows = q(db, "SELECT DISTINCT status::text, detail FROM app.ip_snapshot")
    assert rows == [("skipped", "10.231.203.80 is not a public address: not looked up")]


def test_snapshots_are_insert_only(queued, settings, db):
    run_tick(settings, FakeLookups())
    with scratch_db.connect("thadam_owner", db) as c:
        for table in ("app.dns_snapshot", "app.registration_snapshot", "app.ip_snapshot"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(f"UPDATE {table} SET queried_at = now()")
            c.rollback()


def test_seed_markers_match_the_code(db):
    rows = q(db, "SELECT kind, value, cdn_name FROM cfg.cdn_marker ORDER BY id")
    assert [tuple(r) for r in rows] == list(enrich.DEFAULT_CDN_MARKERS)


# ------------------------------------------------------------------ API

def test_analyst_reads_the_18_fields(queued, client, settings, db):
    run_tick(settings, FakeLookups())
    d = ind_id(db, "quickprofit-trade.test")
    r = client.get(f"{API}/domains/{d}/intel")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert [f["field"] for f in body["fields"]] == list(enrich.PS_E_FIELDS)
    f = {x["field"]: x for x in body["fields"]}
    assert f["Domain registrar"]["value"] == "Lab Registrar One (SYNTHETIC)"
    assert f["Resolved IP address"]["value"] == ["10.231.203.80"]
    assert body["domain"] == "quickprofit-trade.test" and body["registrable"] == "quickprofit-trade.test"
    assert body["lookups"]["dns"]["status"] == "ok"
    # a URL id is answered for its host
    u = ind_id(db, "https://quickprofit-trade.test/join", "url")
    assert client.get(f"{API}/domains/{u}/intel").json()["domain"] == "quickprofit-trade.test"


def test_analyst_asks_for_a_fresh_lookup(queued, client, settings, db):
    run_tick(settings, FakeLookups())
    d = ind_id(db, "quickprofit-trade.test")
    r = client.post(f"{API}/domains/{d}/intel")
    assert r.status_code == 201 and r.json()["state"] == "queued"
    again = client.post(f"{API}/domains/{d}/intel")
    assert again.status_code == 200 and again.json()["job_id"] == r.json()["job_id"]
    run_tick(settings, FakeLookups())
    hist = {x["field"]: x for x in client.get(f"{API}/domains/{d}/intel").json()["fields"]}
    assert hist["Historical DNS/IP information, where authorised sources are available"]["value"]["lookups"] == 2
    assert events(db, "enrich.requested")[0][2] == str(r.json()["job_id"])


def test_only_domains_and_urls(queued, client, db):
    assert client.get(f"{API}/domains/999999/intel").status_code == 404
    phone = q(db, "SELECT id FROM app.indicator WHERE type NOT IN ('url', 'domain') LIMIT 1")[0][0]
    assert client.get(f"{API}/domains/{phone}/intel").status_code == 422
    assert client.post(f"{API}/domains/{phone}/intel").status_code == 422


def test_never_looked_up_is_unknown(queued, client, db):
    d = ind_id(db, "quickprofit-trade.test")
    fields = client.get(f"{API}/domains/{d}/intel").json()["fields"]
    assert all(f["state"] == "unknown" for f in fields)
    assert "not found" not in json.dumps(fields).lower()


@pytest.mark.parametrize("role,post,get", [("reviewer", 201, 200), ("auditor", 403, 200), ("admin", 403, 403)])
def test_who_may_ask_and_read(queued, client, settings, clock, db, role, post, get):
    client.post(f"{API}/auth/logout")
    login(client, make_user(settings, role), clock)
    d = ind_id(db, "quickprofit-trade.test")
    assert client.post(f"{API}/domains/{d}/intel").status_code == post
    assert client.get(f"{API}/domains/{d}/intel").status_code == get


def test_a_slow_whois_server_is_cut_off(settings, monkeypatch):
    """A server that sends one byte at a time just inside the socket timeout must still end at the total limit."""
    import socket as socket_mod

    class Drip:
        def __init__(self):
            self.sent = b""

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def sendall(self, data):
            self.sent += data

        def recv(self, n):
            if b"\r\n\r\n" not in self.sent:
                return b""
            if not getattr(self, "head_done", False):
                self.head_done = True
                return b"HTTP/1.1 200 Connection established\r\n\r\n"
            clock[0] += 1.0
            return b"x"

    clock = [0.0]
    monkeypatch.setattr(enrich.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(socket_mod, "create_connection", lambda *a, **k: Drip())
    settings.lookup_timeout = 5.0
    got = enrich.Lookups(settings, 1).whois("quickprofit-trade.test")
    assert got.status == "timeout" and "WHOIS" in got.detail
    assert clock[0] <= 4 * settings.lookup_timeout + 1
