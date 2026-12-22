"""Stage 4 (DECISIONS C56): complaint details, suspect details (audited), batch complaints and progress, officer marks
and added identifiers (B10). Everything SYNTHETIC; no real worker sees the scratch database."""

import psycopg
import pytest

from app import complaint, correlate
from tests.authhelp import API, events
from tests.test_capture_flow import queued, settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role
from tools import scratch_db


def rev_of(db, ack_like="SYNTHETIC-%"):
    return q(db, "SELECT cr.id FROM app.complaint_revision cr JOIN app.complaint c ON c.id = cr.complaint_id "
                 "WHERE c.ncrp_ack_no LIKE %s ORDER BY cr.id LIMIT 1", ack_like)[0][0]


def sightings(client, rev):
    r = client.get(f"{API}/revisions/{rev}/identifiers")
    assert r.status_code == 200, r.text
    return r.json()["identifiers"]


# ------------------------------------------------------------------ B1

def test_details_name_the_file_revision_and_records_but_no_suspect_or_text(queued, client, db):  # noqa: F811
    rev = rev_of(db)
    r = client.get(f"{API}/revisions/{rev}/details")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    d = r.json()
    assert d["ack_no"].startswith("SYNTHETIC-") and d["is_synthetic"] is True and d["batch_id"] == queued
    assert d["file_name"].startswith("SYNTHETIC") and d["revisions"][0]["revision_id"] == rev
    assert d["records"] and {x["website"] for x in d["records"]} >= {"https://quickprofit-trade.test/join"}
    text = r.text.lower()
    assert "suspect_" not in text and "narrative_enc" not in text and "kavitha" not in text
    assert client.get(f"{API}/revisions/999999/details").status_code == 404


def test_suspect_details_are_audited_before_they_leave_and_closed_to_auditors(queued, client, db, settings,  # noqa: F811
                                                                             clock):
    rev = rev_of(db)
    before = len(events(db, "suspect."))
    r = client.get(f"{API}/revisions/{rev}/suspect-details")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    got = {f["field"]: f["value"] for f in r.json()["fields"]}
    assert set(got) == set(complaint.SUSPECT_FIELDS) and r.json()["warning"]   # this batch left them empty (QUIET)
    assert {"suspects", "platforms", "payments", "crypto"} <= set(r.json())
    assert len(events(db, "suspect.")) == before + 1
    as_role(client, settings, clock, "auditor")
    assert client.get(f"{API}/revisions/{rev}/suspect-details").status_code == 403
    assert client.get(f"{API}/revisions/{rev}/details").status_code == 200        # facts without personal data
    assert client.get(f"{API}/revisions/{rev}/identifiers").status_code == 200
    as_role(client, settings, clock, "admin")
    assert client.get(f"{API}/revisions/{rev}/details").status_code == 403


# ------------------------------------------------------------------ B2, B3

def test_batch_complaints_count_what_was_found_and_filter(queued, client, db):  # noqa: F811
    r = client.get(f"{API}/batches/{queued}/complaints")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["counts"]["all"] == 1 and got["counts"]["nothing_found"] == 0 and got["counts"]["new"] == 1
    row = got["complaints"][0]
    assert row["extracted"] is True and row["total"] > 0 and row["websites"] >= 3 and row["kind"] == "new"
    assert row["types"].get("url", 0) >= 1
    assert client.get(f"{API}/batches/{queued}/complaints", params={"show": "nothing_found"}).json()["complaints"] == []
    assert client.get(f"{API}/batches/{queued}/complaints", params={"find": "quickprofit"}).json()["counts"]["all"] == 1
    assert client.get(f"{API}/batches/{queued}/complaints", params={"find": "nowhere-at-all"}).json()["counts"]["all"] == 0
    assert client.get(f"{API}/batches/{queued}/complaints", params={"show": "bogus"}).status_code == 422
    assert client.get(f"{API}/batches/999999/complaints").status_code == 404


def test_progress_says_waiting_for_work_not_done_and_never_clean(queued, client, db):  # noqa: F811
    r = client.get(f"{API}/batches/{queued}/progress")
    assert r.status_code == 200, r.text
    p = r.json()
    s = p["steps"]
    assert s["rows"]["done"] == 1 and s["extracted"]["done"] == 1 and s["extracted"]["nothing_found"] == 0
    assert s["compared"]["state"] == "done"
    assert s["visits"]["websites"] >= 3 and s["visits"]["planned"] >= 1
    assert s["visits"]["waiting"] >= 1                     # lab visits queued, nobody ran them
    assert s["scored"]["done"] == 0 and s["scored"]["websites"] >= 3
    assert p["active"] is True
    assert s["roles"]["waiting"] == 1                      # no model pass yet


def test_a_case_decided_before_the_ai_was_asked_is_not_waiting_for_it(queued, client, db):  # noqa: F811
    steps = lambda: client.get(f"{API}/batches/{queued}/progress").json()["steps"]["suggestions"]  # noqa: E731
    was = steps()
    assert was["waiting"] == was["records"] >= 2 and was["decided_first"] == 0
    rid = q(db, "SELECT min(id) FROM app.record WHERE batch_id = %s", queued)[0][0]
    decide = lambda **b: client.post(f"{API}/records/{rid}/decisions", json=b)  # noqa: E731
    assert decide(action="requires_further_examination").status_code == 201
    assert steps() == was                                  # still open: the AI is asked later
    assert decide(action="mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    assert steps() == {**was, "decided_first": 1, "waiting": was["waiting"] - 1}
    assert client.post(f"{API}/records/{rid}/suggestion").status_code in (200, 201, 202)
    assert steps() == was                                  # an officer asked all the same


# ------------------------------------------------------------------ B10: marks

def test_marks_are_new_rows_the_newest_counts_and_reject_needs_a_reason(queued, client, db):  # noqa: F811
    rev = rev_of(db)
    first = sightings(client, rev)[0]
    sid = first["sighting_id"]
    assert first["review"] is None and "other_complaints" in first
    post = lambda body: client.post(f"{API}/revisions/{rev}/identifier-marks", json=body)  # noqa: E731
    assert post({"sighting_id": sid, "action": "reject"}).json()["detail"] == "reason_required"
    assert post({"sighting_id": sid, "action": "role"}).status_code == 422
    assert post({"sighting_id": sid, "action": "role", "role": "anything"}).status_code == 422
    assert post({"sighting_id": sid, "action": "confirm"}).status_code == 201
    assert post({"sighting_id": sid, "action": "reject", "reason": "SYNTHETIC the bank's own page"}).status_code == 201
    got = next(x for x in sightings(client, rev) if x["sighting_id"] == sid)
    assert got["review"]["action"] == "reject" and got["review"]["reason"] == "SYNTHETIC the bank's own page"
    assert post({"sighting_id": sid, "action": "role", "role": "legitimate_reference"}).status_code == 201
    got = next(x for x in sightings(client, rev) if x["sighting_id"] == sid)
    assert got["review"] == {**got["review"], "action": "role", "role": "legitimate_reference"}
    assert q(db, "SELECT count(*) FROM app.sighting_review WHERE sighting_id = %s", sid)[0][0] == 3
    assert {e[0] for e in q(db, "SELECT action FROM audit.event WHERE action LIKE 'identifier.%%'")} == \
        {"identifier.confirm", "identifier.reject", "identifier.role"}
    other = q(db, "SELECT max(id) + 1000 FROM app.sighting")[0][0]
    assert post({"sighting_id": other, "action": "confirm"}).status_code == 404


def test_marks_cannot_be_changed_or_deleted_even_by_the_owner_role(queued, client, db):  # noqa: F811
    rev = rev_of(db)
    sid = sightings(client, rev)[0]["sighting_id"]
    client.post(f"{API}/revisions/{rev}/identifier-marks", json={"sighting_id": sid, "action": "confirm"})
    with scratch_db.connect("thadam_owner", db) as c:
        for sql in ("UPDATE app.sighting_review SET action = 'reject'", "DELETE FROM app.sighting_review",
                    "TRUNCATE app.sighting_review CASCADE"):
            with pytest.raises(psycopg.Error):
                c.execute(sql)
            c.rollback()


def test_a_mark_must_name_a_sighting_of_the_same_complaint_also_in_the_database(queued, client, db):  # noqa: F811
    rev = rev_of(db)
    sid = sightings(client, rev)[0]["sighting_id"]
    uid = q(db, "SELECT id FROM app.app_user LIMIT 1")[0][0]
    other_rev = q(db, "SELECT max(id) FROM app.complaint_revision")[0][0]
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.Error, match="not part of this complaint"):
            c.execute("INSERT INTO app.sighting_review (complaint_revision_id, sighting_id, action, created_by) "
                      "VALUES (%s, %s, 'confirm', %s)", (other_rev + 1 if other_rev == rev else other_rev, sid, uid))


# ------------------------------------------------------------------ B10: added identifiers

def test_an_added_identifier_is_a_normal_sighting_and_correlation_runs_again(queued, client, db, settings):  # noqa: F811
    rev = rev_of(db)
    r = client.post(f"{API}/revisions/{rev}/identifiers",
                    json={"type": "url", "value": "https://missed-offer.test/pay", "role": "scam_site",
                          "reason": "SYNTHETIC written with spaces in the complaint"})
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["batch_id"] == queued and got["next"] == "correlation_queued"
    row = q(db, "SELECT source_field, extractor::text, rule, rules_version, role::text FROM app.sighting WHERE id = %s",
            got["sighting_id"])[0]
    assert row == ("officer", "analyst", "officer.add", "officer", "scam_site")
    shown = next(x for x in sightings(client, rev) if x["sighting_id"] == got["sighting_id"])
    assert shown["role_source"] == "officer" and shown["review"]["action"] == "add"
    assert q(db, "SELECT state::text FROM app.work_item WHERE stage = 'correlate' AND subject_id = %s",
             queued)[0][0] == "queued"
    assert correlate.process_batch(settings, queued, "w1") == "done"
    recs = q(db, "SELECT count(*) FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id "
                 "WHERE i.value_norm = 'https://missed-offer.test/pay'")[0][0]
    assert recs == 1
    assert q(db, "SELECT count(*) FROM app.capture_job WHERE target_url = 'https://missed-offer.test/pay'")[0][0] == 1
    assert [e for e in events(db, "identifier.add")]


def test_added_values_are_checked_by_the_intake_readers(queued, client, db):  # noqa: F811
    rev = rev_of(db)
    add = lambda **b: client.post(f"{API}/revisions/{rev}/identifiers", json={"role": "scam_contact", **b})  # noqa: E731
    assert add(type="phone", value="hello").json()["detail"] == "value_not_recognised"
    assert add(type="upi_vpa", value="not a upi").json()["detail"] == "value_not_recognised"
    assert add(type="asn", value="AS1234").json()["detail"] == "type_not_addable"
    assert add(type="url", value="https://quickprofit-trade.test/join").json()["detail"] == "already_in_complaint"
    r = add(type="phone", value="+91 90000 20202")
    assert r.status_code == 201, r.text
    assert q(db, "SELECT value_norm FROM app.indicator WHERE id = %s", r.json()["indicator_id"])[0][0] == "+919000020202"
    # the batch's correlation is queued again; a second add waits until it has run
    assert add(type="phone", value="+91 90000 30303").json()["detail"] == "batch_still_processing"


def test_a_corrected_value_rejects_the_wrong_one_with_the_reason(queued, client, db, settings):  # noqa: F811
    rev = rev_of(db)
    wrong = next(x for x in sightings(client, rev) if x["value"] == "refund-helpdesk.test")
    body = {"type": "domain", "value": "refund-help-desk.test", "role": "scam_site",
            "replaces": wrong["sighting_id"]}
    assert client.post(f"{API}/revisions/{rev}/identifiers", json=body).json()["detail"] == "reason_required"
    r = client.post(f"{API}/revisions/{rev}/identifiers", json={**body, "reason": "SYNTHETIC typo in the file"})
    assert r.status_code == 201, r.text
    old = next(x for x in sightings(client, rev) if x["sighting_id"] == wrong["sighting_id"])
    assert old["review"]["action"] == "reject" and old["review"]["reason"] == "SYNTHETIC typo in the file"


def test_a_span_must_hold_the_value(queued, client, db, settings):  # noqa: F811
    rev = rev_of(db)
    from app import pii

    text = pii.decrypt_narrative(settings, q(db, "SELECT narrative_enc FROM app.complaint_revision WHERE id = %s",
                                             rev)[0][0])
    at = text.index("example.com/offer")
    bad = client.post(f"{API}/revisions/{rev}/identifiers",
                      json={"type": "domain", "value": "missed.test", "role": "unknown", "span": [at, at + 11]})
    assert bad.json()["detail"] == "span_does_not_hold_value"


def test_only_officers_may_mark_or_add(queued, client, db, settings, clock):  # noqa: F811
    rev = rev_of(db)
    sid = sightings(client, rev)[0]["sighting_id"]
    for role in ("auditor", "admin"):
        as_role(client, settings, clock, role)
        assert client.post(f"{API}/revisions/{rev}/identifier-marks",
                           json={"sighting_id": sid, "action": "confirm"}).status_code == 403
        assert client.post(f"{API}/revisions/{rev}/identifiers",
                           json={"type": "domain", "value": "x.test", "role": "unknown"}).status_code == 403
        assert client.get(f"{API}/batches/{queued}/progress").status_code == 403
    as_role(client, settings, clock, "reviewer")
    assert client.post(f"{API}/revisions/{rev}/identifier-marks",
                       json={"sighting_id": sid, "action": "confirm"}).status_code == 201


def test_normalise_uses_the_same_readers_as_intake():
    assert complaint.normalise("email", "Desk@QuickProfit-Trade.test")[0] == "desk@quickprofit-trade.test"
    assert complaint.normalise("domain", "WWW.Quickprofit-Trade.TEST") is not None
    assert complaint.normalise("ifsc", "SBIN0001234") is not None
    assert complaint.normalise("ifsc", "SBIN1234") is None
    assert complaint.normalise("phone", "") is None
