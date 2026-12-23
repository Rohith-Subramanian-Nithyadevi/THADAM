"""F11 scorer (app/scoring.py): a pure function of (input snapshot, rule config). No database, no network.

Golden vectors with exact expected numbers (PS (j)), three-valued flags, levels and hard rules, the config hash, the
seed rule set (44 rules from the PS lists, DECISIONS A16) and each detector built so far.
"""

import copy
import json
from decimal import Decimal

import pytest

from app import scoring as S

AS_OF = "2026-12-13T00:00:00+00:00"


def cfg(rules, levels=None, hard=None, params=None):
    return {
        "schema": S.CONFIG_SCHEMA,
        "levels": levels or [{"level": "low", "min_pct": 0}, {"level": "medium", "min_pct": 25},
                             {"level": "high", "min_pct": 50}, {"level": "critical", "min_pct": 75}],
        "params": params or dict(S.SEED_CONFIG["params"]),
        "rules": rules,
        "hard_rules": hard or [],
    }


def rule(code, weight, detector, family="domain_infrastructure", **kw):
    r = {"code": code, "family": family, "ps_reference": f"SYNTHETIC rule {code}", "title_en": f"Rule {code}",
         "title_ta": f"விதி {code}", "weight": weight, "detector": detector, "applies_to": "all"}
    r.update(kw)
    return r


# Test-only detectors: their result is read from the inputs, so a vector of results can be scored directly.
@pytest.fixture(autouse=True)
def fixed_detectors(monkeypatch):
    def make(name):
        def det(inputs, params):
            v = inputs.get("fixed", {}).get(name)
            return S.Outcome(v, f"fixed {v}", f"நிலை {v}", [])
        return det
    for n in ("t_a", "t_b", "t_c", "t_d", "t_p1", "t_p2"):
        monkeypatch.setitem(S.DETECTORS, n, make(n))


def run(results: dict, rules, **kw):
    return S.score({"schema": S.INPUTS_SCHEMA, "as_of": AS_OF, "fixed": results}, cfg(rules, **kw))


# ------------------------------------------------------------------ golden vectors (PS (j))

def test_golden_vector_exact_numbers():
    rules = [rule("A", 5, "t_a"), rule("B", 3, "t_b"), rule("C", 2, "t_c")]
    r = run({"t_a": True, "t_b": False, "t_c": None}, rules)
    assert (r["applicable_count"], r["evaluated_count"], r["triggered_count"]) == (3, 2, 1)
    assert (r["applicable_weight"], r["evaluated_weight"], r["triggered_weight"]) == (10, 8, 5)
    assert r["weighted_score"] == Decimal("0.62500")
    assert r["red_flag_pct"] == Decimal("62.50")
    assert r["coverage_pct"] == Decimal("80.00")
    assert r["level"] == "high" and r["hard_rule_code"] is None
    assert [f["result"] for f in r["flags"]] == [True, False, None]


def test_unknown_changes_coverage_not_the_percentage():
    base = [rule("A", 5, "t_a"), rule("B", 3, "t_b")]
    r1 = run({"t_a": True, "t_b": False}, base)
    r2 = run({"t_a": True, "t_b": False, "t_c": None}, base + [rule("C", 7, "t_c")])
    assert r1["red_flag_pct"] == r2["red_flag_pct"] == Decimal("62.50")
    assert r1["coverage_pct"] == Decimal("100.00") and r2["coverage_pct"] == Decimal("53.33")


@pytest.mark.parametrize("level,coverage,shown", [
    ("low", 13.16, None), ("low", 49.99, None), ("low", None, None), ("low", 50, "low"), ("low", 90, "low"),
    ("medium", 10, "medium"), ("high", 10, "high"), ("critical", 10, "critical"), (None, 90, None)])
def test_low_is_shown_only_when_enough_was_checked(level, coverage, shown):
    """C51: "Low" with 5 of 44 checks done reads as safe. A level that rests on found red flags always stands."""
    assert S.shown_level(level, coverage) == shown


def test_nothing_evaluated_is_not_enough_data_never_zero():
    r = run({"t_a": None, "t_b": None}, [rule("A", 5, "t_a"), rule("B", 3, "t_b")])
    assert r["weighted_score"] is None and r["red_flag_pct"] is None and r["level"] is None
    assert r["coverage_pct"] == Decimal("0.00")
    assert S.pct_label(r["red_flag_pct"]) == "Not enough data"


def test_all_false_is_zero_percent_and_low():
    r = run({"t_a": False}, [rule("A", 5, "t_a")])
    assert r["red_flag_pct"] == Decimal("0.00") and r["level"] == "low"


def test_rounding_is_half_up_on_the_exact_value():
    r = run({"t_a": True, "t_b": False, "t_c": False}, [rule("A", 1, "t_a"), rule("B", 1, "t_b"), rule("C", 1, "t_c")])
    assert r["red_flag_pct"] == Decimal("33.33") and r["weighted_score"] == Decimal("0.33333")
    r = run({"t_a": True, "t_b": True, "t_c": False}, [rule("A", 1, "t_a"), rule("B", 1, "t_b"), rule("C", 1, "t_c")])
    assert r["red_flag_pct"] == Decimal("66.67") and r["weighted_score"] == Decimal("0.66667")
    r = run({"t_a": True, "t_b": False}, [rule("A", 1, "t_a"), rule("B", 7, "t_b")])
    assert r["red_flag_pct"] == Decimal("12.50")


@pytest.mark.parametrize("t,f,pct,ws", [(1, 31, "3.13", "0.03125"),     # 3.125 exactly: half-up, not half-even 3.12
                                        (1, 63, "1.56", "0.01563"),     # 0.015625 exactly: half-up, not 0.01562
                                        (3, 29, "9.38", "0.09375")])    # 9.375 exactly
def test_exact_halves_round_up(t, f, pct, ws):
    r = run({"t_a": True, "t_b": False}, weighted(t, f))
    assert (r["red_flag_pct"], r["weighted_score"]) == (Decimal(pct), Decimal(ws))


def weighted(t: int, f: int) -> list:
    """Rules whose TRUE weights sum to t and FALSE weights to f (each weight 1..10)."""
    out, k = [], 0
    for n, det in ((t, "t_a"), (f, "t_b")):
        while n:
            w = min(n, 10)
            out.append(rule(f"R{k}", w, det))
            n, k = n - w, k + 1
    return out


@pytest.mark.parametrize("t,f,level", [(1, 4, "low"), (1, 3, "medium"), (24, 76, "low"), (49, 51, "medium"),
                                       (99, 101, "medium"), (1, 1, "high"), (74, 26, "high"), (3, 1, "critical"),
                                       (1, 0, "critical")])
def test_level_boundaries_use_the_exact_value(t, f, level):
    assert run({"t_a": True, "t_b": False}, weighted(t, f))["level"] == level


def test_level_is_decided_on_the_exact_value_not_the_rounded_one():
    # 10/41 = 24.390243...% -> shown 24.39; a threshold of 24.3903 is above the exact value
    rules = weighted(10, 31)
    levels = [{"level": "low", "min_pct": 0}, {"level": "medium", "min_pct": "24.3903"},
              {"level": "high", "min_pct": 50}, {"level": "critical", "min_pct": 75}]
    r = run({"t_a": True, "t_b": False}, rules, levels=levels)
    assert r["red_flag_pct"] == Decimal("24.39") and r["level"] == "low"
    levels[1]["min_pct"] = "24.3902"
    assert run({"t_a": True, "t_b": False}, rules, levels=levels)["level"] == "medium"


def test_hard_rule_raises_the_level_and_is_recorded():
    rules = [rule("A", 1, "t_a"), rule("B", 9, "t_b")]
    hard = [{"code": "H1", "rule": "A", "min_level": "high", "description": "SYNTHETIC hard rule"}]
    r = run({"t_a": True, "t_b": False}, rules, hard=hard)
    assert r["red_flag_pct"] == Decimal("10.00") and r["level"] == "high" and r["hard_rule_code"] == "H1"


def test_hard_rule_never_lowers_a_level():
    rules = [rule("A", 9, "t_a"), rule("B", 1, "t_b")]
    hard = [{"code": "H1", "rule": "A", "min_level": "medium", "description": "x"}]
    r = run({"t_a": True, "t_b": False}, rules, hard=hard)
    assert r["level"] == "critical" and r["hard_rule_code"] is None


def test_hard_rule_sets_a_level_when_nothing_else_is_known():
    rules = [rule("A", 5, "t_a"), rule("B", 5, "t_b")]
    hard = [{"code": "H1", "rule": "A", "min_level": "high", "description": "x"}]
    r = run({"t_a": True, "t_b": None}, rules, hard=hard)
    assert r["level"] == "critical"   # 5/5 = 100%
    r = run({"t_a": None, "t_b": None}, rules, hard=hard)
    assert r["level"] is None and r["hard_rule_code"] is None   # an UNKNOWN rule fires no hard rule


def test_payment_percentage_uses_payment_rules_only():
    rules = [rule("A", 5, "t_a"), rule("P1", 4, "t_p1", family="payment"), rule("P2", 4, "t_p2", family="payment")]
    r = run({"t_a": True, "t_p1": True, "t_p2": False}, rules)
    assert r["payment_risk_pct"] == Decimal("50.00")
    assert r["red_flag_pct"] == Decimal("69.23")
    assert (r["payment_flag_count"], r["website_flag_count"]) == (1, 1)
    r = run({"t_a": True, "t_p1": None, "t_p2": None}, rules)
    assert r["payment_risk_pct"] is None


def test_payment_rules_apply_only_when_a_payment_mode_may_exist():
    rules = [rule("A", 5, "t_a"), rule("P1", 4, "t_p1", family="payment", applies_to="payment_mode")]
    inputs = {"schema": S.INPUTS_SCHEMA, "as_of": AS_OF, "fixed": {"t_a": True, "t_p1": None}}
    # payment modes not checked yet (F17): the rule counts, as UNKNOWN
    r = S.score(dict(inputs, payment=None), cfg(rules))
    assert r["flags"][1]["applicable"] is True and r["applicable_count"] == 2
    # checked and none found: not applicable
    r = S.score(dict(inputs, payment={"modes": []}), cfg(rules))
    assert r["flags"][1]["applicable"] is False and r["flags"][1]["result"] is None
    assert r["applicable_count"] == 1 and r["coverage_pct"] == Decimal("100.00")


def test_score_is_deterministic_and_survives_a_json_round_trip():
    inputs = S.example_inputs(AS_OF)
    a = S.score(inputs, S.SEED_CONFIG)
    b = S.score(json.loads(S.canonical(inputs)), json.loads(S.canonical(S.SEED_CONFIG)))
    assert a == b


# ------------------------------------------------------------------ config: hash and checks

def test_config_hash_is_canonical():
    c = copy.deepcopy(S.SEED_CONFIG)
    shuffled = json.loads(json.dumps(c, sort_keys=False))
    shuffled = dict(reversed(list(shuffled.items())))
    assert S.config_hash(c) == S.config_hash(shuffled)
    assert S.canonical(c) == S.canonical(shuffled)


def test_changing_one_weight_changes_the_hash():
    c = copy.deepcopy(S.SEED_CONFIG)
    before = S.config_hash(c)
    c["rules"][0]["weight"] += 1 if c["rules"][0]["weight"] < 10 else -1
    assert S.config_hash(c) != before


@pytest.mark.parametrize("change,needle", [
    (lambda c: c["rules"][0].update(weight=0), "weight"),
    (lambda c: c["rules"][0].update(weight=11), "weight"),
    (lambda c: c["rules"][0].update(weight=True), "weight"),
    (lambda c: c["rules"][0].update(weight=2.5), "weight"),
    (lambda c: c["rules"][1].update(code=c["rules"][0]["code"]), "duplicate"),
    (lambda c: c["rules"][0].update(detector="no_such_detector"), "detector"),
    (lambda c: c["rules"][0].update(detector="not_built", needs=None), "needs"),
    (lambda c: c["rules"][0].update(family="other"), "family"),
    (lambda c: c["rules"][0].update(applies_to="sometimes"), "applies_to"),
    (lambda c: c["levels"].reverse(), "levels"),
    (lambda c: c["levels"][0].update(min_pct=5), "levels"),
    (lambda c: c["levels"][1].update(min_pct=60), "levels"),          # starts at 0 but medium above high
    (lambda c: c["levels"][2].update(min_pct=25), "levels"),          # two levels at the same point
    (lambda c: c["hard_rules"].append({"code": "H9", "rule": "ZZ99", "min_level": "high", "description": "x"}),
     "hard rule"),
    (lambda c: c["hard_rules"][0].update(min_level="severe"), "hard rule"),
    (lambda c: c["params"].update(recent_registration_days=1.5), "float"),
    (lambda c: c.update(schema="rule-config-0"), "schema"),
    (lambda c: c["rules"].clear(), "rules"),
    (lambda c: c["rules"][0].update(title_en=""), "title"),
    (lambda c: c.update(extra=1), "unknown key"),
])
def test_bad_configs_are_refused_with_a_reason(change, needle):
    c = copy.deepcopy(S.SEED_CONFIG)
    change(c)
    errors = S.validate_config(c)
    assert errors and any(needle in e for e in errors), errors


def test_the_seed_config_is_valid():
    assert S.validate_config(S.SEED_CONFIG) == []


# ------------------------------------------------------------------ the seed rule set (44 rules, A16)

PS_DOMAIN = ["Domain recently registered", "Domain registration information unavailable/privacy protected",
             "Suspicious or frequently changing infrastructure", "Hosting/IP associated with known malicious infrastructure",
             "Multiple suspicious domains on common infrastructure", "Look-alike/typosquatting characteristics",
             "Blacklist/threat-intelligence match", "Suspicious SSL/certificate characteristics",
             "Frequent DNS/IP changes"]
PS_CONTENT = ["False or misleading claims", "Fake government/financial/institutional identity",
              "Unrealistic offers or returns", "Urgent payment demands", "Requests for sensitive information",
              "Fake customer-support/contact information", "Fake login or credential collection pages",
              "Inconsistent branding/domain identity", "Suspicious redirects",
              "Newly created website with high-risk content", "Content matching previously reported fraudulent websites"]
PS_PAYMENT = ["Anonymous fund transfer mechanisms", "Payment instructions directing users to personal/individual bank accounts",
              "Payment to unrelated third-party accounts", "UPI IDs inconsistent with the claimed business/entity",
              "Multiple unrelated UPI IDs/accounts", "Payment links redirecting to unknown or suspicious domains",
              "Suspicious or unidentified payment gateways", "Illegal or unauthorised payment gateway integration",
              "Payment gateway/domain mismatch", "Payment pages hosted on a different suspicious domain",
              "Cryptocurrency-only or difficult-to-trace payment requests",
              "Requests for payment through gift cards/vouchers", "QR codes with unidentified beneficiary information",
              "Payment methods inconsistent with the claimed nature of business",
              "Repeated changes in payment identifiers",
              "Payment details embedded in images/text rather than through a recognised payment interface"]
PS_INTEL = ["Previous NCRP complaints", "Previous internal reports", "Previous blocking/takedown action",
            "Association with blacklisted domains", "Association with known malicious infrastructure",
            "Similarity to known fraudulent websites", "Repeated use of the same payment identifiers"]

BUILT = {"D01": "recent_registration", "D02": "registration_hidden", "D03": "infrastructure_change",
         "D05": "shared_with_suspicious", "D06": "lookalike", "D07": "blacklist_listed", "D08": "certificate",
         "D09": "ip_change", "C09": "redirect_offsite", "I01": "prior_complaints", "I02": "internal_reports",
         "I03": "prior_action", "I04": "blacklisted_neighbour"}
BUILT.update(S.payrules.BUILT)  # F17
BUILT.update(S.contentrules.BUILT)  # F19


def test_seed_has_the_44_ps_rules_in_order_with_verbatim_references():
    rules = S.SEED_CONFIG["rules"]
    assert len(rules) == 44
    by = {}
    for r in rules:
        by.setdefault(r["code"][0], []).append(r)
    assert [r["ps_reference"] for r in by["D"]] == PS_DOMAIN
    assert [r["ps_reference"] for r in by["C"]] == PS_CONTENT
    assert [r["ps_reference"] for r in by["P"]] == PS_PAYMENT
    assert [r["ps_reference"] for r in by["I"]] == PS_INTEL
    assert [r["code"] for r in by["X"]] == ["X01"] and "Not in the PS" in by["X"][0]["ps_reference"]
    assert {r["family"] for r in by["P"]} == {"payment"} and all(r["applies_to"] == "payment_mode" for r in by["P"])
    assert {r["family"] for r in by["C"] + by["X"]} == {"website_content"}
    assert {r["family"] for r in by["I"]} == {"intelligence_correlation"}
    assert {r["family"] for r in by["D"]} == {"domain_infrastructure"}
    for r in rules:
        assert 1 <= r["weight"] <= 10 and r["title_en"] and r["title_ta"]


def test_seed_detectors_all_44_are_built():
    rules = {r["code"]: r for r in S.SEED_CONFIG["rules"]}
    assert {c: r["detector"] for c, r in rules.items() if r["detector"] != "not_built"} == BUILT
    assert len(BUILT) == 44 and not any("needs" in r for r in rules.values())


def test_seed_levels_hard_rules_and_placeholder_label():
    c = S.SEED_CONFIG
    assert [(l["level"], l["min_pct"]) for l in c["levels"]] == [("low", 0), ("medium", 25), ("high", 50),
                                                                ("critical", 75)]
    assert [(h["code"], h["rule"], h["min_level"]) for h in c["hard_rules"]] == [("H1", "D07", "high"),
                                                                              ("H2", "P08", "high")]
    assert "PLACEHOLDER" in c["note"]


def test_a_rule_waiting_for_its_feature_is_unknown_with_the_reason():
    r = S.score(S.example_inputs(AS_OF), S.SEED_V2)  # v2 still waits for F19
    c01 = next(f for f in r["flags"] if f["rule_code"] == "C01")
    assert c01["applicable"] is True and c01["result"] is None
    assert "not built yet" in c01["reason_en"] and "F19" in c01["reason_en"] and c01["reason_ta"]
    assert len(r["flags"]) == 44
    for f in r["flags"]:
        assert f["reason_en"] and f["reason_ta"], f


# ------------------------------------------------------------------ detectors on facts (F08, F09, F10)

def facts(**kw):
    base = S.example_inputs(AS_OF)
    base.update(kw)
    return base


def flag(inputs, code):
    r = S.score(inputs, S.SEED_CONFIG)
    return next(f for f in r["flags"] if f["rule_code"] == code)


REG_OK = {"rdap_status": "ok", "whois_status": "ok", "created_on": "2026-11-18", "registrant": "Lab Org",
          "privacy_protected": False, "at": AS_OF}


@pytest.mark.parametrize("reg,expected", [
    ({**REG_OK, "created_on": "2026-11-18"}, True),     # 25 days
    ({**REG_OK, "created_on": "2026-09-15"}, True),     # 89 days
    ({**REG_OK, "created_on": "2026-09-14"}, False),    # 90 days: not "under 90"
    ({**REG_OK, "created_on": "2020-01-01"}, False),
    ({**REG_OK, "created_on": None}, None),
    ({**REG_OK, "rdap_status": "offline", "whois_status": "offline", "created_on": None}, None),
    (None, None),
])
def test_d01_recent_registration(reg, expected):
    f = flag(facts(registration=reg), "D01")
    assert f["result"] is expected, f
    if expected is not None:
        assert reg["created_on"] in f["reason_en"]


@pytest.mark.parametrize("reg,expected", [
    ({**REG_OK, "privacy_protected": True, "registrant": "Privacy service"}, True),
    ({**REG_OK, "registrant": None, "privacy_protected": None}, True),
    (REG_OK, False),
    ({**REG_OK, "rdap_status": "timeout", "whois_status": "offline"}, None),
    ({**REG_OK, "rdap_status": "no_record", "whois_status": "no_record", "registrant": None}, None),
    (None, None),
])
def test_d02_registration_hidden(reg, expected):
    assert flag(facts(registration=reg), "D02")["result"] is expected


def lookup(at, a=("10.0.0.1",), ns=("ns1.lab-dns.test",), status="ok"):
    return {"status": status, "at": at, "a": list(a), "aaaa": [], "ns": list(ns)}


@pytest.mark.parametrize("history,d09,d03", [
    ([lookup("2026-12-12T00:00:00+00:00")], None, None),                       # one lookup: cannot tell
    ([lookup("2026-12-01T00:00:00+00:00"), lookup("2026-12-12T00:00:00+00:00")], False, False),
    ([lookup("2026-12-01T00:00:00+00:00"), lookup("2026-12-12T00:00:00+00:00", a=("10.0.0.2",))], True, False),
    ([lookup("2026-12-01T00:00:00+00:00"), lookup("2026-12-12T00:00:00+00:00", ns=("ns9.other.test",))], False, True),
    # the change is older than the window (30 days): only one lookup inside it
    ([lookup("2026-10-01T00:00:00+00:00", a=("10.0.0.9",)), lookup("2026-12-12T00:00:00+00:00")], None, None),
    # failed lookups do not count as a change
    ([lookup("2026-12-01T00:00:00+00:00"), lookup("2026-12-05T00:00:00+00:00", a=(), status="timeout"),
      lookup("2026-12-12T00:00:00+00:00")], False, False),
])
def test_d09_ip_changes_and_d03_infrastructure_changes(history, d09, d03):
    inp = facts(dns=history)
    assert flag(inp, "D09")["result"] is d09
    assert flag(inp, "D03")["result"] is d03


@pytest.mark.parametrize("neighbours,cdn,d05,i04", [
    ([], "none", False, False),
    ([{"domain": "a.test", "statuses": ["new"]}], "none", False, False),
    ([{"domain": "a.test", "statuses": ["previously_reported"]}], "none", True, False),
    ([{"domain": "a.test", "statuses": ["under_monitoring"]}], "none", False, False),   # C65
    ([{"domain": "a.test", "statuses": ["blacklisted"]}], "none", True, True),
    ([{"domain": "a.test", "statuses": ["blacklisted"]}], "yes", None, None),   # a shared CDN address means nothing
    (None, "unknown", None, None),                                               # no answered DNS
])
def test_d05_and_i04_shared_infrastructure(neighbours, cdn, d05, i04):
    inp = facts(neighbours=neighbours, cdn=cdn)
    assert flag(inp, "D05")["result"] is d05
    assert flag(inp, "I04")["result"] is i04


def test_d06_lookalike():
    m = [{"matched_domain": "labbank.test", "method": "edit_distance", "score": "0.9500", "brand": "Lab Bank (SYNTHETIC)"}]
    f = flag(facts(lookalikes=m), "D06")
    assert f["result"] is True and "labbank.test" in f["reason_en"] and f["evidence"]
    assert flag(facts(lookalikes=[]), "D06")["result"] is False


def test_d07_blacklist_is_true_or_unknown_never_false():
    assert flag(facts(statuses=[{"status": "blacklisted", "source": "lab_feed"}]), "D07")["result"] is True
    f = flag(facts(statuses=[]), "D07")
    assert f["result"] is None and "Not checked against any blacklist" in f["reason_en"]
    src = lambda **k: {"sources": [{"source": "lab", "current": True, "listed": False, **k}]}
    assert flag(facts(intel=src()), "D07")["result"] is False              # checked, current, not listed
    for doubt in (src(current=False), src(listed=None), {"sources": []}):  # stale or not answered: never "not listed"
        assert flag(facts(intel=doubt), "D07")["result"] is None


@pytest.mark.parametrize("capture,expected", [
    ({"id": 1, "outcome": "success", "scheme": "https", "tls": {"checked": True, "valid": True}, "hops": []}, False),
    ({"id": 1, "outcome": "success", "scheme": "https",
      "tls": {"checked": True, "valid": False, "error": "self-signed certificate"}, "hops": []}, True),
    ({"id": 1, "outcome": "success", "scheme": "https", "tls": {"checked": False, "reason": "no connection"},
      "hops": []}, None),
    ({"id": 1, "outcome": "success", "scheme": "https",   # not checked: a "valid" value next to it means nothing
      "tls": {"checked": False, "valid": False, "reason": "handshake timed out"}, "hops": []}, None),
    ({"id": 1, "outcome": "success", "scheme": "http", "tls": None, "hops": []}, None),
    (None, None),
])
def test_d08_certificate(capture, expected):
    assert flag(facts(capture=capture), "D08")["result"] is expected


def hop(host, reg):
    return {"host": host, "registrable": reg}


@pytest.mark.parametrize("hops,expected", [
    ([hop("x.test", "x.test"), hop("www.x.test", "x.test")], False),
    ([hop("x.test", "x.test"), hop("pay.other.test", "other.test")], True),
    ([], None),
])
def test_c09_redirects_off_site(hops, expected):
    cap = {"id": 3, "outcome": "success", "scheme": "https", "tls": None, "hops": hops}
    inp = facts(capture=cap, website={"id": 1, "type": "domain", "value": "x.test", "registrable": "x.test"})
    f = flag(inp, "C09")
    assert f["result"] is expected
    if expected:
        assert "other.test" in f["reason_en"]
    assert flag(facts(capture=None), "C09")["result"] is None


@pytest.mark.parametrize("n,expected", [(1, False), (2, True), (5, True)])
def test_i01_previous_complaints(n, expected):
    assert flag(facts(complaints=n), "I01")["result"] is expected


@pytest.mark.parametrize("statuses,i02,i03", [
    ([], False, False),
    ([{"status": "previously_reported", "source": "internal_complaints"}], False, False),  # that is I01
    ([{"status": "under_monitoring", "source": "monitoring"}], False, False),              # C65: our own watching
    ([{"status": "under_monitoring", "source": "analyst"}], False, False),
    ([{"status": "previously_reported", "source": "analyst:case-7"}], True, False),
    ([{"status": "previously_actioned", "source": "analyst"}], False, True),
])
def test_i02_internal_reports_and_i03_previous_action(statuses, i02, i03):
    inp = facts(statuses=statuses)
    assert flag(inp, "I02")["result"] is i02
    assert flag(inp, "I03")["result"] is i03


@pytest.mark.parametrize("broken", [
    {"registration": {"created_on": "not a date", "rdap_status": "ok", "whois_status": "ok"}},
    {"registration": "x"}, {"dns": "x"}, {"dns": [None, 3]}, {"capture": {"hops": "x", "tls": 5}},
    {"neighbours": [None]}, {"lookalikes": "x"}, {"statuses": [None, {"status": 3}]}, {"complaints": "many"},
])
def test_odd_inputs_give_unknown_not_a_crash(broken):
    r = S.score(facts(**broken), S.SEED_CONFIG)
    assert len(r["flags"]) == 44


def test_a_detector_that_fails_gives_unknown_with_the_reason(monkeypatch):
    def broken(inputs, params):
        raise KeyError("SYNTHETIC")

    monkeypatch.setitem(S.DETECTORS, "t_c", broken)
    r = run({"t_a": True, "t_b": False}, [rule("A", 1, "t_a"), rule("B", 1, "t_b"), rule("C", 5, "t_c")])
    c = next(f for f in r["flags"] if f["rule_code"] == "C")
    assert c["result"] is None and "KeyError" in c["reason_en"]
    assert r["red_flag_pct"] == Decimal("50.00") and r["coverage_pct"] == Decimal("28.57")


def test_inputs_with_another_schema_are_refused():
    with pytest.raises(ValueError):
        S.score({"schema": "score-inputs-0", "as_of": AS_OF}, S.SEED_CONFIG)


def test_scorer_version_names_the_code():
    assert S.SCORER_VERSION.startswith("scorer-1+") and len(S.SCORER_VERSION) == len("scorer-1+") + 12


SEED_V2_SHA256 = "9cde9fbec157537ef493ac16039849f7a12e4cb5b36096cb4dafcac4b1204180"
SEED_V3_SHA256 = "73f3edd6d7d45762672855b36e49c1a8fd7424ffd9361338aaff8cbdcdbd1aef"
SEED_V1_SHA256 = "12ba3fd2a687c97a07fb652a2dc4ebe77fdce2d3fc974cb409c826ae60e35dba"


def test_seed_v1_is_frozen_in_its_data_file():
    """Migration 0010 seeds v1 from this file. Changing the seed means a new config version, not an edit here."""
    from pathlib import Path

    raw = (Path(S.__file__).parent / "data" / "rule_config_v1.json").read_bytes()
    assert raw.decode("utf-8") == S.canonical(S.SEED_V1)
    assert S.config_hash(S.SEED_V1) == SEED_V1_SHA256


def test_shipped_v3_is_frozen_and_changes_only_detectors_and_new_limits():
    from pathlib import Path

    raw = (Path(S.__file__).parent / "data" / "rule_config_v3.json").read_bytes()
    assert raw.decode("utf-8") == S.canonical(S.SEED_V3) and S.config_hash(S.SEED_V3) == SEED_V3_SHA256
    assert all(S.SEED_V3[k] == S.SEED_V1[k] for k in ("schema", "levels", "hard_rules"))
    assert S.SEED_V2["params"].items() <= S.SEED_V3["params"].items() and S.validate_config(S.SEED_V3) == []
    strip = lambda rs: [{k: v for k, v in r.items() if k not in ("detector", "needs")} for r in rs]
    assert strip(S.SEED_V1["rules"]) == strip(S.SEED_V3["rules"])


def test_shipped_v2_is_frozen_and_changes_only_detectors():
    from pathlib import Path

    raw = (Path(S.__file__).parent / "data" / "rule_config_v2.json").read_bytes()
    assert raw.decode("utf-8") == S.canonical(S.SEED_V2) and S.config_hash(S.SEED_V2) == SEED_V2_SHA256
    for k in ("schema", "levels", "params", "hard_rules"):
        assert S.SEED_V2[k] == S.SEED_V1[k]
    strip = lambda rs: [{k: v for k, v in r.items() if k not in ("detector", "needs")} for r in rs]
    assert strip(S.SEED_V1["rules"]) == strip(S.SEED_V2["rules"])
