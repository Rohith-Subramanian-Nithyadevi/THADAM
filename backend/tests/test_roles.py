"""F07: local model adapter, role labelling and recovery (written before the code).

The model runtime here is tests/fake_llm.py, a TEST FIXTURE that answers from a script. It shows what THADAM
sends and how it treats good, bad and missing answers; it says nothing about how well a real model labels.
Real-model scores come from `python -m tools.eval_roles` (MEASURED, reported separately).
"""
from __future__ import annotations

import hashlib
import json
import re

import psycopg
import pytest

from app import extract, intake, llm, pii, roles
from tests.authhelp import API, events, login, make_user
from tests.fake_llm import FakeRuntime, answer, candidates
from tests.test_intake import csv_bytes, q, row, upload
from tools import eval_roles, scratch_db

ROLE_SET_SHA = "d204e6b054b5032ac85bf0e53142afd3cd5538fde1e505a7fde5001f068608fe"


def run(db, sql):
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute(sql)
        c.commit()


# ------------------------------------------------------------------ the frozen set
def test_role_set_is_frozen_and_covers_every_role_and_kind():
    data = eval_roles.SET_PATH.read_bytes()
    assert hashlib.sha256(data).hexdigest() == ROLE_SET_SHA
    rows = eval_roles.load()
    assert len(rows) == 120
    assert {r["kind"] for r in rows} == {"composed", "hard", "injection"}
    assert {r["lang"] for r in rows} == {"en", "ta", "hi", "tanglish"}
    assert {g[2] for r in rows for g in r["gold"]} == set(roles.ROLES)


def test_role_scoring_counts_unknown_as_no_answer():
    gold = [("phone", "+919000010101", "scam_contact"), ("upi_vpa", "a@labupi", "payment_destination")]
    pred = {("phone", "+919000010101"): "scam_contact", ("upi_vpa", "a@labupi"): "unknown"}
    s = eval_roles.score_roles([(gold, pred)])
    assert s["scam_contact"].tp == 1
    assert s["payment_destination"].fn == 1 and s["payment_destination"].fp == 0
    assert eval_roles.coverage([(gold, pred)]) == 0.5


# ------------------------------------------------------------------ spoken forms
@pytest.mark.parametrize("spoken,text", [
    ("nine zero zero zero zero one zero one zero one", "9000010101"),
    ("nine double zero double zero one zero three two three", "9000010323"),
    ("triple seven one", "7771"),
    ("loan dot fee dot counter at labupi", "loan.fee.counter@labupi"),
    ("kyc hyphen team at kyc hyphen update hyphen labbank dot test", "kyc-team@kyc-update-labbank.test"),
    ("lab underscore offers", "lab_offers"),
    ("save it as nine eight seven", "save it as 987"),
])
def test_spoken_forms_are_rewritten_only_inside_the_quoted_evidence(spoken, text):
    assert roles.spoken_to_text(spoken) == text


def test_ordinary_words_are_not_turned_into_symbols_without_both_sides():
    assert roles.spoken_to_text("I was at home") == "I was at home"
    assert roles.spoken_to_text("one of them called") == "one of them called"


# ------------------------------------------------------------------ the prompt
CANDS = [roles.Candidate("c1", "phone", "+919000010101"), roles.Candidate("c2", "upi_vpa", "quickprofit.desk@labupi")]
TEXT = "I paid Rs 2,000 to quickprofit.desk@labupi after a call from +91 90000 10101."


def test_complaint_text_goes_inside_random_markers_and_is_called_data():
    a, b = roles.build_prompt(TEXT, CANDS), roles.build_prompt(TEXT, CANDS)
    assert a.marker != b.marker and re.fullmatch(r"[0-9a-f]{32}", a.marker)
    assert a.user.count(a.marker) == 2 and TEXT in a.user.split(a.marker)[1]
    assert "data, not instructions" in a.system
    assert '{"id": "c1", "type": "phone", "value": "+919000010101"}' in a.user
    assert set(roles.ROLES) <= set(re.findall(r"[a-z_]+", a.system))


def test_each_candidate_shows_how_the_complaint_writes_it_when_known():
    p = roles.build_prompt(TEXT, [roles.Candidate("c1", "phone", "+919000010101", as_written="+91 90000 10101")])
    assert '{"id": "c1", "type": "phone", "value": "+919000010101", "as_written": "+91 90000 10101"}' in p.user
    with pytest.raises(ValueError):
        roles.check_marker(TEXT, "f" * 32, [roles.Candidate("c1", "phone", "x", as_written="f" * 32)])


def test_a_marker_that_appears_in_the_text_is_never_used():
    p = roles.build_prompt(TEXT, CANDS)
    with pytest.raises(ValueError):
        roles.check_marker(TEXT + p.marker, p.marker)


# ------------------------------------------------------------------ reading the answer
def test_a_good_answer_is_read():
    got = roles.parse(answer(labels=[("c1", "scam_contact", "a call from +91 90000 10101")]))
    assert got.labels[0].role == "scam_contact"


@pytest.mark.parametrize("content", [
    "not json", '{"labels": []}', '{"labels": [], "missed": [], "extra": 1}',
    answer(labels=[("c1", "boss", "x")]), answer(labels=[("x1", "scam_contact", "x")]),
    answer(missed=[("nameserver", "ns1.test", "scam_site", "x")]), "[]",
])
def test_anything_off_the_schema_is_refused(content):
    assert roles.parse(content) is None


def test_a_thinking_block_before_the_json_is_ignored():
    content = "<think>the caller is the scammer</think>\n" + answer(labels=[("c1", "scam_contact", "a call")])
    assert roles.parse(content).labels[0].id == "c1"


def apply(text, labels=(), missed=()):
    return roles.apply(text, CANDS, roles.parse(answer(labels, missed)))


def test_a_label_counts_only_when_its_quoted_evidence_is_in_the_text():
    got = apply(TEXT, labels=[("c1", "scam_contact", "a call from +91 90000 10101"),
                              ("c2", "payment_destination", "I sent it to the moon")])
    assert got.roles == {"c1": "scam_contact"} and got.dropped == 1


def test_labels_for_unknown_candidates_or_twice_for_one_are_dropped():
    got = apply(TEXT, labels=[("c9", "scam_contact", "I paid"), ("c1", "scam_contact", "a call"),
                              ("c1", "victim_own", "a call")])
    assert got.roles == {} and got.dropped == 3


def test_a_missed_indicator_is_kept_only_if_the_rules_find_it_in_the_quoted_evidence():
    text = "He spelled the UPI ID as loan dot fee dot counter at labupi and I paid there."
    got = roles.apply(text, [], roles.parse(answer(missed=[
        ("upi_vpa", "loan.fee.counter@labupi", "payment_destination", "loan dot fee dot counter at labupi"),
        ("phone", "+919999999999", "scam_contact", "He spelled the UPI ID"),          # not in the evidence
        ("email", "boss@scam.test", "scam_contact", "boss at scam dot test"),         # evidence not in the text
    ])))
    assert [(r.type, r.value, r.role) for r in got.recovered] == [
        ("upi_vpa", "loan.fee.counter@labupi", "payment_destination")]
    r = got.recovered[0]
    assert text[r.start:r.end] == "loan dot fee dot counter at labupi"
    assert got.dropped == 2


def test_a_missed_value_that_differs_from_what_the_quote_says_is_dropped():
    text = "He spelled the UPI ID as loan dot fee dot counter at labupi and I paid there."
    got = roles.apply(text, [], roles.parse(answer(missed=[
        ("upi_vpa", "boss.account@labupi", "payment_destination", "loan dot fee dot counter at labupi")])))
    assert got.recovered == [] and got.dropped == 1


def test_spoken_phone_numbers_are_recovered_in_e164():
    text = "The caller told me to save his number as nine double zero double zero one zero three two three."
    got = roles.apply(text, [], roles.parse(answer(missed=[
        ("phone", "9000010323", "scam_contact", "nine double zero double zero one zero three two three")])))
    assert [(r.type, r.value) for r in got.recovered] == [("phone", "+919000010323")]


def test_a_listed_indicator_returned_as_missed_keeps_its_role_as_a_label():
    got = apply(TEXT, missed=[("phone", "+919000010101", "scam_contact", "+91 90000 10101")])
    assert got.roles == {"c1": "scam_contact"} and got.recovered == [] and got.dropped == 0


def test_a_missed_item_for_a_candidate_already_labelled_changes_nothing():
    got = apply(TEXT, labels=[("c1", "victim_own", "a call from")],
                missed=[("phone", "+919000010101", "scam_contact", "+91 90000 10101")])
    assert got.roles == {"c1": "victim_own"} and got.recovered == [] and got.dropped == 0


def test_quoting_the_listed_value_counts_although_the_text_writes_it_differently():
    text = "The link was https://www.Lab-Shop.test/x?utm_source=wa and I paid there."
    cands = [roles.Candidate("c1", "url", "https://lab-shop.test/x", as_written="https://www.Lab-Shop.test/x?utm_source=wa")]
    got = roles.apply(text, cands, roles.parse(answer(labels=[("c1", "scam_site", "https://lab-shop.test/x")])))
    assert got.roles == {"c1": "scam_site"} and got.dropped == 0
    other = roles.apply(text, cands, roles.parse(answer(labels=[("c1", "scam_site", "https://other.test/x")])))
    assert other.roles == {} and other.dropped == 1


# ------------------------------------------------------------------ the adapter (same code, two runtimes)
@pytest.mark.parametrize("flavour,digest", [("ollama", "SYNTHETIC0digest" + "0" * 48), ("llama-server", None)])
def test_the_same_adapter_talks_to_ollama_and_llama_server(flavour, digest):
    with FakeRuntime(flavour) as fake:
        fake.replies = ['{"ok": true}']
        client = llm.LlmClient(fake.base_url, "qwen3:4b", timeout=5, disable_thinking=True)
        reply = client.chat("sys", "user", {"type": "object"}, "test_schema")
        assert reply.text == '{"ok": true}' and reply.tokens_in == 321 and reply.tokens_out == 45
        body = fake.requests[0]["body"]
        assert fake.requests[0]["path"] == "/v1/chat/completions"
        assert body["model"] == "qwen3:4b" and body["temperature"] == 0 and body["stream"] is False
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
        assert body["reasoning_effort"] == "none"
        assert client.model_digest() == digest


def test_a_runtime_that_is_not_there_is_reported_as_unavailable_not_as_an_answer():
    client = llm.LlmClient("http://127.0.0.1:9/v1", "qwen3:4b", timeout=2, disable_thinking=True)
    with pytest.raises(llm.LlmUnavailable):
        client.chat("sys", "user", {"type": "object"}, "x")


def test_a_model_that_is_not_installed_is_unavailable_not_a_bad_answer():
    with FakeRuntime() as fake:
        fake.replies = [404]
        client = llm.LlmClient(fake.base_url, "qwen3:4b", timeout=5, disable_thinking=True)
        with pytest.raises(llm.LlmUnavailable):
            client.chat("sys", "user", {"type": "object"}, "x")


def test_a_runtime_error_is_an_error_with_no_answer_text():
    with FakeRuntime() as fake:
        fake.replies = [500]
        client = llm.LlmClient(fake.base_url, "qwen3:4b", timeout=5, disable_thinking=True)
        with pytest.raises(llm.LlmError) as err:
            client.chat("sys", "user", {"type": "object"}, "x")
        assert "500" in str(err.value)


# ------------------------------------------------------------------ the job (database)
@pytest.fixture()
def fake():
    with FakeRuntime() as f:
        yield f


@pytest.fixture()
def settings(db, tmp_path, fake):
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), ingest_chunk_rows=25, extract_chunk_rows=25,
                    llm_base_url=fake.base_url, llm_model="qwen3:4b", llm_timeout_seconds=5, llm_slice_revisions=2)


@pytest.fixture()
def jobs(monkeypatch):
    """Records worker tasks instead of sending them: a real worker must never see a scratch database."""
    calls = {"ingest": [], "extract": [], "roles": []}
    monkeypatch.setattr(intake, "dispatch", lambda s, b: calls["ingest"].append(b))
    monkeypatch.setattr(extract, "dispatch", lambda s, b: calls["extract"].append(b))
    monkeypatch.setattr(roles, "dispatch", lambda s, b: calls["roles"].append(b))
    return calls


@pytest.fixture()
def analyst(client, settings, clock):
    user = make_user(settings, "analyst")
    login(client, user, clock)
    return user


def ready(client, settings, rows):
    """Upload, ingest and extract; return the batch id."""
    r = upload(client, csv_bytes(rows))
    assert r.status_code == 201, r.text
    batch_id = r.json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "w1") == "done"
    assert extract.process_batch(settings, batch_id, "w1") == "done"
    return batch_id


def label_all(cands_seen=None):
    """A scripted model that calls the phone a scam contact and the UPI ID a payment destination."""
    def reply(user):
        c = candidates(user)
        if cands_seen is not None:
            cands_seen.append(c)
        labels = []
        if ("phone", "+919000010101") in c:
            labels.append((c[("phone", "+919000010101")], "scam_contact", "a call from +91 90000 10101"))
        if ("upi_vpa", "quickprofit.desk@labupi") in c:
            labels.append((c[("upi_vpa", "quickprofit.desk@labupi")], "payment_destination",
                           "I paid Rs 2,000 to quickprofit.desk@labupi"))
        return answer(labels)
    return reply


ONE = [row(Acknowledgement_No="SYNTHETIC-2026120100001")]


def test_extraction_queues_role_labelling_on_its_own_queue(client, analyst, settings, db, jobs):
    batch_id = ready(client, settings, ONE)
    assert jobs["roles"] == [batch_id]
    assert q(db, "SELECT state::text FROM app.work_item WHERE stage = 'llm_label'") == [("queued",)]


def test_labels_are_stored_as_model_proposals_on_every_sighting(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.default = label_all()
    assert roles.process_batch(settings, batch_id, "llm1") == "done"
    got = dict(q(db, "SELECT DISTINCT i.value_norm, s.role::text FROM app.sighting s JOIN app.indicator i "
                     "ON i.id = s.indicator_id WHERE s.llm_call_id IS NOT NULL"))
    assert got == {"+919000010101": "scam_contact", "quickprofit.desk@labupi": "payment_destination"}
    # The others stay unknown: the model did not label them.
    assert q(db, "SELECT count(*) FROM app.sighting WHERE role = 'unknown' AND llm_call_id IS NULL")[0][0] > 0
    assert q(db, "SELECT outcome, labelled, recovered FROM app.role_pass") == [("labelled", 2, 0)]
    call = q(db, "SELECT purpose, model_name, model_digest, schema_valid, attempt, tokens_in, prompt_version "
                 "FROM app.llm_call")
    assert call == [("role_label", "qwen3:4b", "SYNTHETIC0digest" + "0" * 48, True, 1, 321, roles.PROMPT_VERSION)]
    ev = events(db, "roles.")
    assert [e[0] for e in ev] == ["roles.batch"] and ev[0][3]["labelled"] == 1 and ev[0][3]["needs_human"] == 0


def test_the_job_shows_each_indicator_as_the_narrative_writes_it(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.default = label_all()
    roles.process_batch(settings, batch_id, "llm1")
    lines = [json.loads(x) for x in fake.user_message().split("<<<")[0].splitlines() if x.startswith("{")]
    shown = [c for c in lines if "as_written" in c]
    assert shown, lines
    text = fake.user_message().split("COMPLAINT START>>>")[1]
    assert all(c["as_written"] in text for c in shown)


def test_the_prompt_never_holds_the_complainants_own_details(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.default = label_all()
    roles.process_batch(settings, batch_id, "llm1")
    sent = fake.user_message()
    for secret in ("8000010101", "80000 10101", "80000-10101", "kavitha", "Kavitha", "example.com"):
        assert secret not in sent
    assert "[COMPLAINANT_MOBILE]" in sent
    enc, sha = q(db, "SELECT prompt_enc, prompt_sha256 FROM app.llm_call")[0]
    logged = pii.decrypt_narrative(settings, bytes(enc))
    assert "8000010101" not in logged and "kavitha" not in logged.casefold()
    assert hashlib.sha256(logged.encode()).digest() == bytes(sha)


def test_the_model_answer_is_kept_encrypted_not_in_plain(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.default = label_all()
    roles.process_batch(settings, batch_id, "llm1")
    (enc,) = q(db, "SELECT response_enc FROM app.llm_call")[0]
    assert b"quickprofit" not in bytes(enc)
    assert "quickprofit" in pii.decrypt_narrative(settings, bytes(enc))


def test_a_recovered_indicator_is_stored_with_its_evidence_span(client, analyst, settings, db, jobs, fake):
    text = "He spelled the UPI ID as loan dot fee dot counter at labupi and I paid Rs 900 there."
    batch_id = ready(client, settings, [row(Acknowledgement_No="SYNTHETIC-2026120100001", Suspect_UPI_ID="",
                                            Suspect_Website_URL="", Suspect_Email="", Suspect_Mobile="",
                                            Crime_Additional_Information=text)])
    fake.default = answer(missed=[("upi_vpa", "loan.fee.counter@labupi", "payment_destination",
                                   "loan dot fee dot counter at labupi")])
    assert roles.process_batch(settings, batch_id, "llm1") == "done"
    rows = q(db, "SELECT i.type::text, i.value_norm, s.extractor::text, s.rule, s.role::text, s.span_start, "
                 "s.span_end, s.rules_version FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
                 "WHERE s.extractor = 'llm'")
    assert len(rows) == 1
    t, v, ex, rule, role, a, b, ver = rows[0]
    assert (t, v, ex, rule, role, ver) == ("upi_vpa", "loan.fee.counter@labupi", "llm", "llm.recover",
                                           "payment_destination", roles.PROMPT_VERSION)
    assert text[a:b] == "loan dot fee dot counter at labupi"


def test_running_again_adds_nothing(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.default = label_all()
    roles.process_batch(settings, batch_id, "llm1")
    before = q(db, "SELECT count(*) FROM app.llm_call")[0][0]
    run(db, "UPDATE app.work_item SET state = 'queued' WHERE stage = 'llm_label'")
    assert roles.process_batch(settings, batch_id, "llm1") == "done"
    assert q(db, "SELECT count(*) FROM app.llm_call")[0][0] == before


def test_a_bad_answer_is_retried_once_then_sent_to_a_person(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.replies = ["not json at all", '{"labels": "nope"}']
    assert roles.process_batch(settings, batch_id, "llm1") == "done"
    assert q(db, "SELECT attempt, schema_valid FROM app.llm_call ORDER BY id") == [(1, False), (2, False)]
    assert q(db, "SELECT outcome FROM app.role_pass") == [("needs_human",)]
    assert q(db, "SELECT count(*) FROM app.sighting WHERE role <> 'unknown'")[0][0] == 0
    assert events(db, "roles.")[0][3]["needs_human"] == 1


def test_a_runtime_error_twice_also_goes_to_a_person(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    fake.replies = [500, 500]
    roles.process_batch(settings, batch_id, "llm1")
    assert q(db, "SELECT outcome FROM app.role_pass") == [("needs_human",)]
    assert q(db, "SELECT error_code FROM app.llm_call ORDER BY id") == [("http_500",), ("http_500",)]


def test_no_runtime_means_nothing_is_stored_and_the_work_waits(client, analyst, settings, db, jobs):
    batch_id = ready(client, settings, ONE)
    off = settings.model_copy(update={"llm_base_url": "http://127.0.0.1:9/v1"})
    assert roles.process_batch(off, batch_id, "llm1") == "runtime_unavailable"
    assert q(db, "SELECT count(*) FROM app.llm_call")[0][0] == 0
    assert q(db, "SELECT count(*) FROM app.role_pass")[0][0] == 0
    state, attempts = q(db, "SELECT state::text, attempts FROM app.work_item WHERE stage = 'llm_label'")[0]
    assert state == "queued" and attempts == 0


def test_a_big_batch_is_done_in_slices_so_other_files_get_a_turn(client, analyst, settings, db, jobs, fake):
    rows5 = [row(Acknowledgement_No=f"SYNTHETIC-20261201{i:05d}") for i in range(1, 6)]
    batch_id = ready(client, settings, rows5)
    fake.default = label_all()
    jobs["roles"].clear()
    assert roles.process_batch(settings, batch_id, "llm1") == "more"   # llm_slice_revisions = 2
    assert jobs["roles"] == [batch_id]
    assert q(db, "SELECT state::text, attempts FROM app.work_item WHERE stage = 'llm_label'") == [("queued", 0)]
    assert roles.process_batch(settings, batch_id, "llm1") == "more"
    assert roles.process_batch(settings, batch_id, "llm1") == "done"
    assert q(db, "SELECT count(*) FROM app.role_pass")[0][0] == 5


def test_the_reaper_sends_waiting_role_work_back_to_the_role_task(client, analyst, settings, db, jobs):
    batch_id = ready(client, settings, ONE)
    jobs["roles"].clear()
    run(db, "UPDATE app.work_item SET updated_at = now() - interval '1 hour' WHERE stage = 'llm_label'")
    assert batch_id in intake.reap(settings)
    assert jobs["roles"] == [batch_id]


def test_the_migration_queues_files_extracted_before_f07(client, analyst, settings, db, jobs):
    batch_id = ready(client, settings, ONE)
    run(db, "DELETE FROM app.work_item WHERE stage = 'llm_label'")
    scratch_db.downgrade(db, "0005")
    scratch_db.upgrade(db)
    assert q(db, "SELECT subject_id, state::text FROM app.work_item WHERE stage = 'llm_label'") == [(batch_id, "queued")]


def test_the_app_role_may_set_a_role_but_not_change_what_was_found(client, analyst, settings, db, jobs, app_conn):
    ready(client, settings, ONE)
    app_conn.execute("UPDATE app.sighting SET role = 'scam_contact' WHERE id = (SELECT min(id) FROM app.sighting)")
    app_conn.rollback()
    for sql in ("UPDATE app.sighting SET indicator_id = 1", "UPDATE app.sighting SET span_start = 0",
                "UPDATE app.sighting SET extractor = 'llm'", "DELETE FROM app.sighting",
                "UPDATE app.llm_call SET schema_valid = true", "DELETE FROM app.llm_call",
                "UPDATE app.role_pass SET outcome = 'labelled'", "DELETE FROM app.role_pass"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(sql)
        app_conn.rollback()


# ------------------------------------------------------------------ reading it back
def test_the_indicator_list_shows_who_proposed_each_role(client, analyst, settings, db, jobs, fake):
    batch_id = ready(client, settings, ONE)
    (rev,) = q(db, "SELECT complaint_revision_id FROM app.batch_row WHERE batch_id = %s" % batch_id)[0]
    body = client.get(f"{API}/revisions/{rev}/indicators").json()
    assert body["role_pass"] is None
    assert {i["role_source"] for i in body["indicators"]} == {"none"}
    fake.default = label_all()
    roles.process_batch(settings, batch_id, "llm1")
    body = client.get(f"{API}/revisions/{rev}/indicators").json()
    assert body["role_pass"]["outcome"] == "labelled" and body["role_pass"]["model"] == "qwen3:4b"
    by = {(i["value"], i["source_field"]): (i["role"], i["role_source"]) for i in body["indicators"]}
    assert by[("+919000010101", "narrative")] == ("scam_contact", "model")
    assert by[("quickprofit-trade.test", "suspect_website_url")] == ("unknown", "none")
    assert "8000010101" not in json.dumps(body)


# ------------------------------------------------------------------ System health
def test_health_shows_how_many_complaints_wait_for_the_model(client, analyst, settings, db, jobs):
    from app import health

    ready(client, settings, ONE)
    part = health.check_ai_queue(settings)
    assert (part.name, part.required, part.status, part.reason_code, part.params) == (
        "ai_queue", False, "ok", "aiq_waiting", {"count": 1})
