"""F17 storage: visits -> payment scans -> findings, payment link visits, facts for the score, insert-only tables,
the shipped rule set. Fake capture service; the analysis is real on SYNTHETIC pages, with a fake OCR."""

import copy
import json

import psycopg
import pytest

from app import evidence, payflow, payments, score, scoring
from tests.authhelp import events, make_user
from tests.test_capture_flow import FakeBus, fake_visit, queued, run_tick, settings, store  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401 (fixtures)
from tests.test_intake import q
from tools import scratch_db

TEXT = ("Quick Profit trading\nPay by UPI to ravi.k77@labupi\nAccount name: Ravi Kumar (SYNTHETIC)\n"
        "Pay now https://go.hoplink-lab.test/p")


def analyse(**kw):
    return payments.analyse(**kw, qr=lambda d: [], ocr=lambda d: [])


def ptick(settings, **kw):  # noqa: F811
    return payflow.tick(settings, analyse=kw.get("analyse", analyse), versions=lambda: {"analyser": "test"})


def visit_all(settings, text=TEXT, html=None):  # noqa: F811
    bus = FakeBus()
    for _ in range(6):
        run_tick(settings, bus)
        for job in bus.jobs:
            fake_visit(settings, bus, job, title="Quick Profit", text=text)
        bus.jobs.clear()
    run_tick(settings, bus)


def website(db, value="https://quickprofit-trade.test/join"):
    return q(db, "SELECT id FROM app.indicator WHERE value_norm = %s", value)[0][0]


def facts(settings, db, value="https://quickprofit-trade.test/join"):  # noqa: F811
    with score.connect(settings, "test") as conn:
        return payflow.facts(conn, website(db, value))


def drain(settings):  # noqa: F811
    for _ in range(10):
        if not ptick(settings)["done"]:
            return


def test_a_visit_is_analysed_once_and_feeds_the_score(queued, settings, db):  # noqa: F811
    assert facts(settings, db) is None                                            # not analysed = Unknown
    visit_all(settings)
    drain(settings)
    n = q(db, "SELECT count(*) FROM app.payment_scan WHERE status = 'ok'")[0][0]
    assert n == q(db, "SELECT count(*) FROM app.capture WHERE outcome = 'success'")[0][0] > 0
    assert ptick(settings) == {"done": 0, "failed": 0}
    pay = facts(settings, db)
    assert pay["modes"] == ["upi"] and pay["findings"][0]["value"] == "ravi.k77@labupi"
    assert all(len(f["evidence_sha256"]) == 64 for f in pay["findings"])
    assert pay["used_elsewhere"][0]["other_websites"], "the same UPI ID is on the other fake sites"
    while score.tick(settings, store(settings)).get("done"):
        pass
    got = dict(q(db, "SELECT f.rule_code, f.result FROM app.flag_result f WHERE f.score_run_id = (SELECT max(id) FROM "
                     "app.score_run WHERE indicator_id = %s)", website(db)))
    assert got["P02"] is True and got["P03"] is True and got["I07"] is True and got["P12"] is False
    with score.connect(settings, "test") as conn:
        for (rid,) in q(db, "SELECT id FROM app.score_run"):
            assert score.verify_run(conn, store(settings), rid)["ok"]
    assert events(db, "payment.scanned")


def test_a_payment_link_gets_one_visit_and_is_not_followed_further(queued, settings, db):  # noqa: F811
    page = '<a href="https://go.hoplink-lab.test/p">Pay now</a>'
    visit_all(settings, text=page)
    drain(settings)
    assert q(db, "SELECT count(*) FROM app.capture_job WHERE reason = 'payment_link'")[0][0] == 1  # shared by all sites
    before = q(db, "SELECT count(*) FROM app.payment_link_visit")[0][0]
    visit_all(settings, text='<a href="https://deeper.test/pay">Pay</a>')
    drain(settings)
    assert q(db, "SELECT count(*) FROM app.payment_link_visit")[0][0] == before
    assert q(db, "SELECT count(*) FROM app.capture_job WHERE target_url LIKE '%%deeper%%'")[0][0] == 0
    link = facts(settings, db)["links"][0]
    assert link["url"] == "https://go.hoplink-lab.test/p" and link["outcome"] == "success" and link["landed_host"]


def test_offline_a_payment_link_is_not_visited(queued, settings, db):  # noqa: F811
    visit_all(settings, text='<a href="https://go.hoplink-lab.test/p">Pay now</a>')
    off = settings.model_copy(update={"network_mode": "offline"})
    drain(off)
    link = facts(settings, db)["links"][0]
    assert link["outcome"] == "not_attempted_offline" and link["landed_host"] is None


def test_a_failed_analysis_is_recorded_and_stays_unknown(queued, settings, db):  # noqa: F811
    def broken(**kw):
        raise RuntimeError("SYNTHETIC")

    visit_all(settings)
    out = ptick(settings, analyse=broken)
    assert out["failed"] >= 1 and out["done"] == 0
    assert set(q(db, "SELECT status, detail FROM app.payment_scan")) == {("failed", "RuntimeError")}
    assert q(db, "SELECT count(*) FROM app.payment_finding")[0][0] == 0 and facts(settings, db) is None
    assert events(db, "payment.scan_failed")


def test_failed_visits_are_not_analysed(queued, settings, db):  # noqa: F811
    bus = FakeBus()
    run_tick(settings, bus)
    for job in bus.jobs:
        fake_visit(settings, bus, job, status=503)
    run_tick(settings, bus)
    assert ptick(settings)["done"] == 0


def test_bundle_items_7_to_10_come_from_the_analysis(queued, settings, db):  # noqa: F811
    qr = ("upi://pay?pa=ravi.k77@labupi&pn=Ravi%20Kumar", b"\x89PNG\r\n\x1a\nSYNTHETIC")
    visit_all(settings)
    ptick(settings, analyse=lambda **kw: payments.analyse(**kw, qr=lambda d: [qr], ocr=lambda d: []))
    drain(settings)
    user = make_user(settings, "analyst")
    rid = q(db, "SELECT r.id FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id WHERE i.value_norm = %s",
            "https://quickprofit-trade.test/join")[0][0]
    with score.connect(settings, "test") as conn:
        conn.execute("SELECT set_config('app.user_id', %s, true)", (str(user["id"]),))
        bid = evidence.create(conn, settings, rid, user["id"])
        m = evidence.manifest_of(conn, settings, bid)
        conn.commit()
    by = {i["no"]: i for i in m["ps_items"]}
    assert by[7]["value"] == ["UPI", "UPI QR", "QR-code based payments"] and by[8]["status"] == "not available"
    assert by[9]["value"] == ["upi_vpa: ravi.k77@labupi (Ravi Kumar)", "upi_vpa: ravi.k77@labupi (Ravi Kumar (SYNTHETIC))"] \
        or any("ravi.k77@labupi" in v for v in by[9]["value"])
    assert by[10]["files"] == ["files/qr_01.png"]


def test_a_visit_without_an_analysis_gives_no_bundle_items(queued, settings, db):  # noqa: F811
    def broken(**kw):
        raise RuntimeError("SYNTHETIC")

    visit_all(settings)
    cap = q(db, "SELECT max(id) FROM app.capture WHERE outcome = 'success'")[0][0]
    with score.connect(settings, "test") as conn:
        assert payflow.bundle_facts(conn, None) is None and payflow.bundle_facts(conn, cap) is None
    ptick(settings, analyse=broken)
    with score.connect(settings, "test") as conn:
        assert payflow.bundle_facts(conn, cap) is None  # failed: "not available", never "no payment found"


def test_other_pages_of_the_same_website_are_not_another_website():
    values = ["https://quickprofit-trade.test/pay", "https://www.quickprofit-trade.test/", "quickprofit-trade.test", "https://instaloan-cash.test/apply"]
    assert payflow._other_sites(values, {"host": "quickprofit-trade.test"}) == ["https://instaloan-cash.test/apply"]


@pytest.mark.parametrize("table,col", [("app.payment_scan", "status"), ("app.payment_finding", "mode"),
                                       ("app.payment_link_visit", "link_url")])
def test_payment_tables_are_insert_only(queued, settings, db, table, col):  # noqa: F811
    visit_all(settings, text=TEXT + '<a href="https://go.hoplink-lab.test/p">Pay now</a>')
    drain(settings)
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0
        for sql in (f"UPDATE {table} SET {col} = {col}", f"DELETE FROM {table}"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(sql)


def test_lookups_are_labelled_and_complete(db):
    assert q(db, "SELECT code, label_ps, label_ta FROM cfg.payment_mode ORDER BY sort") == [tuple(m) for m in payments.MODES]
    rows = q(db, "SELECT name, rbi_status, source_ref, is_placeholder FROM cfg.gateway")
    assert all(p for *_, p in rows)
    assert {s for n, s, *_ in rows if "SYNTHETIC" not in n} == {"unlisted"}        # no real gateway is called legal or illegal


def test_ocr_findings_need_a_confidence_in_sql(queued, settings, db):  # noqa: F811
    visit_all(settings)
    drain(settings)
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO app.payment_finding (capture_id, mode, extractor, evidence_sha256) SELECT capture_id, "
                      "'upi', 'ocr', evidence_sha256 FROM app.payment_finding LIMIT 1")


# ------------------------------------------------------------------ the shipped rule set

def test_the_new_rule_set_is_active_after_the_upgrade(db):
    rows = q(db, "SELECT version, state::text, shipped, authored_by FROM cfg.rule_config ORDER BY version")
    assert rows[0] == (1, "retired", True, None) and rows[-1][1:] == ("active", True, None)


def test_the_app_cannot_pretend_a_rule_set_is_shipped(db, settings):  # noqa: F811
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO cfg.rule_config (version, body, note, shipped) VALUES (9, '{}', 'x', true)")
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO cfg.rule_config (version, body, note) VALUES (9, %s, 'x')",
                      (scoring.canonical(scoring.SEED_CONFIG),))
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT cfg.ship_rule_config('{}', 'x')")


def test_a_rule_set_the_wing_activated_is_never_replaced(db, settings):  # noqa: F811
    admin, reviewer = make_user(settings, "admin"), make_user(settings, "reviewer")
    mine = copy.deepcopy(scoring.SEED_CONFIG)
    mine["params"]["min_complaints"] = 4
    with score.connect(settings, "test") as conn:
        cid, version = score.create_config(conn, mine, admin["id"], "SYNTHETIC")
        conn.execute("SELECT set_config('app.user_id', %s, true)", (str(reviewer["id"]),))
        score.activate_config(conn, cid, reviewer["id"])
        conn.commit()
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute("SELECT cfg.ship_rule_config(%s, 'x')", (json.dumps({**mine, "note": "new"}),)).fetchone()[0] == 0
        assert c.execute("SELECT version FROM cfg.rule_config WHERE state = 'active'").fetchone()[0] == version
