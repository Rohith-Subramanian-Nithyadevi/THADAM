"""F30b (written before the code): one report per complaint from the list, all of them as one batch, the ZIP, lost workers, cancel,
the LibreOffice limit and what the audit log gets. 25 SYNTHETIC complaints."""

import csv
import hashlib
import io
import re
import threading
import time
import zipfile

import psycopg
import pytest

from app import intake, report, reportdoc, worklist
from tests.authhelp import API, make_user
from tests.reporthelp import STORY, STORY_TA, SUSPECT, load, rev_of, world
from tests.test_intake import row
from tests.test_report_api import Desk
from tools import scratch_db

N = 25
TEXT_MARK = "WhatsApp group"          # words of the complaint text that stand nowhere else
OPTS = {"language": "en", "include_narrative": False, "include_screenshots": True, "full_links": False}


def ack(i):
    return f"SYNTHETIC-20261219{i:05d}"


def pdf_for(docx: bytes) -> bytes:
    """Stands in for LibreOffice: a different file for every report."""
    return b"%PDF-1.4 SYNTHETIC /Type/Pages/Count 7 " + hashlib.sha256(docx).hexdigest().encode()


def many(client, settings, clock, db):
    people = {role: make_user(settings, role) for role in ("analyst", "reviewer", "auditor", "admin")}
    from tests.authhelp import login
    login(client, people["analyst"], clock)
    b = load(client, settings, [row(Acknowledgement_No=ack(i), Crime_Additional_Information=STORY, **SUSPECT) for i in range(1, N + 1)],
             "SYNTHETIC-25.csv")
    b2 = load(client, settings, [row(Acknowledgement_No=f"SYNTHETIC-2026122200{i:03d}", Crime_Additional_Information=STORY_TA)
                                 for i in range(1, 4)], "SYNTHETIC-3.csv")
    return {"rev": rev_of(db, ack(1)), "rid": 0, "people": people, "other": rev_of(db, ack(2)), "file": b, "file2": b2}


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    with world(tmp_path_factory.mktemp("batch"), many) as w:
        yield w


class BatchDesk(Desk):
    def all(self, expected=N, **body):
        return self.client.post(f"{API}/report-batches", json={"batch_id": self.w.case["file"], "expected": expected, **OPTS, **body})

    def batch(self, bid):
        r = self.client.get(f"{API}/report-batches/{bid}")
        assert r.status_code == 200, r.text
        return r.json()

    def work(self, convert=pdf_for, most=200):
        """The two workers, one report after the other, until nothing waits."""
        for _ in range(most):
            before = len(self.sent)
            self.build()
            if len(self.sent) == before:
                return
            for rid, key in self.sent[before:]:
                report.render(self.settings, rid, key, convert=convert)

    def list(self, **params):
        r = self.client.get(f"{API}/complaints", params={"batch_id": self.w.case["file"], **params})
        assert r.status_code == 200, r.text
        return r.json()

    def rows(self, sql, *args):
        return self.w.q(sql, *args)

    def zip(self, bid):
        r = self.client.get(f"{API}/report-batches/{bid}/zip")
        assert r.status_code == 200, r.text
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert z.testzip() is None
        text = z.read("INDEX.csv").decode("utf-8-sig")
        return z, list(csv.DictReader(io.StringIO(text))), r


@pytest.fixture()
def desk(shared, monkeypatch):
    monkeypatch.setattr(reportdoc, "logo", lambda: None)
    d = BatchDesk(shared)
    d.as_("analyst")                  # a new account each time, so no test sees another test's reports
    yield d
    d.sql("UPDATE app.report SET state = 'cancelled' WHERE state IN ('queued', 'building', 'rendering')")
    d.sql("UPDATE app.report_batch SET state = 'cancelled' WHERE state = 'running'")
    d.sql("UPDATE app.work_item SET state = 'done' WHERE stage = 'report' AND state IN ('queued', 'leased')")
    shared.settings.report_processes = 1


# ------------------------------------------------------------------ the list

def test_every_row_carries_its_own_latest_report(desk):
    first = desk.list()["complaints"]
    assert len(first) == N and all(c["latest_report"] is None and c["has_text"] is True for c in first)
    assert all(c["latest_revision_id"] == rev_of(desk.db, c["ack_no"]) for c in first)
    rid = desk.ask().json()["id"]
    got = {c["ack_no"]: c["latest_report"] for c in desk.list()["complaints"]}
    assert got[ack(1)]["id"] == rid and got[ack(1)]["state"] == "queued" and got[ack(1)]["created_at"]
    assert [a for a, r in got.items() if r] == [ack(1)]              # that complaint only
    desk.work()
    page = desk.list(limit=1)["complaints"]                          # the same after a reload, on any page
    assert page[0]["latest_report"]["id"] == rid and page[0]["latest_report"]["state"] == "ready"


def test_a_row_never_offers_a_colleagues_report(desk):
    desk.ready()
    desk.as_("reviewer")
    assert all(c["latest_report"] is None for c in desk.list()["complaints"])


def test_a_cancelled_report_leaves_the_row_as_it_was(desk):
    rid = desk.ready()
    second = desk.ask(language="ta").json()["id"]
    assert desk.list(limit=1)["complaints"][0]["latest_report"]["id"] == second
    desk.client.post(f"{API}/reports/{second}/cancel")
    assert desk.list(limit=1)["complaints"][0]["latest_report"]["id"] == rid


def test_a_report_of_an_older_version_is_not_offered(desk):
    a = "SYNTHETIC-2026122200001"
    old = rev_of(desk.db, a)
    desk.ready(rev=old)
    look = lambda: next(c for c in desk.client.get(f"{API}/complaints", params={"find": a}).json()["complaints"])
    assert look()["latest_report"]["state"] == "ready"
    load(desk.client, desk.settings, [row(Acknowledgement_No=a, Crime_Additional_Information=STORY_TA, Current_NCRP_Status="Changed")], "SYNTHETIC-new.csv")
    got = look()
    assert got["latest_revision_id"] == rev_of(desk.db, a) != old and got["latest_report"] is None


def count_queries(monkeypatch, call):
    seen = []
    real = psycopg.Connection.execute
    monkeypatch.setattr(psycopg.Connection, "execute", lambda self, sql, *a, **k: (seen.append(str(sql)), real(self, sql, *a, **k))[1])
    call()
    monkeypatch.setattr(psycopg.Connection, "execute", real)
    return len(seen)


def test_the_number_of_queries_does_not_grow_with_the_rows(desk, monkeypatch):
    desk.ready()
    five = count_queries(monkeypatch, lambda: desk.list(limit=5))
    more = count_queries(monkeypatch, lambda: desk.list(limit=25))
    assert five == more and 0 < five < 20


def test_a_second_row_can_be_pressed_while_the_first_is_made(desk):
    a, b = desk.ask(), desk.ask(rev=desk.w.case["other"])
    assert a.status_code == b.status_code == 201
    desk.work()
    assert desk.get(a.json()["id"])["state"] == desk.get(b.json()["id"])["state"] == "ready"


# ------------------------------------------------------------------ all of them

def test_25_complaints_give_25_separate_reports_and_one_zip(desk):
    r = desk.all()
    assert r.status_code == 201, r.text
    b = r.json()
    assert re.fullmatch(r"THADAM-RPB-\d{4}-\d{6}", b["ref_no"]) and (b["state"], b["total"], b["ready"]) == ("running", N, 0)
    assert b["mine"] is True and b["can_download"] is False
    assert desk.client.get(f"{API}/report-batches/{b['id']}/zip").json()["detail"] == "batch_running"
    desk.build()
    desk.render(pdf_for)
    assert desk.batch(b["id"])["ready"] == 1 and desk.list()["report_batch"]["ready"] == 1
    desk.work()
    got = desk.batch(b["id"])
    assert (got["state"], got["ready"], got["failed"], got["cancelled"]) == ("done", N, 0, 0) and got["can_download"] is True
    rows = desk.rows("SELECT ref_no, encode(pdf_sha256, 'hex'), complaint_id, state, is_synthetic FROM app.report WHERE report_batch_id = %s", b["id"])
    assert len(rows) == len({x[0] for x in rows}) == len({x[1] for x in rows}) == len({x[2] for x in rows}) == N
    assert {x[3] for x in rows} == {"ready"}
    z, index, answer = desk.zip(b["id"])
    names = z.namelist()
    assert names[-1] == "INDEX.csv" and len(names) == N + 1 == len(set(names)) and all(n.endswith(".pdf") for n in names[:-1])
    assert answer.headers["content-type"] == "application/zip" and answer.headers["cache-control"] == "no-store"
    assert re.search(r'filename="THADAM-Reports-[A-Za-z0-9._-]+\.zip"', answer.headers["content-disposition"])
    assert list(index[0]) == ["Complaint ID", "Report reference", "Status", "SHA-256", "Time (IST)", "Language", "Failure reason"]
    assert {(i["Report reference"], i["SHA-256"]) for i in index} == {(x[0], x[1]) for x in rows}
    assert {hashlib.sha256(z.read(n)).hexdigest() for n in names[:-1]} == {x[1] for x in rows}
    assert [i["Complaint ID"] for i in index] == [ack(i) for i in range(1, N + 1)]
    assert {i["Status"] for i in index} == {"Ready"} and {i["Language"] for i in index} == {"English"}


def test_n_is_the_whole_filtered_list_not_the_page(desk):
    assert desk.list(limit=5)["counts"]["all"] == N
    b = desk.all().json()
    assert b["total"] == N
    revs = {x[0] for x in desk.rows("SELECT revision_id FROM app.report WHERE report_batch_id = %s", b["id"])}
    assert revs == {c["latest_revision_id"] for c in desk.list(limit=100)["complaints"]}


def test_the_search_and_the_file_narrow_the_batch(desk):
    assert desk.all(expected=1, find=ack(7)).json()["total"] == 1
    desk.as_("reviewer")
    assert desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["total"] == 3


def test_a_list_that_changed_opens_nothing(desk):
    r = desk.all(expected=24)
    assert r.status_code == 409 and r.json()["detail"] == "list_changed"
    assert desk.all(expected=1, find="nobody").status_code == 409
    assert not desk.events("report") and not desk.events("suspect.view")


def test_an_empty_list_is_refused(desk):
    r = desk.all(expected=0, find="nobody-here")
    assert r.status_code == 409 and r.json()["detail"] == "nothing_to_report"


def test_over_the_limit_is_refused(desk, monkeypatch):
    monkeypatch.setattr(report, "MAX_BATCH", N - 1)
    r = desk.all()
    assert r.status_code == 413 and r.json()["detail"] == "too_many_reports"
    assert not desk.events("report")
    assert desk.list()["report_limit"] == N - 1
    monkeypatch.undo()
    assert report.MAX_BATCH == 100


def test_the_same_request_twice_is_one_batch(desk):
    a, b = desk.all(), desk.all()
    assert (a.status_code, b.status_code) == (201, 200) and a.json()["id"] == b.json()["id"]
    other = desk.all(language="ta")
    assert other.status_code == 409 and other.json()["detail"] == "batch_running"
    desk.work()
    assert desk.all().json()["id"] == a.json()["id"]                 # finished, but less than 10 seconds ago
    desk.sql("ALTER TABLE app.report_batch DISABLE TRIGGER report_batch_guard")
    desk.sql("UPDATE app.report_batch SET created_at = created_at - interval '11 seconds' WHERE id = %s", a.json()["id"])
    desk.sql("ALTER TABLE app.report_batch ENABLE TRIGGER report_batch_guard")
    again = desk.all()
    assert again.status_code == 201 and again.json()["id"] != a.json()["id"]


def test_a_single_report_goes_before_a_waiting_batch(desk):
    desk.all()
    desk.build()
    one = desk.ask(language="ta").json()["id"]
    desk.render(pdf_for)
    desk.build()
    assert desk.sent[-1][0] == one


# ------------------------------------------------------------------ when something goes wrong

def test_one_failure_never_stops_the_others(desk):
    b = desk.all().json()["id"]
    calls = []

    def convert(docx):
        calls.append(1)
        if len(calls) == 4:
            raise RuntimeError("SYNTHETIC fault")
        return pdf_for(docx)
    desk.work(convert)
    got = desk.batch(b)
    assert (got["state"], got["ready"], got["failed"]) == ("done", N - 1, 1)
    assert got["failures"] == [{"ack_no": ack(4), "error": "convert_failed"}]
    z, index, _ = desk.zip(b)
    assert len(z.namelist()) == N and len(index) == N                # 24 PDFs and the index, which lists all 25
    bad = [i for i in index if i["Status"] == "Failed"]
    assert len(bad) == 1 and bad[0]["Complaint ID"] == ack(4) and bad[0]["Failure reason"] == "The PDF could not be made." and not bad[0]["SHA-256"]


def test_cancel_keeps_what_is_finished(desk):
    b = desk.all().json()["id"]
    for _ in range(3):
        desk.build()
        desk.render(pdf_for)
    assert (desk.batch(b)["state"], desk.batch(b)["ready"]) == ("running", 3)
    desk.build()                                                     # the fourth is being laid out when the officer presses Cancel
    r = desk.client.post(f"{API}/report-batches/{b}/cancel")
    assert r.status_code == 200, r.text
    assert (r.json()["state"], r.json()["ready"], r.json()["cancelled"]) == ("cancelled", 3, N - 3)
    assert desk.render(pdf_for) == ["gone"]
    desk.work()
    assert desk.batch(b)["ready"] == 3
    z, index, _ = desk.zip(b)
    assert len(z.namelist()) == 4 and [i["Status"] for i in index].count("Cancelled") == N - 3
    assert desk.client.post(f"{API}/report-batches/{b}/cancel").status_code == 409
    assert desk.all(language="ta").status_code == 201                # free again


def test_only_the_person_who_asked_cancels_a_batch(desk):
    b = desk.all().json()["id"]
    desk.as_("reviewer")
    assert desk.client.post(f"{API}/report-batches/{b}/cancel").status_code == 403
    assert desk.batch(b)["state"] == "running" and desk.batch(b)["mine"] is False


def test_a_batch_without_one_finished_report_has_no_zip(desk):
    b = desk.all().json()["id"]
    desk.client.post(f"{API}/report-batches/{b}/cancel")
    r = desk.client.get(f"{API}/report-batches/{b}/zip")
    assert r.status_code == 409 and r.json()["detail"] == "no_report_ready"


def expire(desk):
    desk.sql("UPDATE app.work_item SET lease_until = now() - interval '1 second' WHERE stage = 'report' AND state = 'leased'")


def test_a_killed_worker_loses_and_repeats_nothing(desk):
    b = desk.all().json()["id"]
    for _ in range(4):
        desk.build()
        desk.render(pdf_for)
    desk.build()
    lost = desk.sent[-1]                                             # the document worker dies here
    desk.build()
    assert desk.sent[-1] == lost                                     # nothing else starts while its time runs
    expire(desk)
    intake.reap(desk.settings)
    assert desk.get(lost[0])["state"] == "queued"
    desk.work()
    assert report.render(desk.settings, *lost, convert=pdf_for) == "gone"
    got = desk.batch(b)
    assert (got["state"], got["ready"]) == ("done", N)
    assert desk.rows("SELECT count(*), count(DISTINCT complaint_id) FROM app.report WHERE report_batch_id = %s", b) == [(N, N)]
    assert len([e for e in desk.events("report.generated")]) == N
    assert desk.rows("SELECT DISTINCT state::text FROM app.work_item WHERE stage = 'report' AND subject_type = 'report' AND subject_id IN "
                     "(SELECT id FROM app.report WHERE report_batch_id = %s)", b) == [("done",)]


def test_a_report_that_stops_the_worker_twice_is_given_up_and_the_rest_goes_on(desk):
    b = desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["id"]
    for _ in range(2):
        desk.build()
        expire(desk)
        intake.reap(desk.settings)
    desk.work()
    got = desk.batch(b)
    assert (got["state"], got["ready"], got["failed"]) == ("done", 2, 1) and got["failures"][0]["error"] == "stopped"


@pytest.mark.parametrize("most", [1, 2])
def test_never_more_libreoffice_than_allowed(desk, most):
    desk.settings.report_processes = most
    b = desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["id"]
    lock, now, top = threading.Lock(), [0], [0]

    def convert(docx):
        with lock:
            now[0] += 1
            top[0] = max(top[0], now[0])
        time.sleep(0.4)
        with lock:
            now[0] -= 1
        return pdf_for(docx)
    # the scheduler starts no more than allowed
    desk.build()
    assert len(desk.sent) == most
    # and even if more were sent (an old task delivered again), the document worker holds them back
    desk.sql("UPDATE app.work_item SET state = 'done' WHERE stage = 'report' AND state = 'leased'")
    desk.build()
    ts = [threading.Thread(target=report.render, args=(desk.settings, rid, key), kwargs={"convert": convert}) for rid, key in desk.sent]
    assert len(ts) > most
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert top[0] == most and desk.batch(b)["ready"] == len(ts)


def test_the_limit_can_only_be_one_or_two():
    from app.config import Settings

    assert Settings().report_processes == 1
    for bad in (0, 3):
        with pytest.raises(ValueError):
            Settings(report_processes=bad)


# ------------------------------------------------------------------ names, formulas

def test_a_formula_in_the_index_is_only_text(desk):
    cell = report.index_row({"ack_no": "=HYPERLINK(1)", "ref_no": "THADAM-RPT-2026-000001", "state": "ready", "pdf_sha256": "ab" * 32,
                             "finished_at": None, "created_at": None, "language": "ta", "error": None})
    assert cell[0] == "'=HYPERLINK(1)" and cell[5] == "Tamil"
    data = report.index_csv([cell]).decode("utf-8-sig")
    assert "'=HYPERLINK(1)" in data and "\n=HYPERLINK" not in data


def test_file_names_are_clean_and_different(desk):
    used = set()
    names = [report.free_name(n, used) for n in ("THADAM-Report-A-1.pdf", "thadam-report-a-1.pdf", "THADAM-Report-A-1.pdf")]
    assert len({n.lower() for n in names}) == 3 and all(n.endswith(".pdf") for n in names)
    from datetime import datetime, timezone
    assert "/" not in report.file_name("../../x/=y\\z", datetime.now(timezone.utc)) and "\\" not in report.file_name("a\\b", datetime.now(timezone.utc))


def test_a_damaged_stored_report_is_named_in_the_index(desk):
    b = desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["id"]
    desk.work()
    sha = desk.rows("SELECT encode(pdf_blob, 'hex') FROM app.report WHERE report_batch_id = %s ORDER BY id LIMIT 1", b)[0][0]
    from pathlib import Path
    p = Path(desk.settings.blob_root) / "sha256" / sha[:2] / sha[2:4] / sha
    p.chmod(0o644)
    kept = p.read_bytes()
    p.write_bytes(b"x" + kept[1:])
    try:
        z, index, _ = desk.zip(b)
    finally:
        p.write_bytes(kept)
    assert len(z.namelist()) == 3 and index[0]["Status"] == "Damaged" and "stored file" in index[0]["Failure reason"].lower()


# ------------------------------------------------------------------ who, and what is written down

def test_text_off_leaves_no_complaint_text_in_any_report(desk):
    seen = []

    def convert(docx):
        xml = zipfile.ZipFile(io.BytesIO(docx)).read("word/document.xml").decode()
        seen.append(re.sub(r"<[^>]+>", "", xml))
        return pdf_for(docx)
    desk.all()
    desk.work(convert)
    assert len(seen) == N and not any(TEXT_MARK in x for x in seen)
    assert not desk.events("narrative.view")
    seen.clear()
    desk.as_("analyst")
    desk.all(expected=1, find=ack(3), include_narrative=True)
    desk.work(convert)
    assert len(seen) == 1 and TEXT_MARK in seen[0]                   # so the check above can see the text when it is there


def test_text_on_writes_one_event_per_complaint(desk):
    b = desk.all(include_narrative=True).json()
    ev = desk.events("narrative.view")
    assert len(ev) == N == len({e[1] for e in ev}) and all(set(e[2]) == {"cleared", "empty", "report"} for e in ev)
    assert len(desk.events("report.requested")) == N and len(desk.events("report_batch.requested")) == 1
    assert b["options"]["include_narrative"] is True


def test_the_log_of_a_batch(desk):
    bid = desk.all(expected=1, find=ack(5)).json()["id"]
    desk.work()
    desk.zip(bid)
    two = desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["id"]
    desk.client.post(f"{API}/report-batches/{two}/cancel")
    ev = desk.events("report_batch.")
    assert [e[0].split(".")[1] for e in ev] == ["requested", "completed", "downloaded", "requested", "cancelled"]
    assert [e[1] for e in ev] == [str(bid)] * 3 + [str(two)] * 2
    assert ev[1][2]["ready"] == 1 and len(ev[2][2]["report_ids"]) == 1 and ev[4][2]["cancelled"] == 3
    assert len(desk.events("report.downloaded")) == 1
    everything = str(desk.rows("SELECT payload FROM audit.event WHERE seq > %s AND action LIKE 'report%%'", desk.since))
    assert ack(5) not in everything and "Kavitha" not in everything and TEXT_MARK not in everything


def test_the_search_words_are_not_kept(desk):
    b = desk.all(expected=1, find=ack(6)).json()["id"]
    assert ack(6) not in str(desk.rows("SELECT row_to_json(b)::text FROM app.report_batch b WHERE id = %s", b))
    assert ack(6) not in str(desk.events("report"))


def test_roles_are_the_same_as_for_one_report(desk):
    officer = desk.all(expected=1, find=ack(8)).json()["id"]
    desk.work()
    desk.as_("admin")
    assert desk.all().status_code == 403 and desk.client.get(f"{API}/report-batches/{officer}").status_code == 403
    desk.as_("auditor")
    assert desk.client.get(f"{API}/report-batches/{officer}/zip").json()["detail"] == "officers_only"
    assert desk.batch(officer)["can_download"] is False
    r = desk.all(expected=1, find=ack(8), include_narrative=True)
    assert r.status_code == 403 and r.json()["detail"] == "narrative_not_allowed"
    own = desk.all(expected=1, find=ack(8))
    assert own.status_code == 201
    desk.work()
    z, index, _ = desk.zip(own.json()["id"])
    assert len(index) == 1 and not desk.events("narrative.view")


def test_a_colleague_opening_the_zip_is_recorded_as_a_view_of_every_text(desk):
    b = desk.all(expected=3, batch_id=desk.w.case["file2"], include_narrative=True).json()["id"]
    desk.work()
    assert len(desk.events("narrative.view")) == 3
    desk.as_("reviewer")
    desk.zip(b)
    assert len(desk.events("narrative.view")) == 6


def test_batches_are_listed_newest_first(desk):
    a = desk.all(expected=1, find=ack(9)).json()["id"]
    desk.work()
    b = desk.all(expected=1, find=ack(10)).json()["id"]
    got = desk.client.get(f"{API}/report-batches", params={"limit": 2}).json()["batches"]
    assert [x["id"] for x in got] == [b, a]
    desk.as_("reviewer")
    assert desk.client.get(f"{API}/report-batches", params={"mine": True}).json()["batches"] == []
    assert desk.list()["report_batch"] is None


def test_bad_batch_requests_are_refused(desk):
    for bad in ({"language": "hi"}, {"expected": -1}, {"extra": 1}, {"show": "everything"}, {"include_narrative": "yes"}):
        assert desk.all(**{"expected": 1, **bad}).status_code == 422, bad
    r = desk.client.post(f"{API}/report-batches", json={"expected": 1, **OPTS}, headers={"X-Requested-With": ""})
    assert r.status_code == 403
    assert desk.client.get(f"{API}/report-batches/999999").status_code == 404
    assert desk.client.post(f"{API}/report-batches/999999/cancel").status_code == 404
    assert desk.client.get(f"{API}/report-batches/999999/zip").status_code == 404


# ------------------------------------------------------------------ the database rules, attacked directly

def straight(desk, sets_user, sql, *args):
    with scratch_db.connect("thadam_app", desk.db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(sets_user),))
        try:
            cur = c.execute(sql, args)
            return cur.fetchone() if cur.description else None
        finally:
            c.rollback()


NEW = ("INSERT INTO app.report_batch (id, ref_no, options, total, is_synthetic, created_by) OVERRIDING SYSTEM VALUE VALUES "
       "(900001, 'THADAM-RPB-2026-900001', %s, 3, true, %s) RETURNING officers_only")


def test_sql_who_may_make_a_batch(desk):
    ids = {k: v["id"] for k, v in desk.w.case["people"].items()}
    assert straight(desk, ids["analyst"], NEW, "{}", ids["analyst"]) == (True,)
    assert straight(desk, ids["auditor"], NEW, "{}", ids["auditor"]) == (False,)
    with pytest.raises(psycopg.errors.RaiseException, match="may not make reports"):
        straight(desk, ids["admin"], NEW, "{}", ids["admin"])
    with pytest.raises(psycopg.errors.RaiseException, match="transaction user"):
        straight(desk, ids["auditor"], NEW, "{}", ids["analyst"])
    with pytest.raises(psycopg.errors.RaiseException, match="may not open the complaint text"):
        straight(desk, ids["auditor"], NEW, '{"include_narrative": true}', ids["auditor"])


def test_sql_a_report_cannot_be_slipped_into_another_persons_batch(desk):
    b = desk.all(expected=1, find=ack(11)).json()["id"]
    put = ("INSERT INTO app.report (id, ref_no, revision_id, language, options, created_by, report_batch_id) OVERRIDING SYSTEM VALUE VALUES "
           "(900002, 'THADAM-RPT-2026-900002', %s, 'en', '{}', %s, %s)")
    other = desk.w.case["people"]["reviewer"]["id"]
    with pytest.raises(psycopg.errors.RaiseException, match="another batch"):
        straight(desk, other, put, desk.rev, other, b)
    desk.client.post(f"{API}/report-batches/{b}/cancel")
    me = desk.rows("SELECT created_by FROM app.report_batch WHERE id = %s", b)[0][0]
    with pytest.raises(psycopg.errors.RaiseException, match="another batch"):
        straight(desk, me, put, desk.rev, me, b)                     # finished: nothing can be added


def test_sql_a_finished_batch_never_changes(desk):
    b = desk.all(expected=1, find=ack(12)).json()["id"]
    desk.work()
    for text, why in (("UPDATE app.report_batch SET state = 'running' WHERE id = %s", "finished batch"),
                      ("DELETE FROM app.report_batch WHERE id = %s", "append-only")):
        with pytest.raises(psycopg.errors.RaiseException, match=why):
            desk.sql(text, b)
    for text in ("UPDATE app.report_batch SET total = 1 WHERE id = %s", "UPDATE app.report_batch SET officers_only = false WHERE id = %s",
                 "UPDATE app.report SET report_batch_id = NULL WHERE report_batch_id = %s"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            straight(desk, desk.w.case["people"]["analyst"]["id"], text, b)


def test_batches_of_lab_complaints_show_only_in_lab_mode(desk):
    b = desk.all(expected=3, batch_id=desk.w.case["file2"]).json()["id"]
    desk.work()
    # every file these complaints came from, or they are not lab data
    files = [x[0] for x in desk.rows("SELECT DISTINCT br.batch_id FROM app.batch_row br JOIN app.complaint_revision cr ON "
                                     "cr.id = br.complaint_revision_id WHERE cr.complaint_id IN (SELECT complaint_id FROM app.report WHERE report_batch_id = %s)", b)]
    desk.sql("SELECT app.mark_lab_batches(%s, true)", files)
    try:
        assert desk.client.get(f"{API}/report-batches/{b}").status_code == 200
        desk.settings.network_mode = "offline"
        assert desk.client.get(f"{API}/report-batches/{b}").status_code == 404
        assert desk.client.get(f"{API}/report-batches/{b}/zip").status_code == 404
        assert desk.client.get(f"{API}/report-batches").json()["batches"] == [] or b not in [
            x["id"] for x in desk.client.get(f"{API}/report-batches").json()["batches"]]
        assert desk.all(expected=1, find=ack(13)).status_code == 201   # a batch can be made outside Lab mode
    finally:
        desk.settings.network_mode = "lab"
        desk.sql("SELECT app.mark_lab_batches(%s, false)", files)


def test_the_list_and_the_batch_use_the_same_filters(desk):
    """Every filter of the list, counted by the list and by the batch."""
    with scratch_db.connect("thadam_app", desk.db) as c:
        for high in (False, True):
            for show in worklist.SHOW:
                n = worklist.page(c, show, desk.w.case["file"], None, 0, 1, high)["counts"][show]
                assert len(worklist.chosen(c, show, desk.w.case["file"], None, high, 1000)) == n, (show, high)
