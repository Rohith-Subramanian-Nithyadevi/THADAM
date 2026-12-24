"""F30 report jobs and API (written before the code): roles, the complaint-text option checked by the server, one key per report,
audit events, double clicks, cancel, lost workers, the 60 second limit and downloads. Everything is SYNTHETIC."""

import hashlib
import json
import logging
import re

import psycopg
import pytest
from cryptography.fernet import Fernet

from app import documents, intake, pii, report, reportdoc
from tests.authhelp import API, login, make_user
from tests.reporthelp import STORY, STORY_TA, SUSPECT, load, rev_of, store, world
from tests.test_intake import row
from tools import scratch_db

PDF = b"%PDF-1.4 SYNTHETIC /Type/Pages/Count 7"
ACK = "SYNTHETIC-2026122000777"


def small_case(client, settings, clock, db):
    """Two complaints without visits: enough for the job rules and quick to build."""
    people = {role: make_user(settings, role) for role in ("analyst", "reviewer", "auditor", "admin")}
    login(client, people["analyst"], clock)
    load(client, settings, [row(Acknowledgement_No=ACK, Crime_Additional_Information=STORY, **SUSPECT),
                            row(Acknowledgement_No="SYNTHETIC-2026122000778", Crime_Additional_Information=STORY_TA)], "SYNTHETIC-small.csv")
    return {"rev": rev_of(db, ACK), "rid": 0, "people": people, "other": rev_of(db, "SYNTHETIC-2026122000778")}


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    with world(tmp_path_factory.mktemp("api"), small_case) as w:
        yield w


class Desk:
    """One test's view of the shared case: signs in, asks for reports, runs the workers by hand."""

    def __init__(self, w):
        self.w, self.client, self.settings, self.db, self.rev = w, w.client, w.settings, w.db, w.rev
        self.sent = []
        self.since = w.q("SELECT coalesce(max(seq), 0) FROM audit.event")[0][0]

    def as_(self, who):
        self.w.clock.advance(30)
        person = who if isinstance(who, dict) else make_user(self.settings, who)
        login(self.client, person, self.w.clock)
        return person

    def ask(self, rev=None, **options):
        body = {"language": "en", "include_narrative": False, "include_screenshots": True, "full_links": False, **options}
        return self.client.post(f"{API}/revisions/{rev or self.rev}/reports", json=body)

    def build(self):
        return report.tick(self.settings, send=lambda rid, key: self.sent.append((rid, key)))

    def render(self, convert=lambda docx: PDF):
        return [report.render(self.settings, rid, key, convert=convert) for rid, key in self.sent[-1:]]

    def ready(self, **options):
        rid = self.ask(**options).json()["id"]
        self.build()
        assert self.render() == ["ready"], self.get(rid)
        return rid

    def get(self, rid):
        r = self.client.get(f"{API}/reports/{rid}")
        assert r.status_code == 200, r.text
        return r.json()

    def pdf(self, rid):
        return self.client.get(f"{API}/reports/{rid}/pdf")

    def events(self, prefix):
        return self.w.q("SELECT action, entity_id, payload FROM audit.event WHERE seq > %s AND action LIKE %s ORDER BY seq", self.since, prefix + "%")

    def sql(self, text, *args):
        with scratch_db.connect("thadam_owner", self.db) as c:
            c.execute(text, args)
            c.commit()


@pytest.fixture()
def desk(shared, monkeypatch):
    monkeypatch.setattr(report.reportdoc, "logo", lambda: None)     # the same result with or without the Wing's file in the folder
    d = Desk(shared)
    d.as_("analyst")
    yield d
    # finish what a test left open, so the next test starts clean
    d.sql("UPDATE app.report SET state = 'cancelled' WHERE state IN ('queued', 'building', 'rendering')")
    d.sql("UPDATE app.work_item SET state = 'done' WHERE stage = 'report' AND state IN ('queued', 'leased')")


# ------------------------------------------------------------------ the whole way

def test_from_button_to_pdf(desk):
    r = desk.ask(include_narrative=True)
    assert r.status_code == 201, r.text
    got = r.json()
    assert got["state"] == "queued" and got["ref_no"] == f"THADAM-RPT-{got['created_at'][:4]}-{got['id']:06d}"
    assert desk.pdf(got["id"]).status_code == 409 and desk.pdf(got["id"]).json()["detail"] == "report_not_ready"
    assert desk.build() == {"sent": 1, "failed": 0}
    assert desk.get(got["id"])["state"] == "rendering"
    assert desk.render() == ["ready"]
    v = desk.get(got["id"])
    assert v["state"] == "ready" and v["pdf_sha256"] == hashlib.sha256(PDF).hexdigest() and v["pdf_size"] == len(PDF) and v["pages"] == 7
    assert v["warnings"] == ["logo_missing"] and re.fullmatch("[0-9a-f]{64}", v["data_fingerprint"]) and v["can_download"] is True
    d = desk.pdf(got["id"])
    assert d.status_code == 200 and d.content == PDF and d.headers["content-type"] == "application/pdf"
    assert re.fullmatch(rf'attachment; filename="THADAM-Report-{ACK}-\d{{8}}-\d{{4}}\.pdf"', d.headers["content-disposition"])
    assert d.headers["cache-control"] == "no-store" and d.headers["x-content-type-options"] == "nosniff"
    assert [e[0] for e in desk.events("report.")] == ["report.requested", "report.generated", "report.downloaded"]


def test_a_real_pdf_through_libreoffice(desk):
    rid = desk.ask(include_narrative=True, language="ta").json()["id"]
    desk.build()
    assert desk.render(convert=reportdoc.to_pdf) == ["ready"]
    from io import BytesIO

    from pypdf import PdfReader
    v, data = desk.get(rid), desk.pdf(rid).content
    assert v["pages"] == len(PdfReader(BytesIO(data)).pages) > 2 and v["pdf_size"] == len(data)


# ------------------------------------------------------------------ roles and the complaint text

def test_who_may_ask(desk):
    desk.as_("admin")
    assert desk.ask().status_code == 403
    assert desk.client.get(f"{API}/reports").status_code == 403
    desk.client.post(f"{API}/auth/logout")
    assert desk.ask().status_code == 401
    assert desk.client.get(f"{API}/reports").status_code == 401 and desk.pdf(1).status_code == 401
    for role in ("reviewer", "auditor"):
        desk.as_(role)
        assert desk.ask().status_code == 201


def test_an_auditor_cannot_get_the_complaint_text(desk):
    desk.as_("auditor")
    r = desk.ask(include_narrative=True)
    assert r.status_code == 403 and r.json()["detail"] == "narrative_not_allowed"
    assert desk.w.q("SELECT count(*) FROM app.report WHERE state = 'queued'") == [(0,)]
    assert [e[0] for e in desk.events("access.")] == ["access.denied"]
    rid = desk.ready()
    model = json.dumps(open_model(desk, rid), ensure_ascii=False)
    assert "WhatsApp group" not in model and SUSPECT["Suspect_Name"] not in model
    assert not desk.events("suspect.view") and not desk.events("narrative.view")
    assert desk.pdf(rid).status_code == 200


def test_an_auditor_cannot_open_an_officers_report(desk):
    rid = desk.ready()
    desk.as_("auditor")
    seen = {r["id"]: r for r in desk.client.get(f"{API}/revisions/{desk.rev}/reports").json()["reports"]}
    assert seen[rid]["officers_only"] is True and seen[rid]["can_download"] is False
    r = desk.pdf(rid)
    assert r.status_code == 403 and r.json()["detail"] == "officers_only"
    assert [e[0] for e in desk.events("access.")] == ["access.denied"]
    desk.as_("reviewer")
    assert desk.pdf(rid).status_code == 200


def test_the_text_option_writes_the_same_event_as_the_button(desk):
    desk.ask(include_narrative=True)
    assert [(e[0], e[1]) for e in desk.events("narrative.")] == [("narrative.view", str(desk.rev))]
    assert [(e[0], e[1]) for e in desk.events("suspect.")] == [("suspect.view", str(desk.rev))]


def test_without_the_text_option_the_text_is_not_opened(desk):
    rid = desk.ready()
    assert not desk.events("narrative.")
    assert "WhatsApp group" not in json.dumps(open_model(desk, rid), ensure_ascii=False)


def test_somebody_else_opening_a_report_with_the_text_is_recorded_as_a_view(desk):
    rid = desk.ready(include_narrative=True)
    assert len(desk.events("narrative.")) == 1
    desk.pdf(rid)
    assert len(desk.events("narrative.")) == 1
    desk.as_("reviewer")
    desk.pdf(rid)
    assert len(desk.events("narrative.")) == 2


def test_the_audit_log_holds_no_personal_data(desk):
    rid = desk.ready(include_narrative=True)
    desk.pdf(rid)
    everything = json.dumps([e[2] for e in desk.events("")], ensure_ascii=False)
    for secret in (SUSPECT["Suspect_Name"], SUSPECT["Suspect_Mobile"], "WhatsApp", "Kavitha", desk.sent[-1][1]):
        assert secret not in everything
    done = next(e[2] for e in desk.events("report.generated"))
    assert done["pdf_sha256"] == hashlib.sha256(PDF).hexdigest() and done["data_fingerprint"] == desk.get(rid)["data_fingerprint"]


# ------------------------------------------------------------------ nothing readable is stored

def blob(desk, rid, column):
    sha = desk.w.q(f"SELECT encode({column}, 'hex') FROM app.report WHERE id = %s", rid)[0][0]
    return sha, b"".join(store(desk.settings).read_verified(sha))


def open_model(desk, rid):
    key = pii.decrypt_narrative(desk.settings, desk.w.q("SELECT key_enc FROM app.report WHERE id = %s", rid)[0][0])
    return json.loads(Fernet(key).decrypt(blob(desk, rid, "model_blob")[1]))


def test_files_are_stored_encrypted_each_with_its_own_key(desk):
    a, b = desk.ready(include_narrative=True), None
    desk.as_("reviewer")
    b = desk.ready(include_narrative=True)
    keys = {k for _, k in desk.sent}
    assert len(keys) == 2
    for rid in (a, b):
        for column in ("model_blob", "pdf_blob"):
            sha, raw = blob(desk, rid, column)
            assert b"%PDF" not in raw and b"WhatsApp" not in raw and ACK.encode() not in raw
            r = desk.client.get(f"{API}/blobs/{sha}")
            assert b"%PDF" not in r.content and b"WhatsApp" not in r.content
    raw = bytes(desk.w.q("SELECT key_enc FROM app.report WHERE id = %s", a)[0][0])
    assert not any(k.encode() in raw for k in keys)


def test_the_key_and_the_blobs_never_leave_through_the_api(desk):
    rid = desk.ready()
    for text in (desk.client.get(f"{API}/reports/{rid}").text, desk.client.get(f"{API}/reports").text):
        assert "key" not in text and "blob" not in text and desk.sent[-1][1] not in text


def test_the_document_worker_needs_no_main_key(desk, monkeypatch):
    rid = desk.ask().json()["id"]
    desk.build()
    bare = desk.settings.model_copy(update={"thadam_text_key": None, "thadam_app_key": None})
    assert report.render(bare, *desk.sent[-1], convert=lambda docx: PDF) == "ready"
    assert desk.pdf(rid).content == PDF


def test_a_changed_stored_report_is_not_handed_out(desk):
    rid = desk.ready()
    sha, _ = blob(desk, rid, "pdf_blob")
    path = store(desk.settings).path(sha)
    import os
    os.chmod(path, 0o644)
    with open(path, "ab") as f:
        f.write(b"x")
    r = desk.pdf(rid)
    assert r.status_code == 500 and r.json()["detail"] == "stored_report_damaged"
    assert not desk.events("report.downloaded")


# ------------------------------------------------------------------ double clicks, one at a time, cancel

def test_a_double_click_gives_the_same_report(desk):
    a, b = desk.ask(), desk.ask()
    assert a.status_code == 201 and b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert len(desk.events("report.requested")) == 1


def test_an_identical_request_within_ten_seconds_gives_the_finished_one(desk):
    rid = desk.ready()
    assert desk.ask().json()["id"] == rid
    desk.sql("ALTER TABLE app.report DISABLE TRIGGER report_guard")
    desk.sql("UPDATE app.report SET created_at = created_at - interval '11 seconds' WHERE id = %s", rid)
    desk.sql("ALTER TABLE app.report ENABLE TRIGGER report_guard")
    assert desk.ask().json()["id"] != rid


def test_one_running_report_per_person_and_complaint(desk):
    desk.ask()
    for change in ({"language": "ta"}, {"full_links": True}):
        r = desk.ask(**change)
        assert r.status_code == 409 and r.json()["detail"] == "report_running", change
    assert desk.ask(rev=desk.w.case["other"]).status_code == 201      # F30b: another row of the list can be pressed
    desk.as_("reviewer")
    assert desk.ask(language="ta").status_code == 201


def test_cancel(desk):
    rid = desk.ask().json()["id"]
    desk.build()
    desk_key = desk.sent[-1]
    me = desk.client
    r = me.post(f"{API}/reports/{rid}/cancel")
    assert r.status_code == 200 and r.json()["state"] == "cancelled"
    assert report.render(desk.settings, *desk_key, convert=lambda docx: PDF) == "gone"
    assert desk.get(rid)["state"] == "cancelled" and desk.pdf(rid).status_code == 409
    assert me.post(f"{API}/reports/{rid}/cancel").status_code == 409
    assert [e[0] for e in desk.events("report.")] == ["report.requested", "report.cancelled"]
    assert desk.ask().status_code == 201  # free again


def test_cancel_while_libreoffice_runs(desk):
    rid = desk.ask().json()["id"]
    desk.build()

    def convert(docx):
        assert desk.client.post(f"{API}/reports/{rid}/cancel").status_code == 200
        return PDF
    assert desk.render(convert) == ["gone"]
    assert desk.get(rid)["state"] == "cancelled" and not desk.events("report.generated")


def test_only_the_person_who_asked_may_cancel(desk):
    rid = desk.ask().json()["id"]
    desk.as_("reviewer")
    assert desk.client.post(f"{API}/reports/{rid}/cancel").status_code == 403
    assert desk.get(rid)["state"] == "queued"


# ------------------------------------------------------------------ the database rules, attacked directly

INSERT = ("INSERT INTO app.report (id, ref_no, revision_id, language, options, created_by{more}) OVERRIDING SYSTEM VALUE VALUES "
          "(%s, 'THADAM-RPT-2026-' || lpad(%s::text, 6, '0'), %s, 'en', %s, %s{vals}) RETURNING officers_only, is_synthetic, complaint_id")


def straight(desk, sets_user, person, options="{}", more="", vals="", n=900000):
    """As the app's own database account, past every check in the code. Rolled back."""
    with scratch_db.connect("thadam_app", desk.db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(sets_user),))
        try:
            return c.execute(INSERT.format(more=more, vals=vals), (n, n, desk.rev, options, person)).fetchone()
        finally:
            c.rollback()


def test_sql_who_may_make_a_report(desk):
    ids = {k: v["id"] for k, v in desk.w.case["people"].items()}
    assert straight(desk, ids["analyst"], ids["analyst"])[0] is True and straight(desk, ids["auditor"], ids["auditor"])[0] is False
    with pytest.raises(psycopg.errors.RaiseException, match="may not make reports"):
        straight(desk, ids["admin"], ids["admin"])
    with pytest.raises(psycopg.errors.RaiseException, match="transaction user"):
        straight(desk, ids["auditor"], ids["analyst"])
    with pytest.raises(psycopg.errors.RaiseException, match="may not open the complaint text"):
        straight(desk, ids["auditor"], ids["auditor"], '{"include_narrative": true}')


def test_sql_the_marks_cannot_be_faked(desk):
    me = desk.w.case["people"]["analyst"]["id"]
    made = straight(desk, me, me, more=", complaint_id, officers_only, is_synthetic", vals=", 1, false, false")
    assert made[:2] == (True, True)


def test_sql_a_finished_report_never_changes(desk):
    rid = desk.ready()
    for text in ("UPDATE app.report SET state = 'queued' WHERE id = %s", "UPDATE app.report SET pages = 1 WHERE id = %s", "DELETE FROM app.report WHERE id = %s"):
        with pytest.raises(psycopg.Error):
            desk.sql(text, rid)
    with scratch_db.connect("thadam_app", desk.db) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE app.report SET officers_only = false WHERE id = %s", (rid,))


# ------------------------------------------------------------------ when something goes wrong

def test_the_time_limit_gives_a_plain_reason_and_a_retry_works(desk):
    rid = desk.ask().json()["id"]
    desk.build()

    def slow(docx):
        raise documents.ConvertTimeout("PDF conversion took more than 60 s")
    assert desk.render(slow) == ["failed"]
    v = desk.get(rid)
    assert v["state"] == "failed" and v["error"] == "convert_timeout"
    assert [(e[0], e[2]["why"]) for e in desk.events("report.failed")] == [("report.failed", "convert_timeout")]
    again = desk.ask()  # Retry: the same request at once makes a new report
    assert again.status_code == 201 and again.json()["id"] != rid


def test_the_limit_is_sixty_seconds_and_libreoffice_is_killed(tmp_path, monkeypatch):
    assert reportdoc.CONVERT_SECONDS == 60
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nsleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setattr(reportdoc, "CONVERT_SECONDS", 0.5)
    with pytest.raises(documents.ConvertTimeout):
        reportdoc.to_pdf(b"x", str(fake))


def test_a_broken_conversion_fails_without_details(desk, caplog):
    rid = desk.ask(include_narrative=True).json()["id"]
    desk.build()

    def broken(docx):
        raise RuntimeError("WhatsApp group /srv/secret")
    with caplog.at_level(logging.INFO):
        assert desk.render(broken) == ["failed"]
    assert desk.get(rid)["error"] == "convert_failed"
    assert "WhatsApp" not in caplog.text and "WhatsApp" not in json.dumps([e[2] for e in desk.events("report.")])


def test_a_model_that_cannot_be_built_fails_with_a_reason(desk, monkeypatch):
    rid = desk.ask().json()["id"]
    monkeypatch.setattr(report.reportmodel, "build_report_model", lambda *a, **k: 1 / 0)
    assert desk.build() == {"sent": 0, "failed": 1}
    assert desk.get(rid)["error"] == "build_failed"


def test_a_lost_worker_is_tried_once_more_then_fails(desk):
    rid = desk.ask().json()["id"]
    desk.build()
    first = desk.sent[-1]
    intake.reap(desk.settings)
    assert desk.build() == {"sent": 0, "failed": 0}                  # the time is not up yet
    late = "UPDATE app.work_item SET lease_until = now() - interval '1 second' WHERE stage = 'report' AND subject_id = %s"
    desk.sql(late, rid)
    intake.reap(desk.settings)
    assert desk.build() == {"sent": 1, "failed": 0}
    assert report.render(desk.settings, *first, convert=lambda docx: PDF) == "gone"  # the late first try has an old key
    assert desk.get(rid)["state"] == "rendering"
    desk.sql(late, rid)
    intake.reap(desk.settings)
    assert desk.build() == {"sent": 0, "failed": 0}
    assert desk.get(rid)["error"] == "stopped"


def test_a_failed_check_of_a_stored_file_warns_and_is_recorded(desk, monkeypatch):
    real = report.reportmodel.build_report_model

    def damaged(*a, **k):
        return {**real(*a, **k), "integrity_failed": ["ab" * 32]}
    monkeypatch.setattr(report.reportmodel, "build_report_model", damaged)
    rid = desk.ready()
    assert desk.get(rid)["warnings"] == ["integrity_failed", "logo_missing"] and desk.get(rid)["state"] == "ready"
    assert [e[2] for e in desk.events("report.integrity_failed")] == [{"files": ["ab" * 32]}]


def test_with_the_logo_there_is_no_warning(desk, monkeypatch):
    from tests.test_report_pdf import logo_png
    monkeypatch.setattr(report.reportdoc, "logo", lambda: logo_png())
    assert desk.get(desk.ready())["warnings"] == []


# ------------------------------------------------------------------ input, lists, lab data

@pytest.mark.parametrize("bad", [{"language": "hi"}, {"language": None}, {"include_narrative": "maybe"}, {"extra": 1}])
def test_bad_input_is_refused(desk, bad):
    assert desk.ask(**bad).status_code == 422


def test_unknown_complaint_and_report(desk):
    assert desk.ask(rev=999999).status_code == 404
    assert desk.client.get(f"{API}/reports/999999").status_code == 404 and desk.pdf(999999).status_code == 404
    assert desk.client.get(f"{API}/revisions/999999/reports").status_code == 404


def test_the_change_header_is_needed(desk):
    r = desk.client.post(f"{API}/revisions/{desk.rev}/reports", json={"language": "en"}, headers={"X-Requested-With": ""})
    assert r.status_code == 403 and not desk.events("report.")


def test_lists_newest_first_and_by_complaint(desk):
    a = desk.ready()
    b = desk.ready(language="ta")
    c = desk.ready(rev=desk.w.case["other"])
    mine = [r["id"] for r in desk.client.get(f"{API}/revisions/{desk.rev}/reports").json()["reports"]]
    assert mine[:2] == [b, a] and c not in mine
    got = desk.client.get(f"{API}/reports", params={"limit": 2}).json()["reports"]
    assert [r["id"] for r in got] == [c, b]
    assert got[1]["ack_no"] == ACK and got[1]["language"] == "ta" and got[1]["created_by"].startswith("analyst_")
    assert got[0]["revision_id"] == desk.w.case["other"]


def test_reports_of_lab_complaints_show_only_in_lab_mode(desk):
    rid = desk.ready()
    batch = desk.w.q("SELECT id FROM app.batch ORDER BY id LIMIT 1")[0][0]
    desk.sql("SELECT app.mark_lab_batches(%s, true)", [batch])
    try:
        assert desk.client.get(f"{API}/reports/{rid}").status_code == 200
        desk.settings.network_mode = "offline"
        assert desk.client.get(f"{API}/reports/{rid}").status_code == 404 and desk.pdf(rid).status_code == 404
        assert rid not in [r["id"] for r in desk.client.get(f"{API}/reports").json()["reports"]]
        with scratch_db.connect("thadam_app", desk.db) as c:            # the table itself hides it, not only the complaint it joins
            count = "SELECT count(*) FROM app.report WHERE id = %s"
            assert c.execute(count, (rid,)).fetchone() == (1,)
            c.execute("SELECT set_config('thadam.hide_lab', 'on', false)")
            assert c.execute(count, (rid,)).fetchone() == (0,)
    finally:
        desk.settings.network_mode = "lab"
        desk.sql("SELECT app.mark_lab_batches(%s, false)", [batch])


# ------------------------------------------------------------------ the workers

def test_the_tasks_run_in_the_right_places():
    from app import worker

    c = worker.celery_app.conf
    assert c.task_routes["thadam.report_render"] == {"queue": "docs"} and "thadam.report_tick" not in c.task_routes
    beat = c.beat_schedule["report-tick"]
    assert beat["task"] == "thadam.report_tick" and beat["schedule"] == 10.0
    assert worker.report_tick("another_db") == "wrong_database" and worker.report_render("another_db", 1, "k") == "wrong_database"


def test_the_one_time_key_is_kept_out_of_the_worker_log(desk, monkeypatch):
    from app import worker

    seen = {}
    monkeypatch.setattr(worker.report_render, "apply_async", lambda **k: seen.update(k))
    report.send_render(desk.settings, 5, "SECRET-KEY")
    assert seen["args"] == [desk.settings.postgres_db, 5, "SECRET-KEY"] and "SECRET-KEY" not in seen["argsrepr"]
