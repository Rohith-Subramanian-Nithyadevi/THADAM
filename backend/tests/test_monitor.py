"""F23: monitoring of watched websites, the 11 PS (p) change types, alerts and their export. All data SYNTHETIC."""

import csv
import io
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app import monitor, payments, payflow
from tests.authhelp import API
from tests.test_capture_flow import FakeBus, fake_visit, queued, run_tick  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role
from tools import scratch_db

PAGE = "Quick Profit trading\nPay by UPI to {upi}\nAccount name: Ravi Kumar (SYNTHETIC)\n"


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="lab", blob_root=str(tmp_path / "blobs"),
                    capture_outbox=str(tmp_path / "outbox"), capture_host_gap_seconds=0)


# ------------------------------------------------------------------ the comparison, one test per PS (p) type

BEFORE = {"ip_change": ["10.0.0.1"], "dns_change": {"ns": ["ns1.a.test"], "cname": [], "mx": []},
          "hosting_change": ["AS64512 Lab"], "registrar_change": "Lab Registrar One",
          "ssl_certificate_change": "CA|01|2027", "website_content_change": "aa",
          "payment_gateway_change": ["checkout.okaypay-lab.test"], "payment_identifier_change": ["upi_vpa:a@labupi"],
          "new_related_domain": ["b.test"], "blacklist_status_change": "not_found",
          "availability_status_change": "success"}
AFTER = {"ip_change": ["10.0.0.2"], "dns_change": {"ns": ["ns9.b.test"], "cname": [], "mx": []},
         "hosting_change": ["AS64513 Spare"], "registrar_change": "Example Names Lab Ltd",
         "ssl_certificate_change": "CA|02|2027", "website_content_change": "bb",
         "payment_gateway_change": ["pay.shadowpay-lab.test"], "payment_identifier_change": ["upi_vpa:b@labupi"],
         "new_related_domain": ["b.test", "c.test"], "blacklist_status_change": "confirmed_blacklisted",
         "availability_status_change": "account_suspended"}


def test_the_eleven_types_are_the_ps_list_in_order(db):
    assert [r[0] for r in q(db, "SELECT code FROM cfg.change_type ORDER BY sort")] == list(monitor.TYPES)
    assert len(monitor.TYPES) == 11
    assert q(db, "SELECT count(*) FROM cfg.change_type WHERE NOT is_placeholder")[0][0] == 0


@pytest.mark.parametrize("t", monitor.TYPES)
def test_each_change_type_is_found(t):
    before = dict(BEFORE)
    after = {**BEFORE, t: AFTER[t]}
    got = monitor.compare(before, after)
    assert [c[0] for c in got] == [t]
    if t == "new_related_domain":
        assert got[0][2] == ["c.test"]          # only the domain that is new


@pytest.mark.parametrize("t", monitor.TYPES)
def test_unknown_on_either_side_is_never_a_change(t):
    unknown_after = {k: v for k, v in AFTER.items() if k != t}
    unknown_before = {k: v for k, v in BEFORE.items() if k != t}
    assert t not in [c[0] for c in monitor.compare(BEFORE, unknown_after)]
    assert t not in [c[0] for c in monitor.compare(unknown_before, AFTER)]


def test_a_related_domain_leaving_is_not_a_new_related_domain():
    assert monitor.compare({"new_related_domain": ["b.test", "c.test"]}, {"new_related_domain": ["b.test"]}) == []


def test_the_schedule_moves_by_at_most_ten_percent():
    now = datetime(2026, 12, 17, tzinfo=timezone.utc)
    import random
    r = random.Random(7)
    for tier, step in monitor.TIERS.items():
        for _ in range(50):
            gap = monitor.next_due(tier, now, r) - now
            assert step * 0.9 <= gap <= step * 1.1


# ------------------------------------------------------------------ a watched website end to end

def website(db, value="quickprofit-trade.test"):
    return q(db, "SELECT id FROM app.indicator WHERE value_norm = %s", value)[0][0]


def visit(settings, upi):
    bus = FakeBus()
    for _ in range(6):
        run_tick(settings, bus)
        for job in bus.jobs:
            fake_visit(settings, bus, job, title="Quick Profit", text=PAGE.format(upi=upi))
        bus.jobs.clear()
    run_tick(settings, bus)
    for _ in range(10):
        if not payflow.tick(settings, analyse=lambda **kw: payments.analyse(**kw, qr=lambda d: [], ocr=lambda d: []),
                            versions=lambda: {"analyser": "test"})["done"]:
            break


def later(minutes=31):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


@pytest.fixture()
def watched(queued, client, settings, db):  # noqa: F811
    r = client.post(f"{API}/monitor/targets", json={"website_id": website(db), "tier": "daily"})
    assert r.status_code == 201, r.text
    visit(settings, "ravi.k77@labupi")
    out = monitor.tick(settings, later())          # the lookup never answers in the tests: finished as incomplete
    assert out["finished"] == 1 and out["alerts"] == 0   # the first run is the baseline
    return r.json()["id"]


def test_watching_marks_the_site_under_monitoring_and_takes_a_baseline(watched, client, db):
    assert q(db, "SELECT count(*) FROM app.indicator_status_fact WHERE status = 'under_monitoring' "
                 "AND source = 'monitoring' AND valid_to IS NULL")[0][0] == 1
    run = q(db, "SELECT reason, status, state FROM app.monitor_run")[0]
    assert run[0] == "first" and run[1] == "incomplete"
    assert run[2]["payment_identifier_change"] == ["upi_vpa:ravi.k77@labupi"]
    assert "ip_change" not in run[2]               # no lookup answer = Unknown, not "no address"
    got = client.get(f"{API}/monitor/targets").json()["targets"]
    assert got[0]["website"] == "quickprofit-trade.test" and got[0]["tier"] == "daily"


def test_a_page_that_swaps_its_upi_id_raises_a_high_alert_on_the_next_run(watched, client, settings, db):
    assert client.post(f"{API}/monitor/targets/{watched}/check").status_code == 202
    assert client.post(f"{API}/monitor/targets/{watched}/check").status_code == 409   # one run at a time
    visit(settings, "other.desk@labupi")
    out = monitor.tick(settings, later())
    assert out["finished"] == 1
    got = client.get(f"{API}/alerts", params={"state": "open"}).json()["alerts"]
    pay = [a for a in got if a["type"] == "payment_identifier_change"]
    assert len(pay) == 1 and pay[0]["severity"] == "high"
    assert pay[0]["before"] == ["upi_vpa:ravi.k77@labupi"] and pay[0]["after"] == ["upi_vpa:other.desk@labupi"]
    assert {a["type"] for a in got} == {"payment_identifier_change", "website_content_change"}


def test_nothing_changed_means_no_alert(watched, client, settings):
    client.post(f"{API}/monitor/targets/{watched}/check")
    visit(settings, "ravi.k77@labupi")
    assert monitor.tick(settings, later())["alerts"] == 0


def test_acknowledge_once_and_export_csv_and_xlsx(watched, client, settings, db):
    client.post(f"{API}/monitor/targets/{watched}/check")
    visit(settings, "=HYPERLINK@labupi")
    monitor.tick(settings, later())
    aid = client.get(f"{API}/alerts").json()["alerts"][0]["id"]
    assert client.post(f"{API}/alerts/{aid}/acknowledge", json={"note": "seen"}).status_code == 204
    assert client.post(f"{API}/alerts/{aid}/acknowledge", json={}).status_code == 409
    r = client.get(f"{API}/alerts.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == list(monitor.HEAD) and len(rows) >= 2
    assert all(not c.startswith(("=", "+", "-", "@")) for row in rows[1:] for c in row)
    x = client.get(f"{API}/alerts.xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'alerts.exported'")[0][0] == 2


def test_stop_ends_the_status_and_schedules_nothing(watched, client, settings, db):
    assert client.patch(f"{API}/monitor/targets/{watched}", json={"active": False}).status_code == 204
    assert q(db, "SELECT count(*) FROM app.indicator_status_fact WHERE status = 'under_monitoring' "
                 "AND valid_to IS NULL")[0][0] == 0
    assert monitor.tick(settings, later(60 * 24 * 9))["started"] == 0
    assert client.post(f"{API}/monitor/targets/{watched}/check").status_code == 409


def test_a_due_target_is_checked_by_the_schedule(watched, settings, db):
    assert monitor.tick(settings, later(60 * 24 * 2))["started"] == 1
    assert q(db, "SELECT reason FROM app.monitor_run ORDER BY id DESC LIMIT 1")[0][0] == "scheduled"


def test_alerts_and_changes_cannot_be_altered(watched, client, settings, db):
    client.post(f"{API}/monitor/targets/{watched}/check")
    visit(settings, "other.desk@labupi")
    monitor.tick(settings, later())
    with scratch_db.connect("thadam_owner", db) as c:
        for sql in ("UPDATE app.alert SET severity = 'low'", "DELETE FROM app.alert",
                    "UPDATE app.change_event SET after = '[]'"):
            with pytest.raises(psycopg.errors.RaiseException):
                c.execute(sql)
            c.rollback()


@pytest.mark.parametrize("role,read,write", [("reviewer", 200, 202), ("auditor", 200, 403), ("admin", 403, 403)])
def test_who_may_read_and_act(watched, client, clock, settings, role, read, write):  # noqa: F811
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/alerts").status_code == read
    assert client.get(f"{API}/alerts.csv").status_code == read
    assert client.post(f"{API}/monitor/targets/{watched}/check").status_code == write


def test_export_cells_from_pages_can_never_become_formulas():
    alert = {"id": 1, "website": "a.test", "name_en": "Payment identifier change", "severity": "high",
             "before": "=1+1", "after": ["+cmd|' /C calc'!A0"], "detected_at": "2026-12-17T10:00:00",
             "state": "open", "acknowledged_by": None, "acknowledged_at": None, "note": "@SUM(A1)"}
    rows = list(csv.reader(io.StringIO(monitor.to_csv([alert]).decode("utf-8-sig"))))
    assert all(not c.startswith(("=", "+", "-", "@")) for c in rows[1])


def test_today_counts_open_alerts_by_level_and_watched_sites(watched, client, settings):
    """Stage 7 (B4): Today's alert numbers are the Monitoring lists' numbers."""
    assert client.post(f"{API}/monitor/targets/{watched}/check").status_code == 202
    visit(settings, "other.desk@labupi")
    monitor.tick(settings, later())
    d = client.get(f"{API}/dashboard").json()["monitoring"]
    open_ = client.get(f"{API}/alerts", params={"state": "open"}).json()["alerts"]
    assert d["open_alerts"] == len(open_) >= 2
    assert d["by_level"] == {k: sum(a["severity"] == k for a in open_) for k in ("high", "medium", "low")}
    targets = client.get(f"{API}/monitor/targets").json()["targets"]
    assert d["watched"] == 1 and d["next_check_at"] is not None
    assert datetime.fromisoformat(d["next_check_at"]) == datetime.fromisoformat(targets[0]["next_due_at"])
    first = open_[0]["id"]
    assert client.post(f"{API}/alerts/{first}/acknowledge", json={}).status_code == 204
    assert client.get(f"{API}/dashboard").json()["monitoring"]["open_alerts"] == len(open_) - 1
    # A watch that was stopped is no longer counted as watched.
    assert client.patch(f"{API}/monitor/targets/{watched}", json={"active": False}).status_code == 204
    assert client.get(f"{API}/dashboard").json()["monitoring"]["watched"] == 0
