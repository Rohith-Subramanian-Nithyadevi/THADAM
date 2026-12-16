"""F19 storage and API: visits -> content scans -> facts, copied pages, where a website leads to, the risk profile."""

import json

import psycopg
import pytest

from app import content, contentflow, correlate, payflow, score
from tests.authhelp import events
from tests.test_capture_flow import FakeBus, fake_visit, queued, run_tick, settings, store  # noqa: F401
from tests.test_correlate import analyst, batch, jobs  # noqa: F401
from tests.test_intake import q
from tests.test_payflow import visit_all, website
from tests.test_review_flow import approve, as_role, decide, record_id
from tools import scratch_db

API = "/api/v1"
SITE = "https://quickprofit-trade.test/join"
TEXT = ("Quick Profit trading. Guaranteed 30% weekly returns with zero risk for every member of our group. "
        "Only 12 seats left today. Pay by UPI to ravi.k77@labupi within 24 hours and start earning from home.")


def drain(settings):  # noqa: F811
    while contentflow.tick(settings)["done"]:
        pass


def facts(settings, db, value=SITE):  # noqa: F811
    with score.connect(settings, "test") as conn:
        return contentflow.facts(conn, website(db, value))


def test_a_visit_is_analysed_once_and_feeds_the_score(queued, settings, db):  # noqa: F811
    assert facts(settings, db) is None  # not analysed = Unknown
    visit_all(settings, text=TEXT)
    drain(settings)
    n = q(db, "SELECT count(*) FROM app.content_scan WHERE status = 'ok'")[0][0]
    assert n == q(db, "SELECT count(*) FROM app.capture WHERE outcome = 'success'")[0][0] > 0
    assert contentflow.tick(settings) == {"done": 0, "failed": 0}
    got = facts(settings, db)
    assert got["signs"]["unrealistic"] and got["signs"]["urgent"]
    while score.tick(settings, store(settings)).get("done"):
        pass
    flags = dict(q(db, "SELECT rule_code, result FROM app.flag_result WHERE score_run_id = (SELECT max(id) FROM app.score_run "
                       "WHERE indicator_id = %s)", website(db)))
    assert flags["C03"] is True and flags["X01"] is False and len(flags) == 44
    with score.connect(settings, "test") as conn:
        for (rid,) in q(db, "SELECT id FROM app.score_run"):
            assert score.verify_run(conn, store(settings), rid)["ok"]
    assert events(db, "content.scanned")


def test_the_same_page_on_another_website_is_found_and_says_what_is_known(queued, settings, db):  # noqa: F811
    visit_all(settings, text=TEXT)
    drain(settings)
    got = facts(settings, db)
    assert got["similar"] and all(s["percent"] == 100 for s in got["similar"])
    assert not any("quickprofit-trade.test" in s["website"] for s in got["similar"])  # never its own domain
    other = got["similar"][0]
    domain = q(db, "SELECT domain_id FROM app.url WHERE indicator_id = %s", other["indicator_id"])
    dom = domain[0][0] if domain and domain[0][0] else other["indicator_id"]
    assert "blacklisted" not in other["why"]
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES (%s, 'blacklisted', 'lab_feed', 'SYNTHETIC')", (dom,))
    assert "blacklisted" in facts(settings, db)["similar"][0]["why"]


def test_its_own_other_page_is_not_another_website(queued, client, settings, db):  # noqa: F811
    b = batch(client, settings, ["They also sent https://quickprofit-trade.test/second to me."], 50)
    assert correlate.process_batch(settings, b, "w1") == "done"
    settings.capture_host_gap_seconds = 0  # both pages of the website in one go
    visit_all(settings, text=TEXT)
    drain(settings)
    assert q(db, "SELECT count(*) FROM app.content_scan s JOIN app.capture c ON c.id = s.capture_id WHERE c.input_url LIKE "
                 "'https://quickprofit-trade.test/%%'")[0][0] >= 2
    assert not [s for s in facts(settings, db)["similar"] if "quickprofit-trade.test" in s["website"]]


def test_only_an_approved_fraud_decision_makes_a_website_known(queued, client, settings, clock, db):  # noqa: F811
    rid, ind = record_id(db), website(db)

    def known():
        with score.connect(settings, "test") as conn:
            return "confirmed_fraud" in contentflow.known_as(conn, ind)

    for decision in ("returned", "approved"):
        as_role(client, settings, clock, "analyst")
        assert decide(client, rid, "select_other_category", website_type="phishing").status_code == 201
        assert known() is False                      # decided, not approved yet
        as_role(client, settings, clock, "reviewer")
        assert approve(client, rid, decision, remark="SYNTHETIC").status_code == 201
        assert known() is (decision == "approved")


def test_a_failed_analysis_is_recorded_and_stays_unknown(queued, settings, db):  # noqa: F811
    def broken(**kw):
        raise RuntimeError("SYNTHETIC")

    visit_all(settings, text=TEXT)
    out = contentflow.tick(settings, analyse=broken)
    assert out["failed"] >= 1 and out["done"] == 0
    assert q(db, "SELECT DISTINCT status FROM app.content_scan") == [("failed",)] and facts(settings, db) is None
    assert events(db, "content.scan_failed")


def test_failed_visits_are_not_analysed(queued, settings, db):  # noqa: F811
    bus = FakeBus()
    run_tick(settings, bus)
    for job in bus.jobs:
        fake_visit(settings, bus, job, status=503)
    run_tick(settings, bus)
    assert contentflow.tick(settings)["done"] == 0


def test_where_a_website_leads(db, settings):  # noqa: F811
    cap = {"hops": [{"host": "a.test", "registrable": "a.test"}, {"host": "x.b.test", "registrable": "b.test"}]}
    page = {"forms": [{"offsite": True, "target": "get.c.test"}, {"offsite": False, "target": "a.test"}]}
    pay = {"links": [{"landed_registrable": "d.test"}, {"landed_registrable": None}]}
    with score.connect(settings, "test") as conn:
        assert contentflow.leads_to(conn, None, None, None, "a.test") is None
        got = contentflow.leads_to(conn, cap, page, pay, "a.test")
        assert [(x["domain"], x["how"]) for x in got] == [("b.test", "redirect"), ("c.test", "form"), ("d.test", "payment link")]


@pytest.mark.parametrize("sql", ["UPDATE app.content_scan SET status = 'ok'", "DELETE FROM app.content_scan", "TRUNCATE app.content_scan"])
def test_content_scans_are_insert_only(queued, settings, db, sql):  # noqa: F811
    visit_all(settings, text=TEXT)
    contentflow.tick(settings)
    with scratch_db.connect("thadam_owner", db) as c, pytest.raises(psycopg.errors.RaiseException):
        c.execute(sql)


def test_the_37_parameters_over_the_api(queued, client, settings, clock, db):  # noqa: F811
    ind = website(db)
    as_role(client, settings, clock, "analyst")
    body = client.get(f"{API}/websites/{ind}/risk-profile").json()
    assert body["scored"] is False and body["counts"]["unknown"] == 37  # not scored: Unknown, never "not found"
    visit_all(settings, text=TEXT)
    drain(settings)
    while payflow.tick(settings, versions=lambda: {}, analyse=lambda **kw: payflow.payments.analyse(
            **kw, qr=lambda d: [], ocr=lambda d: []))["done"]:
        pass
    while score.tick(settings, store(settings)).get("done"):
        pass
    r = client.get(f"{API}/websites/{ind}/risk-profile")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert sum(body["counts"].values()) == 37 and [len(f["parameters"]) for f in body["families"]] == [9, 11, 10, 7]
    row = next(p for f in body["families"] for p in f["parameters"] if p["name"] == "Unrealistic offers or returns")
    assert row["state"] == "found" and "returns" in row["reasons"][0]["en"]
    as_role(client, settings, clock, "admin")
    assert client.get(f"{API}/websites/{ind}/risk-profile").status_code == 403


def test_the_sketch_search_uses_its_index(db):
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("SET enable_seqscan = off")
        plan = json.dumps(c.execute("EXPLAIN (FORMAT JSON) SELECT capture_id FROM app.content_scan WHERE sketch && %s::bigint[]",
                                    ([1, 2, 3],)).fetchone()[0])
    assert "content_scan_sketch" in plan and content.SKETCH_SIZE == 128
