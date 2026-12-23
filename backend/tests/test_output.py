"""F21: the 24-field record of PS section C: exact columns, Unknown stays Unknown, safe cells, the five actions."""

import csv
import io
import itertools
import re

import pytest

from app import output as O
from tests.authhelp import API, events
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, record_id, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import URL, as_role, decide, propose
from tools import scratch_db

PS_C = ["Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source",
        "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator",
        "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available",
        "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time"]  # typed from the PS, section C
OPEN = {"status": "new", "statuses": ["new"], "state": "under_review", "wall": None, "coverage": 80.0, "level": "low",
        "abstained": False, "listed": False, "illegal_gateway": False, "contact": True}


def test_the_24_columns_have_the_exact_ps_names_and_order():
    assert list(O.FIELDS) == PS_C and len(PS_C) == 24


# ------------------------------------------------------------------ Action Recommended (A13)

@pytest.mark.parametrize("change,want,rule", [
    ({}, "Monitor", 6),
    ({"level": "medium"}, "Verify", 5),
    ({"level": "high"}, "Verify", 5),
    ({"level": "high", "state": "confirmed"}, "Notice", 4),
    ({"level": "critical", "state": "modified"}, "Notice", 4),
    ({"level": "high", "state": "confirmed", "contact": False}, "Verify", 5),
    ({"level": "high", "listed": True}, "Block", 3),
    ({"level": "critical", "illegal_gateway": True, "state": "confirmed"}, "Block", 3),
    ({"level": "medium", "listed": True}, "Verify", 5),
    ({"level": "high", "listed": True, "coverage": 49.9}, "Verify", 2),
    ({"level": "high", "listed": True, "wall": "a CAPTCHA"}, "Verify", 2),
    ({"coverage": None, "level": None}, "Verify", 2),
    ({"level": None}, "Verify", 2),
    ({"level": "high", "listed": True, "abstained": True}, "Verify", 2),
    ({"level": "high", "state": "confirmed", "abstained": True}, "Notice", 4),
    ({"level": "critical", "listed": True, "state": "rejected"}, "Other", 1),
    ({"level": "critical", "state": "benign_false_positive"}, "Other", 1),
    ({"level": "high", "status": "whitelisted_benign"}, "Other", 1),
    ({"level": "high", "listed": True, "statuses": ["blacklisted", "previously_actioned"], "status": "blacklisted"}, "Other", 1),
])
def test_the_first_rule_that_fits_wins(change, want, rule):
    action, n, why = O.recommend({**OPEN, **change})
    assert (action, n) == (want, rule) and why.endswith(".")


def test_every_reason_has_a_tamil_text():
    seen = set()
    for level, listed, gateway, contact, state, abstained, coverage, wall in itertools.product(
            (None, "low", "medium", "high", "critical"), (True, False), (True, False), (True, False),
            ("under_review", "confirmed", "rejected"), (True, False), (None, 1.0, 99.0), (None, *O.WALLS.values())):
        seen.add(O.recommend({**OPEN, "level": level, "listed": listed, "illegal_gateway": gateway, "contact": contact,
                              "state": state, "abstained": abstained, "coverage": coverage, "wall": wall})[2])
    seen |= {O.recommend({**OPEN, **c})[2] for c in ({"status": "whitelisted_benign"}, {"statuses": ["previously_actioned"]})}
    assert len(seen) == 25
    for why in seen:
        ta = O.reason_ta(why)
        assert ta != why and not re.search(r"[A-Za-z]{3,}", ta.replace("CAPTCHA", "")), why
    assert O.reason_ta("Something new.") == "Something new."


def test_every_ps_action_can_be_reached():
    got = {O.recommend({**OPEN, **c})[0] for c in (
        {}, {"level": "medium"}, {"level": "high", "listed": True}, {"level": "high", "state": "confirmed"}, {"state": "rejected"})}
    assert got == set(O.ACTIONS) == {"Monitor", "Verify", "Block", "Notice", "Other"}


# ------------------------------------------------------------------ over the API

def fields(client, rid):
    r = client.get(f"{API}/records/{rid}/output")
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    assert [f["name"] for f in r.json()["fields"]] == PS_C
    return {f["name"]: f["value"] for f in r.json()["fields"]}


def test_nothing_checked_yet_is_unknown_never_no(queued, client, db):  # noqa: F811
    got = fields(client, record_id(db))
    for k in ("Website Type", "Fraud Type", "Blacklist Status", "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway",
              "Anonymous Transfer", "Suspicious Payment Indicator", "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage",
              "Risk Level"):
        assert got[k] == "Unknown", k
    assert got["Final URL"] == "Not visited yet" and got["Date/Time"] == "Not captured yet" and got["Evidence Available"] == "No"
    assert got["AI Confidence"] == "Not available" and got["Human Verification"] == "Pending" and got["Action Recommended"] == "Verify"


def test_a_visited_and_scored_website(visited, client, db):  # noqa: F811
    rid = record_id(db)
    got = fields(client, rid)
    ind = q(db, "SELECT indicator_id FROM app.record WHERE id = %s", rid)[0][0]
    run = client.get(f"{API}/websites/{ind}/score").json()["score"]
    assert got["URL"] == URL and got["Domain"] == "quickprofit-trade.test" and got["Final URL"].startswith("https://")
    assert got["Red-Flag Percentage"] == run["pct_label"] and got["Risk Level"].lower() == (run["level"] or "unknown")
    n = sum(1 for f in run["flags"] if f["applicable"] and f["result"] is True and f["family"] != "payment")
    assert got["Website Red Flags"].split(":")[0] == str(n)
    assert got["Evidence Available"] == "Yes" and got["Date/Time"].endswith(" IST")


def test_the_ai_is_named_as_a_suggestion_and_a_person_replaces_it(visited, client, db):  # noqa: F811
    rid = record_id(db)
    propose(db, rid)
    got = fields(client, rid)
    assert got["Website Type"].endswith("(AI suggestion, not confirmed)") and got["AI Confidence"].endswith("%")
    assert got["Human Verification"] == "Pending"
    decide(client, rid, "modify", website_type="fake_investment_trading", remarks="=SYNTHETIC remark")
    got = fields(client, rid)
    assert "AI" not in got["Website Type"] and got["Human Verification"] == "Confirmed" and got["Reviewer Remarks"] == "=SYNTHETIC remark"
    decide(client, rid, "mark_benign_false_positive")
    got = fields(client, rid)
    assert got["Human Verification"] == "Rejected" and got["Action Recommended"] == "Other"


def test_csv_has_exactly_the_24_columns_and_no_formula(visited, client, db):  # noqa: F811
    rid = record_id(db)
    decide(client, rid, "select_other_category", website_type="fake_investment_trading", remarks="=HYPERLINK(\"http://x.test\")")
    r = client.get(f"{API}/output-records.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'filename="SYNTHETIC-THADAM-records-' in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == PS_C and len(rows) == 7 and all(len(x) == 24 for x in rows)
    remark = next(x for x in rows[1:] if x[1] == URL)[21]
    assert remark.startswith("'=HYPERLINK")
    assert not [c for x in rows[1:] for c in x if c[:1] in "=+-@" and c]
    assert events(db, "output.exported")
    assert q(db, "SELECT payload->>'records', payload->>'format' FROM audit.event WHERE action = 'output.exported'") == [("6", "csv")]


def test_xlsx_sheets_hold_text_only(visited, client, db):  # noqa: F811
    from openpyxl import load_workbook

    decide(client, record_id(db), "select_other_category", website_type="fake_investment_trading", remarks="=1+1")
    r = client.get(f"{API}/output-records.xlsx")
    assert r.status_code == 200
    book = load_workbook(io.BytesIO(r.content))
    assert book.sheetnames == ["Output record", "Extended (PLACEHOLDER)", "Red flags", "Payment risk", "About"]
    assert [c.value for c in book["Output record"][1]] == PS_C
    assert not [c.coordinate for ws in book for row in ws.iter_rows() for c in row if c.data_type == "f"]
    assert len(book["Output record"]["A"]) == 7 and "Unknown" in {c.value for c in book["About"]["A"]}


def test_the_export_follows_the_queue_filters(visited, client, db):  # noqa: F811
    rid = record_id(db)
    decide(client, rid, "select_other_category", website_type="fake_investment_trading")
    rows = client.get(f"{API}/output-records.csv", params={"step": "to_approve"}).content.decode("utf-8-sig").splitlines()
    assert len(rows) == 2 and URL in rows[1]
    assert len(client.get(f"{API}/output-records.csv", params={"record_id": rid}).content.decode("utf-8-sig").splitlines()) == 2
    def count(**params):
        got = client.get(f"{API}/output-records.csv", params=params)
        return 0 if got.status_code == 404 else len(list(csv.reader(io.StringIO(got.content.decode("utf-8-sig"))))) - 1

    levels = [count(level=x) for x in ("critical", "high", "medium", "low", "not_scored")]
    assert count() == 6 and levels == [0, 0, 0, 0, 6]  # nothing is scored yet in this fixture
    assert count(batch_id=q(db, "SELECT max(id) FROM app.batch")[0][0]) == 6 and count(batch_id=999999) == 0
    r = client.get(f"{API}/output-records.csv", params={"find": "no-such-website"})
    assert r.status_code == 404 and r.json()["detail"] == "no_records"


def test_too_many_records_are_refused_not_cut(visited, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(O, "MAX_RECORDS", 5)
    r = client.get(f"{API}/output-records.csv")
    assert r.status_code == 413 and r.json()["detail"] == "too_many_records"


@pytest.mark.parametrize("role,code", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_export(queued, client, settings, clock, db, role, code):  # noqa: F811
    rid = record_id(db)
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/records/{rid}/output").status_code == code
    assert client.get(f"{API}/output-records.csv").status_code == code


def test_unknown_record(client, analyst):  # noqa: F811
    assert client.get(f"{API}/records/999999/output").status_code == 404


def rescore(db, ind, level, p08=False, coverage=80):
    """A SYNTHETIC newer score of the website: a copy of its stored one with another level."""
    with scratch_db.connect("thadam_owner", db) as c:
        def copy(table, where, args, **change):
            cols = [r[0] for r in c.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'app' AND "
                                            "table_name = %s AND column_name <> 'id' ORDER BY ordinal_position", (table,))]
            sel = ", ".join("%s" if k in change else k for k in cols)
            c.execute(f"INSERT INTO app.{table} ({', '.join(cols)}) SELECT {sel} FROM app.{table} WHERE {where}",
                      (*[change[k] for k in cols if k in change], *args))

        old = c.execute("SELECT max(id) FROM app.score_run WHERE indicator_id = %s", (ind,)).fetchone()[0]
        copy("score_run", "id = %s", (old,), level=level, coverage_pct=coverage)
        new = c.execute("SELECT max(id) FROM app.score_run WHERE indicator_id = %s", (ind,)).fetchone()[0]
        copy("flag_result", "score_run_id = %s AND rule_code <> 'P08'", (old,), score_run_id=new)
        copy("flag_result", "score_run_id = %s AND rule_code = 'P08'", (old,), score_run_id=new, applicable=True, result=p08)


def test_each_of_the_five_actions_comes_from_a_stored_record(visited, client, db):  # noqa: F811
    recs = q(db, "SELECT r.id, r.indicator_id, i.value_norm FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id "
                 "WHERE EXISTS (SELECT 1 FROM app.score_run s WHERE s.indicator_id = i.id) AND "
                 "app.primary_status(i.id)::text <> 'whitelisted_benign' ORDER BY r.id")
    mine = next(r for r in recs if r[2] == URL)
    rest = [r for r in recs if "quickprofit" not in r[2]]
    assert len(rest) >= 3
    low, medium, gateway = rest[:3]
    rescore(db, mine[1], "high")
    rescore(db, low[1], "low")
    rescore(db, medium[1], "medium")
    rescore(db, gateway[1], "high", p08=True)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("INSERT INTO app.registration_snapshot (domain_id, registrable, rdap_status, whois_status, registrar, abuse_email) "
                  "SELECT indicator_id, registrable, 'ok', 'ok', 'Lab Registrar One (SYNTHETIC)', 'abuse@lab-registrar-one.test' "
                  "FROM app.domain WHERE registrable = 'quickprofit-trade.test'")
    act = lambda r: fields(client, r[0])["Action Recommended"]  # noqa: E731
    assert act(low) == "Monitor" and act(medium) == "Verify" and act(gateway) == "Block"
    assert act(mine) == "Verify"                                                         # high, but nobody decided yet
    decide(client, mine[0], "select_other_category", website_type="fake_investment_trading")
    assert act(mine) == "Notice"
    decide(client, mine[0], "mark_benign_false_positive")
    assert act(mine) == "Other"
