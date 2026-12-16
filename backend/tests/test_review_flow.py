"""F12: human verification (PS (l), 9 actions) and maker-checker, on a scratch database.

Records are one per complaint x website. AI classification (F20) is not built, so tests insert SYNTHETIC proposals;
without one, accept / reject / modify are refused (owner decision 13 Dec). Analysts and Reviewers decide; a different
Reviewer approves (owner decision 13 Dec). The maker-checker trigger is also attacked directly in SQL, with the API
bypassed (DECISIONS C15). The notice part of the trigger comes with notices (F14).
"""

import copy
import json

import psycopg
import pytest

from app import correlate, review, score, scoring
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_enrich_flow import TEXTS
from tests.test_intake import q
from tools import scratch_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
URL = "https://quickprofit-trade.test/join"
FINAL = ("confirmed", "modified", "rejected", "benign_false_positive")


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="lab", blob_root=str(tmp_path / "blobs"))


@pytest.fixture()
def queued(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def record_id(db, value=URL):
    return q(db, "SELECT r.id FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id "
                 "WHERE i.value_norm = %s", value)[0][0]


def as_user(client, user, clock):
    client.post(f"{API}/auth/logout")
    clock.advance(30)  # a new code each time: the same person may sign in twice (a reused code is refused, F02)
    login(client, user, clock)
    return user


def as_role(client, settings, clock, role):
    return as_user(client, make_user(settings, role), clock)


def decide(client, rid, action, **body):
    return client.post(f"{API}/records/{rid}/decisions", json={"action": action, **body})


def approve(client, rid, decision="approved", **body):
    return client.post(f"{API}/records/{rid}/approval", json={"decision": decision, **body})


def propose(db, rid, top="phishing", others=("fake_banking_financial", "scam_landing")):
    """A SYNTHETIC AI proposal (F20 is not built): inserted directly, as the classifier will."""
    top3 = [{"code": c, "confidence": str(p), "evidence": []} for c, p in zip((top, *others), ("0.810", "0.120", "0.050"))]
    with scratch_db.connect("thadam_owner", db) as c:
        return c.execute("INSERT INTO app.classification_proposal (record_id, website_type_top3, confidence, abstained, "
                         "signals_used, is_synthetic, prompt_version, model_name, revision_id, facts_sha256) "
                         "VALUES (%s, %s, 0.810, false, '{}', true, 'test', 'SYNTHETIC', (SELECT max(cr.id) FROM app.complaint_revision cr JOIN app.record r ON r.complaint_id = cr.complaint_id), sha256('x')) RETURNING id",
                         (rid, json.dumps(top3))).fetchone()[0]


def view(client, rid):
    r = client.get(f"{API}/records/{rid}")
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ records and the website types

def test_correlation_creates_one_record_per_complaint_and_sighted_website(queued, db):
    got = q(db, "SELECT c.ncrp_ack_no, i.value_norm FROM app.record r JOIN app.complaint c ON c.id = r.complaint_id "
                "JOIN app.indicator i ON i.id = r.indicator_id ORDER BY 2")
    # quickprofit-trade.test is also named on its own (in the e-mail address), so it has its own record
    assert got == [("SYNTHETIC-2026121300001", URL), ("SYNTHETIC-2026121300001", "quickprofit-trade.test"),
                   ("SYNTHETIC-2026121300001", "refund-helpdesk.test")]
    with scratch_db.connect("thadam_owner", db) as c:
        assert review.create_records(c, q(db, "SELECT id FROM app.batch")[0][0]) == 0   # idempotent


def test_the_21_ps_website_types_verbatim(client, analyst):  # noqa: F811
    types = client.get(f"{API}/website-types").json()["website_types"]
    assert len(types) == 21
    assert types[0]["label_ps"] == "Phishing website" and types[-1]["label_ps"] == "Benign/legitimate website"
    assert types[19]["label_ps"] == "Suspicious website – category undetermined"
    assert all(t["label_ta"] for t in types)


def test_a_new_record_is_under_review_or_ai_proposed(queued, client, db):
    rid = record_id(db)
    v = view(client, rid)
    assert v["record"]["state"] == "under_review" and v["record"]["proposal"] is None
    assert v["record"]["website"]["value"] == URL and v["record"]["complaint"]["ncrp_ack_no"].startswith("SYNTHETIC-")
    propose(db, rid)
    v = view(client, rid)
    assert v["record"]["state"] == "ai_proposed" and v["record"]["proposal"]["website_type_top3"][0]["code"] == "phishing"


# ------------------------------------------------------------------ the 9 PS (l) actions

@pytest.mark.parametrize("action", ["accept", "reject", "modify"])
def test_without_an_ai_classification_there_is_nothing_to_accept_reject_or_modify(queued, client, db, action):
    r = decide(client, record_id(db), action, website_type="fake_loan")
    assert r.status_code == 409 and r.json()["detail"] == "no_ai_classification"


def test_select_another_category_works_without_ai(queued, client, db):
    rid = record_id(db)
    r = decide(client, rid, "select_other_category", website_type="fake_investment_trading", remarks="SYNTHETIC")
    assert r.status_code == 201 and r.json()["state"] == "modified"
    rec = view(client, rid)["record"]
    assert rec["state"] == "modified" and rec["website_type"]["code"] == "fake_investment_trading"
    assert rec["decisions"][0]["remarks"] == "SYNTHETIC"


def test_accept_takes_the_ai_top_choice(queued, client, db):
    rid = record_id(db)
    pid = propose(db, rid)
    r = decide(client, rid, "accept")
    assert r.status_code == 201 and r.json()["state"] == "confirmed"
    rec = view(client, rid)["record"]
    assert rec["website_type"]["code"] == "phishing" and rec["decisions"][-1]["proposal_id"] == pid


def test_reject_and_modify(queued, client, db):
    rid = record_id(db)
    propose(db, rid)
    assert decide(client, rid, "reject", remarks="SYNTHETIC: not phishing").json()["state"] == "rejected"
    assert decide(client, rid, "modify", website_type="phishing").status_code == 422      # same as the AI's choice
    assert decide(client, rid, "modify").status_code == 422                                # no type given
    r = decide(client, rid, "modify", website_type="fake_customer_care")
    assert r.status_code == 201 and r.json()["state"] == "modified"


def test_further_examination_and_benign(queued, client, db):
    rid = record_id(db)
    assert decide(client, rid, "requires_further_examination").json()["state"] == "needs_examination"
    r = decide(client, rid, "mark_benign_false_positive", remarks="SYNTHETIC: a real shop")
    assert r.json()["state"] == "benign_false_positive"
    assert view(client, rid)["record"]["website_type"]["code"] == "benign_legitimate"


def test_remarks_and_evidence_keep_the_state(queued, client, db, settings):
    rid = record_id(db)
    decide(client, rid, "requires_further_examination")
    assert decide(client, rid, "add_remark").status_code == 422                            # remark required
    assert decide(client, rid, "add_remark", remarks="SYNTHETIC note").json()["state"] == "needs_examination"
    assert decide(client, rid, "record_evidence").status_code == 422                       # evidence required
    up = client.post(f"{API}/evidence-files", content=PNG, headers={"X-File-Name": "SYNTHETIC.png"})
    assert up.status_code == 201
    sha = up.json()["sha256"]
    r = decide(client, rid, "record_evidence", evidence=[sha], remarks="SYNTHETIC screenshot")
    assert r.status_code == 201 and r.json()["state"] == "needs_examination"
    assert view(client, rid)["record"]["decisions"][-1]["evidence"] == [sha]
    assert decide(client, rid, "record_evidence", evidence=["ab" * 32]).status_code == 422  # not a stored file


@pytest.mark.parametrize("body", [{"action": "fly"}, {"action": "select_other_category", "website_type": "nope"},
                                  {"action": "add_remark", "remarks": "x" * 2001},
                                  {"action": "select_other_category", "website_type": "fake_loan", "extra": 1},
                                  {"action": "record_evidence", "evidence": ["zz"]}])
def test_bad_decisions_are_refused(queued, client, db, body):
    assert client.post(f"{API}/records/{record_id(db)}/decisions", json=body).status_code == 422


def test_every_action_is_audited(queued, client, db, settings):
    rid = record_id(db)
    propose(db, rid)
    sha = client.post(f"{API}/evidence-files", content=PNG, headers={"X-File-Name": "a.png"}).json()["sha256"]
    for action, body in [("accept", {}), ("reject", {}), ("modify", {"website_type": "fake_loan"}),
                         ("select_other_category", {"website_type": "fake_job_recruitment"}),
                         ("requires_further_examination", {}), ("mark_benign_false_positive", {}),
                         ("add_remark", {"remarks": "SYNTHETIC"}), ("record_evidence", {"evidence": [sha]})]:
        assert decide(client, rid, action, **body).status_code == 201, action
    ev = events(db, "review.decision")
    assert [e[3]["action"] for e in ev] == ["accept", "reject", "modify", "select_other_category",
                                            "requires_further_examination", "mark_benign_false_positive",
                                            "add_remark", "record_evidence"]
    assert all(e[1] == "user" for e in ev)
    assert events(db, "review.evidence_file")


@pytest.mark.parametrize("role,code", [("reviewer", 201), ("auditor", 403), ("admin", 403)])
def test_who_may_decide(queued, client, settings, clock, db, role, code):
    as_role(client, settings, clock, role)
    assert decide(client, record_id(db), "requires_further_examination").status_code == code


@pytest.mark.parametrize("role,code", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_read_records(queued, client, settings, clock, db, role, code):
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/records/{record_id(db)}").status_code == code


def test_unknown_record(client, analyst):  # noqa: F811
    assert client.get(f"{API}/records/999999").status_code == 404
    assert decide(client, 999999, "add_remark", remarks="x").status_code == 404


# ------------------------------------------------------------------ evidence files

def test_evidence_files_are_checked(client, analyst, settings, clock, db):  # noqa: F811
    r = client.post(f"{API}/evidence-files", content=b"%PDF-1.7\nSYNTHETIC", headers={"X-File-Name": "n.pdf"})
    assert r.status_code == 201 and r.json()["mime"] == "application/pdf"
    BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes).check(r.json()["sha256"])
    assert client.post(f"{API}/evidence-files", content=b"<html>x</html>",
                       headers={"X-File-Name": "x.html"}).status_code == 415
    big = PNG + b"\x00" * settings.evidence_max_bytes
    assert client.post(f"{API}/evidence-files", content=big, headers={"X-File-Name": "big.png"}).status_code == 413
    as_role(client, settings, clock, "auditor")
    assert client.post(f"{API}/evidence-files", content=PNG, headers={"X-File-Name": "a.png"}).status_code == 403


# ------------------------------------------------------------------ approval (maker-checker) through the API

@pytest.fixture()
def people(settings):
    return {"analyst": make_user(settings, "analyst"), "r1": make_user(settings, "reviewer"),
            "r2": make_user(settings, "reviewer")}


def test_reviewer_2_approves_reviewer_1(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["r1"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    assert approve(client, rid).status_code == 403                       # the decider cannot approve
    as_user(client, people["r2"], clock)
    r = approve(client, rid, remark="SYNTHETIC: checked")
    assert r.status_code == 201
    rec = view(client, rid)["record"]
    assert rec["approval"]["state"] == "approved" and rec["approval"]["by"] == people["r2"]["username"]
    assert approve(client, rid).status_code == 409                       # already approved
    ev = events(db, "review.approval")
    assert ev and ev[0][3]["decision"] == "approved" and ev[0][3]["maker"] == str(people["r1"]["id"])


def test_an_analyst_decides_but_cannot_approve(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["analyst"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    assert approve(client, rid).status_code == 403
    as_user(client, people["r1"], clock)
    assert approve(client, rid).status_code == 201


def test_only_a_final_state_can_be_approved(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["r2"], clock)
    assert approve(client, rid).status_code == 409                       # nothing decided yet
    as_user(client, people["r1"], clock)
    decide(client, rid, "requires_further_examination")
    as_user(client, people["r2"], clock)
    assert approve(client, rid).status_code == 409 and approve(client, rid).json()["detail"] == "nothing_to_approve"


def test_a_new_decision_needs_a_new_approval(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["r1"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    as_user(client, people["r2"], clock)
    approve(client, rid)
    as_user(client, people["analyst"], clock)
    decide(client, rid, "select_other_category", website_type="fake_loan")
    assert view(client, rid)["record"]["approval"]["state"] == "pending"
    as_user(client, people["r1"], clock)        # r1 decided before the last approval: may check this one
    assert approve(client, rid).status_code == 201


def test_a_remark_by_someone_else_does_not_let_the_decider_approve(queued, client, clock, db, people):
    """If the maker were only the author of the latest row, A could decide, B add a remark, and A approve."""
    rid = record_id(db)
    as_user(client, people["r1"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    as_user(client, people["analyst"], clock)
    decide(client, rid, "add_remark", remarks="SYNTHETIC")
    as_user(client, people["r1"], clock)
    assert approve(client, rid).status_code == 403
    as_user(client, people["r2"], clock)
    assert approve(client, rid).status_code == 201         # a remark author is not a maker


def test_every_decider_since_the_last_approval_is_excluded(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["r1"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    as_user(client, people["r2"], clock)
    decide(client, rid, "select_other_category", website_type="fake_loan")
    for who in ("r1", "r2"):
        as_user(client, people[who], clock)
        assert approve(client, rid).status_code == 403, who


def test_returned_goes_back_for_review(queued, client, clock, db, people):
    rid = record_id(db)
    as_user(client, people["r1"], clock)
    decide(client, rid, "select_other_category", website_type="phishing")
    as_user(client, people["r2"], clock)
    assert approve(client, rid, "returned").status_code == 422          # a return needs a remark
    assert approve(client, rid, "returned", remark="SYNTHETIC: check the payment page").status_code == 201
    rec = view(client, rid)["record"]
    assert rec["approval"]["state"] == "returned" and rec["approval"]["remark"].startswith("SYNTHETIC")
    assert approve(client, rid).status_code == 201                      # may still approve later


# ------------------------------------------------------------------ the trigger, attacked directly in SQL

def _decide_in_sql(db, rid, user_id, state="modified"):
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))
        action, wt = ("select_other_category", "phishing") if state == "modified" else ("requires_further_examination", None)
        c.execute("INSERT INTO app.review_decision (record_id, action, resulting_state, website_type_code, decided_by) "
                  "VALUES (%s, %s, %s, %s, %s)", (rid, action, state, wt, user_id))
        c.commit()


def _approve_in_sql(db, rid, checker, maker=None, txn_user=None):
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        if txn_user is not False:
            c.execute("SELECT set_config('app.user_id', %s, true)", (str(txn_user or checker),))
        row = c.execute("INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision) "
                        "VALUES ('record', %s, %s, %s, 'approved') RETURNING maker_id",
                        (rid, maker or checker, checker)).fetchone()
        c.commit()
        return row[0]


def test_sql_a_supplied_maker_is_replaced_by_the_real_author(queued, db, people):
    rid = record_id(db)
    _decide_in_sql(db, rid, people["r1"]["id"])
    got = _approve_in_sql(db, rid, people["r2"]["id"], maker=people["analyst"]["id"])
    assert str(got) == str(people["r1"]["id"])


def test_sql_checker_who_decided_is_refused(queued, db, people):
    rid = record_id(db)
    _decide_in_sql(db, rid, people["r1"]["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="decided"):
        _approve_in_sql(db, rid, people["r1"]["id"], maker=people["r2"]["id"])


def test_sql_analyst_checker_is_refused(queued, db, people):
    rid = record_id(db)
    _decide_in_sql(db, rid, people["r1"]["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="Reviewer"):
        _approve_in_sql(db, rid, people["analyst"]["id"])


def test_sql_inactive_checker_is_refused(queued, db, settings, people):
    rid = record_id(db)
    _decide_in_sql(db, rid, people["r1"]["id"])
    gone = make_user(settings, "reviewer", active=False)
    with pytest.raises(psycopg.errors.RaiseException, match="active"):
        _approve_in_sql(db, rid, gone["id"])


def test_sql_checker_must_be_the_transaction_user(queued, db, people):
    rid = record_id(db)
    _decide_in_sql(db, rid, people["r1"]["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="transaction user"):
        _approve_in_sql(db, rid, people["r2"]["id"], txn_user=people["analyst"]["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="transaction user"):
        _approve_in_sql(db, rid, people["r2"]["id"], txn_user=False)


def test_sql_nothing_final_nothing_to_approve(queued, db, people):
    rid = record_id(db)
    with pytest.raises(psycopg.errors.RaiseException, match="nothing to approve"):
        _approve_in_sql(db, rid, people["r2"]["id"])
    _decide_in_sql(db, rid, people["r1"]["id"], state="needs_examination")
    with pytest.raises(psycopg.errors.RaiseException, match="nothing to approve"):
        _approve_in_sql(db, rid, people["r2"]["id"])


def test_sql_decision_author_must_be_the_transaction_user(queued, db, people):
    rid = record_id(db)
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(people["r2"]["id"]),))
        with pytest.raises(psycopg.errors.RaiseException, match="transaction user"):
            c.execute("INSERT INTO app.review_decision (record_id, action, resulting_state, decided_by) "
                      "VALUES (%s, 'requires_further_examination', 'needs_examination', %s)", (rid, people["r1"]["id"]))


@pytest.mark.parametrize("table,col", [("app.review_decision", "decided_at"), ("app.approval", "at"),
                                       ("app.flag_confirmation", "at"), ("app.record", "created_at"),
                                       ("app.classification_proposal", "created_at")])
def test_review_rows_are_insert_only(scored, client, clock, db, people, table, col):
    rid = record_id(db)
    propose(db, rid)
    as_user(client, people["r1"], clock)
    assert decide(client, rid, "accept").status_code == 201
    fid = flag_id(db, "refund-helpdesk.test", "I01")
    assert client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed"}).status_code == 201
    as_user(client, people["r2"], clock)
    assert approve(client, rid).status_code == 201
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0
        for sql in (f"UPDATE {table} SET {col} = {col}", f"DELETE FROM {table}"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(sql)


# ------------------------------------------------------------------ rule configs use the same trigger (F11)

def test_rule_config_activation_writes_an_approval_with_the_real_author(client, settings, clock, db):
    admin = as_role(client, settings, clock, "admin")
    changed = copy.deepcopy(scoring.SEED_CONFIG)
    changed["params"]["min_complaints"] = 3
    cid = client.post(f"{API}/rule-configs", json={"config": changed, "note": "SYNTHETIC"}).json()["id"]
    reviewer = as_role(client, settings, clock, "reviewer")
    assert client.post(f"{API}/rule-configs/{cid}/activate").status_code == 200
    got = q(db, "SELECT subject_type, maker_id::text, checker_id::text, decision FROM app.approval")
    assert got == [("rule_config", str(admin["id"]), str(reviewer["id"]), "approved")]


def test_sql_rule_config_author_cannot_approve(db, settings):
    reviewer = make_user(settings, "reviewer")
    with scratch_db.connect("thadam_owner", db) as c:
        cid = c.execute("INSERT INTO cfg.rule_config (version, body, authored_by, note) VALUES ((SELECT max(version) + 1 FROM cfg.rule_config), %s, %s, 'SYNTHETIC') "
                        "RETURNING id", (scoring.canonical(scoring.SEED_CONFIG) + " ", reviewer["id"])).fetchone()[0]
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(reviewer["id"]),))
        with pytest.raises(psycopg.errors.RaiseException, match="decided|author"):
            c.execute("INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision) "
                      "VALUES ('rule_config', %s, %s, %s, 'approved')", (cid, reviewer["id"], reviewer["id"]))


# ------------------------------------------------------------------ confirm individual red flags

@pytest.fixture()
def scored(queued, settings):
    score.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))
    return queued


def flag_id(db, value, rule):
    return q(db, "SELECT f.id FROM app.flag_result f JOIN app.score_run r ON r.id = f.score_run_id "
                 "JOIN app.indicator i ON i.id = r.indicator_id WHERE i.value_norm = %s AND f.rule_code = %s "
                 "ORDER BY f.id DESC LIMIT 1", value, rule)[0][0]


def test_confirm_and_reject_individual_flags(scored, client, db):
    d = ind_id(db, "refund-helpdesk.test")
    before = client.get(f"{API}/websites/{d}/score").json()["score"]
    fid = flag_id(db, "refund-helpdesk.test", "I01")                     # FALSE: one complaint
    r = client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed", "remark": "SYNTHETIC"})
    assert r.status_code == 201
    unknown = flag_id(db, "refund-helpdesk.test", "P08")
    assert client.post(f"{API}/flags/{unknown}/confirmation", json={"state": "confirmed"}).status_code == 422
    assert client.post(f"{API}/flags/{fid}/confirmation", json={"state": "maybe"}).status_code == 422
    assert client.post(f"{API}/flags/999999/confirmation", json={"state": "confirmed"}).status_code == 404
    client.post(f"{API}/flags/{fid}/confirmation", json={"state": "rejected", "remark": "SYNTHETIC: wrong"})
    after = client.get(f"{API}/websites/{d}/score").json()["score"]
    i01 = next(f for f in after["flags"] if f["rule_code"] == "I01")
    assert i01["human"]["state"] == "rejected" and i01["human"]["current"] is True
    assert next(f for f in after["flags"] if f["rule_code"] == "D01")["human"] is None
    # a human confirmation never changes the rule numbers
    assert {k: after[k] for k in ("red_flag_pct", "coverage_pct", "level")} == \
           {k: before[k] for k in ("red_flag_pct", "coverage_pct", "level")}
    assert [e[3]["state"] for e in events(db, "review.flag")] == ["confirmed", "rejected"]


def test_a_confirmation_on_an_older_score_is_shown_as_not_current(scored, client, settings, db):
    d = ind_id(db, "refund-helpdesk.test")
    fid = flag_id(db, "refund-helpdesk.test", "I01")
    client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed"})
    with score.connect(settings, "test") as conn:
        score.queue_websites(conn, [d], "analyst_request")
        conn.commit()
    score.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))
    i01 = next(f for f in client.get(f"{API}/websites/{d}/score").json()["score"]["flags"] if f["rule_code"] == "I01")
    assert i01["human"]["state"] == "confirmed" and i01["human"]["current"] is False


@pytest.mark.parametrize("role,code", [("reviewer", 201), ("auditor", 403), ("admin", 403)])
def test_who_may_confirm_flags(scored, client, settings, clock, db, role, code):
    as_role(client, settings, clock, role)
    fid = flag_id(db, "refund-helpdesk.test", "I01")
    assert client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed"}).status_code == code


# ------------------------------------------------------------------ Fraud Type (owner's NCRP-based list, 13 Dec)

FRAUD_CATEGORIES = ["Online Financial Fraud", "Online and Social Media Related Crime",
                    "Hacking / Damage to Computer, Computer System, etc.", "Cryptocurrency Crime",
                    "Crime Related to Women / Children", "Other Recognized NCRP Domains"]


def test_the_owners_fraud_type_list_is_a_placeholder_with_its_categories(client, analyst):  # noqa: F811
    body = client.get(f"{API}/fraud-types").json()
    assert "PLACEHOLDER - NOT THE OFFICIAL SCHEMA" in body["note"]
    assert [c["label"] for c in body["categories"]] == FRAUD_CATEGORIES
    types = body["fraud_types"]
    assert len(types) == 24 and sum(1 for t in types if t["category"]) == 23
    upi = next(t for t in types if t["code"] == "upi")
    assert upi["label"] == "UPI Related Frauds" and upi["category"] == "online_financial_fraud"
    assert upi["placeholder"] is True and upi["label_ta"] and "source_ref" not in upi
    last = types[-1]
    assert last["code"] == "category_undetermined" and last["category"] is None


def test_a_decision_can_carry_a_fraud_type(queued, client, db):
    rid = record_id(db)
    r = decide(client, rid, "select_other_category", website_type="fake_investment_trading",
               fraud_type="cryptocurrency_fraud")
    assert r.status_code == 201
    rec = view(client, rid)["record"]
    assert rec["fraud_type"]["code"] == "cryptocurrency_fraud"
    assert rec["fraud_type"]["category"]["label"] == "Cryptocurrency Crime"
    assert decide(client, rid, "select_other_category", website_type="phishing").status_code == 201
    assert view(client, rid)["record"]["fraud_type"] is None          # each decision says it again, or none


def test_accept_takes_the_ai_fraud_type_too(queued, client, db):
    rid = record_id(db)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("INSERT INTO app.classification_proposal (record_id, website_type_top3, fraud_type_top3, confidence, "
                  "abstained, signals_used, is_synthetic, prompt_version, model_name, revision_id, facts_sha256) "
                  "VALUES (%s, %s, %s, 0.700, false, '{}', true, 'test', 'SYNTHETIC', (SELECT max(cr.id) FROM app.complaint_revision cr JOIN app.record r ON r.complaint_id = cr.complaint_id), sha256('x'))",
                  (rid, json.dumps([{"code": "fake_loan", "confidence": "0.700", "evidence": []}]),
                   json.dumps([{"code": "upi", "confidence": "0.600", "evidence": []}])))
    assert decide(client, rid, "accept").status_code == 201
    assert view(client, rid)["record"]["fraud_type"]["code"] == "upi"


@pytest.mark.parametrize("action,body", [("select_other_category", {"website_type": "phishing", "fraud_type": "nope"}),
                                         ("mark_benign_false_positive", {"fraud_type": "upi"}),
                                         ("requires_further_examination", {"fraud_type": "upi"}),
                                         ("add_remark", {"remarks": "x", "fraud_type": "upi"})])
def test_fraud_type_refused_where_it_does_not_belong(queued, client, db, action, body):
    assert decide(client, record_id(db), action, **body).status_code == 422


def test_sql_benign_never_has_a_fraud_type(queued, db, people):
    rid = record_id(db)
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(people["r1"]["id"]),))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO app.review_decision (record_id, action, resulting_state, website_type_code, "
                      "fraud_type_code, decided_by) VALUES (%s, 'mark_benign_false_positive', 'benign_false_positive', "
                      "'benign_legitimate', 'upi', %s)", (rid, people["r1"]["id"]))
