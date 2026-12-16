"""F18: the 11 PS (h) parameters, on screen and in the export. SYNTHETIC lab pages only."""

import csv
import io

import pytest

from app import payreport as PR
from app import scoring as S
from app.sheets import safe_cell
from tests import test_payflow as flow
from tests.authhelp import events, make_user  # noqa: F401
from tests.test_capture_flow import queued, settings, store  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_intake import q
from tests.test_payments import AS_OF, facts_of, lab, scan
from tests.test_score_flow import as_role

API = "/api/v1"
PS_H = ["Payment Mode", "Payment Gateway", "Gateway Domain", "Beneficiary Information", "Anonymous Payment Indicator",
        "Suspicious Payment Indicator", "Illegal/Unauthorised Gateway Indicator", "Number of Payment Red Flags",
        "Payment Risk Percentage", "AI Explanation", "Human Verification"]
YN, MODES = {"Yes", "No", "Unknown"}, {"UPI", "Card", "Bank Transfer", "Gateway", "Crypto", "Other"}


def run_of(pay, human=None):
    r = S.score({**S.example_inputs(AS_OF), "payment": pay}, S.SEED_CONFIG)
    return {**r, "flags": [{**f, "human": (human or {}).get(f["rule_code"])} for f in r["flags"]]}


def values(pay, human=None):
    rep = PR.report(pay, run_of(pay, human))
    assert [p["name"] for p in rep["parameters"]] == PS_H
    return {p["code"]: p["value"] for p in rep["parameters"]}


def mark(state, current=True):
    return {"state": state, "current": current}


def test_the_11_parameters_have_the_exact_ps_names_and_order():
    assert list(PR.PARAMETERS) == PS_H and len(PR.CODES) == 11


@pytest.mark.parametrize("kind,want", [
    ("pay bank account", dict(payment_mode="Bank Transfer", payment_gateway="Not Identified", gateway_domain="Not available",
                              beneficiary="Visible", anonymous="No", suspicious="Yes", illegal_gateway="No")),
    ("pay authorised gateway", dict(payment_gateway="Identified", gateway_domain="checkout.okaypay-lab.test",
                                    illegal_gateway="No", anonymous="No", beneficiary="Not Visible")),
    ("pay unknown gateway", dict(payment_mode="Card / Gateway", payment_gateway="Not Identified",
                                 gateway_domain="secure.fastpay-lab.test", illegal_gateway="Requires Verification",
                                 suspicious="Yes")),
    ("pay listed illegal gateway", dict(payment_gateway="Identified", illegal_gateway="Yes", suspicious="Yes")),
    ("pay crypto only", dict(payment_mode="Crypto", anonymous="Yes", suspicious="Yes")),
    ("pay gift cards", dict(payment_mode="Other", anonymous="Yes", suspicious="Yes")),
])
def test_values_for_each_lab_pattern(kind, want):
    page = {"card": 1} if kind == "pay unknown gateway" else None  # the browser's count of card number boxes
    got = values(facts_of(lab(kind, elements=page)))
    assert {k: got[k] for k in want} == want


@pytest.mark.parametrize("kind", ["pay bank account", "pay authorised gateway", "pay unknown gateway", "pay crypto only",
                                  "pay listed illegal gateway", "pay gift cards", "pay abroad or cash"])
def test_every_value_is_in_the_ps_value_set(kind):
    v = values(facts_of(lab(kind)))
    assert set(v["payment_mode"].split(" / ")) <= MODES
    assert v["payment_gateway"] in ("Identified", "Not Identified") and v["beneficiary"] in ("Visible", "Not Visible")
    assert v["anonymous"] in YN and v["suspicious"] in YN
    assert v["illegal_gateway"] in ("Yes", "No", "Requires Verification")
    assert v["red_flags"].isdigit()
    pct = v["risk_pct"]
    assert pct == "Not enough data" or (pct.endswith("%") and 0 <= float(pct[:-1]) <= 100)
    assert v["human"] in ("Pending", "Confirmed", "Rejected")


def test_a_website_that_was_not_analysed_is_unknown_never_no():
    rep = PR.report(None, run_of(None))
    v = {p["code"]: p["value"] for p in rep["parameters"]}
    for code in ("payment_mode", "payment_gateway", "gateway_domain", "beneficiary", "anonymous", "suspicious",
                 "illegal_gateway", "red_flags", "risk_pct"):
        assert v[code] == "Unknown", code
    assert "not analysed" in v["explanation"] and v["human"] == "Pending" and rep["analysed"] is False
    v = {p["code"]: p["value"] for p in PR.report(None, None)["parameters"]}
    assert v["risk_pct"] == v["red_flags"] == "Unknown"


def test_no_payment_on_the_page_is_said_plainly():
    v = values(facts_of(scan("<p>Garden tips</p>")))
    assert (v["payment_mode"], v["risk_pct"], v["red_flags"], v["anonymous"], v["suspicious"]) == (
        "None found", "Not applicable", "0", "No", "No")


def test_an_open_question_keeps_suspicious_unknown():
    flags = [{"applicable": True, "result": r} for r in (False, None)]
    assert PR._any_flag(flags) is None and PR._any_flag(flags[:1]) is False
    assert PR._any_flag(flags + [{"applicable": True, "result": True}]) is True


def test_the_number_and_explanation_list_every_flag_with_its_reason():
    pay = facts_of(lab("pay gift cards"))
    run, v = run_of(pay), values(pay)
    red = [f for f in run["flags"] if f["family"] == "payment" and f["result"] is True]
    assert int(v["red_flags"]) == len(red) == run["payment_flag_count"]
    for f in red:
        assert f"{f['rule_code']}: {f['reason_en']}" in v["explanation"]
    assert v["risk_pct"] == f"{run['payment_risk_pct']}%"


def test_human_verification_needs_a_mark_on_every_red_flag():
    pay = facts_of(lab("pay gift cards"))
    red = [f["rule_code"] for f in run_of(pay)["flags"] if f["family"] == "payment" and f["result"] is True]
    assert len(red) >= 2
    assert values(pay)["human"] == "Pending"
    assert values(pay, {red[0]: mark("confirmed")})["human"] == "Pending"
    assert values(pay, {c: mark("confirmed") for c in red})["human"] == "Confirmed"
    assert values(pay, {c: mark("rejected") for c in red})["human"] == "Rejected"
    assert values(pay, {c: mark("confirmed" if c == red[0] else "rejected") for c in red})["human"] == "Confirmed"
    assert values(pay, {c: mark("confirmed", current=False) for c in red})["human"] == "Pending"  # an older score


@pytest.mark.parametrize("bad", ["=1+1", "+91", "-2", "@x", "\t=1", "\r=1", "\n=1", "  =HYPERLINK(1)", "\uff1dA1"])
def test_cells_that_could_start_a_formula_are_neutralised(bad):
    assert safe_cell(bad).startswith("'")


def test_long_cells_are_cut_also_when_neutralised():
    assert len(safe_cell("x" * 40_000)) == len(safe_cell("=" * 40_000)) == 32_000


def test_ordinary_cells_are_unchanged():
    assert safe_cell("Kumar = Co") == "Kumar = Co" and safe_cell(None) == "" and safe_cell(5) == "5"
    assert safe_cell("a\x00b") == "ab"


# ------------------------------------------------------------------ the API

@pytest.fixture()
def analysed(queued, settings, db):  # noqa: F811
    flow.visit_all(settings)
    flow.drain(settings)
    while flow.score.tick(settings, store(settings)).get("done"):
        pass
    return flow.website(db)


def test_screen_and_export_show_the_same_11_values(analysed, client, settings, clock, db):  # noqa: F811
    as_role(client, settings, clock, "analyst")
    r = client.get(f"{API}/websites/{analysed}/payment")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert [p["name"] for p in body["parameters"]] == PS_H
    shown = {p["code"]: p["value"] for p in body["parameters"]}
    assert shown["payment_mode"] == "UPI" and shown["beneficiary"] == "Visible" and shown["suspicious"] == "Yes"
    f = body["findings"][0]
    assert f["value"] == "ravi.k77@labupi" and len(f["evidence_sha256"]) == 64 and f["mode_label"]["en"] == "UPI"
    r = client.get(f"{API}/websites/{analysed}/payment.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    head, row = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert head == ["URL", *PS_H] and row[1:] == [p["value"] for p in body["parameters"]]
    assert events(db, "payment.exported")


def test_a_hostile_name_cannot_become_a_formula_in_the_export(analysed):
    out = PR.to_csv("https://x.test/", ['=cmd|"/c calc"!A1', "ok"]).decode("utf-8-sig")
    assert list(csv.reader(io.StringIO(out)))[1][1].startswith("'=")


def test_a_persons_mark_is_shown_at_once(analysed, client, settings, clock):  # noqa: F811
    as_role(client, settings, clock, "reviewer")
    body = client.get(f"{API}/websites/{analysed}/payment").json()
    red = [f for f in body["flags"] if f["result"] is True]
    assert red and all(f["reason_en"] and f["reason_ta"] for f in red)
    for f in red:
        r = client.post(f"{API}/flags/{f['id']}/confirmation", json={"state": "confirmed"})
        assert r.status_code in (200, 201), r.text
    body = client.get(f"{API}/websites/{analysed}/payment").json()
    assert body["parameters"][10]["value"] == "Confirmed"


def test_who_may_read_it(analysed, client, settings, clock, db):  # noqa: F811
    for role, code in (("auditor", 200), ("admin", 403)):
        as_role(client, settings, clock, role)
        assert client.get(f"{API}/websites/{analysed}/payment").status_code == code
        assert client.get(f"{API}/websites/{analysed}/payment.csv").status_code == code
    as_role(client, settings, clock, "analyst")
    assert client.get(f"{API}/websites/999999/payment").status_code == 404
    upi = q(db, "SELECT id FROM app.indicator WHERE type = 'upi_vpa' LIMIT 1")[0][0]
    assert client.get(f"{API}/websites/{upi}/payment").status_code == 422
