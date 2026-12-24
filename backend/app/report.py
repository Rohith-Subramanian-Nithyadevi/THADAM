"""Complaint report jobs (F30, DECISIONS C68): asked for -> data collected -> laid out -> ready.

- api (`create`): checks role and options, stores one row and the audit events, answers at once.
- worker (`tick`, has the complaint-text key): collects the data, checks every evidence file again, encrypts the data with a new key for
  this one report and hands that key to the document worker.
- doc-worker (`render`, LibreOffice, no main key, no internet): opens the data with the one-time key, writes DOCX and PDF, stores the
  PDF encrypted with the same key.
The key is kept in app.report.key_enc, itself encrypted with the complaint-text key. So the file store never holds a readable report,
and only `open_pdf` (after the route's role check) can open one.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import psycopg
from cryptography.fernet import Fernet, InvalidToken

from app import documents, pii, reportdoc, reportmodel
from app.audit import record_event
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore
from app.netmode import scope
from app.score import connect

log = logging.getLogger("thadam.report")

OPEN = ("queued", "building", "rendering")
SAME_SECONDS = 10       # an identical request this soon after the last one is a double click
BUILD_SECONDS = 180     # a worker that is silent for longer than this is taken to be lost
RENDER_SECONDS = 300    # the 60 s limit, plus waiting for the document worker's other work
MAX_TRIES = 2


class Refused(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _store(settings) -> BlobStore:
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


# ------------------------------------------------------------------ asking for a report

def create(conn: psycopg.Connection, user, revision_id: int, language: str, options: dict) -> tuple[int, bool]:
    """(report id, True when it is new). The caller commits."""
    rev = conn.execute("SELECT narrative_enc IS NULL, narrative_cleared_at IS NOT NULL FROM app.complaint_revision WHERE id = %s",
                       (revision_id,)).fetchone()
    if rev is None:
        raise Refused(404, "not_found")
    officer = user.role in ("analyst", "reviewer")
    if options["include_narrative"] and not officer:
        raise Refused(403, "narrative_not_allowed")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('report:' || %s))", (str(user.id),))
    same = conn.execute(
        "SELECT id FROM app.report WHERE created_by = %s AND revision_id = %s AND language = %s AND options = %s::jsonb AND "
        "(state = ANY (%s) OR state = 'ready' AND created_at > now() - make_interval(secs => %s)) ORDER BY id DESC LIMIT 1",
        (user.id, revision_id, language, json.dumps(options), list(OPEN), SAME_SECONDS)).fetchone()
    if same:
        return same[0], False
    if conn.execute("SELECT 1 FROM app.report WHERE created_by = %s AND state = ANY (%s)", (user.id, list(OPEN))).fetchone():
        raise Refused(409, "report_running")
    rid = conn.execute("SELECT nextval('app.report_id_seq')").fetchone()[0]
    # complaint_id, is_synthetic and officers_only are filled in by the database trigger
    ref, officers_only = conn.execute(
        "INSERT INTO app.report (id, ref_no, revision_id, language, options, created_by) OVERRIDING SYSTEM VALUE VALUES "
        "(%s, 'THADAM-RPT-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') || '-' || lpad(%s::text, 6, '0'), %s, %s, %s, %s) "
        "RETURNING ref_no, officers_only", (rid, rid, revision_id, language, json.dumps(options), user.id)).fetchone()
    record_event(conn, action="report.requested", entity_type="report", entity_id=rid, actor_id=user.id,
                 payload={"ref_no": ref, "revision_id": revision_id, "language": language, "officers_only": officers_only, **options})
    if officer:
        record_event(conn, action="suspect.view", entity_type="complaint_revision", entity_id=revision_id, actor_id=user.id,
                     payload={"report": ref})
    if options["include_narrative"]:
        _text_opened(conn, revision_id, user.id, ref, cleared=rev[1], empty=rev[0])
        if conn.execute("SELECT 1 FROM app.reading_request WHERE complaint_revision_id = %s LIMIT 1", (revision_id,)).fetchone():
            record_event(conn, action="reading.view", entity_type="complaint_revision", entity_id=revision_id, actor_id=user.id,
                         payload={"report": ref})
    return rid, True


def _text_opened(conn, revision_id: int, user_id, ref: str, *, cleared: bool, empty: bool) -> None:
    """The same event as the "Show complaint text" button writes."""
    record_event(conn, action="narrative.view", entity_type="complaint_revision", entity_id=revision_id, actor_id=user_id,
                 payload={"cleared": cleared, "empty": empty, "report": ref})


def dispatch(settings) -> None:
    """Ask the worker to look now; the scheduler asks again anyway."""
    from app.worker import report_tick

    try:
        report_tick.apply_async(args=[settings.postgres_db], retry=False)
    except Exception as exc:
        log.warning("report not queued (%s); the scheduler will pick it up", exc.__class__.__name__)


def cancel(conn: psycopg.Connection, report_id: int, user_id) -> None:
    row = conn.execute("SELECT created_by, ref_no FROM app.report WHERE id = %s", (report_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    if row[0] != user_id:
        raise Refused(403, "not_your_report")
    done = conn.execute("UPDATE app.report SET state = 'cancelled', finished_at = now(), lease_until = NULL WHERE id = %s AND "
                        "state = ANY (%s) RETURNING id", (report_id, list(OPEN))).fetchone()
    if done is None:
        raise Refused(409, "already_finished")
    record_event(conn, action="report.cancelled", entity_type="report", entity_id=report_id, actor_id=user_id, payload={"ref_no": row[1]})


# ------------------------------------------------------------------ reading

VIEW = ("SELECT r.id, r.ref_no, r.complaint_id, r.revision_id, c.ncrp_ack_no, r.language, r.options, r.officers_only, r.state, r.error_code, "
        "r.warnings, encode(r.data_fingerprint, 'hex'), encode(r.pdf_sha256, 'hex'), r.pdf_size, r.pages, u.username, r.created_at, "
        "r.finished_at, r.created_by FROM app.report r JOIN app.complaint c ON c.id = r.complaint_id JOIN app.app_user u ON u.id = r.created_by ")


def _view(r, user) -> dict:
    return {"id": r[0], "ref_no": r[1], "complaint_id": r[2], "revision_id": r[3], "ack_no": r[4], "language": r[5], "options": r[6],
            "officers_only": r[7], "state": r[8], "error": r[9], "warnings": r[10], "data_fingerprint": r[11], "pdf_sha256": r[12],
            "pdf_size": r[13], "pages": r[14], "created_by": r[15], "created_at": r[16], "finished_at": r[17], "mine": r[18] == user.id,
            "can_download": r[8] == "ready" and may_open(r[7], user.role)}


def may_open(officers_only: bool, role: str) -> bool:
    return role in ("analyst", "reviewer") or not officers_only


def view(conn: psycopg.Connection, report_id: int, user) -> dict | None:
    r = conn.execute(VIEW + "WHERE r.id = %s", (report_id,)).fetchone()
    return _view(r, user) if r else None


def listing(conn: psycopg.Connection, user, revision_id: int | None = None, limit: int = 50) -> list[dict]:
    """Newest first. With a revision: the reports of that complaint, whichever version they were made from."""
    where = "WHERE r.complaint_id = (SELECT complaint_id FROM app.complaint_revision WHERE id = %s) " if revision_id is not None else ""
    args = ([revision_id] if revision_id is not None else []) + [limit]
    return [_view(r, user) for r in conn.execute(VIEW + where + "ORDER BY r.id DESC LIMIT %s", args).fetchall()]


def file_name(ack_no: str, finished_at: datetime) -> str:
    return f"THADAM-Report-{re.sub(r'[^A-Za-z0-9._-]', '_', ack_no)}-{finished_at.astimezone(ZoneInfo('Asia/Kolkata')):%Y%m%d-%H%M}.pdf"


def open_pdf(conn: psycopg.Connection, settings, report_id: int, user) -> tuple[bytes, str]:
    """The readable PDF and its file name; writes the audit event. The caller commits before anything is sent."""
    v = view(conn, report_id, user)
    if v is None:
        raise Refused(404, "not_found")
    if not may_open(v["officers_only"], user.role):
        raise Refused(403, "officers_only")
    if v["state"] != "ready":
        raise Refused(409, "report_not_ready")
    key_enc, sha = conn.execute("SELECT key_enc, encode(pdf_blob, 'hex') FROM app.report WHERE id = %s", (report_id,)).fetchone()
    try:
        data = Fernet(pii.decrypt_narrative(settings, key_enc)).decrypt(b"".join(_store(settings).read_verified(sha)))
    except (BlobMissing, BlobCorrupt, InvalidToken):
        raise Refused(500, "stored_report_damaged") from None
    if hashlib.sha256(data).hexdigest() != v["pdf_sha256"]:
        raise Refused(500, "stored_report_damaged")
    text = bool(v["options"].get("include_narrative"))
    record_event(conn, action="report.downloaded", entity_type="report", entity_id=report_id, actor_id=user.id,
                 payload={"ref_no": v["ref_no"], "pdf_sha256": v["pdf_sha256"], "include_narrative": text})
    if text and not v["mine"]:
        empty, cleared = conn.execute("SELECT narrative_enc IS NULL, narrative_cleared_at IS NOT NULL FROM app.complaint_revision "
                                      "WHERE id = %s", (v["revision_id"],)).fetchone()
        _text_opened(conn, v["revision_id"], user.id, v["ref_no"], cleared=cleared, empty=empty)
    return data, file_name(v["ack_no"], v["finished_at"])


# ------------------------------------------------------------------ the worker: collect the data

def _fail(conn, report_id: int, why: str, states: tuple = OPEN) -> bool:
    """Marks an open report as failed, with a code only: an error text could hold complaint data. Commits."""
    row = conn.execute("UPDATE app.report SET state = 'failed', error_code = %s, finished_at = now(), lease_until = NULL WHERE id = %s "
                       "AND state = ANY (%s) RETURNING ref_no", (why, report_id, list(states))).fetchone()
    if row:
        record_event(conn, action="report.failed", entity_type="report", entity_id=report_id, payload={"ref_no": row[0], "why": why})
    conn.commit()
    return row is not None


def send_render(settings, report_id: int, key: str) -> None:
    from app.worker import report_render

    report_render.apply_async(args=[settings.postgres_db, report_id, key], argsrepr=f"(report {report_id}, key hidden)", retry=False)


def tick(settings, send=None) -> dict:
    send = send or (lambda rid, key: send_render(settings, rid, key))
    counts = {"sent": 0, "failed": 0, "again": 0}
    with connect(settings, "thadam-report") as conn:
        scope(conn, settings)
        lost = conn.execute("SELECT id, attempts FROM app.report WHERE state IN ('building', 'rendering') AND lease_until < now() "
                            "FOR UPDATE SKIP LOCKED").fetchall()
        for rid, attempts in lost:
            if attempts >= MAX_TRIES:
                counts["failed"] += _fail(conn, rid, "stopped")
            else:
                conn.execute("UPDATE app.report SET state = 'queued', lease_until = NULL WHERE id = %s", (rid,))
                counts["again"] += 1
        conn.commit()
        while row := conn.execute(
                "UPDATE app.report SET state = 'building', attempts = attempts + 1, lease_until = now() + make_interval(secs => %s) "
                "WHERE id = (SELECT id FROM app.report WHERE state = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) "
                "RETURNING id, revision_id, language, options, officers_only", (BUILD_SECONDS,)).fetchone():
            conn.commit()
            counts["sent" if _collect(conn, settings, row, send) else "failed"] += 1
    return counts


def _collect(conn, settings, row, send) -> bool:
    rid, revision_id, language, options, officer = row
    try:
        model = reportmodel.build_report_model(conn, settings, revision_id, {"language": language, **options}, officer=officer)
        if model is None:
            _fail(conn, rid, "complaint_not_found")
            return False
        key = Fernet.generate_key()
        ref = _store(settings).put(conn, Fernet(key).encrypt(json.dumps(model, ensure_ascii=False).encode()), component="report")
        failed = model["integrity_failed"]
        kept = conn.execute(
            "UPDATE app.report SET state = 'rendering', key_enc = %s, model_blob = %s, data_fingerprint = %s, warnings = %s, "
            "lease_until = now() + make_interval(secs => %s) WHERE id = %s AND state = 'building' RETURNING id",
            (pii.encrypt_narrative(settings, key.decode()), bytes.fromhex(ref.sha256), bytes.fromhex(reportmodel.fingerprint(model)),
             ["integrity_failed"] if failed else [], RENDER_SECONDS, rid)).fetchone()
        if kept is None:                                     # cancelled in the meantime
            conn.rollback()
            return True
        if failed:
            record_event(conn, action="report.integrity_failed", entity_type="report", entity_id=rid, payload={"files": failed})
        conn.commit()
    except Exception as exc:
        conn.rollback()
        log.warning("report %s: data not collected (%s)", rid, exc.__class__.__name__)
        _fail(conn, rid, "build_failed")
        return False
    try:
        send(rid, key.decode())
    except Exception as exc:
        # not lost: when its time is up the report is collected again with a new key
        log.warning("report %s: document worker not reached (%s)", rid, exc.__class__.__name__)
    return True


# ------------------------------------------------------------------ the document worker: DOCX and PDF

def render(settings, report_id: int, key: str, convert=None) -> str:
    """ready, failed, or gone (cancelled, already done, or a late first try whose key is no longer in use)."""
    convert = convert or reportdoc.to_pdf
    store = _store(settings)

    def read(sha: str) -> bytes:
        try:
            return b"".join(store.read_verified(sha))
        except (BlobMissing, BlobCorrupt):
            return b""                                       # printed as "the picture could not be read"

    with connect(settings, "thadam-report") as conn:
        row = conn.execute("SELECT encode(model_blob, 'hex'), ref_no, language, encode(data_fingerprint, 'hex'), warnings FROM app.report "
                           "WHERE id = %s AND state = 'rendering'", (report_id,)).fetchone()
        conn.commit()
        if row is None:
            return "gone"
        model_sha, ref_no, language, fingerprint, warnings = row
        try:
            box = Fernet(key)
            model = json.loads(box.decrypt(b"".join(store.read_verified(model_sha))))
        except InvalidToken:
            return "gone"
        except (BlobMissing, BlobCorrupt):
            _fail(conn, report_id, "data_damaged", ("rendering",))
            return "failed"
        try:
            logo = reportdoc.logo()
            info = {"ref_no": ref_no, "generated_at": datetime.now(timezone.utc).isoformat(), "fingerprint": fingerprint}
            pdf = convert(reportdoc.build_docx(model, language, info, read, logo))
            warnings = warnings + ([] if logo else ["logo_missing"])
            sha, pages = hashlib.sha256(pdf).hexdigest(), reportdoc.page_count(pdf) or None
            kept = store.put(conn, box.encrypt(pdf), component="report").sha256
            done = conn.execute(
                "UPDATE app.report SET state = 'ready', pdf_blob = %s, pdf_sha256 = %s, pdf_size = %s, pages = %s, warnings = %s, "
                "finished_at = now(), lease_until = NULL WHERE id = %s AND state = 'rendering' AND model_blob = %s RETURNING id",
                (bytes.fromhex(kept), bytes.fromhex(sha), len(pdf), pages, warnings, report_id, bytes.fromhex(model_sha))).fetchone()
            if done is None:
                conn.rollback()
                return "gone"
            record_event(conn, action="report.generated", entity_type="report", entity_id=report_id,
                         payload={"ref_no": ref_no, "pdf_sha256": sha, "pdf_size": len(pdf), "pages": pages,
                                  "data_fingerprint": fingerprint, "warnings": warnings})
            conn.commit()
            return "ready"
        except Exception as exc:
            conn.rollback()
            log.warning("report %s: not written (%s)", report_id, exc.__class__.__name__)
            why = "convert_timeout" if isinstance(exc, documents.ConvertTimeout) else "convert_failed"
            return "failed" if _fail(conn, report_id, why, ("rendering",)) else "gone"
