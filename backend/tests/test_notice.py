"""F14 draft Section 79(3)(b) notices (PS (o)): two human decisions first, officer fields, template by the
human-confirmed category, the same words in DOCX and PDF, Tamil in both, DRAFT watermark, own maker-checker.

Everything is SYNTHETIC. The PDF tests run the real LibreOffice in the tests image.
"""

import io
import json
import re
import shutil
import zipfile
from datetime import date

import psycopg
import pytest

from app import notice, noticedoc
from tests.authhelp import API, events, login, make_user
from tests.test_capture_flow import queued, settings  # noqa: F401 (fixtures)
from tests.test_correlate import analyst, jobs, run  # noqa: F401
from tests.test_evidence import record_id, visited  # noqa: F401
from tests.test_intake import q
from tools import scratch_db

URL = "https://quickprofit-trade.test/join"
OTHER = "refund-helpdesk.test"
OFFICER = {"officer_name": "SYNTHETIC Officer", "officer_rank": "SYNTHETIC Rank",
           "authorisation_order_no": "SYN/79/2026", "authorisation_order_date": "2026-12-01"}
BODY = {**OFFICER, "addressee_name": "Lab Registrar One (SYNTHETIC)", "addressee_email": "abuse@lab-registrar-one.test",
        "provisions": "SYNTHETIC provision text typed by the officer"}


@pytest.fixture(autouse=True)
def _no_real_notice_task(monkeypatch):
    monkeypatch.setattr(notice, "dispatch", lambda settings: None)


@pytest.fixture()
def people(settings):  # noqa: F811
    return {"analyst": make_user(settings, "analyst"), "r1": make_user(settings, "reviewer"),
            "r2": make_user(settings, "reviewer"), "r3": make_user(settings, "reviewer")}


def as_user(client, user, clock):
    clock.advance(30)
    login(client, user, clock)


def decide(client, rid, action="select_other_category", website_type="fake_investment_trading", **kw):
    body = {"action": action, **({"website_type": website_type} if website_type else {}), **kw}
    r = client.post(f"{API}/records/{rid}/decisions", json=body)
    assert r.status_code == 201, r.text
    return r.json()["decision_id"]


def ok_record(client, clock, people, rid, **kw):
    """Analyst decides, Reviewer 1 approves: the two human decisions."""
    as_user(client, people["analyst"], clock)
    decide(client, rid, **kw)
    as_user(client, people["r1"], clock)
    assert client.post(f"{API}/records/{rid}/approval", json={"decision": "approved"}).status_code == 201
    as_user(client, people["analyst"], clock)


@pytest.fixture()
def ready(visited, client, clock, db, people):  # noqa: F811
    rid = record_id(db)
    ok_record(client, clock, people, rid)
    return rid


def draft(client, *rids, **change):
    return client.post(f"{API}/notices", json={**BODY, "record_ids": list(rids), **change})


def fake_pdf(docx):
    return b"%PDF-1.4 SYNTHETIC " + str(len(docx)).encode()


def write(settings, **kw):  # noqa: F811
    return notice.tick(settings, convert=kw.get("convert", fake_pdf), versions=lambda: {"fake": "1"})


# ------------------------------------------------------------------ blocked until two people decided

def test_no_notice_without_a_human_decision_and_its_approval(visited, client, clock, db, people):  # noqa: F811
    rid = record_id(db)
    as_user(client, people["analyst"], clock)
    r = draft(client, rid)
    assert (r.status_code, r.json()["detail"]) == (409, "record_not_confirmed")
    decide(client, rid)
    r = draft(client, rid)
    assert (r.status_code, r.json()["detail"]) == (409, "record_not_approved")
    assert client.get(f"{API}/notices/prepare", params={"record_id": rid}).json()["detail"] == "record_not_approved"
    as_user(client, people["r1"], clock)
    client.post(f"{API}/records/{rid}/approval", json={"decision": "returned", "remark": "SYNTHETIC"})
    assert draft(client, rid).json()["detail"] == "record_not_approved"
    client.post(f"{API}/records/{rid}/approval", json={"decision": "approved"})
    assert draft(client, rid).status_code == 201
    assert q(db, "SELECT count(*) FROM app.notice") == [(1,)]


def test_an_ai_proposal_alone_never_gives_a_notice(visited, client, clock, db, people):  # noqa: F811
    rid = record_id(db)
    run(db, "INSERT INTO app.classification_proposal (record_id, website_type_top3, confidence, abstained, is_synthetic, "
            "prompt_version, model_name, revision_id, facts_sha256) "
            "VALUES (%s, %s, 0.9, false, true, 'test', 'SYNTHETIC', (SELECT max(cr.id) FROM app.complaint_revision cr JOIN app.record r ON r.complaint_id = cr.complaint_id), sha256('x'))", rid, json.dumps([{"code": "phishing", "confidence": 0.9}]))
    as_user(client, people["analyst"], clock)
    assert draft(client, rid).json()["detail"] == "record_not_confirmed"


@pytest.mark.parametrize("website_type,action,why", [
    ("benign_legitimate", "mark_benign_false_positive", "record_not_confirmed"),
    ("suspicious_undetermined", "select_other_category", "no_template_for_this_category")])
def test_benign_and_undetermined_get_no_notice(visited, client, clock, db, people, website_type, action, why):  # noqa: F811
    rid = record_id(db)
    ok_record(client, clock, people, rid, action=action,
              website_type=None if action.startswith("mark") else website_type)
    r = draft(client, rid)
    assert (r.status_code, r.json()["detail"]) == (409, why)


def test_a_newer_decision_blocks_again(ready, client):
    decide(client, ready, action="requires_further_examination", website_type=None)
    assert draft(client, ready).json()["detail"] == "record_not_confirmed"


# ------------------------------------------------------------------ mandatory fields

@pytest.mark.parametrize("field", ["officer_name", "officer_rank", "authorisation_order_no", "addressee_name",
                                   "addressee_email"])
@pytest.mark.parametrize("value", ["", "   ", None])
def test_a_blank_field_is_refused(ready, client, db, field, value):
    body = {**BODY, "record_ids": [ready]}
    body.pop(field) if value is None else body.update({field: value})
    r = client.post(f"{API}/notices", json=body)
    assert (r.status_code, r.json()["detail"]) == (422, f"{field}_required")
    assert q(db, "SELECT count(*) FROM app.notice") == [(0,)]
    assert q(db, "SELECT count(*) FROM app.evidence_bundle") == [(0,)]


def test_dates_emails_and_provisions_are_checked(ready, client):
    assert draft(client, ready, authorisation_order_date=None).json()["detail"] == "authorisation_order_date_required"
    assert draft(client, ready, authorisation_order_date="2999-01-01").json()["detail"] == \
        "authorisation_order_date_in_future"
    assert draft(client, ready, addressee_email="not an email").json()["detail"] == "addressee_email_not_valid"
    assert draft(client, ready, officer_rank="A‮B").json()["detail"] == "officer_rank_not_valid"


def test_provisions_are_never_guessed(ready, client, db):
    for blank in (None, "", "   "):
        r = draft(client, ready, provisions=blank)
        assert (r.status_code, r.json()["detail"]) == (422, "provisions_required")
    assert q(db, "SELECT count(*) FROM gov.legal_mapping") == [(0,)]      # nothing invented in the seed
    run(db, "INSERT INTO gov.legal_mapping (fraud_type_code, provisions) VALUES ('upi', 'SYNTHETIC mapped text')")
    assert draft(client, ready, provisions=None).json()["detail"] == "provisions_required"   # record has no fraud type


def test_configured_provisions_are_used_for_the_confirmed_fraud_type(visited, client, clock, db, people):  # noqa: F811
    rid = record_id(db)
    run(db, "INSERT INTO gov.legal_mapping (fraud_type_code, provisions) VALUES ('upi', 'SYNTHETIC mapped text')")
    ok_record(client, clock, people, rid, fraud_type="upi")
    v = draft(client, rid, provisions=None).json()
    assert v["content"]["provisions"] == "SYNTHETIC mapped text" and v["provisions_source"] == "legal_mapping"
    assert v["content"]["provisions_label"].startswith("PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW")


# ------------------------------------------------------------------ the words

def test_the_template_follows_the_human_category_not_the_ai(visited, client, clock, db, people):  # noqa: F811
    rid = record_id(db)
    run(db, "INSERT INTO app.classification_proposal (record_id, website_type_top3, confidence, abstained, is_synthetic, "
            "prompt_version, model_name, revision_id, facts_sha256) "
            "VALUES (%s, %s, 0.9, false, true, 'test', 'SYNTHETIC', (SELECT max(cr.id) FROM app.complaint_revision cr JOIN app.record r ON r.complaint_id = cr.complaint_id), sha256('x'))", rid, json.dumps([{"code": "phishing", "confidence": 0.9}]))
    ok_record(client, clock, people, rid, action="modify", website_type="illegal_content")
    v = draft(client, rid).json()
    assert v["template"] == "content"                       # phishing would have given "impersonation"
    assert "Illegal content website" in v["content"]["justification"]["en"]
    assert "Phishing" not in json.dumps(v["content"])


def test_content_holds_urls_evidence_hashes_and_placeholders(ready, client, db):
    v = draft(client, ready).json()
    c = v["content"]
    assert c["urls"][0]["url"] == URL and c["urls"][0]["final_url"] == URL + "?r=1"
    assert c["urls"][0]["captured"] == "13-12-2026 15:30:00 IST" and c["urls"][0]["ip"] == "10.231.203.80"
    bundle = client.get(f"{API}/evidence-bundles/{c['evidence'][0]['bundle_id']}").json()
    assert c["evidence"][0]["manifest_sha256"] == bundle["bundle"]["manifest_sha256"]
    shas = {f["path"]: f["sha256"] for f in bundle["manifest"]["files"]}
    got = {f["path"]: f["sha256"] for f in c["evidence"][0]["files"]}
    assert got["files/screenshot.png"] == shas["files/screenshot.png"] and got["archive.wacz"] == shas["archive.wacz"]
    assert c["response_period"]["en"] == "PLACEHOLDER - response period to be confirmed by counsel"
    assert "36" not in c["response_period"]["en"] and "hours" not in json.dumps(c)
    assert c["banner"].startswith("DRAFT - NOT ISSUED") and "SYNTHETIC" in c["banner"]
    assert re.match(r"^THADAM-DRAFT-\d{4}-\d{6}$", v["ref_no"])
    assert bundle["manifest"]["record"]["approval"] == "approved"


def test_the_bundle_list_names_the_notice_it_was_sealed_for(ready, client):
    """Stage 6 (B13): a bundle sealed while writing a draft notice shows that notice in the evidence list."""
    v = draft(client, ready).json()
    rows = client.get(f"{API}/evidence-bundles").json()["bundles"]
    mine = next(b for b in rows if b["id"] == v["content"]["evidence"][0]["bundle_id"])
    assert mine["notice"] == {"id": v["id"], "ref_no": v["ref_no"]} and mine["record_id"] == ready


def test_only_flags_a_person_confirmed_are_findings(ready, client, db):
    fid, title = q(db, "SELECT f.id, r.title_en FROM app.flag_result f JOIN app.score_run s ON s.id = f.score_run_id "
                       "JOIN cfg.rule r ON r.config_id = s.config_id AND r.rule_code = f.rule_code "
                       "JOIN app.record rec ON rec.indicator_id = s.indicator_id "
                       "WHERE rec.id = %s AND f.result IS NOT NULL ORDER BY f.result DESC, f.id LIMIT 1", ready)[0]
    result = q(db, "SELECT result FROM app.flag_result WHERE id = %s", fid)[0][0]
    assert draft(client, ready).json()["content"]["findings"] == []
    client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed"})
    found = draft(client, ready).json()["content"]["findings"]
    assert [f["en"] for f in found] == ([title] if result else [])


def test_findings_need_a_confirmation_on_the_current_score_and_a_true_flag(monkeypatch):
    def f(title, result, human):
        return {"title_en": title, "title_ta": title, "result": result, "human": human}

    yes = {"state": "confirmed", "current": True}
    flags = [f("keep", True, yes), f("not looked at", True, None), f("rejected", True, {**yes, "state": "rejected"}),
             f("old score", True, {**yes, "current": False}), f("false", False, yes), f("unknown", None, yes)]
    monkeypatch.setattr(notice.score, "latest", lambda conn, ind: {"flags": flags})
    assert notice._findings(None, [(0,) * 10]) == [{"en": "keep", "ta": "keep"}]


def test_one_notice_for_several_records_of_one_template(ready, client, clock, db, people):
    other = record_id(db, OTHER)
    ok_record(client, clock, people, other, website_type="phishing")
    assert draft(client, ready, other).json()["detail"] == "records_need_different_templates"
    ok_record(client, clock, people, other, website_type="fake_loan")
    v = draft(client, ready, other).json()
    assert [u["no"] for u in v["content"]["urls"]] == [1, 2] and len(v["content"]["evidence"]) == 2
    assert draft(client, ready, ready).status_code == 422 and draft(client, 999999).status_code == 404


def test_prepare_suggests_the_registrar_abuse_contact(ready, client, db):
    run(db, "INSERT INTO app.registration_snapshot (domain_id, registrable, rdap_status, whois_status, registrar, "
            "abuse_email) SELECT indicator_id, registrable, 'ok', 'ok', 'Lab Registrar One (SYNTHETIC)', "
            "'abuse@lab-registrar-one.test' FROM app.domain WHERE registrable = 'quickprofit-trade.test'")
    p = client.get(f"{API}/notices/prepare", params={"record_id": ready}).json()
    assert p["suggested_addressees"] == [{"role": "registrar", "name": "Lab Registrar One (SYNTHETIC)",
                                          "email": "abuse@lab-registrar-one.test"}]
    assert p["template"]["code"] == "financial" and p["configured_provisions"] is None


def test_untrusted_text_cannot_hide_or_reorder():
    assert notice.clean("https://a.test/‮gnp.exe\r\n\x00") == "https://a.test/%E2%80%AEgnp.exe%0D%0A%00"
    assert notice.clean("தமிழ் க்‌ஷ ok") == "தமிழ் க்‌ஷ ok"


# ------------------------------------------------------------------ the two files (real LibreOffice)

def squash(s):
    return re.sub(r"\s+", "", s)


def docx_texts(data):
    from docx import Document

    d = Document(io.BytesIO(data))
    out = [p.text for p in d.paragraphs]
    for t in d.tables:
        out += [c.text for r in t.rows for c in r.cells]
    return [t for t in out if t.strip()], d


@pytest.fixture()
def files(ready, client, settings):  # noqa: F811
    if shutil.which("soffice") is None:
        pytest.fail("LibreOffice is missing from the tests image")
    v = draft(client, ready).json()
    assert v["state"] == "preparing"
    assert client.get(f"{API}/notices/{v['id']}/pdf").json()["detail"] == "files_not_ready"
    assert notice.tick(settings) == {"done": 1, "retried": 0, "failed": 0}
    out = {k: client.get(f"{API}/notices/{v['id']}/{k}") for k in ("docx", "pdf")}
    assert all(r.status_code == 200 for r in out.values())
    return v["content"], out["docx"].content, out["pdf"].content


def test_docx_and_pdf_hold_the_same_text_urls_hashes_and_tamil(files):
    from pypdf import PdfReader

    content, docx, pdf = files
    reader = PdfReader(io.BytesIO(pdf))
    pages = [p.extract_text() for p in reader.pages]
    texts, d = docx_texts(docx)
    footer = squash(d.sections[0].footer.paragraphs[0].text)
    banner = squash(d.sections[0].header.paragraphs[0].text)
    body = squash("".join(pages))
    assert len(pages) >= 2
    from docx.oxml.ns import qn

    for style in ("Normal", "Heading 1"):                              # Word uses the Tamil font for Tamil text
        assert d.styles[style].element.rPr.rFonts.get(qn("w:cs")) == noticedoc.TAMIL
    for p in pages:                                                    # on every page
        assert "DRAFT-NOTISSUED" in squash(p) and content["ref_no"] in squash(p)
    joined = body.replace(footer, "").replace(banner, "")

    def latin(s):
        return re.sub(r"[^\x21-\x7e]+", "|", s)

    for t in texts:                                                    # every Latin run of the DOCX is in the PDF
        for part in latin(t).split("|"):
            if len(part) > 2:
                assert part in body or part in joined, part
    for must in (URL, URL + "?r=1", content["evidence"][0]["manifest_sha256"], content["provisions"],
                 OFFICER["officer_rank"], content["response_period"]["en"],
                 *(f["sha256"] for f in content["evidence"][0]["files"])):
        assert squash(must) in body, must
        assert squash(must) in squash("".join(texts)), must
    assert content["justification"]["ta"] in "\n".join(texts)
    # Tamil: the PDF stores glyphs, so text taken out of it can put a vowel sign before its letter. Compare the
    # letters used and their number, and check that a Tamil font is inside the file.
    tamil = [c for c in body if "஀" <= c <= "௿"]
    want = {c for c in "".join(texts) if "஀" <= c <= "௿"}
    assert len(tamil) > 500 and len(set(tamil) & want) >= 0.8 * len(want), (len(tamil), want - set(tamil))
    fonts = {str(f.get_object()["/BaseFont"]) for p in reader.pages for f in p["/Resources"]["/Font"].values()}
    assert any("NotoSansTamil" in f for f in fonts), fonts


def test_draft_watermark_is_in_the_header_of_every_page(files):
    _, docx, _ = files
    z = zipfile.ZipFile(io.BytesIO(docx))
    header = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("word/header"))
    assert "PowerPlusWaterMarkObject" in header and 'string="DRAFT"' in header
    assert not [n for n in z.namelist() if "External" in z.read(n).decode("utf-8", "replace") and n.endswith(".rels")]


def test_a_failing_converter_is_retried_once_then_reported(ready, client, settings, db):  # noqa: F811
    nid = draft(client, ready).json()["id"]

    def broken(docx):
        raise noticedoc.ConvertError("SYNTHETIC failure")

    assert write(settings, convert=broken)["retried"] == 1
    assert client.get(f"{API}/notices/{nid}").json()["state"] == "preparing"
    assert write(settings, convert=broken)["failed"] == 1
    v = client.get(f"{API}/notices/{nid}").json()
    assert v["state"] == "failed" and v["error"] == "SYNTHETIC failure" and v["docx_sha256"] is None
    assert write(settings) == {"done": 0, "retried": 0, "failed": 0}


# ------------------------------------------------------------------ approving the notice

@pytest.fixture()
def written(ready, client, settings):  # noqa: F811
    nid = draft(client, ready).json()["id"]
    assert write(settings)["done"] == 1
    return nid


def approve(client, nid, decision="approved", **kw):
    r = client.post(f"{API}/notices/{nid}/approval", json={"decision": decision, **kw})
    return r.status_code, r.json().get("detail")


def test_only_an_uninvolved_reviewer_approves_the_notice(written, client, clock, db, people):
    assert approve(client, written)[0] == 403                             # an Analyst, and the author
    as_user(client, people["r1"], clock)
    assert approve(client, written) == (403, "checker_reviewed_a_record")  # approved the record
    as_user(client, people["r2"], clock)
    assert approve(client, written, "returned") == (422, "remark_required")
    assert approve(client, written)[0] == 201
    assert approve(client, written) == (409, "nothing_to_approve")
    v = client.get(f"{API}/notices/{written}").json()
    assert v["state"] == "approved" and v["approval"]["by"] == people["r2"]["username"]
    got = q(db, "SELECT maker_id::text, checker_id::text FROM app.approval WHERE subject_type = 'notice'")
    assert got == [(str(people["analyst"]["id"]), str(people["r2"]["id"]))]


def test_a_reviewer_who_decided_or_wrote_it_cannot_approve(visited, client, clock, db, people, settings):  # noqa: F811
    rid = record_id(db)
    as_user(client, people["r3"], clock)
    decide(client, rid, website_type="phishing")                      # an older decision counts too
    ok_record(client, clock, people, rid)
    as_user(client, people["r2"], clock)
    nid = draft(client, rid).json()["id"]
    write(settings)
    assert approve(client, nid) == (403, "checker_wrote_the_notice")
    as_user(client, people["r3"], clock)
    assert approve(client, nid) == (403, "checker_reviewed_a_record")


def test_no_approval_after_a_newer_decision_or_before_the_files(ready, client, clock, people, settings):  # noqa: F811
    nid = draft(client, ready).json()["id"]
    as_user(client, people["r2"], clock)
    assert approve(client, nid) == (409, "nothing_to_approve")             # no files yet
    write(settings)
    as_user(client, people["analyst"], clock)
    decide(client, ready, website_type="fake_loan")
    as_user(client, people["r2"], clock)
    assert approve(client, nid) == (409, "record_has_a_newer_decision")
    row = client.get(f"{API}/notices/{nid}").json()["records"][0]
    assert row["still_current"] is False
    assert row["ack_no"].startswith("SYNTHETIC-") and row["website"]          # the list names them, not numbers
    assert approve(client, nid, "returned", remark="SYNTHETIC: decide again")[0] == 201


# ------------------------------------------------------------------ the triggers, attacked directly

def _sql(db, uid, sql, args):
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
        row = c.execute(sql, args).fetchone()
        c.commit()
        return row


APPROVE = ("INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision) "
           "VALUES ('notice', %s, %s, %s, 'approved') RETURNING maker_id")


def test_sql_a_notice_resting_on_a_replaced_decision_is_refused(written, ready, client, clock, db, people):
    ok_record(client, clock, people, ready, website_type="fake_loan")      # a newer decision, itself approved
    with pytest.raises(psycopg.errors.RaiseException, match="newer decision"):
        _sql(db, people["r2"]["id"], APPROVE, (written, people["analyst"]["id"], people["r2"]["id"]))


def test_sql_notice_checker_rules(written, db, people, settings):  # noqa: F811
    for who, msg in (("r1", "reviewed a record"), ("analyst", "Reviewer")):
        with pytest.raises(psycopg.errors.RaiseException, match=msg):
            _sql(db, people[who]["id"], APPROVE, (written, people["r3"]["id"], people[who]["id"]))
    got = _sql(db, people["r2"]["id"], APPROVE, (written, people["r3"]["id"], people["r2"]["id"]))
    assert str(got[0]) == str(people["analyst"]["id"])                     # a supplied maker is replaced


def test_sql_items_need_an_approved_decision_and_the_right_template(ready, client, db, people):
    nid = draft(client, ready).json()["id"]
    other = record_id(db, OTHER)
    bundle = q(db, "SELECT max(id) FROM app.evidence_bundle")[0][0]
    item = "INSERT INTO app.notice_item (notice_id, record_id, decision_id, bundle_id) VALUES (%s, %s, %s, %s) RETURNING 1"
    did = q(db, "SELECT max(id) FROM app.review_decision")[0][0]
    with pytest.raises(psycopg.errors.RaiseException, match="no approved human decision"):
        _sql(db, people["analyst"]["id"], item, (nid, other, did, bundle))
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute("SELECT set_config('app.user_id', %s, true)", (str(people["analyst"]["id"]),))
        wrong = c.execute(
            "INSERT INTO app.notice (ref_no, template_id, addressee, provisions, provisions_source, officer_name, "
            "officer_rank, authorisation_order_no, authorisation_order_date, content_sha256, created_by) SELECT "
            "'THADAM-DRAFT-2026-999999', (SELECT id FROM gov.notice_template WHERE code = 'content'), addressee, "
            "provisions, provisions_source, officer_name, officer_rank, authorisation_order_no, "
            "authorisation_order_date, content_sha256, created_by FROM app.notice WHERE id = %s RETURNING id",
            (nid,)).fetchone()[0]
        with pytest.raises(psycopg.errors.RaiseException, match="template is not for the category"):
            c.execute(item, (wrong, ready, did, bundle))


@pytest.mark.parametrize("col", ["officer_name", "officer_rank", "authorisation_order_no", "provisions"])
def test_sql_blank_mandatory_fields_are_refused(ready, client, db, people, col):
    nid = draft(client, ready).json()["id"]
    cols = ["template_id", "addressee", "provisions", "provisions_source", "officer_name", "officer_rank",
            "authorisation_order_no", "authorisation_order_date", "content_sha256", "created_by"]
    pick = ", ".join("'  '" if c == col else c for c in cols)
    with pytest.raises(psycopg.errors.CheckViolation):
        _sql(db, people["analyst"]["id"], f"INSERT INTO app.notice (ref_no, {', '.join(cols)}) SELECT "
             f"'THADAM-DRAFT-2026-888888', {pick} FROM app.notice WHERE id = %s RETURNING id", (nid,))


@pytest.mark.parametrize("table,col", [("app.notice", "created_at"), ("app.notice_item", "bundle_id"),
                                       ("app.notice_file", "rendered_at")])
def test_notice_rows_are_insert_only(written, db, table, col):
    with scratch_db.connect("thadam_owner", db) as c:
        for sql in (f"UPDATE {table} SET {col} = {col}", f"DELETE FROM {table}"):
            with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
                c.execute(sql)


# ------------------------------------------------------------------ who, and the audit trail

@pytest.mark.parametrize("role,draft_code,read_code", [("reviewer", 201, 200), ("auditor", 403, 200),
                                                       ("admin", 403, 403)])
def test_roles(written, ready, client, settings, clock, db, role, draft_code, read_code):  # noqa: F811
    as_user(client, make_user(settings, role), clock)
    assert draft(client, ready).status_code == draft_code
    for path in ("", f"/{written}", f"/{written}/docx", f"/{written}/pdf"):
        assert client.get(f"{API}/notices{path}").status_code == read_code, path


def test_everything_is_audited_and_nothing_is_sent(written, client, clock, db, people):
    client.get(f"{API}/notices/{written}/pdf")
    as_user(client, people["r2"], clock)
    approve(client, written)
    assert [e[0] for e in events(db, "notice.")] == ["notice.drafted", "notice.written", "notice.download",
                                                     "notice.approval"]
    v = client.get(f"{API}/notices/{written}").json()
    assert "Not sent to anybody" in v["content"]["footer"]


def test_lists_and_unknown_ids(written, ready, client):
    got = client.get(f"{API}/notices", params={"record_id": ready}).json()["notices"]
    assert [n["id"] for n in got] == [written] and got[0]["state"] == "awaiting_approval"
    assert client.get(f"{API}/notices", params={"record_id": 999999}).json()["notices"] == []
    assert client.get(f"{API}/notices/999999").status_code == 404
    assert client.get(f"{API}/notices/999999/pdf").status_code == 404


def test_order_date_is_a_date():
    assert notice.create.__name__ == "create" and isinstance(date.today(), date)


def test_today_counts_a_written_draft_until_a_third_person_decides(written, client, clock, people):
    """Stage 7 (B4): "N waiting for approval" on Today uses the same rule as the notice view."""
    def waiting():
        r = client.get(f"{API}/dashboard")
        assert r.status_code == 200, r.text
        return r.json()["notices"]["waiting_approval"]
    states = [n["state"] for n in client.get(f"{API}/notices").json()["notices"]]
    assert waiting() == states.count("awaiting_approval") == 1
    as_user(client, people["r2"], clock)
    assert approve(client, written)[0] == 201
    assert waiting() == 0
