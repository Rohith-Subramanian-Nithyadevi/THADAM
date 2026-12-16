"""F11 worker side (app/score.py) on a scratch database: queueing, stored score runs, exact replay from the stored
input snapshot file, configs (draft, maker-checker activation, hash), insert-only rows, the API and roles.
The scorer itself is tested in test_scoring_rules.py.
"""

import copy
import json
import os

import psycopg
import pytest

from app import correlate, enrich, score, scoring
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_enrich_flow import TEXTS, FakeLookups
from tests.test_intake import q
from tools import scratch_db

V = 3  # the rule set version this THADAM ships (cfg.ship_rule_config, F19)


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="lab", blob_root=str(tmp_path / "blobs"))


def store(settings):
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def tick(settings):
    return score.tick(settings, store(settings))


def lookups(settings):
    return enrich.tick(settings, store(settings), lambda job_id: FakeLookups())


@pytest.fixture()
def queued(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


WEBSITES = {"https://quickprofit-trade.test/join", "quickprofit-trade.test", "refund-helpdesk.test"}


def score_jobs(db):
    return q(db, "SELECT i.value_norm, j.state::text, j.reason FROM app.score_job j "
                 "JOIN app.indicator i ON i.id = j.indicator_id ORDER BY j.id")


def runs(db, value=None):
    sql = ("SELECT r.id, i.value_norm, r.red_flag_pct, r.coverage_pct, r.level::text, r.config_id "
           "FROM app.score_run r JOIN app.indicator i ON i.id = r.indicator_id")
    return q(db, sql + (" WHERE i.value_norm = %s ORDER BY r.id" if value else " ORDER BY r.id"), *([value] if value else []))


def flags(db, run_id):
    return {r[0]: r[1:] for r in q(db, "SELECT rule_code, applicable, result, reason_en, reason_ta FROM app.flag_result "
                                       "WHERE score_run_id = %s", run_id)}


# ------------------------------------------------------------------ queueing

def test_correlation_queues_one_score_per_website(queued, db):
    got = score_jobs(db)
    assert {g[0] for g in got} == WEBSITES
    assert all(g[1:] == ("queued", "first_seen") for g in got)


def test_a_website_has_at_most_one_queued_job(queued, settings, db):
    with score.connect(settings, "test") as conn:
        assert score.queue_batch(conn, settings, queued) == 0
        d = ind_id(db, "quickprofit-trade.test")
        assert score.queue_websites(conn, [d], "inputs_changed") == 0
        conn.commit()
    assert len(score_jobs(db)) == 3


# ------------------------------------------------------------------ runs, snapshot, replay

def test_tick_scores_every_website_with_all_44_rules(queued, settings, db):
    counts = tick(settings)
    assert counts["done"] == 3
    assert {r[1] for r in runs(db)} == WEBSITES
    seed = q(db, "SELECT id, encode(sha256, 'hex') FROM cfg.rule_config WHERE state = 'active'")[0]
    for run_id, value, pct, cov, level, config_id in runs(db):
        assert config_id == seed[0]
        f = flags(db, run_id)
        assert len(f) == 44 and all(v[2] and v[3] for v in f.values())
        assert f["P08"][:2] == (True, None) and "not analysed" in f["P08"][2]
        assert cov is not None
    row = q(db, "SELECT encode(config_sha256, 'hex'), scorer_version, encode(inputs_sha256, 'hex') FROM app.score_run")
    assert {r[0] for r in row} == {seed[1]}
    assert {r[1] for r in row} == {scoring.SCORER_VERSION}
    for _, _, sha in row:
        store(settings).check(sha)
    ev = events(db, "score.run")
    assert len(ev) == 3 and {"red_flag_pct", "level", "config_sha256", "inputs_sha256"} <= set(ev[0][3])


def test_every_stored_run_replays_exactly_from_its_input_file(queued, settings, db):
    lookups(settings)
    tick(settings)
    st = store(settings)
    with score.connect(settings, "test") as conn:
        for run_id, *_ in runs(db):
            assert score.verify_run(conn, st, run_id) == {"run_id": run_id, "ok": True, "problems": []}
            # the same by hand: input file + config text + scorer -> the stored numbers
            sha, body, pct, cov, level = conn.execute(
                "SELECT encode(r.inputs_sha256, 'hex'), c.body, r.red_flag_pct, r.coverage_pct, r.level::text "
                "FROM app.score_run r JOIN cfg.rule_config c ON c.id = r.config_id WHERE r.id = %s", (run_id,)).fetchone()
            with open(st.path(sha), "rb") as f:
                again = scoring.score(json.load(f), json.loads(body))
            assert (again["red_flag_pct"], again["coverage_pct"], again["level"]) == (pct, cov, level)


def test_a_changed_input_file_is_caught(queued, settings, db):
    tick(settings)
    run_id = runs(db)[0][0]
    sha = q(db, "SELECT encode(inputs_sha256, 'hex') FROM app.score_run WHERE id = %s", run_id)[0][0]
    path = store(settings).path(sha)
    os.chmod(path, 0o644)
    with open(path, "r+b") as f:
        f.seek(0)
        f.write(b" ")
    with score.connect(settings, "test") as conn:
        got = score.verify_run(conn, store(settings), run_id)
    assert got["ok"] is False and got["problems"]


def test_replay_catches_a_changed_rule_outcome(queued, settings, db, monkeypatch):
    """If the scorer now decides differently than when the run was stored, verify_run says where."""
    tick(settings)
    monkeypatch.setitem(scoring.DETECTORS, "prior_complaints",
                        lambda inputs, params: scoring.Outcome(True, "SYNTHETIC", "SYNTHETIC"))
    with score.connect(settings, "test") as conn:
        got = [score.verify_run(conn, store(settings), r[0]) for r in runs(db)]
    assert all(g["ok"] is False for g in got)
    assert all(any(p.startswith("rule I01") for p in g["problems"]) for g in got)
    assert all(any(p.startswith("red_flag_pct") or p.startswith("triggered") for p in g["problems"]) for g in got)


def test_lookups_and_captures_queue_a_new_score(queued, settings, db):
    tick(settings)
    lookups(settings)
    reasons = {(g[0], g[2]) for g in score_jobs(db) if g[1] == "queued"}
    assert ("quickprofit-trade.test", "inputs_changed") in reasons
    assert ("https://quickprofit-trade.test/join", "inputs_changed") in reasons   # its domain changed
    tick(settings)
    latest = runs(db, "refund-helpdesk.test")[-1][0]
    f = flags(db, latest)
    assert f["D02"][1] is True                       # fake RDAP: privacy service
    assert f["D01"][1] is not None                   # creation date known
    assert f["D09"][1] is None and "two" in f["D09"][2]  # one lookup: cannot tell yet


def test_offline_lookups_give_unknown_never_not_found(queued, settings, db):
    settings.network_mode = "offline"
    lookups(settings)
    tick(settings)
    for run_id, *_ in runs(db):
        f = flags(db, run_id)
        assert f["D01"][1] is None and f["D02"][1] is None and f["D08"][1] is None
        assert "not found" not in json.dumps([v[2] for v in f.values()]).lower()
        assert f["I01"][1] is False   # our own complaint records are always known


def test_a_failing_score_is_retried_then_failed(queued, settings, db, monkeypatch):
    def boom(conn, ind, as_of):
        raise RuntimeError("SYNTHETIC failure")

    monkeypatch.setattr(score, "gather", boom)
    settings.score_max_attempts = 2
    tick(settings)
    assert {g[1] for g in score_jobs(db)} == {"queued"}
    tick(settings)
    assert {g[1] for g in score_jobs(db)} == {"failed"}
    assert all("RuntimeError" in r[0] for r in q(db, "SELECT last_error FROM app.score_job"))


# ------------------------------------------------------------------ database rules

def test_score_rows_are_insert_only(queued, settings, db):
    tick(settings)
    with scratch_db.connect("thadam_owner", db) as c:
        for sql in ("UPDATE app.score_run SET level = 'critical'", "DELETE FROM app.flag_result",
                    "UPDATE app.flag_result SET result = true"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(sql)
            c.rollback()


def test_a_run_must_carry_its_configs_hash(queued, settings, db):
    tick(settings)
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.errors.RaiseException, match="config"):
            c.execute("INSERT INTO app.score_run (indicator_id, config_id, config_sha256, inputs_sha256, scorer_version, "
                      "applicable_weight, evaluated_weight, triggered_weight, applicable_count, evaluated_count, "
                      "triggered_count, payment_flag_count, website_flag_count, coverage_pct) "
                      "SELECT indicator_id, config_id, '\\x00'::bytea, inputs_sha256, scorer_version, 1, 1, 0, 1, 1, 0, "
                      "0, 0, 100 FROM app.score_run LIMIT 1")


def test_seed_config_in_the_database_equals_the_code(db):
    row = q(db, "SELECT version, body, encode(sha256, 'hex'), state::text, authored_by FROM cfg.rule_config ORDER BY version")
    assert len(row) == V and [x[3] for x in row] == ["retired"] * (V - 1) + ["active"]
    version, body, sha, state, author = row[-1]
    assert (version, state, author) == (V, "active", None)
    assert row[0][1] == scoring.canonical(scoring.SEED_V1)  # an older shipped rule set stays as it was
    assert body == scoring.canonical(scoring.SEED_CONFIG) and sha == scoring.config_hash(scoring.SEED_CONFIG)
    assert q(db, "SELECT count(*) FROM cfg.rule WHERE config_id = %s", V)[0][0] == 44


def test_config_text_cannot_change_and_one_weight_changes_the_hash(db, settings):
    admin = make_user(settings, "admin")
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.errors.RaiseException, match="cannot change"):
            c.execute("UPDATE cfg.rule_config SET body = body || ' ' WHERE version = %s", (V,))
        c.rollback()
    changed = copy.deepcopy(scoring.SEED_CONFIG)
    changed["rules"][0]["weight"] = 1 if changed["rules"][0]["weight"] != 1 else 2
    with score.connect(settings, "test") as conn:
        cid, version = score.create_config(conn, changed, admin["id"], "SYNTHETIC test change")
        conn.commit()
    shas = q(db, "SELECT encode(sha256, 'hex') FROM cfg.rule_config ORDER BY version")
    assert version == V + 1 and shas[-2] != shas[-1] and shas[-1][0] == scoring.config_hash(changed)


def test_maker_cannot_be_checker_even_in_sql(db, settings):
    reviewer = make_user(settings, "reviewer")
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("INSERT INTO cfg.rule_config (version, body, state, authored_by, note) "
                  "VALUES (%s, %s, 'draft', %s, 'SYNTHETIC')", (V + 1, scoring.canonical(scoring.SEED_CONFIG) + " ", reviewer["id"]))
        c.execute("UPDATE cfg.rule_config SET state = 'retired' WHERE state = 'active'")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE cfg.rule_config SET state = 'active', activated_by = authored_by, "
                      "activated_at = now() WHERE version = %s", (V + 1,))
        c.rollback()


def test_the_author_cannot_activate_in_code_either(db, settings):
    admin = make_user(settings, "admin")
    changed = copy.deepcopy(scoring.SEED_CONFIG)
    changed["params"]["min_complaints"] = 3
    with score.connect(settings, "test") as conn:
        cid, _ = score.create_config(conn, changed, admin["id"], "SYNTHETIC")
        with pytest.raises(score.MakerChecker):
            score.activate_config(conn, cid, admin["id"])


def test_only_one_active_config(db, settings):
    admin, reviewer = make_user(settings, "admin"), make_user(settings, "reviewer")
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute("INSERT INTO cfg.rule_config (version, body, state, authored_by, activated_by, activated_at, note) "
                      "VALUES (2, %s, 'active', %s, %s, now(), 'SYNTHETIC')",
                      (scoring.canonical(scoring.SEED_CONFIG) + " ", admin["id"], reviewer["id"]))


# ------------------------------------------------------------------ API: scores

def test_analyst_reads_the_ps_j_numbers(queued, client, settings, db):
    lookups(settings)
    tick(settings)
    d = ind_id(db, "refund-helpdesk.test")
    r = client.get(f"{API}/websites/{d}/score")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    s = r.json()["score"]
    for key in ("red_flags", "applicable_criteria", "weighted_score", "red_flag_pct", "pct_label", "coverage_pct",
                "level", "payment_risk_pct", "hard_rule_code", "config", "scorer_version", "inputs_sha256"):
        assert key in s, key
    assert len(s["flags"]) == 44
    f0 = s["flags"][0]
    assert {"rule_code", "title_en", "title_ta", "family", "weight", "applicable", "result", "reason_en",
            "reason_ta", "evidence"} <= set(f0)
    assert s["red_flags"] == sum(1 for f in s["flags"] if f["result"] is True)
    assert s["config"]["version"] == V and len(s["config"]["sha256"]) == 64
    assert isinstance(s["red_flag_pct"], (str, type(None)))
    assert r.json()["website"]["value"] == "refund-helpdesk.test"


def test_not_scored_yet(queued, client, db):
    d = ind_id(db, "refund-helpdesk.test")
    body = client.get(f"{API}/websites/{d}/score").json()
    assert body["score"] is None and body["queued"] is True


def test_analyst_asks_for_a_fresh_score(queued, client, settings, db):
    tick(settings)
    d = ind_id(db, "refund-helpdesk.test")
    r = client.post(f"{API}/websites/{d}/score")
    assert r.status_code == 201 and r.json()["state"] == "queued"
    again = client.post(f"{API}/websites/{d}/score")
    assert again.status_code == 200 and again.json()["job_id"] == r.json()["job_id"]
    assert events(db, "score.requested")[0][2] == str(r.json()["job_id"])


def test_only_websites(queued, client, db):
    assert client.get(f"{API}/websites/999999/score").status_code == 404
    phone = q(db, "SELECT id FROM app.indicator WHERE type NOT IN ('url', 'domain') LIMIT 1")[0][0]
    assert client.get(f"{API}/websites/{phone}/score").status_code == 422
    assert client.post(f"{API}/websites/{phone}/score").status_code == 422


@pytest.mark.parametrize("role,post,get", [("reviewer", 201, 200), ("auditor", 403, 200), ("admin", 403, 403)])
def test_who_may_ask_and_read_scores(queued, client, settings, clock, db, role, post, get):
    tick(settings)  # otherwise the first-seen job is still queued and a request answers 200 with that job
    client.post(f"{API}/auth/logout")
    login(client, make_user(settings, role), clock)
    d = ind_id(db, "refund-helpdesk.test")
    assert client.post(f"{API}/websites/{d}/score").status_code == post
    assert client.get(f"{API}/websites/{d}/score").status_code == get


# ------------------------------------------------------------------ API: rule configs

def as_role(client, settings, clock, role):
    client.post(f"{API}/auth/logout")
    user = make_user(settings, role)
    login(client, user, clock)
    return user


def test_configs_are_listed_for_every_role(client, settings, clock):
    for role in ("analyst", "reviewer", "auditor", "admin"):
        as_role(client, settings, clock, role)
        r = client.get(f"{API}/rule-configs")
        assert r.status_code == 200, role
        c = r.json()["configs"][-1]
        assert (c["version"], c["state"], c["sha256"]) == (V, "active", scoring.config_hash(scoring.SEED_CONFIG))
        assert "PLACEHOLDER" in c["note"]
    one = client.get(f"{API}/rule-configs/{c['id']}").json()
    assert one["config"] == json.loads(scoring.canonical(scoring.SEED_CONFIG))


def test_admin_drafts_reviewer_activates_and_websites_are_rescored(queued, client, settings, clock, db):
    tick(settings)
    changed = copy.deepcopy(scoring.SEED_CONFIG)
    changed["params"]["min_complaints"] = 1
    as_role(client, settings, clock, "admin")
    r = client.post(f"{API}/rule-configs", json={"config": changed, "note": "SYNTHETIC: one complaint is enough"})
    assert r.status_code == 201 and r.json()["version"] == V + 1 and r.json()["state"] == "draft"
    new_id = r.json()["id"]
    assert client.post(f"{API}/rule-configs/{new_id}/activate").status_code == 403   # admin cannot activate
    as_role(client, settings, clock, "analyst")
    assert client.post(f"{API}/rule-configs/{new_id}/activate").status_code == 403
    as_role(client, settings, clock, "reviewer")
    assert client.post(f"{API}/rule-configs", json={"config": changed, "note": "x"}).status_code == 403
    r = client.post(f"{API}/rule-configs/{new_id}/activate")
    assert r.status_code == 200 and r.json()["state"] == "active"
    states = dict(q(db, "SELECT version, state::text FROM cfg.rule_config"))
    assert states == {n: "retired" for n in range(1, V + 1)} | {V + 1: "active"}
    assert {g[2] for g in score_jobs(db) if g[1] == "queued"} == {"config_changed"}
    tick(settings)
    latest = runs(db, "refund-helpdesk.test")[-1]
    assert latest[5] == new_id and flags(db, latest[0])["I01"][1] is True
    # the old runs still replay exactly with their own config
    with score.connect(settings, "test") as conn:
        assert all(score.verify_run(conn, store(settings), r[0])["ok"] for r in runs(db))
    assert events(db, "rule_config.activated") and events(db, "rule_config.draft")


def test_a_bad_config_is_refused_with_its_reasons(client, settings, clock):
    as_role(client, settings, clock, "admin")
    bad = copy.deepcopy(scoring.SEED_CONFIG)
    bad["rules"][0]["weight"] = 11
    r = client.post(f"{API}/rule-configs", json={"config": bad, "note": "x"})
    assert r.status_code == 422 and any("weight" in e for e in r.json()["detail"]["errors"])
    assert client.post(f"{API}/rule-configs", json={"config": scoring.SEED_CONFIG, "note": "same"}).status_code == 409


def test_activating_twice_or_a_retired_config_is_refused(client, settings, clock, db):
    as_role(client, settings, clock, "reviewer")
    assert client.post(f"{API}/rule-configs/{V}/activate").status_code == 409   # already active
    assert client.post(f"{API}/rule-configs/999/activate").status_code == 404
