"""F05: daily NCRP ingest. Every file here is SYNTHETIC (lab generator or rows built below).

Acceptance (FEATURES F05): same file twice -> one batch; a new header layout asks for mapping once and then
remembers it; bad rows go to quarantine with a reason, good rows continue; a worker crash mid-batch loses and
duplicates nothing; after ingest the database and blob folder hold no complainant name, mobile or email in
clear; the uploaded file is not in the blob store; viewing a narrative writes an audit event.
Owner decisions (12 Dec): re-send after mapping (file never kept), refuse non-SYNTHETIC files while the
real-data gate is closed, 50 MB / 200,000 rows.
"""

import csv
import io
import os
import re
import sys
import threading
import zipfile
from pathlib import Path
from urllib.parse import quote

import psycopg
import pytest

from app import intake, pii
from app.ncrp_file import FileProblem, read_table
from tests.authhelp import API, events, login, make_user
from tools import scratch_db

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import ncrp_gen  # noqa: E402

LAYOUT = list(ncrp_gen.LAYOUT)
BASE = {
    "Acknowledgement_No": "SYNTHETIC-2026120100001", "Complaint_Date_Time": "01-12-2026 10:00:00",
    "Incident_Date_Time": "30-11-2026 09:30:00", "Category": "Online Financial Fraud",
    "Sub_Category": "UPI Related Frauds", "State": "Tamil Nadu", "District": "Chennai",
    "Police_Station": "Cyber Crime Police Station, Chennai", "Complainant_Name": "Kavitha Ramesh",
    "Complainant_Mobile": "8000010101", "Complainant_Email": "kavitha.ramesh42@example.com",
    "Suspect_Name": "Agent Priya", "Suspect_Mobile": "9000010101", "Suspect_Email": "desk@quickprofit-trade.test",
    "Suspect_Website_URL": "https://quickprofit-trade.test/", "Suspect_Social_Handle": "",
    "Suspect_Bank_Account": "", "Suspect_IFSC": "", "Suspect_UPI_ID": "quickprofit.desk@labupi",
    "Suspect_Wallet_ID": "", "Transaction_ID": "SYNTXN100000000001", "Transaction_Date": "30-11-2026",
    "Fraud_Amount": "2000.00",
    "Crime_Additional_Information": ("I paid Rs 2,000 to quickprofit.desk@labupi after a call from +91 90000 10101. "
                                     "Call me on +91 80000 10101 or 80000-10101, mail KAVITHA.RAMESH42@example.com. "
                                     "- kavitha  ramesh"),
    "Current_NCRP_Status": "Registered",
}


def row(**changes):
    return {**BASE, **changes}


def csv_bytes(rows, header=LAYOUT):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=header, lineterminator="\r\n", extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def numbered(n, **changes):
    return [row(Acknowledgement_No=f"SYNTHETIC-20261201{i:05d}", **changes) for i in range(1, n + 1)]


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), ingest_chunk_rows=25)


@pytest.fixture(autouse=True)
def dispatched(monkeypatch):
    """Records worker tasks instead of sending them: a real worker must never see a scratch database."""
    from app import extract, roles

    calls = []
    monkeypatch.setattr(intake, "dispatch", lambda settings, batch_id: calls.append(batch_id))
    monkeypatch.setattr(extract, "dispatch", lambda settings, batch_id: None)  # F06 stage, tested in test_extract
    monkeypatch.setattr(roles, "dispatch", lambda settings, batch_id: None)  # F07 stage, tested in test_roles
    return calls


@pytest.fixture()
def generated(tmp_path):
    return ncrp_gen.write(tmp_path / "gen", seed=7, rows=120)


@pytest.fixture()
def analyst(client, settings, clock):
    user = make_user(settings, "analyst")
    login(client, user, clock)
    return user


def upload(client, data, name="SYNTHETIC.csv"):
    return client.post(f"{API}/batches", content=data,
                       headers={"Content-Type": "application/octet-stream", "X-File-Name": name})


def q(db, sql, *args):
    with scratch_db.connect("thadam_owner", db) as c:
        return c.execute(sql, args).fetchall()


# ------------------------------------------------------------------ personal data helpers

def test_complainant_values_are_keyed_hashes_that_ignore_formatting(settings):
    forms = ["8000010101", "+91 80000 10101", "080000-10101", "91 8000010101"]
    assert len({pii.hmac_value(settings, "mobile", f) for f in forms}) == 1
    assert pii.hmac_value(settings, "email", "A.B@Example.com ") == pii.hmac_value(settings, "email", "a.b@example.com")
    assert pii.hmac_value(settings, "name", "Kavitha  RAMESH") == pii.hmac_value(settings, "name", "kavitha ramesh")
    # Different fields never share a hash, and the hash is not the plain SHA-256 of the value.
    assert pii.hmac_value(settings, "mobile", "8000010101") != pii.hmac_value(settings, "name", "8000010101")
    import hashlib
    assert pii.hmac_value(settings, "mobile", "8000010101") != hashlib.sha256(b"8000010101").digest()
    assert pii.mask_mobile("+91 80000 10101") == "******0101"
    assert pii.mask_mobile("") is None


def test_narrative_redaction_replaces_only_the_complainants_own_details():
    text, counts = pii.redact(BASE["Crime_Additional_Information"], name="Kavitha Ramesh",
                              mobile="8000010101", email="kavitha.ramesh42@example.com")
    assert counts == {"COMPLAINANT_MOBILE": 2, "COMPLAINANT_EMAIL": 1, "COMPLAINANT_NAME": 1}
    assert "80000" not in text and "kavitha" not in text.lower()
    assert "+91 90000 10101" in text  # the suspect's number stays: it is what the officer investigates
    assert "quickprofit.desk@labupi" in text


def test_narrative_encryption_round_trip(settings):
    token = pii.encrypt_narrative(settings, "SYNTHETIC உரை [COMPLAINANT_MOBILE]")
    assert b"SYNTHETIC" not in token
    assert pii.decrypt_narrative(settings, token) == "SYNTHETIC உரை [COMPLAINANT_MOBILE]"


@pytest.mark.parametrize("text,lang", [
    ("I paid money to a UPI ID", "en"),
    ("UPI க்கு ரூ.2000 செலுத்தினேன்", "ta"),
    ("मैंने ₹2000 भेजे", "unknown"),  # not a supported language (owner, 14 Dec)
    ("Naan Rs 2000 anuppunen, reply varala", "tanglish"),
    ("I paid. பணம் போனது", "mixed"),
])
def test_language_guess(text, lang):
    assert pii.guess_lang(text) == lang


# ------------------------------------------------------------------ reading files

def test_csv_and_xlsx_give_the_same_table(generated, settings):
    a = read_table(generated.csv.read_bytes(), settings)
    b = read_table(generated.xlsx.read_bytes(), settings)
    assert a.header == b.header == LAYOUT
    assert list(a.rows) == list(b.rows)


@pytest.mark.parametrize("data,problem", [
    (b"", "empty"),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, "file_type"),
    ("Acknowledgement_No,Name\nSYNTHETIC-1,é".encode("cp1252"), "encoding"),
    (b"Acknowledgement_No,Category,Category\nSYNTHETIC-1,a,b\n", "header_duplicate"),
    (b"Acknowledgement_No,,Category\nSYNTHETIC-1,a,b\n", "header_blank"),
])
def test_bad_files_are_named_clearly(settings, data, problem):
    with pytest.raises(FileProblem) as exc:
        list(read_table(data, settings).rows)
    assert exc.value.code == problem


def test_zip_bomb_is_refused(settings):
    settings.upload_max_unpacked_bytes = 5 * 1024 * 1024
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        with z.open("xl/worksheets/sheet1.xml", "w") as f:
            for _ in range(10):
                f.write(b"\x00" * 1024 * 1024)
    assert len(buf.getvalue()) < 100_000  # small on the wire, 10 MB unpacked
    with pytest.raises(FileProblem) as exc:
        read_table(buf.getvalue(), settings)
    assert exc.value.code == "unpacked_too_large"


# ------------------------------------------------------------------ upload

def test_upload_queues_a_batch_and_logs_it(client, analyst, generated, db, dispatched):
    r = upload(client, generated.xlsx.read_bytes(), generated.xlsx.name)
    assert r.status_code == 201, r.text
    b = r.json()["batch"]
    assert r.json()["duplicate"] is False
    assert b["state"] == "queued" and b["row_count"] == 120 and b["is_synthetic"] is True
    assert b["file_name"] == generated.xlsx.name
    assert dispatched == [b["id"]]
    assert [(e[0], e[1]) for e in events(db, "batch.")] == [("batch.upload", "user")]
    assert q(db, "SELECT count(*) FROM app.batch_row WHERE batch_id = %s", b["id"]) == [(120,)]


def test_same_file_twice_is_one_batch(client, analyst, generated, db, dispatched):
    first = upload(client, generated.csv.read_bytes()).json()["batch"]
    r = upload(client, generated.csv.read_bytes())
    assert r.status_code == 200
    assert r.json()["duplicate"] is True and r.json()["batch"]["id"] == first["id"]
    assert q(db, "SELECT count(*) FROM app.batch") == [(1,)]
    assert q(db, "SELECT count(*) FROM app.batch_row") == [(120,)]
    assert dispatched == [first["id"]]


def test_size_and_row_limits(client, analyst, settings, db):
    settings.upload_max_bytes = 1000
    assert upload(client, csv_bytes(numbered(20))).status_code == 413
    settings.upload_max_bytes = 50 * 1024 * 1024
    settings.upload_max_rows = 10
    r = upload(client, csv_bytes(numbered(11)))
    assert r.status_code == 422 and r.json() == {"detail": "too_many_rows"}
    assert q(db, "SELECT count(*) FROM app.batch") == [(0,)]


def test_defaults_match_the_owner_decision():
    from app.config import Settings

    s = Settings()
    assert (s.upload_max_bytes, s.upload_max_rows, s.real_data_allowed) == (50 * 1024 * 1024, 200_000, False)


def test_only_analyst_and_reviewer_may_upload(client, settings, clock, generated):
    for role, status in (("auditor", 403), ("admin", 403)):
        c = client
        c.cookies.clear()
        login(c, make_user(settings, role), clock)
        assert upload(c, generated.csv.read_bytes()).status_code == status
    client.cookies.clear()
    assert upload(client, generated.csv.read_bytes()).status_code == 401
    reviewer = make_user(settings, "reviewer")
    login(client, reviewer, clock)
    assert upload(client, generated.csv.read_bytes()).status_code == 201


def test_upload_needs_a_file_name(client, analyst):
    r = client.post(f"{API}/batches", content=csv_bytes(numbered(2)),
                    headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 422


def test_real_data_gate_refuses_non_synthetic_files(client, analyst, settings, db):
    rows = numbered(3)
    rows[1]["Acknowledgement_No"] = "31412260012345"  # looks like a real acknowledgement number
    r = upload(client, csv_bytes(rows))
    assert r.status_code == 422 and r.json() == {"detail": "not_synthetic"}
    assert q(db, "SELECT count(*) FROM app.batch") == [(0,)]
    assert q(db, "SELECT count(*) FROM app.batch_row") == [(0,)]
    logged = events(db, "batch.")
    assert [(e[0], e[3]["reason"]) for e in logged] == [("batch.rejected", "not_synthetic")]
    # Only after the gate is passed (a deliberate setting) is such a file accepted.
    settings.real_data_allowed = True
    r = upload(client, csv_bytes(rows))
    assert r.status_code == 201 and r.json()["batch"]["is_synthetic"] is False


def test_bad_file_is_refused_and_logged(client, analyst, db):
    r = upload(client, b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, "photo.png")
    assert r.status_code == 422 and r.json() == {"detail": "file_type"}
    assert [(e[0], e[3]["reason"]) for e in events(db, "batch.")] == [("batch.rejected", "file_type")]


# ------------------------------------------------------------------ column mapping

NEW_HEADER = ["Ack Number", "Reported On", "Victim Name", "Victim Phone", "Victim Mail", "Fraud Site",
              "UPI", "Amount Lost", "Details", "Status", "Extra Column"]
NEW_MAP = {"Ack Number": "Acknowledgement_No", "Reported On": "Complaint_Date_Time",
           "Victim Name": "Complainant_Name", "Victim Phone": "Complainant_Mobile",
           "Victim Mail": "Complainant_Email", "Fraud Site": "Suspect_Website_URL", "UPI": "Suspect_UPI_ID",
           "Amount Lost": "Fraud_Amount", "Details": "Crime_Additional_Information",
           "Status": "Current_NCRP_Status", "Extra Column": None}


def new_layout_file(n=3, start=1):
    rows = [{"Ack Number": f"SYNTHETIC-77{i:05d}", "Reported On": "02-12-2026 11:00:00",
             "Victim Name": "Arun Kumar", "Victim Phone": "7000010101", "Victim Mail": "arun.kumar10@example.net",
             "Fraud Site": "https://instaloan-cash.test/", "UPI": "loan.fee.counter@labupi", "Amount Lost": "1499",
             "Details": "Paid fee. My number 7000010101.", "Status": "Registered", "Extra Column": "x"}
            for i in range(start, start + n)]
    return csv_bytes(rows, NEW_HEADER)


def test_new_layout_asks_for_mapping_once_then_remembers_it(client, analyst, settings, db, dispatched):
    data = new_layout_file()
    r = upload(client, data)
    assert r.status_code == 202
    b = r.json()["batch"]
    assert b["state"] == "mapping_required" and b["header_list"] == NEW_HEADER and b["row_count"] == 0
    assert q(db, "SELECT count(*) FROM app.batch_row") == [(0,)]  # nothing of the file is kept
    assert os.listdir(settings.blob_root) == []
    assert dispatched == []
    assert b["layout_known"] is False

    m = client.post(f"{API}/batches/{b['id']}/mapping", json={"name": "District layout A (SYNTHETIC)",
                                                               "columns": NEW_MAP})
    assert m.status_code == 200, m.text
    # Until the file is sent again, the list says the layout is saved (no second matching is offered).
    assert client.get(f"{API}/batches/{b['id']}").json()["layout_known"] is True
    # The screen sends the same file again; it joins the same batch and is processed.
    r = upload(client, data)
    assert r.status_code == 201 and r.json()["batch"]["id"] == b["id"]
    assert r.json()["batch"]["state"] == "queued" and r.json()["batch"]["row_count"] == 3
    # A later file with the same headers needs no mapping.
    r = upload(client, new_layout_file(n=2, start=10))
    assert r.status_code == 201 and r.json()["batch"]["state"] == "queued"
    assert [e[0] for e in events(db, "mapping.")] == ["mapping.create"]


def test_headers_are_matched_ignoring_case_and_order(client, analyst):
    header = list(reversed([h.upper() for h in LAYOUT]))
    rows = [{h.upper(): v for h, v in r.items()} for r in numbered(2)]
    r = upload(client, csv_bytes(rows, header))
    assert r.status_code == 201  # the placeholder profile still applies


@pytest.mark.parametrize("columns,problem", [
    ({**NEW_MAP, "Ack Number": None}, "mapping_needs_ack"),
    ({**NEW_MAP, "Extra Column": "Fraud_Amount"}, "mapping_field_twice"),
    ({**NEW_MAP, "Extra Column": "Not_A_Field"}, "mapping_unknown_field"),
    ({**NEW_MAP, "Header Not In File": "Category"}, "mapping_header_mismatch"),
    ({k: v for k, v in NEW_MAP.items() if k != "Extra Column"}, "mapping_header_mismatch"),
])
def test_bad_mappings_are_refused(client, analyst, columns, problem):
    b = upload(client, new_layout_file()).json()["batch"]
    r = client.post(f"{API}/batches/{b['id']}/mapping", json={"name": "bad (SYNTHETIC)", "columns": columns})
    assert r.status_code == 422 and r.json() == {"detail": problem}


def test_mapping_only_for_a_waiting_batch(client, analyst, generated):
    b = upload(client, generated.csv.read_bytes()).json()["batch"]
    r = client.post(f"{API}/batches/{b['id']}/mapping", json={"name": "x (SYNTHETIC)", "columns": NEW_MAP})
    assert r.status_code == 409


def test_canonical_fields_are_labelled_placeholder(client, analyst):
    r = client.get(f"{API}/ncrp-fields").json()
    assert r["notice"] == "PLACEHOLDER - NOT THE OFFICIAL SCHEMA"
    # The 25 working-reference columns, then the four portal fields added by migration 0013 (owner, 14 Dec 2026).
    assert [f["code"] for f in r["fields"]] == LAYOUT + ["Sub_Sub_Category", "Lost_Money_INR", "Lost_Crypto",
                                                         "Reported_By"]
    assert all(f["is_placeholder"] for f in r["fields"])
    pii_fields = {f["code"] for f in r["fields"] if f["is_pii"]}
    assert pii_fields == {"Complainant_Name", "Complainant_Mobile", "Complainant_Email"}


# ------------------------------------------------------------------ quarantine

def test_bad_rows_are_quarantined_with_a_reason_and_good_rows_continue(client, analyst, settings, db):
    rows = numbered(8)
    rows[1]["Acknowledgement_No"] = ""
    rows[2]["Suspect_UPI_ID"] = '=HYPERLINK("http://evil.test","x")'
    rows[3]["Transaction_ID"] = "@SUM(1,2)"
    rows[4]["Crime_Additional_Information"] = "y" * (settings.max_cell_chars + 1)
    rows[5]["Complainant_Mobile"] = "+91 80000 10101"   # a phone number is not a formula
    rows[6]["Fraud_Amount"] = "-500"                    # nor is a negative number
    rows[7]["Acknowledgement_No"] = "SYNTHETIC-\x00bad"
    b = upload(client, csv_bytes(rows)).json()["batch"]
    intake.process_batch(settings, b["id"], "test-worker")
    got = client.get(f"{API}/batches/{b['id']}/rows", params={"state": "quarantined"}).json()["rows"]
    reasons = {r["row_no"]: r["quarantine_reason"] for r in got}
    assert reasons == {
        3: "Acknowledgement_No is missing",
        4: "Cell in column Suspect_UPI_ID starts like a spreadsheet formula",
        5: "Cell in column Transaction_ID starts like a spreadsheet formula",
        6: f"Cell in column Crime_Additional_Information is longer than {settings.max_cell_chars} characters",
        9: "Acknowledgement_No has characters that are not allowed",
    }
    assert "evil" not in str(got)  # reasons never repeat the cell value
    batch = client.get(f"{API}/batches/{b['id']}").json()
    assert (batch["state"], batch["ok_count"], batch["quarantined_count"]) == ("completed_with_errors", 3, 5)


def test_a_real_formula_in_an_xlsx_is_quarantined(client, analyst, settings, tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(LAYOUT)
    for r in numbered(2):
        ws.append([r[h] for h in LAYOUT])
    ws["W3"] = "=1+1"  # Fraud_Amount (column W) of the second data row, stored as a formula
    buf = io.BytesIO()
    wb.save(buf)
    b = upload(client, buf.getvalue(), "SYNTHETIC.xlsx").json()["batch"]
    intake.process_batch(settings, b["id"], "test-worker")
    rows = client.get(f"{API}/batches/{b['id']}/rows", params={"state": "quarantined"}).json()["rows"]
    assert [(r["row_no"], r["quarantine_reason"]) for r in rows] == [
        (3, "Cell in column Fraud_Amount starts like a spreadsheet formula")]


# ------------------------------------------------------------------ the worker

def test_processing_builds_complaints_and_clears_the_staged_narrative(client, analyst, settings, db, generated):
    b = upload(client, generated.csv.read_bytes()).json()["batch"]
    assert intake.process_batch(settings, b["id"], "test-worker") == "done"
    batch = client.get(f"{API}/batches/{b['id']}").json()
    assert (batch["state"], batch["ok_count"], batch["quarantined_count"], batch["error_count"]) == \
        ("completed", 120, 0, 0)
    assert q(db, "SELECT count(*) FROM app.complaint") == [(120,)]
    assert q(db, "SELECT count(*) FROM app.complaint_revision") == [(120,)]
    assert q(db, "SELECT count(*) FROM app.batch_row WHERE narrative_enc IS NOT NULL") == [(0,)]
    assert q(db, "SELECT count(*) FROM app.complaint WHERE latest_revision_id IS NULL") == [(0,)]
    assert q(db, "SELECT state FROM app.work_item WHERE stage = 'ingest'") == [("done",)]
    assert q(db, "SELECT state FROM app.work_item WHERE stage = 'extract'") == [("queued",)]  # F06 follows
    assert [e[3]["ok"] for e in events(db, "batch.processed")] == [120]
    langs = {r[0] for r in q(db, "SELECT narrative_lang FROM app.complaint_revision")}
    assert {"en", "ta", "tanglish"} <= langs
    assert "hi" not in langs
    # Parsed values
    (amount, when) = q(db, "SELECT fraud_amount, complaint_datetime FROM app.complaint_revision r "
                           "JOIN app.complaint c ON c.id = r.complaint_id ORDER BY c.ncrp_ack_no LIMIT 1")[0]
    assert amount is not None and when is not None


def test_csv_and_xlsx_of_the_same_rows_add_no_new_revisions(client, analyst, settings, db, generated):
    for f in (generated.csv, generated.xlsx):
        b = upload(client, f.read_bytes(), f.name).json()["batch"]
        intake.process_batch(settings, b["id"], "test-worker")
    assert q(db, "SELECT count(*) FROM app.batch") == [(2,)]
    assert q(db, "SELECT count(*) FROM app.complaint_revision") == [(120,)]


def test_a_changed_status_is_a_new_revision(client, analyst, settings, db):
    first = upload(client, csv_bytes(numbered(2))).json()["batch"]
    intake.process_batch(settings, first["id"], "w")
    later = numbered(2)
    later[0]["Current_NCRP_Status"] = "Under Process"
    second = upload(client, csv_bytes(later)).json()["batch"]
    intake.process_batch(settings, second["id"], "w")
    assert q(db, "SELECT count(*) FROM app.complaint") == [(2,)]
    assert q(db, "SELECT count(*) FROM app.complaint_revision") == [(3,)]
    assert q(db, "SELECT r.ncrp_status FROM app.complaint c JOIN app.complaint_revision r "
                 "ON r.id = c.latest_revision_id WHERE c.ncrp_ack_no = %s", later[0]["Acknowledgement_No"]) == \
        [("Under Process",)]


class Crash(Exception):
    pass


def test_crash_mid_batch_loses_and_duplicates_nothing(client, analyst, settings, db, generated, monkeypatch,
                                                      dispatched):
    b = upload(client, generated.csv.read_bytes()).json()["batch"]
    chunks = []

    def crash_after_two(settings_, batch_id):
        chunks.append(batch_id)
        if len(chunks) == 2:
            raise Crash("worker killed")

    monkeypatch.setattr(intake, "after_chunk_commit", crash_after_two)
    with pytest.raises(Crash):
        intake.process_batch(settings, b["id"], "worker-1")
    assert q(db, "SELECT count(*) FROM app.batch_row WHERE state = 'done'") == [(50,)]
    # The screen shows progress while a batch is open: rows still waiting (120 rows, 50 done, none set aside).
    mid = client.get(f"{API}/batches/{b['id']}").json()
    assert (mid["state"], mid["pending_count"]) == ("processing", 70)
    monkeypatch.setattr(intake, "after_chunk_commit", lambda s, i: None)
    # The lease is still held, so another worker leaves the batch alone ...
    assert intake.process_batch(settings, b["id"], "worker-2") == "busy"
    # ... until the lease runs out; then the reaper queues it again.
    q(db, "UPDATE app.work_item SET lease_until = now() - interval '1 second' RETURNING id")
    assert intake.reap(settings) == [b["id"]]
    assert dispatched[-1] == b["id"]
    assert intake.process_batch(settings, b["id"], "worker-2") == "done"
    assert q(db, "SELECT count(*) FROM app.complaint_revision") == [(120,)]
    assert q(db, "SELECT count(*), count(DISTINCT batch_row_id) FROM app.complaint_revision") == [(120, 120)]
    assert q(db, "SELECT state, attempts FROM app.work_item WHERE stage = 'ingest'") == [("done", 2)]
    final = client.get(f"{API}/batches/{b['id']}").json()
    assert (final["ok_count"], final["pending_count"]) == (120, None)  # counted only while the batch is open


def test_two_workers_never_hold_the_same_batch(client, analyst, settings, db, generated, monkeypatch):
    b = upload(client, generated.csv.read_bytes()).json()["batch"]
    gate = threading.Event()
    results = []

    def slow(settings_, batch_id):
        gate.wait(5)

    monkeypatch.setattr(intake, "after_chunk_commit", slow)
    t = threading.Thread(target=lambda: results.append(intake.process_batch(settings, b["id"], "w1")))
    t.start()
    import time
    for _ in range(50):
        if q(db, "SELECT state FROM app.work_item") == [("leased",)]:
            break
        time.sleep(0.05)
    results.append(intake.process_batch(settings, b["id"], "w2"))
    gate.set()
    t.join()
    assert sorted(results) == ["busy", "done"]


def test_after_too_many_attempts_the_batch_is_failed_and_shown(client, analyst, settings, db, generated,
                                                                monkeypatch):
    b = upload(client, generated.csv.read_bytes()).json()["batch"]

    def boom(settings_, batch_id):
        raise Crash("worker killed")

    monkeypatch.setattr(intake, "after_chunk_commit", boom)
    for _ in range(3):
        with pytest.raises(Crash):
            intake.process_batch(settings, b["id"], "w")
        q(db, "UPDATE app.work_item SET lease_until = now() - interval '1 second' RETURNING id")
        intake.reap(settings)
    assert q(db, "SELECT state FROM app.work_item") == [("dead",)]
    batch = client.get(f"{API}/batches/{b['id']}").json()
    assert batch["state"] == "failed"
    assert "3 attempts" in batch["last_error"]


def test_worker_ignores_a_task_for_another_database(settings):
    from app import worker

    assert worker.ingest_batch.run(1, "some_other_database") == "wrong_database"


# ------------------------------------------------------------------ personal data after ingest (acceptance)

def test_no_complainant_detail_in_clear_anywhere(client, analyst, settings, db, generated):
    data = generated.xlsx.read_bytes()
    b = upload(client, data, generated.xlsx.name).json()["batch"]
    intake.process_batch(settings, b["id"], "w")
    with open(generated.csv, encoding="utf-8-sig", newline="") as f:
        source = list(csv.DictReader(f))
    needles = set()
    for r in source:
        m = r["Complainant_Mobile"]
        needles |= {r["Complainant_Name"].lower(), r["Complainant_Email"].lower(), m, f"{m[:5]} {m[5:]}",
                    f"{m[:5]}-{m[5:]}"}
    dump = []
    with scratch_db.connect("postgres", db) as c:
        tables = c.execute("SELECT table_schema, table_name FROM information_schema.tables "
                           "WHERE table_schema IN ('app', 'gov', 'cfg', 'audit') AND table_type = 'BASE TABLE'"
                           ).fetchall()
        for schema, table in tables:
            dump += [r[0] for r in c.execute(f'SELECT t::text FROM "{schema}"."{table}" t')]
    text = "\n".join(dump).lower()
    found = sorted(n for n in needles if n in text)
    assert found == []
    # The uploaded file is not in the blob store (nothing was stored there at all).
    stored = [os.path.join(d, f) for d, _, fs in os.walk(settings.blob_root) for f in fs]
    assert all(open(p, "rb").read() != data for p in stored)
    # Every narrative that repeated the complainant's number now has a token instead.
    with scratch_db.connect("thadam_owner", db) as c:
        tokens = [pii.decrypt_narrative(settings, bytes(t[0])) for t in
                  c.execute("SELECT narrative_enc FROM app.complaint_revision")]
    assert sum("[COMPLAINANT_MOBILE]" in t for t in tokens) >= 10
    assert not any(re.search(r"(?<!\d)(?:8000|7000|6300)0\d{5}(?!\d)", t.replace(" ", "").replace("-", ""))
                   for t in tokens)


def test_row_list_shows_no_personal_detail(client, analyst, settings, db):
    b = upload(client, csv_bytes(numbered(2))).json()["batch"]
    intake.process_batch(settings, b["id"], "w")
    rows = client.get(f"{API}/batches/{b['id']}/rows").json()["rows"]
    assert rows[0]["complainant_mobile_mask"] == "******0101"
    text = str(rows).lower()
    assert "kavitha" not in text and "8000010101" not in text and "example.com" not in text
    assert "complaint_revision_id" in rows[0]


# ------------------------------------------------------------------ viewing a narrative

def _first_revision(db):
    return q(db, "SELECT id FROM app.complaint_revision ORDER BY id LIMIT 1")[0][0]


def test_viewing_a_narrative_is_logged(client, analyst, settings, db):
    b = upload(client, csv_bytes(numbered(1))).json()["batch"]
    intake.process_batch(settings, b["id"], "w")
    rev = _first_revision(db)
    r = client.get(f"{API}/revisions/{rev}/narrative")
    assert r.status_code == 200
    body = r.json()
    assert "[COMPLAINANT_MOBILE]" in body["text"] and "8000010101" not in body["text"]
    assert body["redactions"] == {"COMPLAINANT_MOBILE": 2, "COMPLAINANT_EMAIL": 1, "COMPLAINANT_NAME": 1}
    assert "may still contain" in body["warning"]
    assert r.headers["cache-control"] == "no-store"
    logged = events(db, "narrative.")
    assert [(e[0], e[1], e[2]) for e in logged] == [("narrative.view", "user", str(rev))]


@pytest.mark.parametrize("role", ["auditor", "admin"])
def test_other_roles_cannot_read_narratives(client, analyst, settings, clock, db, role):
    b = upload(client, csv_bytes(numbered(1))).json()["batch"]
    intake.process_batch(settings, b["id"], "w")
    rev = _first_revision(db)
    client.cookies.clear()
    login(client, make_user(settings, role), clock)
    assert client.get(f"{API}/revisions/{rev}/narrative").status_code == 403
    assert events(db, "narrative.") == []


def test_unknown_revision_is_404(client, analyst):
    assert client.get(f"{API}/revisions/999999/narrative").status_code == 404


def test_read_only_database_role_cannot_read_narratives(client, analyst, settings, db):
    b = upload(client, csv_bytes(numbered(1))).json()["batch"]
    intake.process_batch(settings, b["id"], "w")
    with scratch_db.connect("postgres", db) as c:
        c.execute("SET ROLE thadam_readonly")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT narrative_enc FROM app.complaint_revision")


def test_list_of_batches_newest_first(client, analyst, settings):
    ids = [upload(client, csv_bytes(numbered(n))).json()["batch"]["id"] for n in (1, 2)]
    listed = client.get(f"{API}/batches").json()["batches"]
    assert [b["id"] for b in listed] == list(reversed(ids))


def test_list_carries_the_limits_the_screen_shows(client, analyst, settings):
    """The Intake screen shows the real limits and the real-data gate from the server, never hard-coded."""
    body = client.get(f"{API}/batches").json()
    assert body["limits"] == {"max_bytes": settings.upload_max_bytes, "max_rows": settings.upload_max_rows,
                              "real_data_allowed": False}


def test_file_name_is_sent_percent_encoded(client, analyst, db):
    """Browsers cannot put Tamil letters in a header, so the screen sends the name percent-encoded."""
    name = "SYNTHETIC புகார் 12-12.csv"
    r = client.post(f"{API}/batches", content=csv_bytes(numbered(1)),
                    headers={"Content-Type": "application/octet-stream", "X-File-Name": quote(name)})
    assert r.status_code == 201, r.text
    assert r.json()["batch"]["file_name"] == name
    # Path parts are dropped; control characters are removed.
    r = client.post(f"{API}/batches", content=csv_bytes(numbered(2)),
                    headers={"Content-Type": "application/octet-stream", "X-File-Name": quote("C:\\x\\a\nb.csv")})
    assert r.json()["batch"]["file_name"] == "ab.csv"
