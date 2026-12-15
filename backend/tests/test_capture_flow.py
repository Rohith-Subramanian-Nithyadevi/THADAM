"""F09 worker side (app/capture.py) on a scratch database, with a fake capture service.

The fake writes the same outbox files and result.json the real service writes (capture/capture_svc), so this
checks queueing, the network gate, rate limits, collection (re-hashing every file, refusing bad files), the
stored rows and the API without a browser. The real browser runs in test_capture_live.py.
"""

import hashlib
import json
import os
from pathlib import Path

import psycopg
import pytest

from app import capture, correlate
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_intake import q
from tools import scratch_db

PNG = b"\x89PNG\r\n\x1a\n" + b"SYNTHETIC screenshot bytes" * 20


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="lab", blob_root=str(tmp_path / "blobs"),
                    capture_outbox=str(tmp_path / "outbox"))


class FakeBus:
    def __init__(self):
        self.jobs, self.results = [], {}

    def push_job(self, payload):
        self.jobs.append(payload)

    def pop_result(self, db):
        queue = self.results.get(db) or []
        return queue.pop(0) if queue else None

    def put_result(self, db, token):
        self.results.setdefault(db, []).append(token)


def fake_visit(settings, bus, job, *, status=200, title="SYNTHETIC shop", text="Welcome", final=None,
               nav_error=None, hops=None, blocked=(), proxy_log=None, tamper=None, extra_files=(), result=None):
    """Write what the capture service writes for one job."""
    out = Path(settings.capture_outbox) / job["token"]
    out.mkdir(parents=True, exist_ok=True)
    files = {"screenshot": ("screenshot.png", PNG), "dom_html": ("dom.html", f"<html>{text}</html>".encode()),
             "visible_text": ("text.txt", text.encode()), "har": ("har.json", b'{"log": {"entries": []}}')}
    meta = {}
    for kind, (name, data) in files.items():
        (out / name).write_bytes(data)
        meta[kind] = {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    if tamper:
        tamper(out, meta)
    for name, data in extra_files:
        (out / name).write_bytes(data)
    host = job["url"].split("/")[2]
    body = result if result is not None else {
        "schema": capture.RESULT_SCHEMA, "token": job["token"], "db": job["db"], "input_url": job["url"],
        "final_url": final or (job["url"] if status else None), "started_at": "2026-12-13T10:00:00Z",
        "finished_at": "2026-12-13T10:00:05Z", "nav_error": nav_error, "http_status": status, "title": title,
        "hops": hops if hops is not None else [{"url": job["url"], "status": status, "location": None}],
        "blocked": list(blocked), "third_party_hosts": ["cdn.synthetic-cdn.test"],
        "elements": {"forms": 1, "password": 0, "otp": 1, "card": 0, "aadhaar": 0, "pan": 0, "upi": 1},
        "tls": {"protocol": "TLS 1.3", "issuer": "SYNTHETIC Lab CA", "valid": True},
        "proxy_log": proxy_log if proxy_log is not None else [
            {"host": host, "port": 443, "ip": "10.231.203.80", "outcome": "ok", "reason": None, "method": "CONNECT"}],
        "files": meta, "persona": job["persona"]["name"], "user_agent": "SYNTHETIC-UA",
        "tool_versions": {"playwright": "1.66.0", "chromium": "test", "capture": "fake"},
    }
    (out / "result.json").write_text(json.dumps(body), encoding="utf-8")
    bus.put_result(job["db"], job["token"])
    return out


def store(settings):
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def run_tick(settings, bus):
    return capture.tick(settings, bus, store(settings))


TEXTS = ["They sent https://quickprofit-trade.test/join and later refund-helpdesk.test for help. "
         "Also https://example.com/offer and the real bank labbank-official.test."]


@pytest.fixture()
def queued(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def captures(db):
    return {r[0]: r[1:] for r in q(db, "SELECT j.target_url, c.outcome::text, c.outcome_confidence, c.outcome_detail "
                                       "FROM app.capture_job j LEFT JOIN app.capture c ON c.job_id = j.id")}


# ------------------------------------------------------------------ queueing and the gate

def test_correlation_queues_a_visit_for_each_website(queued, db, settings):
    got = captures(db)
    assert got["https://quickprofit-trade.test/join"] == (None, None, None)      # queued for the lab
    assert got["https://refund-helpdesk.test/"] == (None, None, None)            # bare domain -> https://<domain>/
    assert got["https://example.com/offer"][0] == "not_attempted_offline"         # not a lab name in lab mode
    assert got["https://labbank-official.test/"][0] == "skipped_allow_listed"
    assert "allow-list" in got["https://labbank-official.test/"][2]
    # The URL's own host is not visited a second time as a bare domain.
    assert "https://quickprofit-trade.test/" not in got
    # Running the queue step again adds nothing.
    with psycopg.connect(**{**settings.postgres_conninfo(), "application_name": "t"}) as conn:
        assert capture.queue_batch(conn, settings, queued) == 0


def test_offline_mode_records_not_attempted_and_never_sends(client, analyst, db, jobs, tmp_path):  # noqa: F811
    from app.config import Settings

    off = Settings(postgres_db=db, network_mode="offline", blob_root=str(tmp_path / "b"),
                   capture_outbox=str(tmp_path / "o"))
    b = batch(client, off, TEXTS, 1)
    correlate.process_batch(off, b, "w1")
    assert {v[0] for v in captures(db).values()} == {"not_attempted_offline", "skipped_allow_listed"}
    bus = FakeBus()
    run_tick(off, bus)
    assert bus.jobs == []


def test_tick_sends_jobs_with_only_what_the_browser_needs(queued, settings):
    bus = FakeBus()
    run_tick(settings, bus)
    assert len(bus.jobs) == 2
    job = bus.jobs[0]
    assert set(job) == {"schema", "token", "url", "db", "persona", "lab"}
    assert job["db"] == settings.postgres_db and job["lab"] is True
    assert set(job["persona"]) == {"name", "device", "locale", "timezone"}
    assert job["persona"]["locale"] == "en-IN" and job["persona"]["timezone"] == "Asia/Kolkata"
    # Nothing is sent twice while it is out.
    run_tick(settings, bus)
    assert len(bus.jobs) == 2


def test_one_site_at_a_time_and_at_most_n_in_flight(client, analyst, db, jobs, settings):  # noqa: F811
    b = batch(client, settings, ["See https://quickprofit-trade.test/a and https://quickprofit-trade.test/b "
                                 "and https://task-earn-daily.test/x and https://instaloan-cash.test/y"], 1)
    correlate.process_batch(settings, b, "w1")
    settings.capture_max_in_flight = 2
    bus = FakeBus()
    run_tick(settings, bus)
    hosts = [j["url"].split("/")[2] for j in bus.jobs]
    assert len(hosts) == 2 and len(set(hosts)) == 2


def test_a_site_waits_for_the_gap_even_with_room_to_spare(client, analyst, db, jobs, settings):  # noqa: F811
    b = batch(client, settings, ["See https://quickprofit-trade.test/a and https://quickprofit-trade.test/b"], 1)
    correlate.process_batch(settings, b, "w1")
    settings.capture_max_in_flight, settings.capture_host_gap_seconds = 5, 10
    bus = FakeBus()
    run_tick(settings, bus)
    run_tick(settings, bus)
    assert [j["url"] for j in bus.jobs] == ["https://quickprofit-trade.test/a"]
    settings.capture_host_gap_seconds = 0          # gap over: the second page of the site goes out
    run_tick(settings, bus)
    assert [j["url"] for j in bus.jobs] == ["https://quickprofit-trade.test/a", "https://quickprofit-trade.test/b"]


# ------------------------------------------------------------------ collection

def test_collect_stores_files_rows_and_rechecks_the_screenshot_hash(queued, settings, db):
    bus = FakeBus()
    run_tick(settings, bus)
    job = next(j for j in bus.jobs if j["url"].endswith("/join"))
    out = fake_visit(settings, bus, job, hops=[
        {"url": "https://quickprofit-trade.test/join", "status": 301, "location": "/"},
        {"url": "https://quickprofit-trade.test/", "status": 200, "location": None}],
        final="https://quickprofit-trade.test/",
        blocked=[{"method": "POST", "url": "https://quickprofit-trade.test/register",
                  "reason": "POST blocked by the read-only policy"}],
        proxy_log=[{"host": "quickprofit-trade.test", "port": 443, "ip": "10.231.203.80", "outcome": "ok",
                    "reason": None, "method": "CONNECT"},
                   {"host": "10.0.0.9", "port": 80, "ip": None, "outcome": "refused",
                    "reason": "private address 10.0.0.9", "method": "GET"}])
    counts = run_tick(settings, bus)
    assert counts["collected"] == 1
    row = q(db, "SELECT c.outcome::text, c.http_status, c.final_url, c.page_title, c.screenshot_sha256, c.scheme, "
                "c.third_party_domains, c.elements, c.tls, c.tool_versions FROM app.capture c "
                "JOIN app.capture_job j ON j.id = c.job_id WHERE j.token = %s", job["token"])[0]
    assert row[:4] == ("success", 200, "https://quickprofit-trade.test/", "SYNTHETIC shop")
    assert bytes(row[4]).hex() == hashlib.sha256(PNG).hexdigest()
    store(settings).check(bytes(row[4]).hex())                      # recomputed from disk: equal
    assert row[5] == "https" and row[6] == ["cdn.synthetic-cdn.test"] and row[7]["otp"] == 1
    assert row[9]["playwright"] == "1.66.0"
    kinds = q(db, "SELECT a.kind::text FROM app.capture_artifact a JOIN app.capture c ON c.id = a.capture_id "
                  "JOIN app.capture_job j ON j.id = c.job_id WHERE j.token = %s ORDER BY 1", job["token"])
    assert [k for (k,) in kinds] == ["dom_html", "har", "screenshot", "visible_text"]
    hops = q(db, "SELECT h.hop_no, h.url, h.status, h.location, host(h.ip) FROM app.capture_hop h "
                 "JOIN app.capture c ON c.id = h.capture_id JOIN app.capture_job j ON j.id = c.job_id "
                 "WHERE j.token = %s ORDER BY 1", job["token"])
    assert hops == [(0, "https://quickprofit-trade.test/join", 301, "/", "10.231.203.80"),
                    (1, "https://quickprofit-trade.test/", 200, None, "10.231.203.80")]
    blocked = q(db, "SELECT b.method, b.url, b.reason FROM app.blocked_request b JOIN app.capture c ON c.id = "
                    "b.capture_id JOIN app.capture_job j ON j.id = c.job_id WHERE j.token = %s ORDER BY 1", job["token"])
    assert blocked == [("GET", "http://10.0.0.9/", "private address 10.0.0.9 (egress-proxy)"),
                       ("POST", "https://quickprofit-trade.test/register", "POST blocked by the read-only policy")]
    assert not out.exists()                                         # outbox cleaned
    assert q(db, "SELECT state::text FROM app.capture_job WHERE token = %s", job["token"]) == [("done",)]
    ev = events(db, "capture.collected")
    assert len(ev) == 1 and ev[0][3]["outcome"] == "success" and ev[0][3]["screenshot_sha256"] == bytes(row[4]).hex()


def test_a_file_whose_hash_does_not_match_is_refused(queued, settings, db):
    bus = FakeBus()
    run_tick(settings, bus)
    job = bus.jobs[0]

    def swap(out, meta):
        (out / "screenshot.png").write_bytes(PNG + b"changed")      # bytes no longer match the claimed hash

    fake_visit(settings, bus, job, tamper=swap)
    run_tick(settings, bus)
    sha, detail = q(db, "SELECT c.screenshot_sha256, c.outcome_detail FROM app.capture c JOIN app.capture_job j "
                        "ON j.id = c.job_id WHERE j.token = %s", job["token"])[0]
    assert sha is None and "screenshot refused: hash does not match" in detail
    assert q(db, "SELECT count(*) FROM app.capture_artifact a JOIN app.capture c ON c.id = a.capture_id "
                 "JOIN app.capture_job j ON j.id = c.job_id WHERE a.kind = 'screenshot' AND j.token = %s",
             job["token"]) == [(0,)]


def test_links_and_unexpected_files_are_never_read(queued, settings, db, tmp_path):
    bus = FakeBus()
    run_tick(settings, bus)
    job = bus.jobs[0]
    secret = tmp_path / "secret.txt"
    secret.write_text("not for the evidence store")

    def link(out, meta):
        os.remove(out / "text.txt")
        os.symlink(secret, out / "text.txt")
        meta["visible_text"]["sha256"] = hashlib.sha256(secret.read_bytes()).hexdigest()

    out = fake_visit(settings, bus, job, tamper=link, extra_files=[("run.sh", b"#!/bin/sh\necho hi")])
    run_tick(settings, bus)
    detail = q(db, "SELECT c.outcome_detail FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
                   "WHERE j.token = %s", job["token"])[0][0]
    assert "visible_text refused: not a regular file" in detail
    assert not out.exists()
    assert q(db, "SELECT count(*) FROM app.artifact_blob WHERE size_bytes = %s", len(secret.read_bytes())) == [(0,)]


def test_an_unreadable_result_is_recorded_as_error_other(queued, settings, db):
    bus = FakeBus()
    run_tick(settings, bus)
    job = bus.jobs[0]
    fake_visit(settings, bus, job, result={"schema": "something else"})
    run_tick(settings, bus)
    outcome, detail = q(db, "SELECT c.outcome::text, c.outcome_detail FROM app.capture c JOIN app.capture_job j "
                            "ON j.id = c.job_id WHERE j.token = %s", job["token"])[0]
    assert outcome == "error_other" and "result not readable" in detail


def test_a_result_for_an_unknown_job_is_ignored(queued, settings, db):
    bus = FakeBus()
    bus.put_result(settings.postgres_db, "tok_unknown_0001")
    run_tick(settings, bus)
    assert q(db, "SELECT count(*) FROM app.capture") == [(2,)]       # only the two recorded at queue time


def test_no_result_in_time_retries_once_then_records_error_other(queued, settings, db):
    settings.capture_result_seconds = 0
    bus = FakeBus()
    run_tick(settings, bus)                          # send
    run_tick(settings, bus)                          # overdue -> sent again
    run_tick(settings, bus)                          # overdue again -> give up
    assert len(bus.jobs) == 4
    rows = q(db, "SELECT c.outcome::text, c.outcome_detail FROM app.capture c JOIN app.capture_job j "
                 "ON j.id = c.job_id WHERE j.reason = 'first_seen' AND j.target_url LIKE '%%.test/%%' "
                 "AND c.outcome = 'error_other'")
    assert len(rows) == 2 and all("no result from the capture service" in d.lower() for _, d in rows)


def test_geo_blocked_is_stored_as_suspected(queued, settings, db):
    bus = FakeBus()
    run_tick(settings, bus)
    job = bus.jobs[0]
    fake_visit(settings, bus, job, status=451, title="Not available", text="not available in your region")
    run_tick(settings, bus)
    assert q(db, "SELECT c.outcome::text, c.outcome_confidence FROM app.capture c JOIN app.capture_job j "
                 "ON j.id = c.job_id WHERE j.token = %s", job["token"]) == [("geo_blocked", "suspected")]


# ------------------------------------------------------------------ the database protects the evidence

def test_geo_blocked_can_never_be_confirmed(queued, db):
    job_id = q(db, "SELECT id FROM app.capture_job LIMIT 1")[0][0]
    with scratch_db.connect("thadam_app", db) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("INSERT INTO app.capture (job_id, input_url, outcome, outcome_confidence, started_at, finished_at, "
                  "tool_versions, persona_id) VALUES (%s, 'x', 'geo_blocked', 'confirmed', now(), now(), '{}', 1)",
                  (job_id,))


@pytest.mark.parametrize("table", ["app.capture", "app.capture_hop", "app.capture_artifact", "app.blocked_request"])
def test_capture_rows_cannot_be_changed(queued, settings, db, table):
    bus = FakeBus()
    run_tick(settings, bus)
    fake_visit(settings, bus, bus.jobs[0], blocked=[{"method": "POST", "url": "https://x.test/", "reason": "r"}])
    run_tick(settings, bus)
    for sql in (f"UPDATE {table} SET capture_id = capture_id" if table != "app.capture" else
                "UPDATE app.capture SET page_title = 'changed'", f"DELETE FROM {table}"):
        with scratch_db.connect("thadam_app", db) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)


def test_the_seeded_patterns_are_the_ones_the_rules_tests_use(db):
    seeded = q(db, "SELECT outcome::text, field, pattern, host_suffixes FROM cfg.capture_pattern ORDER BY id")
    assert [(p.outcome, p.field, p.regex.pattern, list(p.hosts) if p.hosts else None)
            for p in capture.DEFAULT_PATTERNS] == [tuple(r) for r in seeded]


# ------------------------------------------------------------------ API

def website(db, value="quickprofit-trade.test"):
    return ind_id(db, value)


def test_analyst_requests_a_capture_and_reads_it(queued, client, settings, db):
    i = ind_id(db, "https://quickprofit-trade.test/join", "url")
    r = client.post(f"{API}/websites/{i}/captures")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["state"] == "queued" and body["url"] == "https://quickprofit-trade.test/join"
    again = client.post(f"{API}/websites/{i}/captures")
    assert again.status_code == 200 and again.json()["job_id"] == body["job_id"]   # same hour: same job
    assert events(db, "capture.requested")[0][2] == str(body["job_id"])

    settings.capture_host_gap_seconds, settings.capture_max_in_flight = 0, 5
    bus = FakeBus()
    run_tick(settings, bus)
    job = next(j for j in bus.jobs if j["token"] == q(db, "SELECT token FROM app.capture_job WHERE id = %s",
                                                     body["job_id"])[0][0])
    fake_visit(settings, bus, job, blocked=[{"method": "POST", "url": "https://quickprofit-trade.test/register",
                                             "reason": "POST blocked by the read-only policy"}])
    run_tick(settings, bus)
    listed = client.get(f"{API}/websites/{i}/captures").json()
    cap_id = next(c["capture_id"] for c in listed["captures"] if c["job_id"] == body["job_id"])
    cap = client.get(f"{API}/captures/{cap_id}")
    assert cap.status_code == 200 and cap.headers["cache-control"] == "no-store"
    c = cap.json()
    assert c["outcome"] == "success" and c["outcome_label"] == "Success"
    assert c["screenshot_sha256"] == hashlib.sha256(PNG).hexdigest()
    assert {a["kind"] for a in c["files"]} == {"screenshot", "dom_html", "visible_text", "har"}
    assert c["blocked_requests"][0]["method"] == "POST"
    assert c["hops"][0]["url"] == "https://quickprofit-trade.test/join"


def test_only_websites_can_be_captured(queued, client, db):
    assert client.post(f"{API}/websites/999999/captures").status_code == 404
    phone = q(db, "SELECT id FROM app.indicator WHERE type NOT IN ('url', 'domain') LIMIT 1")
    if phone:
        assert client.post(f"{API}/websites/{phone[0][0]}/captures").status_code == 422


@pytest.mark.parametrize("role,post,get", [("reviewer", 201, 200), ("auditor", 403, 200), ("admin", 403, 403)])
def test_who_may_request_and_read_captures(queued, client, settings, clock, db, role, post, get):
    client.post(f"{API}/auth/logout")
    user = make_user(settings, role)
    login(client, user, clock)
    i = ind_id(db, "https://quickprofit-trade.test/join", "url")
    assert client.post(f"{API}/websites/{i}/captures").status_code == post
    assert client.get(f"{API}/websites/{i}/captures").status_code == get


def test_a_collected_capture_queues_a_new_score_for_the_site_and_its_domain(queued, settings, db):
    """F11: a capture changes what the rules see (certificate, redirects), so the website is scored again."""
    from app import score

    score.tick(settings, store(settings))           # first-seen scores done: nothing queued now
    bus = FakeBus()
    run_tick(settings, bus)
    job = next(j for j in bus.jobs if j["url"].endswith("/join"))
    fake_visit(settings, bus, job)
    run_tick(settings, bus)
    got = q(db, "SELECT i.value_norm, j.reason FROM app.score_job j JOIN app.indicator i ON i.id = j.indicator_id "
                "WHERE j.state = 'queued' ORDER BY 1")
    assert got == [("https://quickprofit-trade.test/join", "inputs_changed"), ("quickprofit-trade.test", "inputs_changed")]
