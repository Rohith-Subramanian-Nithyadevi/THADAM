"""Optional NCRP portal fields at intake (owner decisions 14 Dec 2026; docs/NCRP_PORTAL_FIELDS.md, DECISIONS C29).

Layout A: one XLSX with a Complaints sheet and up to four child sheets (Payments, Crypto, Incident_Platforms,
Suspects) joined by Acknowledgement_No. Every portal field is optional; a file without them works as before.
The payment table is the victim's own account (owner, 14 Dec): kept only as a keyed hash and the last four
characters, and replaced in the narrative. Every value here is SYNTHETIC.
"""

import io
import json

import pytest
from openpyxl import Workbook

from app import intake, pii, portal
from app.ncrp_file import FileProblem, read_table
from tests.authhelp import events
from tests.test_intake import BASE, LAYOUT, analyst, dispatched, q, row, settings, upload  # noqa: F401 (fixtures)

PORTAL_LAYOUT = LAYOUT[:5] + ["Sub_Sub_Category"] + LAYOUT[5:] + ["Lost_Money_INR", "Lost_Crypto", "Reported_By"]
ACK1, ACK2 = "SYNTHETIC-2026121400001", "SYNTHETIC-2026121400002"
VICTIM_ACCOUNT, VICTIM_UPI = "50100123456781", "kavitha.own@labupi"
STORY = ("They asked me to pay Rs 4,500 to quickprofit.desk@labupi. The money left my account 5010 0123 4567 81 "
         f"through my UPI {VICTIM_UPI}. The scammer also sent task-earn-daily.test on WhatsApp.")


def complaint(**changes):
    return {**row(Acknowledgement_No=ACK1, Crime_Additional_Information=STORY, Sub_Sub_Category="Investment Fraud",
                  Lost_Money_INR="Yes", Lost_Crypto="No", Reported_By="Self"), **changes}


PAYMENT = {portal.ACK: ACK1, "Mode_of_Payment": "UPI", "Bank": "SYNTHETIC Lab Bank", "Account_No": VICTIM_ACCOUNT,
           "Transaction_ID_UTR": "412345678901", "Amount": "4500", "Transaction_Date": "13-12-2026",
           "VPA_UPI_ID": VICTIM_UPI, "Card_Holder_Mobile": "8000010101"}
PLATFORM = {portal.ACK: ACK1, "Platform": "WhatsApp", "Platform_Identifier": "+91 90000 10101"}
SUSPECT = {portal.ACK: ACK1, "Suspect_Name": "Agent Priya", "Document_Type": "URL",
           "ID_Number": "https://task-earn-daily.test/join"}
CRYPTO = {portal.ACK: ACK1, "Asset": "Tether (USDT)", "Sender_Wallet_Address": "0x" + "ab" * 20,
          "Receiver_Wallet_Address": "0x" + "cd" * 20, "Transfer_Amount_INR": "10000"}


def workbook(complaints, sheets=None, main_name="Complaints", header=PORTAL_LAYOUT) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = main_name
    ws.append(header)
    for c in complaints:
        ws.append([c.get(h, "") for h in header])
    for name, rows in (sheets or {}).items():
        cols = [portal.ACK] + list(portal.CHILD_SHEETS.get(name, ()))
        if rows and set(rows[0]) - set(cols):  # a test may add an unknown column
            cols += sorted(set(rows[0]) - set(cols))
        s = wb.create_sheet(name)
        s.append(cols)
        for r in rows:
            s.append([r.get(h, "") for h in cols])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture()
def portal_profile(db):
    return q(db, "SELECT id FROM gov.mapping_profile WHERE name LIKE 'Portal fields%%'")[0][0]


# ------------------------------------------------------------------ personal data helpers

def test_the_victims_own_account_upi_and_wallet_are_replaced_in_the_narrative():
    text, counts = pii.redact(STORY + " Wallet 0xABAB.", name="", mobile="", email="",
                              accounts=[VICTIM_ACCOUNT], upis=[VICTIM_UPI], wallets=["0xabab"])
    assert "[COMPLAINANT_ACCOUNT]" in text and "[COMPLAINANT_UPI]" in text and "[COMPLAINANT_WALLET]" in text
    assert "5010" not in text and VICTIM_UPI not in text
    assert "quickprofit.desk@labupi" in text  # the scammer's UPI ID stays
    assert counts == {"COMPLAINANT_UPI": 1, "COMPLAINANT_WALLET": 1, "COMPLAINANT_ACCOUNT": 1}


def test_a_upi_id_inside_an_email_address_is_not_replaced():
    text, _ = pii.redact("mail kavitha.own@labupi.example please", name="", mobile="", email="", upis=[VICTIM_UPI])
    assert text == "mail kavitha.own@labupi.example please"


def test_short_values_are_never_used_for_replacement():
    text, counts = pii.redact("a 12345 b", name="", mobile="", email="", accounts=["12345"], upis=["ab"])
    assert text == "a 12345 b" and counts == {}


def test_last_four_and_hash_ignore_formatting(settings):
    assert pii.last4("account", "5010-0123 4567 81") == "6781"
    assert pii.hmac_value(settings, "account", "5010 0123 4567 81") == pii.hmac_value(settings, "account", VICTIM_ACCOUNT)
    assert pii.hmac_value(settings, "upi", "Kavitha.Own@LabUPI") == pii.hmac_value(settings, "upi", VICTIM_UPI)


# ------------------------------------------------------------------ reading the workbook

def test_child_sheets_are_read_by_name_and_other_sheets_are_ignored(settings):
    data = workbook([complaint()], {"Payments": [PAYMENT], "Suspects": [SUSPECT], "Notes": []})
    t = read_table(data, settings)
    assert t.header == PORTAL_LAYOUT
    assert sorted(t.children) == ["Payments", "Suspects"]
    assert next(t.children["Payments"].rows)[1] == "UPI"


def test_without_a_complaints_sheet_the_first_sheet_is_the_main_one(settings):
    t = read_table(workbook([complaint()], main_name="Sheet1"), settings)
    assert t.header == PORTAL_LAYOUT and t.children == {}


def test_an_empty_child_sheet_is_the_same_as_none(settings):
    data = workbook([complaint()])
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data))
    wb.create_sheet("Payments")
    buf = io.BytesIO()
    wb.save(buf)
    assert read_table(buf.getvalue(), settings).children == {}


def test_a_child_sheet_with_a_blank_header_is_refused(settings):
    wb = Workbook()
    wb.active.title = "Complaints"
    wb.active.append(PORTAL_LAYOUT)
    s = wb.create_sheet("Payments")
    s.append([portal.ACK, "", "Bank"])
    s.append([ACK1, "x", "y"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(FileProblem) as e:
        read_table(buf.getvalue(), settings)
    assert e.value.code == "child_header_blank"


# ------------------------------------------------------------------ hashing a row

def test_a_row_without_child_rows_keeps_its_old_hash(settings):
    values = {c: v for c, v in row().items() if c in LAYOUT}
    rec = intake._prepare(settings, 2, values, {c: c for c in values}, None)
    assert rec["row_sha256"] == pii.row_hmac(settings, json.dumps(values, sort_keys=True, ensure_ascii=False))


def test_a_changed_payment_row_makes_a_new_revision_hash(settings):
    values = {c: v for c, v in complaint().items() if c in PORTAL_LAYOUT}
    hdr = {c: c for c in values}
    a = intake._prepare(settings, 2, values, hdr, {"Payments": [PAYMENT]})
    b = intake._prepare(settings, 2, values, hdr, {"Payments": [{**PAYMENT, "Amount": "4600"}]})
    c = intake._prepare(settings, 2, values, hdr, {"Payments": [{**PAYMENT, "Card_Holder_Mobile": "8000010199"}]})
    assert a["row_sha256"] != b["row_sha256"]
    assert a["row_sha256"] == c["row_sha256"]  # a discarded column does not count


# ------------------------------------------------------------------ the whole path

def test_a_full_portal_workbook_is_stored_with_its_child_rows(client, analyst, settings, db, portal_profile):
    data = workbook([complaint(), complaint(Acknowledgement_No=ACK2, Sub_Sub_Category="", Lost_Money_INR="",
                                           Lost_Crypto="", Reported_By="")],
                    {"Payments": [PAYMENT], "Incident_Platforms": [PLATFORM], "Suspects": [SUSPECT],
                     "Crypto": [CRYPTO]})
    r = upload(client, data, "SYNTHETIC-portal.xlsx")
    assert r.status_code == 201, r.text
    batch_id = r.json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "test-worker") == "done"
    revs = q(db, "SELECT c.ncrp_ack_no, r.sub_sub_category, r.lost_money, r.lost_crypto, r.reported_by, "
                 "r.has_portal_children FROM app.complaint_revision r JOIN app.complaint c ON c.id = r.complaint_id "
                 "ORDER BY 1")
    assert revs == [(ACK1, "Investment Fraud", True, False, "Self", True), (ACK2, None, None, None, None, False)]
    pay = q(db, "SELECT mode, bank, account_last4, account_hmac, vpa_hmac, vpa_handle, transaction_id, amount "
                "FROM app.revision_payment")
    assert len(pay) == 1
    mode, bank, last4, acc_h, vpa_h, handle, utr, amount = pay[0]
    assert (mode, bank, last4, handle, utr, str(amount)) == ("UPI", "SYNTHETIC Lab Bank", "6781", "labupi",
                                                            "412345678901", "4500.00")
    assert bytes(acc_h) == pii.hmac_value(settings, "account", VICTIM_ACCOUNT)
    assert bytes(vpa_h) == pii.hmac_value(settings, "upi", VICTIM_UPI)
    assert q(db, "SELECT platform, identifier FROM app.revision_platform") == [("WhatsApp", "+91 90000 10101")]
    assert q(db, "SELECT document_type, id_number FROM app.revision_suspect") == [
        ("URL", "https://task-earn-daily.test/join")]
    crypto = q(db, "SELECT receiver_wallet, sender_wallet_last4, transfer_amount_inr FROM app.revision_crypto")
    assert crypto == [("0x" + "cd" * 20, "abab", 10000)]
    assert q(db, "SELECT count(*) FROM app.batch_row WHERE children IS NOT NULL") == [(0,)]  # staging cleared
    ev = events(db, "batch.upload")[-1][3]
    assert ev["portal_sheets"]["rows"] == {"Payments": 1, "Incident_Platforms": 1, "Suspects": 1, "Crypto": 1}


def test_the_victims_own_payment_details_are_nowhere_in_clear(client, analyst, settings, db):
    data = workbook([complaint()], {"Payments": [PAYMENT], "Crypto": [CRYPTO]})
    batch_id = upload(client, data, "SYNTHETIC-portal.xlsx").json()["batch"]["id"]
    intake.process_batch(settings, batch_id, "test-worker")
    dump = q(db, "SELECT string_agg(t::text, ' ') FROM (SELECT row_to_json(x)::text t FROM app.revision_payment x "
                 "UNION ALL SELECT row_to_json(y)::text FROM app.revision_crypto y "
                 "UNION ALL SELECT row_to_json(z)::text FROM app.batch_row z "
                 "UNION ALL SELECT row_to_json(w)::text FROM audit.event w) s")[0][0]
    for secret in (VICTIM_ACCOUNT, "5010 0123", VICTIM_UPI, "ab" * 20, "8000010101"):
        assert secret not in dump, secret
    (enc,) = q(db, "SELECT narrative_enc FROM app.complaint_revision")[0]
    text = pii.decrypt_narrative(settings, bytes(enc))
    assert "[COMPLAINANT_ACCOUNT]" in text and "[COMPLAINANT_UPI]" in text
    assert VICTIM_UPI not in text and "5010 0123" not in text


@pytest.mark.parametrize("sheets,complaint_changes,reason", [
    ({"Payments": [{**PAYMENT, "Mode_of_Payment": "Bitcoin ATM"}]}, {},
     "Payments sheet: Mode_of_Payment is not one of the portal values"),
    ({"Suspects": [{**SUSPECT, "ID_Number": "=HYPERLINK(\"x\")"}]}, {},
     "Suspects sheet: a cell in column ID_Number starts like a spreadsheet formula"),
    ({"Incident_Platforms": [{**PLATFORM, "Platform": ""}]}, {}, "Incident_Platforms sheet: a row has no Platform"),
    ({"Payments": [{**PAYMENT, "Bank": "x" * 201}]}, {}, "Payments sheet: a cell in column Bank is too long"),
    ({}, {"Lost_Money_INR": "Maybe"}, "Lost_Money_INR is not Yes or No"),
    ({}, {"Reported_By": "My lawyer"}, "Reported_By is not one of the portal values"),
])
def test_bad_portal_values_quarantine_only_that_complaint(client, analyst, settings, db, sheets, complaint_changes,
                                                          reason):
    data = workbook([complaint(**complaint_changes), complaint(Acknowledgement_No=ACK2)], sheets)
    batch_id = upload(client, data, "SYNTHETIC-portal.xlsx").json()["batch"]["id"]
    assert q(db, "SELECT ncrp_ack_no, quarantine_reason FROM app.batch_row WHERE state = 'quarantined'") == \
        [(ACK1, reason)]
    intake.process_batch(settings, batch_id, "test-worker")
    assert q(db, "SELECT count(*) FROM app.complaint_revision") == [(1,)]


def test_a_child_sheet_without_acknowledgement_number_refuses_the_file(client, analyst, db):
    wb = Workbook()
    wb.active.title = "Complaints"
    wb.active.append(PORTAL_LAYOUT)
    wb.active.append([complaint().get(h, "") for h in PORTAL_LAYOUT])
    s = wb.create_sheet("Payments")
    s.append(["Mode_of_Payment", "Amount"])
    s.append(["UPI", "100"])
    buf = io.BytesIO()
    wb.save(buf)
    r = upload(client, buf.getvalue(), "SYNTHETIC-portal.xlsx")
    assert r.status_code == 422 and r.json() == {"detail": "child_needs_ack"}
    assert q(db, "SELECT count(*) FROM app.batch") == [(0,)]


def test_child_rows_without_a_complaint_and_unknown_columns_are_counted(client, analyst, settings, db):
    data = workbook([complaint()], {"Payments": [PAYMENT, {**PAYMENT, portal.ACK: "SYNTHETIC-2026121499999"}],
                                    "Suspects": [{**SUSPECT, "Favourite_Colour": "blue"}]})
    assert upload(client, data, "SYNTHETIC-portal.xlsx").status_code == 201
    ev = events(db, "batch.upload")[-1][3]
    assert ev["portal_sheets"]["rows_without_complaint"] == 1
    assert ev["portal_sheets"]["ignored_columns"] == {"Suspects": 1}


def test_an_old_csv_file_still_works_without_portal_fields(client, analyst, settings, db):
    from tests.test_intake import csv_bytes

    batch_id = upload(client, csv_bytes([row()])).json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "test-worker") == "done"
    assert q(db, "SELECT lost_money, has_portal_children FROM app.complaint_revision") == [(None, False)]


def test_hindi_can_no_longer_be_stored_as_a_narrative_language(db):
    import psycopg

    from tools import scratch_db
    with scratch_db.connect("thadam_owner", db) as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO app.complaint_revision (complaint_id, batch_row_id, row_sha256, narrative_lang) "
                      "VALUES (1, 1, '\\x00', 'hi')")


# ------------------------------------------------------------------ the lab's portal-layout file
def test_the_lab_portal_file_is_byte_identical_for_the_same_seed(tmp_path):
    from tests.test_intake import ncrp_gen

    a = ncrp_gen.write_portal(tmp_path / "a", seed=5, rows=30).read_bytes()
    b = ncrp_gen.write_portal(tmp_path / "b", seed=5, rows=30).read_bytes()
    assert a == b
    old = ncrp_gen.write(tmp_path / "c", seed=5, rows=30)  # the old files do not change because of the portal file
    assert old.xlsx.read_bytes() == ncrp_gen.write(tmp_path / "d", seed=5, rows=30).xlsx.read_bytes()


def test_the_lab_portal_file_goes_through_intake_with_each_case(client, analyst, settings, db, tmp_path):
    from tests.test_intake import ncrp_gen

    path = ncrp_gen.write_portal(tmp_path, seed=7, rows=30)
    r = upload(client, path.read_bytes(), path.name)
    assert r.status_code == 201, r.text
    batch_id = r.json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "w1") == "done"
    assert q(db, "SELECT state::text, ok_count FROM app.batch") == [("completed", 30)]
    assert q(db, "SELECT has_portal_children, count(*) FROM app.complaint_revision GROUP BY 1 ORDER BY 1") == \
        [(False, 10), (True, 20)]
    assert q(db, "SELECT count(*) FROM app.complaint_revision WHERE reported_by IS NOT NULL") == [(10,)]
    assert q(db, "SELECT count(*) FROM app.revision_payment") == [(20,)]
    dump = q(db, "SELECT string_agg(row_to_json(x)::text, ' ') FROM app.revision_payment x")[0][0]
    for acct in ncrp_gen.catalog.VICTIM_ACCOUNTS + ncrp_gen.catalog.VICTIM_UPI_IDS:
        assert acct not in dump
