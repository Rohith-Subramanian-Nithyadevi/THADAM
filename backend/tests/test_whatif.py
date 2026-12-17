"""F27: back-test of a draft rule configuration over stored cases, and refusal of a draft that makes an action
impossible. All data SYNTHETIC."""

import copy

import pytest

from app import scoring as S
from app import whatif
from tests.authhelp import API
from tests.test_capture_flow import queued, store  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import settings, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role

SEED = S.SEED_CONFIG


def with_levels(cfg, mins):
    c = copy.deepcopy(cfg)
    for lv, m in zip(c["levels"], mins):
        lv["min_pct"] = m
    return c


def test_the_shipped_config_can_reach_every_level_and_action():
    assert whatif.reachable(SEED) == set(S.LEVELS)
    assert whatif.unreachable_actions(SEED) == []


def test_one_rule_alone_gives_only_0_or_100_percent():
    c = copy.deepcopy(SEED)
    c["rules"] = [r for r in c["rules"] if r["code"] == "C03"]
    c["hard_rules"] = []
    assert whatif.reachable(c) == {"low", "critical"}
    assert whatif.unreachable_actions(c) == []          # Notice and Block need high OR critical


def test_thresholds_no_case_can_pass_make_block_and_notice_impossible():
    c = with_levels(SEED, [0, 25, 99, 100])
    c["rules"] = [r for r in c["rules"] if r["code"] in ("C03", "C10")]   # weights cannot make 99 <= pct < 100 or 100
    c["hard_rules"] = []
    got = whatif.reachable(c)
    assert "high" not in got and "critical" in got     # 100 % = all true
    c["rules"] = [r for r in c["rules"] if r["code"] == "C03"]
    c = with_levels(c, [0, 25, 50, 100])
    for r in c["rules"]:
        r["detector"] = "not_built"
    reasons = whatif.unreachable_actions(c)
    assert any("'Block'" in r for r in reasons) and any("'Notice'" in r for r in reasons) and any("'Monitor'" in r for r in reasons)


def test_a_hard_rule_keeps_high_reachable():
    c = copy.deepcopy(SEED)
    c["rules"] = [r for r in c["rules"] if r["code"] in ("D07",)]
    c = with_levels(c, [0, 25, 50, 100])
    for r in c["rules"]:
        r["weight"] = 1
    assert "high" in whatif.reachable(c)


def draft(client, cfg, note="SYNTHETIC test draft"):
    r = client.post(f"{API}/rule-configs", json={"config": cfg, "note": note})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture()
def scored(visited, client, settings, clock, db):  # noqa: F811
    return as_role


def test_back_test_shows_rank_and_level_changes_and_changes_nothing(scored, client, settings, clock, db):
    as_role(client, settings, clock, "admin")
    c = copy.deepcopy(SEED)
    for r in c["rules"]:
        r["weight"] = 10 if r["code"] == "C10" else 1
    did = draft(client, c)
    runs = q(db, "SELECT count(*) FROM app.score_run")[0][0]
    as_role(client, settings, clock, "reviewer")
    r = client.get(f"{API}/rule-configs/{did}/back-test")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["websites"] >= 1 and got["unreachable"] == [] and got["draft"]["state"] == "draft"
    for s in got["sites"]:
        assert {"rank", "pct", "level"} <= set(s["now"]) and s["rank_change"] == s["now"]["rank"] - s["draft"]["rank"]
    assert q(db, "SELECT count(*) FROM app.score_run")[0][0] == runs          # nothing re-scored for real
    assert q(db, "SELECT state::text FROM cfg.rule_config WHERE id = %s", did)[0][0] == "draft"
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'rule_config.back_tested'")[0][0] == 1


def test_a_draft_that_makes_an_action_impossible_is_refused_with_the_reason(scored, client, settings, clock, db):
    as_role(client, settings, clock, "admin")
    c = copy.deepcopy(SEED)
    for r in c["rules"]:
        r["detector"] = "not_built"
        r.setdefault("needs", "F99")
    did = draft(client, c)
    as_role(client, settings, clock, "reviewer")
    bt = client.get(f"{API}/rule-configs/{did}/back-test").json()
    assert any("'Block'" in x for x in bt["unreachable"])
    r = client.post(f"{API}/rule-configs/{did}/activate")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "action_unreachable"
    assert any("'Notice' could never be recommended" in x for x in r.json()["detail"]["reasons"])
    assert q(db, "SELECT state::text FROM cfg.rule_config WHERE id = %s", did)[0][0] == "draft"
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'rule_config.activation_refused'")[0][0] == 1


def test_a_good_draft_is_activated_by_a_checker_and_audited(scored, client, settings, clock, db):
    as_role(client, settings, clock, "admin")
    c = copy.deepcopy(SEED)
    c["note"] = "SYNTHETIC weights moved"
    did = draft(client, c)
    as_role(client, settings, clock, "reviewer")
    assert client.post(f"{API}/rule-configs/{did}/activate").status_code == 200
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'rule_config.activated'")[0][0] >= 1


@pytest.mark.parametrize("role,code", [("analyst", 200), ("auditor", 200), ("admin", 200)])
def test_who_may_back_test(scored, client, settings, clock, db, role, code):
    as_role(client, settings, clock, "admin")
    c = copy.deepcopy(SEED)
    c["note"] = f"SYNTHETIC {role}"
    did = draft(client, c)
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/rule-configs/{did}/back-test").status_code == code
    assert client.get(f"{API}/rule-configs/999/back-test").status_code == 404


def test_back_test_ranks_follow_the_draft(scored, client, settings, clock, db, monkeypatch):
    """Two websites swap places under the draft: the one that rises has a positive rank change."""
    sites = [r[0] for r in q(db, "SELECT DISTINCT indicator_id FROM app.score_run ORDER BY 1")][:2]
    assert len(sites) == 2
    real = whatif.scoring.score

    def fake(inputs, config):
        out = real(inputs, config)
        site = q(db, "SELECT id FROM app.indicator WHERE value_norm = %s", inputs["website"]["value"])
        first = bool(site) and site[0][0] == sites[0]
        draft = config.get("note") == "SYNTHETIC swap"
        out["red_flag_pct"] = 80 if first != draft else 20
        out["level"] = "critical" if out["red_flag_pct"] == 80 else "low"
        return out

    monkeypatch.setattr(whatif.scoring, "score", fake)
    as_role(client, settings, clock, "admin")
    c = copy.deepcopy(SEED)
    c["note"] = "SYNTHETIC swap"
    did = draft(client, c)
    got = client.get(f"{API}/rule-configs/{did}/back-test").json()
    moved = {s["website_id"]: s for s in got["sites"] if s["website_id"] in sites}
    assert moved[sites[1]]["rank_change"] > 0 and moved[sites[0]]["rank_change"] < 0
    assert moved[sites[1]]["draft"]["level"] == "critical" and moved[sites[1]]["now"]["level"] == "low"
