"""Complaint report jobs (F30, DECISIONS C68; batches F30b, C69): asked for -> data collected -> laid out -> ready.

- api (`create`): checks role and options, stores one row and the audit events, answers at once.
- worker (`tick`, has the complaint-text key): collects the data, checks every evidence file again, encrypts the data with a new key for
  this one report and hands that key to the document worker.
- doc-worker (`render`, LibreOffice, no main key, no internet): opens the data with the one-time key, writes DOCX and PDF, stores the
  PDF encrypted with the same key.
The key is kept in app.report.key_enc, itself encrypted with the complaint-text key. So the file store never holds a readable report,
and only `open_pdf` (after the route's role check) can open one.

F30b: every report, single or part of a batch, waits in app.work_item (stage and subject_type 'report'). `tick` starts the next one only
while fewer than `report_processes` are being made; `reap` gives a lost one its second try. A batch is the count of its reports: `_ended`
counts them again each time one ends.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
import zipfile
from collections.abc import Iterator
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import psycopg
from cryptography.fernet import Fernet, InvalidToken

from app import documents, pii, reportdoc, reportmodel, worklist
from app.audit import record_event
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore
from app.netmode import scope
from app.score import connect
from app.sheets import safe_cell

log = logging.getLogger("thadam.report")

OPEN = ("queued", "building", "rendering")
SAME_SECONDS = 10       # an identical request this soon after the last one is a double click
BUILD_SECONDS = 180     # a worker that is silent for longer than this is taken to be lost
RENDER_SECONDS = 300    # waiting for the document worker, which also reads websites and writes notices
LAYOUT_SECONDS = 120    # once it has started: the 60 s limit, plus writing the DOCX and storing the PDF
MAX_TRIES = 2
MAX_BATCH = 100         # separate reports one press of "Generate all reports" may make
IST = ZoneInfo("Asia/Kolkata")


class Refused(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _store(settings) -> BlobStore:
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


# ------------------------------------------------------------------ asking for a report

def create(conn: psycopg.Connection, user, revision_id: int, language: str, options: dict) -> tuple[int, bool]:
    """(report id, True when it is new). The caller commits."""
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise Refused(404, "not_found")
    _ask(conn, user, options)
    same = conn.execute(
        "SELECT id FROM app.report WHERE created_by = %s AND revision_id = %s AND language = %s AND options = %s::jsonb AND "
        "(state = ANY (%s) OR state = 'ready' AND created_at > now() - make_interval(secs => %s)) ORDER BY id DESC LIMIT 1",
        (user.id, revision_id, language, json.dumps(options), list(OPEN), SAME_SECONDS)).fetchone()
    if same:
        return same[0], False
    if conn.execute("SELECT 1 FROM app.report WHERE created_by = %s AND state = ANY (%s) AND report_batch_id IS NULL AND complaint_id = "
                    "(SELECT complaint_id FROM app.complaint_revision WHERE id = %s)", (user.id, list(OPEN), revision_id)).fetchone():
        raise Refused(409, "report_running")
    return _one(conn, user, revision_id, language, options, None), True


def _ask(conn: psycopg.Connection, user, options: dict) -> None:
    """The role check, and one request of a person at a time (a double click is two requests in the same moment)."""
    if options["include_narrative"] and user.role not in ("analyst", "reviewer"):
        raise Refused(403, "narrative_not_allowed")
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('report:' || %s))", (str(user.id),))


def _one(conn: psycopg.Connection, user, revision_id: int, language: str, options: dict, batch_id: int | None) -> int:
    """One report row, its place in the waiting line and its audit events."""
    empty, cleared = conn.execute("SELECT narrative_enc IS NULL, narrative_cleared_at IS NOT NULL FROM app.complaint_revision WHERE id = %s",
                                  (revision_id,)).fetchone()
    rid = conn.execute("SELECT nextval('app.report_id_seq')").fetchone()[0]
    # complaint_id, is_synthetic and officers_only are filled in by the database trigger
    ref, officers_only = conn.execute(
        "INSERT INTO app.report (id, ref_no, revision_id, language, options, created_by, report_batch_id) OVERRIDING SYSTEM VALUE VALUES "
        "(%s, 'THADAM-RPT-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') || '-' || lpad(%s::text, 6, '0'), %s, %s, %s, %s, %s) "
        "RETURNING ref_no, officers_only", (rid, rid, revision_id, language, json.dumps(options), user.id, batch_id)).fetchone()
    conn.execute("INSERT INTO app.work_item (stage, subject_type, subject_id, max_attempts) VALUES ('report', 'report', %s, %s)", (rid, MAX_TRIES))
    record_event(conn, action="report.requested", entity_type="report", entity_id=rid, actor_id=user.id,
                 payload={"ref_no": ref, "revision_id": revision_id, "language": language, "officers_only": officers_only, **options})
    if user.role in ("analyst", "reviewer"):
        record_event(conn, action="suspect.view", entity_type="complaint_revision", entity_id=revision_id, actor_id=user.id,
                     payload={"report": ref})
    if options["include_narrative"]:
        _text_opened(conn, revision_id, user.id, ref, cleared=cleared, empty=empty)
        if conn.execute("SELECT 1 FROM app.reading_request WHERE complaint_revision_id = %s LIMIT 1", (revision_id,)).fetchone():
            record_event(conn, action="reading.view", entity_type="complaint_revision", entity_id=revision_id, actor_id=user.id,
                         payload={"report": ref})
    return rid


def create_batch(conn: psycopg.Connection, user, where: dict, expected: int, language: str, options: dict) -> tuple[int, bool]:
    """A separate report for every complaint the list's filters hold. (batch id, True when it is new). The caller commits.
    `expected` is the number the officer saw: when the list has changed since, nothing is opened and the officer is asked again."""
    _ask(conn, user, options)
    revisions = worklist.chosen(conn, **where, most=MAX_BATCH + 1)
    if not revisions:
        raise Refused(409, "nothing_to_report")
    if len(revisions) > MAX_BATCH:
        raise Refused(413, "too_many_reports")
    kept = json.dumps({"language": language, **options})
    same = conn.execute(
        "SELECT b.id FROM app.report_batch b WHERE b.created_by = %s AND b.options = %s::jsonb AND "
        "(b.state = 'running' OR b.state = 'done' AND b.created_at > now() - make_interval(secs => %s)) AND "
        "(SELECT array_agg(r.revision_id ORDER BY r.id) FROM app.report r WHERE r.report_batch_id = b.id) = %s::bigint[] "
        "ORDER BY b.id DESC LIMIT 1", (user.id, kept, SAME_SECONDS, revisions)).fetchone()
    if same:
        return same[0], False
    if conn.execute("SELECT 1 FROM app.report_batch WHERE created_by = %s AND state = 'running'", (user.id,)).fetchone():
        raise Refused(409, "batch_running")
    if len(revisions) != expected:
        raise Refused(409, "list_changed")
    bid = conn.execute("SELECT nextval('app.report_batch_id_seq')").fetchone()[0]
    # no RETURNING: outside Lab mode a batch can be seen only once it has a report
    conn.execute(
        "INSERT INTO app.report_batch (id, ref_no, options, total, is_synthetic, created_by) OVERRIDING SYSTEM VALUE VALUES "
        "(%s, 'THADAM-RPB-' || to_char(now() AT TIME ZONE 'UTC', 'YYYY') || '-' || lpad(%s::text, 6, '0'), %s, %s, "
        "(SELECT bool_or(c.is_synthetic) FROM app.complaint_revision v JOIN app.complaint c ON c.id = v.complaint_id WHERE v.id = ANY (%s)), %s)",
        (bid, bid, kept, len(revisions), revisions, user.id))
    ids = [_one(conn, user, rev, language, options, bid) for rev in revisions]
    ref = conn.execute("SELECT ref_no FROM app.report_batch WHERE id = %s", (bid,)).fetchone()[0]
    record_event(conn, action="report_batch.requested", entity_type="report_batch", entity_id=bid, actor_id=user.id,
                 payload={"ref_no": ref, "total": len(ids), "report_ids": ids, "language": language, **options})
    return bid, True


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


def _stop(conn: psycopg.Connection, where: str, value: int, user_id) -> list[int]:
    """Cancels the open reports `where` picks and takes them out of the waiting line."""
    rows = conn.execute(f"UPDATE app.report SET state = 'cancelled', finished_at = now() WHERE {where} = %s AND state = ANY (%s) "
                        "RETURNING id, ref_no", (value, list(OPEN))).fetchall()
    for rid, ref in sorted(rows):
        _out_of_line(conn, rid, "done")
        record_event(conn, action="report.cancelled", entity_type="report", entity_id=rid, actor_id=user_id, payload={"ref_no": ref})
    return [r[0] for r in rows]


def cancel(conn: psycopg.Connection, report_id: int, user_id) -> None:
    row = conn.execute("SELECT created_by, report_batch_id FROM app.report WHERE id = %s", (report_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    if row[0] != user_id:
        raise Refused(403, "not_your_report")
    if not _stop(conn, "id", report_id, user_id):
        raise Refused(409, "already_finished")
    _settle(conn, row[1])


def cancel_batch(conn: psycopg.Connection, batch_id: int, user_id) -> None:
    """Finished reports stay; every other one becomes cancelled, also the one being made right now."""
    row = conn.execute("SELECT created_by FROM app.report_batch WHERE id = %s", (batch_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    if row[0] != user_id:
        raise Refused(403, "not_your_report")
    if not _stop(conn, "report_batch_id", batch_id, user_id):
        raise Refused(409, "already_finished")
    _settle(conn, batch_id, "cancelled", user_id)


# ------------------------------------------------------------------ the waiting line and the batch count

def _out_of_line(conn, report_id: int, state: str) -> None:
    conn.execute("UPDATE app.work_item SET state = %s, lease_owner = NULL, lease_until = NULL, updated_at = now() WHERE stage = 'report' AND "
                 "subject_type = 'report' AND subject_id = %s", (state, report_id))


def _ended(conn, report_id: int, state: str) -> None:
    _out_of_line(conn, report_id, state)
    _settle(conn, conn.execute("SELECT report_batch_id FROM app.report WHERE id = %s", (report_id,)).fetchone()[0])


def _counts(conn, batch_id: int) -> dict:
    n = dict(conn.execute("SELECT state, count(*) FROM app.report WHERE report_batch_id = %s GROUP BY 1", (batch_id,)).fetchall())
    return {k: n.get(k, 0) for k in ("ready", "failed", "cancelled")} | {"open": sum(n.get(k, 0) for k in OPEN)}


def _settle(conn, batch_id: int | None, state: str = "done", user_id=None) -> None:
    """The state of a batch is worked out from its reports. The row lock comes first: when two reports end in the same moment, the second
    one counts after the first is stored, so the last one always closes the batch."""
    if batch_id is None:
        return
    row = conn.execute("SELECT ref_no FROM app.report_batch WHERE id = %s AND state = 'running' FOR UPDATE", (batch_id,)).fetchone()
    if row is None:
        return
    n = _counts(conn, batch_id)
    if n.pop("open"):
        return
    conn.execute("UPDATE app.report_batch SET state = %s, finished_at = now() WHERE id = %s", (state, batch_id))
    ids = [r[0] for r in conn.execute("SELECT id FROM app.report WHERE report_batch_id = %s ORDER BY id", (batch_id,)).fetchall()]
    record_event(conn, action="report_batch.cancelled" if state == "cancelled" else "report_batch.completed", entity_type="report_batch",
                 entity_id=batch_id, actor_id=user_id, payload={"ref_no": row[0], **n, "report_ids": ids})


def reap(settings) -> dict:
    """Called by the lease reaper (app/intake.py): a report whose worker went silent waits again, or is given up after its last try."""
    counts = {"again": 0, "failed": 0}
    with connect(settings, "thadam-reaper") as conn:
        lost = conn.execute(
            "SELECT r.id, w.attempts >= w.max_attempts FROM app.work_item w JOIN app.report r ON r.id = w.subject_id WHERE w.stage = 'report' "
            "AND w.subject_type = 'report' AND w.state = 'leased' AND w.lease_until < now() ORDER BY r.id FOR UPDATE OF r, w SKIP LOCKED").fetchall()
        for rid, last in lost:
            if last:
                counts["failed"] += _fail(conn, rid, "stopped", work="dead")
                continue
            conn.execute("UPDATE app.report SET state = 'queued' WHERE id = %s AND state = ANY (%s)", (rid, list(OPEN)))
            _out_of_line(conn, rid, "queued")
            counts["again"] += 1
        conn.commit()
    if lost:
        dispatch(settings)
    return counts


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
    return f"THADAM-Report-{re.sub(r'[^A-Za-z0-9._-]', '_', ack_no)[:80]}-{finished_at.astimezone(IST):%Y%m%d-%H%M}.pdf"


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


# ------------------------------------------------------------------ a batch: reading and the ZIP

def _batch(conn, r, user) -> dict:
    n = _counts(conn, r[0])
    failures = [{"ack_no": a, "error": e} for a, e in conn.execute(
        "SELECT c.ncrp_ack_no, r.error_code FROM app.report r JOIN app.complaint c ON c.id = r.complaint_id WHERE r.report_batch_id = %s AND "
        "r.state = 'failed' ORDER BY r.id", (r[0],)).fetchall()] if n["failed"] else []
    return {"id": r[0], "ref_no": r[1], "state": r[2], "total": r[3], "options": r[4], "officers_only": r[5], "is_synthetic": r[6],
            "created_at": r[7], "finished_at": r[8], "created_by": r[9], "mine": r[10] == user.id, "ready": n["ready"],
            "failed": n["failed"], "cancelled": n["cancelled"], "failures": failures,
            "can_download": r[2] != "running" and n["ready"] > 0 and may_open(r[5], user.role)}


def batches(conn: psycopg.Connection, user, *, batch_id: int | None = None, mine: bool = False, limit: int = 20) -> list[dict]:
    """Newest first."""
    rows = conn.execute(
        "SELECT b.id, b.ref_no, b.state, b.total, b.options, b.officers_only, b.is_synthetic, b.created_at, b.finished_at, u.username, b.created_by "
        "FROM app.report_batch b JOIN app.app_user u ON u.id = b.created_by WHERE (%s::bigint IS NULL OR b.id = %s) AND "
        "(NOT %s OR b.created_by = %s) ORDER BY b.id DESC LIMIT %s", (batch_id, batch_id, mine, user.id, limit)).fetchall()
    return [_batch(conn, r, user) for r in rows]


INDEX = ("Complaint ID", "Report reference", "Status", "SHA-256", "Time (IST)", "Language", "Failure reason")
STATUS = {"ready": "Ready", "failed": "Failed", "cancelled": "Cancelled", "damaged": "Damaged"}
LANGUAGES = {"en": "English", "ta": "Tamil"}
REASONS = {"convert_timeout": "Making the PDF took longer than 60 seconds, so it was stopped.", "convert_failed": "The PDF could not be made.",
           "build_failed": "The data for the report could not be collected.", "stopped": "The work stopped twice before the report was finished.",
           "data_damaged": "The stored data of this report was damaged.", "complaint_not_found": "This complaint could not be shown.",
           "damaged": "The stored file did not pass its check, so it is not in this ZIP."}


def index_row(r: dict) -> list[str]:
    at = r["finished_at"] or r["created_at"]
    bad = r["error"] or ("damaged" if r["state"] == "damaged" else None)
    return [safe_cell(x) for x in (
        r["ack_no"], r["ref_no"], STATUS[r["state"]], r["pdf_sha256"], f"{at.astimezone(IST):%Y-%m-%d %H:%M:%S}" if at else "",
        LANGUAGES[r["language"]], REASONS.get(bad, "The report could not be made.") if bad else "")]


def index_csv(rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(INDEX)
    w.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")            # the mark at the start lets Excel read it as UTF-8


def free_name(name: str, used: set[str]) -> str:
    """`name`, or name-2, name-3 ... when it is taken; upper and lower case count as the same, as on Windows."""
    stem, dot, ext = name.rpartition(".")
    n, i = name, 1
    while n.lower() in used:
        i += 1
        n = f"{stem}-{i}{dot}{ext}"
    used.add(n.lower())
    return n


class _Pipe:
    """What zipfile writes, handed on in pieces; nothing is kept."""

    def __init__(self):
        self.parts: list[bytes] = []

    def write(self, data) -> int:
        self.parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        out, self.parts = b"".join(self.parts), []
        return out


def open_zip(conn: psycopg.Connection, settings, batch_id: int, user) -> tuple[Iterator[bytes], str]:
    """The ZIP of a finished batch, in pieces, and its file name. The caller commits before anything is sent."""
    b = next(iter(batches(conn, user, batch_id=batch_id)), None)
    if b is None:
        raise Refused(404, "not_found")
    if not may_open(b["officers_only"], user.role):
        raise Refused(403, "officers_only")
    if b["state"] == "running":
        raise Refused(409, "batch_running")
    if not b["ready"]:
        raise Refused(409, "no_report_ready")
    reports = [_view(r, user) for r in conn.execute(VIEW + "WHERE r.report_batch_id = %s ORDER BY r.id", (batch_id,)).fetchall()]
    record_event(conn, action="report_batch.downloaded", entity_type="report_batch", entity_id=batch_id, actor_id=user.id,
                 payload={"ref_no": b["ref_no"], "ready": b["ready"], "total": b["total"],
                          "report_ids": [r["id"] for r in reports if r["state"] == "ready"]})
    return _zip(settings, reports, user), f"THADAM-Reports-{b['ref_no'].removeprefix('THADAM-')}-{b['finished_at'].astimezone(IST):%Y%m%d-%H%M}.zip"


def _zip(settings, reports: list[dict], user) -> Iterator[bytes]:
    """One PDF in memory at a time. Every PDF is checked and its download recorded before it is sent. INDEX.csv comes last, so that it can
    also name a stored file that turned out damaged."""
    pipe, rows, used = _Pipe(), [], {"index.csv"}
    with connect(settings, "thadam-api") as conn:
        scope(conn, settings)
        with zipfile.ZipFile(pipe, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            for r in reports:
                if r["state"] == "ready":
                    try:
                        data, name = open_pdf(conn, settings, r["id"], user)
                        conn.commit()
                    except Refused as exc:
                        conn.rollback()
                        log.warning("report %s: left out of the ZIP (%s)", r["id"], exc.code)
                        r = {**r, "state": "damaged", "pdf_sha256": None}
                    else:
                        z.writestr(zipfile.ZipInfo(free_name(name, used), r["finished_at"].astimezone(IST).timetuple()[:6]), data,
                                   zipfile.ZIP_DEFLATED, 1)
                        yield pipe.take()
                rows.append(index_row(r))
            z.writestr("INDEX.csv", index_csv(rows))
        yield pipe.take()


# ------------------------------------------------------------------ the worker: collect the data

def _fail(conn, report_id: int, why: str, states: tuple = OPEN, work: str = "failed") -> bool:
    """Marks an open report as failed, with a code only: an error text could hold complaint data. Commits."""
    row = conn.execute("UPDATE app.report SET state = 'failed', error_code = %s, finished_at = now() WHERE id = %s "
                       "AND state = ANY (%s) RETURNING ref_no", (why, report_id, list(states))).fetchone()
    if row:
        record_event(conn, action="report.failed", entity_type="report", entity_id=report_id, payload={"ref_no": row[0], "why": why})
        _ended(conn, report_id, work)
    conn.commit()
    return row is not None


def send_render(settings, report_id: int, key: str) -> None:
    from app.worker import report_render

    report_render.apply_async(args=[settings.postgres_db, report_id, key], argsrepr=f"(report {report_id}, key hidden)", retry=False)


def tick(settings, send=None) -> dict:
    send = send or (lambda rid, key: send_render(settings, rid, key))
    counts = {"sent": 0, "failed": 0}
    with connect(settings, "thadam-report") as conn:
        scope(conn, settings)
        while row := _next(conn, settings):
            counts["sent" if _collect(conn, settings, row, send) else "failed"] += 1
    return counts


def _next(conn, settings):
    """Leases the next waiting report, unless as many as allowed are being made. A single report goes before a batch: somebody waits for
    it at the screen."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('report:line'))")            # two ticks may not both see the last free place
    busy = conn.execute("SELECT count(*) FROM app.work_item WHERE stage = 'report' AND state = 'leased'").fetchone()[0]
    row = conn.execute(
        "SELECT r.id, w.id, r.revision_id, r.language, r.options, r.officers_only FROM app.work_item w JOIN app.report r ON r.id = w.subject_id "
        "WHERE w.stage = 'report' AND w.subject_type = 'report' AND w.state = 'queued' AND r.state = 'queued' "
        "ORDER BY r.report_batch_id IS NOT NULL, r.id LIMIT 1 FOR UPDATE OF r, w SKIP LOCKED").fetchone() if busy < settings.report_processes else None
    if row:
        conn.execute("UPDATE app.work_item SET state = 'leased', attempts = attempts + 1, lease_owner = 'report', updated_at = now(), "
                     "lease_until = now() + make_interval(secs => %s) WHERE id = %s", (BUILD_SECONDS, row[1]))
        conn.execute("UPDATE app.report SET state = 'building' WHERE id = %s", (row[0],))
    conn.commit()
    return row and (row[0], *row[2:])


def _lease(conn, report_id: int, seconds: int) -> None:
    conn.execute("UPDATE app.work_item SET lease_until = now() + make_interval(secs => %s), updated_at = now() WHERE stage = 'report' AND "
                 "subject_type = 'report' AND subject_id = %s AND state = 'leased'", (seconds, report_id))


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
            "UPDATE app.report SET state = 'rendering', key_enc = %s, model_blob = %s, data_fingerprint = %s, warnings = %s "
            "WHERE id = %s AND state = 'building' RETURNING id",
            (pii.encrypt_narrative(settings, key.decode()), bytes.fromhex(ref.sha256), bytes.fromhex(reportmodel.fingerprint(model)),
             ["integrity_failed"] if failed else [], rid)).fetchone()
        if kept is None:                                     # cancelled in the meantime
            conn.rollback()
            return True
        _lease(conn, rid, RENDER_SECONDS)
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
    """ready, failed, or gone (cancelled, already done, or a late first try whose key is no longer in use). Then the next one may start."""
    try:
        return _render(settings, report_id, key, convert or reportdoc.to_pdf)
    finally:
        dispatch(settings)


def _render(settings, report_id: int, key: str, convert) -> str:
    store = _store(settings)

    def read(sha: str) -> bytes:
        try:
            return b"".join(store.read_verified(sha))
        except (BlobMissing, BlobCorrupt):
            return b""                                       # printed as "the picture could not be read"

    with connect(settings, "thadam-report") as conn:
        # one of `report_processes` places, held until this connection closes: never more LibreOffice than allowed, whoever sent the task
        conn.execute("SELECT pg_advisory_lock(hashtext('report:office'), %s)", (report_id % settings.report_processes,))
        conn.commit()
        row = conn.execute("SELECT encode(model_blob, 'hex'), ref_no, language, encode(data_fingerprint, 'hex'), warnings FROM app.report "
                           "WHERE id = %s AND state = 'rendering'", (report_id,)).fetchone()
        if row is None:
            return "gone"
        _lease(conn, report_id, LAYOUT_SECONDS)
        conn.commit()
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
                "finished_at = now() WHERE id = %s AND state = 'rendering' AND model_blob = %s RETURNING id",
                (bytes.fromhex(kept), bytes.fromhex(sha), len(pdf), pages, warnings, report_id, bytes.fromhex(model_sha))).fetchone()
            if done is None:
                conn.rollback()
                return "gone"
            record_event(conn, action="report.generated", entity_type="report", entity_id=report_id,
                         payload={"ref_no": ref_no, "pdf_sha256": sha, "pdf_size": len(pdf), "pages": pages,
                                  "data_fingerprint": fingerprint, "warnings": warnings})
            _ended(conn, report_id, "done")
            conn.commit()
            return "ready"
        except Exception as exc:
            conn.rollback()
            log.warning("report %s: not written (%s)", report_id, exc.__class__.__name__)
            why = "convert_timeout" if isinstance(exc, documents.ConvertTimeout) else "convert_failed"
            return "failed" if _fail(conn, report_id, why, ("rendering",)) else "gone"
