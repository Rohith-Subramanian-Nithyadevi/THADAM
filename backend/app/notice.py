"""Draft Section 79(3)(b) notices (F14, PS (o), DECISIONS A9, A10, A12, C32).

A notice can be drafted only for records whose latest decision a person confirmed (or changed) and a different
Reviewer approved. The justification wording is chosen by that human-confirmed category, never by the AI's
suggestion. THADAM never supplies a legal provision: it comes from counsel's mapping (gov.legal_mapping, empty today)
or is typed by the officer, and is always labelled as a draft for counsel. Blank officer fields are refused.

The words are fixed in one JSON content file; the document worker makes the DOCX and, from it, the PDF. The result is
a DRAFT: THADAM sends nothing to anybody and does not submit to Sahyog.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import date, datetime, timezone
from urllib.parse import quote

import psycopg

from app import evidence, noticedoc, review, score
from app.audit import record_event
from app.blobstore import BlobStore
from app.db import connect

log = logging.getLogger("thadam.notice")
Refused = review.Refused
SCHEMA = "thadam.notice.v1"
TICK_LOCK = 0x7468_6164_0014
LEGAL_LABEL = "PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW / சட்ட ஆலோசகர் சரிபார்ப்புக்கான வரைவு"
BANNER = "DRAFT - NOT ISSUED / வரைவு - வழங்கப்படவில்லை"
MAX_RECORDS = 50
LIMITS = {"officer_name": 200, "officer_rank": 200, "authorisation_order_no": 200, "addressee_name": 300,
          "addressee_email": 254}
EMAIL = re.compile(r"^[^@\s<>,;\"]{1,64}@[^@\s<>,;\"]{1,185}\.[^@\s<>,;\".]{2,63}$")
SETTINGS = ("issuing_office", "statutory_citation", "response_period", "compliance_direction")


def clean(text: str) -> str:
    """Untrusted text in a legal document: control and direction-changing characters are shown as %XX, not obeyed.

    The joiner characters Tamil uses (U+200C, U+200D) stay."""
    return "".join(quote(ch) if unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
                   and ch not in "\u200c\u200d" else ch for ch in text.encode("utf-8", "replace").decode("utf-8"))


# ------------------------------------------------------------------ what stands in the way

def _record(conn, rid: int):
    """(record id, ack, website, decision id or None, website type, label en, label ta, fraud type, state)"""
    return conn.execute(
        "SELECT r.id, c.ncrp_ack_no, i.value_norm, app.approved_decision(r.id), d.website_type_code, t.label_ps, "
        "t.label_ta, d.fraud_type_code, app.record_state(r.id)::text, i.id, c.is_synthetic FROM app.record r "
        "JOIN app.complaint c ON c.id = r.complaint_id JOIN app.indicator i ON i.id = r.indicator_id "
        "LEFT JOIN app.review_decision d ON d.id = app.approved_decision(r.id) "
        "LEFT JOIN gov.website_type t ON t.code = d.website_type_code WHERE r.id = %s", (rid,)).fetchone()


def _blocker(rec) -> str | None:
    if rec[3] is None:
        return "record_not_confirmed" if rec[8] not in ("confirmed", "modified") else "record_not_approved"
    return None


def _template(conn, website_type: str):
    return conn.execute(
        "SELECT id, code, version, subject_en, subject_ta, justification_en, justification_ta FROM gov.notice_template "
        "WHERE active AND %s = ANY (website_types) ORDER BY version DESC, id LIMIT 1", (website_type,)).fetchone()


def _mapped_provisions(conn, recs) -> str | None:
    """Counsel's provisions, only when every record has a fraud type with a mapping row."""
    out = []
    for r in recs:
        m = conn.execute("SELECT provisions FROM gov.legal_mapping WHERE active AND fraud_type_code = %s "
                         "ORDER BY version DESC LIMIT 1", (r[7],)).fetchone()
        if m is None:
            return None
        if m[0] not in out:
            out.append(m[0])
    return "\n".join(out)


def _load(conn, record_ids: list[int]) -> tuple[list, tuple]:
    if not record_ids or len(record_ids) > MAX_RECORDS or len(set(record_ids)) != len(record_ids):
        raise Refused(422, "records_required")
    recs = [_record(conn, rid) for rid in sorted(record_ids)]
    if None in recs:
        raise Refused(404, "not_found")
    for r in recs:
        if (why := _blocker(r)) is not None:
            raise Refused(409, why)
    templates = {t[0]: t for t in (_template(conn, r[4]) for r in recs) if t is not None}
    if any(_template(conn, r[4]) is None for r in recs):
        raise Refused(409, "no_template_for_this_category")
    if len(templates) != 1:
        raise Refused(409, "records_need_different_templates")
    return recs, next(iter(templates.values()))


def _suggested_addressees(conn, ind_id: int) -> list[dict]:
    from app import enrich

    _, _, domain_id, _ = evidence.website_family(conn, ind_id)
    if domain_id is None:
        return []
    out = []
    r = conn.execute("SELECT registrar, abuse_email FROM app.registration_snapshot WHERE domain_id = %s "
                     "ORDER BY id DESC LIMIT 1", (domain_id,)).fetchone()
    if r and r[0] and r[1]:
        out.append({"role": "registrar", "name": r[0], "email": r[1]})
    dns = conn.execute(f"SELECT {enrich.DNS_COLS} FROM app.dns_snapshot WHERE domain_id = %s AND status = 'ok' "
                       "ORDER BY queried_at DESC, id DESC LIMIT 1", (domain_id,)).fetchone()
    for ip in (list(dns[4]) + list(dns[5]))[:4] if dns else []:
        h = conn.execute("SELECT org, abuse_email FROM app.ip_snapshot WHERE ip = %s AND status = 'ok' "
                         "ORDER BY id DESC LIMIT 1", (ip,)).fetchone()
        if h and h[0] and h[1] and not any(x["email"] == h[1] for x in out):
            out.append({"role": "hosting", "name": h[0], "email": h[1]})
    return out


def prepare(conn, record_ids: list[int]) -> dict:
    """For the form: is a notice possible, which template, who could it go to, which provisions are configured."""
    recs, t = _load(conn, record_ids)
    return {"template": {"code": t[1], "version": t[2], "subject_en": t[3], "subject_ta": t[4]},
            "category": {"code": recs[0][4], "label_ps": recs[0][5], "label_ta": recs[0][6]},
            "suggested_addressees": _suggested_addressees(conn, recs[0][9]),
            "configured_provisions": _mapped_provisions(conn, recs),
            "label": LEGAL_LABEL}


# ------------------------------------------------------------------ making a draft

def _need(value, code: str, limit: int) -> str:
    value = re.sub(r"\s+", " ", value or "").strip() if isinstance(value, str) else ""
    if not value:
        raise Refused(422, f"{code}_required")
    if len(value) > limit or clean(value) != value:
        raise Refused(422, f"{code}_not_valid")
    return value


def _findings(conn, recs) -> list[dict]:
    """Red flags a person confirmed, on the current score of each website."""
    out = []
    for r in recs:
        scored = score.latest(conn, r[9])
        for f in (scored or {}).get("flags", []):
            h = f["human"]
            if h and h["state"] == "confirmed" and h["current"] and f["result"] is True:
                item = {"en": f["title_en"], "ta": f["title_ta"]}
                if item not in out:
                    out.append(item)
    return out


def create(conn: psycopg.Connection, settings, user_id, record_ids: list[int], addressee_name, addressee_email,
           officer_name, officer_rank, authorisation_order_no, authorisation_order_date, provisions=None,
           now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    recs, t = _load(conn, record_ids)
    fields = {k: _need(v, k, LIMITS[k]) for k, v in (
        ("officer_name", officer_name), ("officer_rank", officer_rank),
        ("authorisation_order_no", authorisation_order_no), ("addressee_name", addressee_name),
        ("addressee_email", addressee_email))}
    if not EMAIL.match(fields["addressee_email"]):
        raise Refused(422, "addressee_email_not_valid")
    if not isinstance(authorisation_order_date, date):
        raise Refused(422, "authorisation_order_date_required")
    today = now.astimezone(evidence.IST).date()
    if authorisation_order_date > today:
        raise Refused(422, "authorisation_order_date_in_future")
    source = "officer"
    text = (provisions or "").strip()
    if not text:
        text, source = _mapped_provisions(conn, recs), "legal_mapping"
        if not text:
            raise Refused(422, "provisions_required")       # A12: never guessed
    if len(text) > 2000:
        raise Refused(422, "provisions_not_valid")
    text = "\n".join(clean(line) for line in text.splitlines())

    legal = {k: {"en": en, "ta": ta} for k, en, ta in
             conn.execute("SELECT key, value_en, value_ta FROM gov.legal_setting").fetchall()}
    labels = {"en": [], "ta": []}
    urls, proofs, bundles = [], [], []
    for n, r in enumerate(recs, 1):
        bundle_id = evidence.create(conn, settings, r[0], user_id)
        bundles.append((r[0], bundle_id))
        m = evidence.manifest_of(conn, settings, bundle_id)
        item = {i["no"]: i for i in m["ps_items"]}
        ip = conn.execute("SELECT host(h.ip) FROM app.evidence_bundle b JOIN app.capture_hop h "
                          "ON h.capture_id = b.capture_id WHERE b.id = %s AND h.ip IS NOT NULL ORDER BY h.hop_no DESC "
                          "LIMIT 1", (bundle_id,)).fetchone()
        for lang, label in (("en", r[5]), ("ta", r[6])):
            if label not in labels[lang]:
                labels[lang].append(label)
        urls.append({"no": n, "url": clean(item[1]["value"]),
                     "final_url": clean(item[2]["value"] or "Not available: " + item[2].get("reason", "")),
                     "category": {"en": r[5], "ta": r[6]}, "complaint": clean(r[1]),
                     "captured": (item[4]["value"] or {}).get("ist") or "Not available: " + item[4].get("reason", ""),
                     "ip": ip[0] if ip else "Not available"})
        proofs.append({"no": n, "bundle_id": bundle_id, "manifest_sha256": evidence.row(conn, bundle_id)[3],
                       "files": [{"path": f["path"], "sha256": f["sha256"]} for f in m["files"]
                                 if f["path"].startswith(("files/", "sources/", "officer/", "archive"))]})
    number = conn.execute("SELECT nextval(pg_get_serial_sequence('app.notice', 'id'))").fetchone()[0]
    ref = f"THADAM-DRAFT-{today.year}-{number:06d}"
    content = {
        "schema": SCHEMA, "ref_no": ref, "date": today.strftime("%d-%m-%Y"),
        "banner": BANNER + (" - SYNTHETIC test data" if any(r[10] for r in recs) else ""),
        "footer": "Draft made by THADAM for human review. Not sent to anybody.",
        "issuing_office": legal["issuing_office"], "citation": legal["statutory_citation"],
        "addressee": {"name": fields["addressee_name"], "email": fields["addressee_email"]},
        "subject": {"en": t[3], "ta": t[4]}, "complaints": sorted({clean(r[1]) for r in recs}),
        "justification": {"en": t[5].replace("{category}", ", ".join(labels["en"])),
                          "ta": t[6].replace("{category}", ", ".join(labels["ta"]))},
        "findings": _findings(conn, recs), "provisions_label": LEGAL_LABEL, "provisions": text,
        "direction": legal["compliance_direction"], "response_period": legal["response_period"],
        "officer": {"name": fields["officer_name"], "rank": fields["officer_rank"],
                    "order_no": fields["authorisation_order_no"],
                    "order_date": authorisation_order_date.strftime("%d-%m-%Y")},
        "urls": urls, "evidence": proofs,
        "notes": [f"{LEGAL_LABEL}. Template: {t[1]} version {t[2]}."],
    }
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    sha = store.put(conn, json.dumps(content, ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8"),
                    component="notice").sha256
    conn.execute(
        "INSERT INTO app.notice (id, ref_no, template_id, addressee, provisions, provisions_source, officer_name, "
        "officer_rank, authorisation_order_no, authorisation_order_date, content_sha256, created_by) "
        "OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (number, ref, t[0], json.dumps(content["addressee"]), text, source, fields["officer_name"],
         fields["officer_rank"], fields["authorisation_order_no"], authorisation_order_date, bytes.fromhex(sha),
         user_id))
    for rid, bundle_id in bundles:
        conn.execute("INSERT INTO app.notice_item (notice_id, record_id, decision_id, bundle_id) "
                     "VALUES (%s, %s, app.approved_decision(%s), %s)", (number, rid, rid, bundle_id))
    conn.execute("INSERT INTO app.notice_job (notice_id) VALUES (%s)", (number,))
    record_event(conn, action="notice.drafted", entity_type="notice", entity_id=number, actor_id=user_id, payload={
        "ref_no": ref, "records": [r[0] for r in recs], "bundles": [b for _, b in bundles], "template": t[1],
        "template_version": t[2], "provisions_source": source, "content_sha256": sha})
    return number


# ------------------------------------------------------------------ approval

def approve(conn, notice_id: int, user_id, decision: str, remark: str | None) -> int:
    if conn.execute("SELECT 1 FROM app.notice WHERE id = %s", (notice_id,)).fetchone() is None:
        raise Refused(404, "not_found")
    if decision not in ("approved", "returned"):
        raise Refused(422, "unknown_decision")
    if decision == "returned" and not remark:
        raise Refused(422, "remark_required")
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (TICK_LOCK * 1000 + notice_id,))
    try:
        with conn.transaction():
            aid, maker = conn.execute(
                "INSERT INTO app.approval (subject_type, subject_id, maker_id, checker_id, decision, remark) "
                "VALUES ('notice', %s, %s, %s, %s, %s) RETURNING id, maker_id",
                (notice_id, user_id, user_id, decision, remark)).fetchone()
    except psycopg.errors.RaiseException as exc:
        msg = str(exc)
        if "records changed" in msg:
            raise Refused(409, "record_has_a_newer_decision") from None
        if "nothing to approve" in msg:
            raise Refused(409, "nothing_to_approve") from None
        raise Refused(403, "checker_wrote_the_notice" if "author" in msg else "checker_reviewed_a_record"
                      if "reviewed a record" in msg else "checker_not_allowed") from None
    record_event(conn, action="notice.approval", entity_type="notice", entity_id=notice_id, actor_id=user_id,
                 payload={"approval_id": aid, "decision": decision, "maker": str(maker), "has_remark": bool(remark)})
    return aid


# ------------------------------------------------------------------ reading

def view(conn, settings, notice_id: int) -> dict | None:
    r = conn.execute(
        "SELECT n.id, n.ref_no, n.created_at, u.username, t.code, n.provisions_source, encode(n.content_sha256, 'hex'), "
        "encode(f.docx_sha256, 'hex'), encode(f.pdf_sha256, 'hex'), f.rendered_at, j.state::text, j.last_error "
        "FROM app.notice n JOIN app.app_user u ON u.id = n.created_by JOIN gov.notice_template t ON t.id = n.template_id "
        "LEFT JOIN app.notice_file f ON f.notice_id = n.id LEFT JOIN app.notice_job j ON j.notice_id = n.id "
        "WHERE n.id = %s", (notice_id,)).fetchone()
    if r is None:
        return None
    a = conn.execute("SELECT a.decision, u.username, a.at, a.remark FROM app.approval a JOIN app.app_user u "
                     "ON u.id = a.checker_id WHERE a.subject_type = 'notice' AND a.subject_id = %s ORDER BY a.id DESC "
                     "LIMIT 1", (notice_id,)).fetchone()
    items = conn.execute("SELECT i.record_id, i.bundle_id, app.approved_decision(i.record_id) IS NOT DISTINCT FROM "
                         "i.decision_id, c.ncrp_ack_no, x.value_norm FROM app.notice_item i JOIN app.record r ON r.id = i.record_id "
                         "JOIN app.complaint c ON c.id = r.complaint_id JOIN app.indicator x ON x.id = r.indicator_id "
                         "WHERE i.notice_id = %s ORDER BY 1",
                         (notice_id,)).fetchall()
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    state = a[0] if a else ("awaiting_approval" if r[7] else "failed" if r[10] == "failed" else "preparing")
    return {"id": r[0], "ref_no": r[1], "created_at": r[2], "created_by": r[3], "template": r[4],
            "provisions_source": r[5], "state": state, "docx_sha256": r[7], "pdf_sha256": r[8], "rendered_at": r[9],
            "error": r[11] if state == "failed" else None,
            "approval": None if a is None else {"decision": a[0], "by": a[1], "at": a[2], "remark": a[3]},
            "records": [{"record_id": i[0], "bundle_id": i[1], "still_current": i[2], "ack_no": i[3],
                         "website": i[4]} for i in items],
            "content": json.loads(b"".join(store.read_verified(r[6])))}


# ------------------------------------------------------------------ the document worker

def dispatch(settings) -> None:
    """Ask the document worker to look at the queue now; the scheduler asks again anyway."""
    from app.worker import notice_tick

    try:
        notice_tick.apply_async(args=[settings.postgres_db], retry=False)
    except Exception as exc:
        log.warning("notice tick not queued (%s); the scheduler will pick it up", exc.__class__.__name__)


def tick(settings, convert=noticedoc.to_pdf, versions=noticedoc.tool_versions) -> dict:
    counts = {"done": 0, "retried": 0, "failed": 0}
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    with connect(settings, "thadam-notice") as conn:
        conn.execute("UPDATE app.notice_job SET state = (CASE WHEN attempts < 2 THEN 'queued' ELSE 'failed' END)::"
                     "app.work_state, last_error = 'stopped while writing' WHERE state = 'leased' AND lease_until < now()")
        jobs = conn.execute(
            "UPDATE app.notice_job SET state = 'leased', attempts = attempts + 1, lease_until = now() + "
            "make_interval(secs => %s) WHERE notice_id IN (SELECT notice_id FROM app.notice_job WHERE state = 'queued' "
            "ORDER BY notice_id LIMIT 5 FOR UPDATE SKIP LOCKED) RETURNING notice_id, attempts",
            (settings.lease_seconds * 2,)).fetchall()
        conn.commit()
        for nid, attempts in sorted(jobs):
            try:
                sha = conn.execute("SELECT encode(content_sha256, 'hex') FROM app.notice WHERE id = %s",
                                   (nid,)).fetchone()[0]
                content = json.loads(b"".join(store.read_verified(sha)))
                docx = noticedoc.build_docx(content)
                pdf = convert(docx)
                d, p = (store.put(conn, x, component="notice").sha256 for x in (docx, pdf))
                conn.execute("INSERT INTO app.notice_file (notice_id, docx_sha256, pdf_sha256, tool_versions) "
                             "VALUES (%s, %s, %s, %s)", (nid, bytes.fromhex(d), bytes.fromhex(p), json.dumps(versions())))
                conn.execute("UPDATE app.notice_job SET state = 'done', completed_at = now(), last_error = NULL "
                             "WHERE notice_id = %s", (nid,))
                record_event(conn, action="notice.written", entity_type="notice", entity_id=nid,
                             payload={"docx_sha256": d, "pdf_sha256": p, "content_sha256": sha})
                conn.commit()
                counts["done"] += 1
            except Exception as exc:
                conn.rollback()
                log.warning("notice %s not written: %s", nid, exc.__class__.__name__)
                state = "queued" if attempts < 2 else "failed"
                why = str(exc)[:200] if isinstance(exc, noticedoc.ConvertError) else exc.__class__.__name__
                conn.execute("UPDATE app.notice_job SET state = %s::app.work_state, last_error = %s WHERE notice_id = %s",
                             (state, why, nid))
                if state == "failed":
                    record_event(conn, action="notice.failed", entity_type="notice", entity_id=nid, payload={"why": why})
                conn.commit()
                counts["failed" if state == "failed" else "retried"] += 1
    return counts
