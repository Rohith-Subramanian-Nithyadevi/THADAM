"""Daily NCRP ingest (F05). DATABASE_DESIGN §4.2, §10, §13; DECISIONS C5, C8, C20.

receive()  (api, in the upload request): hash the file; same file -> same batch. Read the header; no
           mapping profile -> batch 'mapping_required', file discarded (the screen sends it again after
           mapping). Otherwise every row becomes a batch_row: complainant name/mobile/e-mail -> keyed HMAC
           (+ mobile mask), narrative -> redacted for that complainant and encrypted, bad rows quarantined
           with a reason. Then a work item is queued and the file is discarded. Nothing of the file is kept.
process_batch()  (worker): under a lease, turn pending rows into complaints and revisions in chunks; each
           chunk and its row states commit together, so a crash loses or repeats nothing.
reap()     (beat, every minute): expired leases go back to the queue, or to 'dead' after max attempts.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import pii
from app.audit import record_event
from app.config import Settings
from app.db import connect
from app.ncrp_file import FileProblem, read_table

log = logging.getLogger("thadam.intake")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))  # NCRP times are taken as Indian Standard Time (C20)
ACK = "Acknowledgement_No"
PII_KIND = {"Complainant_Name": "name", "Complainant_Mobile": "mobile", "Complainant_Email": "email"}
NARRATIVE = "Crime_Additional_Information"
SYNTHETIC_PREFIX = "SYNTHETIC-"
NUMBER_LIKE = re.compile(r"^[+-]?[\d\s().,-]+$")
BAD_ACK = re.compile(r"[\x00-\x1f\x7f]")


class Refused(Exception):
    """The whole file is refused (nothing stored). code is shown to the officer as a plain sentence."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass
class Received:
    batch_id: int
    status: int  # 201 new and queued, 200 same file again, 202 waiting for mapping
    duplicate: bool


# ------------------------------------------------------------------ mapping profiles

def header_signature(headers) -> bytes:
    """SHA-256 of the sorted, trimmed, lower-cased headers (same as migration 0004)."""
    return hashlib.sha256("\n".join(sorted(h.strip().casefold() for h in headers)).encode("utf-8")).digest()


def find_profile(conn: psycopg.Connection, headers: list[str]) -> tuple[int, dict] | None:
    row = conn.execute("SELECT id, columns FROM gov.mapping_profile WHERE header_signature = %s",
                       (header_signature(headers),)).fetchone()
    return (row[0], row[1]) if row else None


def canonical_fields(conn: psycopg.Connection) -> list[tuple]:
    return conn.execute("SELECT code, label, data_type, is_pii, is_placeholder FROM gov.ncrp_canonical_field "
                        "ORDER BY sort").fetchall()


def check_mapping(conn: psycopg.Connection, header: list[str], columns: dict[str, str | None]) -> str | None:
    """Return a problem code, or None if the mapping can be saved."""
    if {k.strip().casefold() for k in columns} != {h.casefold() for h in header} or len(columns) != len(header):
        return "mapping_header_mismatch"
    known = {r[0] for r in canonical_fields(conn)}
    codes = [c for c in columns.values() if c]
    if any(c not in known for c in codes):
        return "mapping_unknown_field"
    if len(codes) != len(set(codes)):
        return "mapping_field_twice"
    if ACK not in codes:
        return "mapping_needs_ack"
    return None


# ------------------------------------------------------------------ receiving a file (api)

def _looks_like_formula(value: str) -> bool:
    if not value:
        return False
    if value[0] in "=@\t\r":
        return True
    return value[0] in "+-" and not NUMBER_LIKE.match(value)


def _prepare(settings: Settings, row_no: int, values: dict[str, str], headers_by_code: dict[str, str]) -> dict:
    """One batch_row record from the canonical values of one row."""
    canonical = json.dumps(values, sort_keys=True, ensure_ascii=False)
    rec = {"row_no": row_no, "row_sha256": pii.row_hmac(settings, canonical), "cells": {}, "ncrp_ack_no": None,
           "name_hmac": None, "mobile_hmac": None, "email_hmac": None, "mobile_mask": None,
           "narrative_enc": None, "redactions": None, "lang": None, "state": "pending", "reason": None}
    ack = values.get(ACK, "").strip()
    reason = None
    if not ack:
        reason = f"{headers_by_code[ACK]} is missing"
    elif BAD_ACK.search(ack) or len(ack) > 64:
        reason = f"{headers_by_code[ACK]} has characters that are not allowed"
    else:
        for code, value in values.items():
            if _looks_like_formula(value):
                reason = f"Cell in column {headers_by_code[code]} starts like a spreadsheet formula"
                break
            if len(value) > settings.max_cell_chars:
                reason = f"Cell in column {headers_by_code[code]} is longer than {settings.max_cell_chars} characters"
                break
    if reason:
        # A quarantined row keeps no cell values at all: they may hold formulas or personal data.
        rec.update(state="quarantined", reason=reason, ncrp_ack_no=ack if ack and not BAD_ACK.search(ack)
                   and len(ack) <= 64 else None)
        return rec
    rec["ncrp_ack_no"] = ack
    rec["name_hmac"] = pii.hmac_value(settings, "name", values.get("Complainant_Name", ""))
    rec["mobile_hmac"] = pii.hmac_value(settings, "mobile", values.get("Complainant_Mobile", ""))
    rec["email_hmac"] = pii.hmac_value(settings, "email", values.get("Complainant_Email", ""))
    rec["mobile_mask"] = pii.mask_mobile(values.get("Complainant_Mobile", ""))
    narrative = values.get(NARRATIVE, "")
    if narrative.strip():
        text, counts = pii.redact(narrative, name=values.get("Complainant_Name", ""),
                                  mobile=values.get("Complainant_Mobile", ""), email=values.get("Complainant_Email", ""))
        rec["narrative_enc"] = pii.encrypt_narrative(settings, text)
        rec["redactions"] = counts
        rec["lang"] = pii.guess_lang(text)
    rec["cells"] = {c: v for c, v in values.items() if c not in PII_KIND and c != NARRATIVE}
    return rec


def _reject(conn: psycopg.Connection, user_id, sha: bytes, size: int, code: str, status: int = 422) -> Refused:
    conn.rollback()
    record_event(conn, action="batch.rejected", entity_type="file", entity_id=sha.hex(), actor_id=user_id,
                 payload={"reason": code, "file_size": size})
    conn.commit()
    return Refused(code, status)


def receive(conn: psycopg.Connection, settings: Settings, user_id, file_name: str, data: bytes) -> Received:
    sha = hashlib.sha256(data).digest()
    existing = conn.execute("SELECT id, state FROM app.batch WHERE file_sha256 = %s", (sha,)).fetchone()
    if existing and existing[1] != "mapping_required":
        return Received(existing[0], 200, True)
    try:
        table = read_table(data, settings)
        header = table.header
        profile = find_profile(conn, header)
        if profile is None:
            if existing:
                return Received(existing[0], 202, False)
            batch_id = conn.execute(
                "INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, state, uploaded_by, "
                "is_synthetic) VALUES (%s, %s, %s, %s, 'mapping_required', %s, false) RETURNING id",
                (file_name, sha, len(data), header, user_id)).fetchone()[0]
            record_event(conn, action="batch.upload", entity_type="batch", entity_id=batch_id, actor_id=user_id,
                         payload={"state": "mapping_required", "file_sha256": sha.hex(), "columns": len(header)})
            conn.commit()
            return Received(batch_id, 202, False)
        profile_id, columns = profile
        by_fold = {k.strip().casefold(): v for k, v in columns.items()}
        code_at = [by_fold.get(h.casefold()) for h in header]
        headers_by_code = {c: h for c, h in zip(code_at, header) if c}
        records, acks = [], []
        for n, values in enumerate(table.rows, start=2):
            if len(records) >= settings.upload_max_rows:
                raise _reject(conn, user_id, sha, len(data), "too_many_rows")
            canonical = {c: (values[i].strip() if i < len(values) else "") for i, c in enumerate(code_at) if c}
            acks.append(canonical.get(ACK, "").strip())
            records.append(_prepare(settings, n, canonical, headers_by_code))
    except FileProblem as problem:
        raise _reject(conn, user_id, sha, len(data), problem.code) from None
    if not records:
        raise _reject(conn, user_id, sha, len(data), "no_rows")
    named = [a for a in acks if a]
    is_synthetic = bool(named) and all(a.startswith(SYNTHETIC_PREFIX) for a in named)
    if not is_synthetic and not settings.real_data_allowed:
        # Real-data gate (CLAUDE.md): refuse the whole file; nothing of it is stored.
        raise _reject(conn, user_id, sha, len(data), "not_synthetic")

    if existing:
        batch_id = existing[0]
        conn.execute("UPDATE app.batch SET mapping_profile_id = %s, state = 'queued', row_count = %s, "
                     "is_synthetic = %s, file_name = %s WHERE id = %s",
                     (profile_id, len(records), is_synthetic, file_name, batch_id))
    else:
        batch_id = conn.execute(
            "INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, mapping_profile_id, state, "
            "row_count, uploaded_by, is_synthetic) VALUES (%s, %s, %s, %s, %s, 'queued', %s, %s, %s) RETURNING id",
            (file_name, sha, len(data), header, profile_id, len(records), user_id, is_synthetic)).fetchone()[0]
    with conn.cursor().copy(
            "COPY app.batch_row (batch_id, row_no, row_sha256, cells, ncrp_ack_no, complainant_name_hmac, "
            "complainant_mobile_hmac, complainant_email_hmac, complainant_mobile_mask, narrative_enc, "
            "narrative_redactions, narrative_lang, state, quarantine_reason) FROM STDIN") as copy:
        for r in records:
            copy.write_row((batch_id, r["row_no"], r["row_sha256"], Jsonb(r["cells"]), r["ncrp_ack_no"],
                            r["name_hmac"], r["mobile_hmac"], r["email_hmac"], r["mobile_mask"], r["narrative_enc"],
                            Jsonb(r["redactions"]) if r["redactions"] is not None else None, r["lang"],
                            r["state"], r["reason"]))
    conn.execute("INSERT INTO app.work_item (stage, subject_type, subject_id) VALUES ('ingest', 'batch', %s) "
                 "ON CONFLICT DO NOTHING", (batch_id,))
    record_event(conn, action="batch.upload", entity_type="batch", entity_id=batch_id, actor_id=user_id,
                 payload={"state": "queued", "file_sha256": sha.hex(), "rows": len(records),
                          "quarantined_at_upload": sum(r["state"] == "quarantined" for r in records),
                          "mapping_profile_id": profile_id, "synthetic": is_synthetic})
    conn.commit()
    dispatch(settings, batch_id)
    return Received(batch_id, 201, False)


def dispatch(settings: Settings, batch_id: int) -> None:
    """Send the ingest task. If the queue is down, the work item stays queued and reap() sends it later."""
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.ingest_batch", args=[batch_id, settings.postgres_db])
    except Exception as exc:  # pragma: no cover - depends on Redis being down
        log.warning("could not queue batch %s now (%s); the reaper will retry", batch_id, exc.__class__.__name__)


# ------------------------------------------------------------------ processing (worker)

DATETIME_FORMATS = ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",
                    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")


def parse_datetime(raw: str) -> dt.datetime | None:
    raw = (raw or "").strip()
    for fmt in DATETIME_FORMATS:
        try:
            return dt.datetime.strptime(raw, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def parse_amount(raw: str) -> Decimal | None:
    cleaned = re.sub(r"(?i)rs\.?|inr|₹|,|\s", "", raw or "")
    try:
        value = Decimal(cleaned).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return value if abs(value) < Decimal("1e12") else None


def after_chunk_commit(settings: Settings, batch_id: int) -> None:
    """Called after each committed chunk. Does nothing; tests replace it to stop a worker mid-batch."""


REVISION_COLUMNS = {
    "Category": "category", "Sub_Category": "sub_category", "State": "state_name", "District": "district",
    "Police_Station": "police_station", "Suspect_Name": "suspect_name", "Suspect_Mobile": "suspect_mobile",
    "Suspect_Email": "suspect_email", "Suspect_Website_URL": "suspect_website_url",
    "Suspect_Social_Handle": "suspect_social_handle", "Suspect_Bank_Account": "suspect_bank_account",
    "Suspect_IFSC": "suspect_ifsc", "Suspect_UPI_ID": "suspect_upi_id", "Suspect_Wallet_ID": "suspect_wallet_id",
    "Transaction_ID": "transaction_id", "Transaction_Date": "transaction_date_raw",
    "Fraud_Amount": "fraud_amount_raw", "Current_NCRP_Status": "ncrp_status",
}


def _process_row(conn: psycopg.Connection, batch_id: int, is_synthetic: bool, r: dict) -> int:
    cells = r["cells"]
    complaint_id = conn.execute(
        "INSERT INTO app.complaint (ncrp_ack_no, first_batch_id, is_synthetic) VALUES (%s, %s, %s) "
        "ON CONFLICT (ncrp_ack_no) DO UPDATE SET ncrp_ack_no = EXCLUDED.ncrp_ack_no RETURNING id",
        (r["ncrp_ack_no"], batch_id, is_synthetic)).fetchone()[0]
    values = {col: (cells.get(code) or None) for code, col in REVISION_COLUMNS.items()}
    values.update(
        complaint_id=complaint_id, batch_row_id=r["id"], row_sha256=r["row_sha256"],
        complaint_datetime=parse_datetime(cells.get("Complaint_Date_Time", "")),
        incident_datetime=parse_datetime(cells.get("Incident_Date_Time", "")),
        complainant_name_hmac=r["complainant_name_hmac"], complainant_mobile_hmac=r["complainant_mobile_hmac"],
        complainant_email_hmac=r["complainant_email_hmac"], complainant_mobile_mask=r["complainant_mobile_mask"],
        fraud_amount=parse_amount(cells.get("Fraud_Amount", "")), narrative_enc=r["narrative_enc"],
        narrative_redactions=Jsonb(r["narrative_redactions"]) if r["narrative_redactions"] is not None else None,
        narrative_lang=r["narrative_lang"])
    cols = list(values)
    rev = conn.execute(
        f"INSERT INTO app.complaint_revision ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
        "ON CONFLICT (complaint_id, row_sha256) DO NOTHING RETURNING id", [values[c] for c in cols]).fetchone()
    if rev:
        rev_id = rev[0]
        conn.execute("UPDATE app.complaint SET latest_revision_id = %s WHERE id = %s", (rev_id, complaint_id))
    else:  # same content already stored (same row in another file): point at it
        rev_id = conn.execute("SELECT id FROM app.complaint_revision WHERE complaint_id = %s AND row_sha256 = %s",
                              (complaint_id, r["row_sha256"])).fetchone()[0]
    return rev_id


def _lease(conn: psycopg.Connection, settings: Settings, batch_id: int, worker_id: str):
    return conn.execute(
        "UPDATE app.work_item SET state = 'leased', lease_owner = %s, lease_until = now() + make_interval(secs => %s), "
        "attempts = attempts + 1, updated_at = now() "
        "WHERE stage = 'ingest' AND subject_type = 'batch' AND subject_id = %s AND attempts < max_attempts "
        "AND (state = 'queued' OR (state = 'leased' AND lease_until < now())) RETURNING id",
        (worker_id[:100], settings.lease_seconds, batch_id)).fetchone()


def process_batch(settings: Settings, batch_id: int, worker_id: str) -> str:
    """Returns 'done', 'busy' (another worker holds the lease) or 'nothing' (no open work for this batch)."""
    with connect(settings, "thadam-worker") as conn:
        item = _lease(conn, settings, batch_id, worker_id)
        conn.commit()
        if item is None:
            state = conn.execute("SELECT state FROM app.work_item WHERE stage = 'ingest' AND subject_type = 'batch' "
                                 "AND subject_id = %s", (batch_id,)).fetchone()
            return "busy" if state and state[0] == "leased" else ("done" if state and state[0] == "done" else "nothing")
        item_id = item[0]
        try:
            is_synthetic = conn.execute("UPDATE app.batch SET state = 'processing' WHERE id = %s RETURNING is_synthetic",
                                        (batch_id,)).fetchone()[0]
            conn.commit()
            while True:
                cur = conn.cursor(row_factory=dict_row)
                rows = cur.execute(
                    "SELECT id, row_sha256, cells, ncrp_ack_no, complainant_name_hmac, complainant_mobile_hmac, "
                    "complainant_email_hmac, complainant_mobile_mask, narrative_enc, narrative_redactions, "
                    "narrative_lang FROM app.batch_row WHERE batch_id = %s AND state = 'pending' "
                    "ORDER BY row_no LIMIT %s FOR UPDATE SKIP LOCKED", (batch_id, settings.ingest_chunk_rows)).fetchall()
                if not rows:
                    break
                for r in rows:
                    try:
                        with conn.transaction():  # savepoint: one bad row does not stop the chunk
                            rev_id = _process_row(conn, batch_id, is_synthetic, r)
                            conn.execute("UPDATE app.batch_row SET state = 'done', complaint_revision_id = %s, "
                                         "narrative_enc = NULL WHERE id = %s", (rev_id, r["id"]))
                    except psycopg.DatabaseError as exc:
                        conn.execute("UPDATE app.batch_row SET state = 'error', error = %s, narrative_enc = NULL "
                                     "WHERE id = %s", (f"Database refused the row ({exc.__class__.__name__})", r["id"]))
                conn.execute("UPDATE app.work_item SET lease_until = now() + make_interval(secs => %s), "
                             "updated_at = now() WHERE id = %s", (settings.lease_seconds, item_id))
                conn.commit()
                after_chunk_commit(settings, batch_id)
            counts = conn.execute(
                "SELECT count(*) FILTER (WHERE state = 'done'), count(*) FILTER (WHERE state = 'quarantined'), "
                "count(*) FILTER (WHERE state = 'error') FROM app.batch_row WHERE batch_id = %s", (batch_id,)).fetchone()
            ok, quarantined, errors = counts
            final = "completed" if quarantined + errors == 0 else "completed_with_errors"
            conn.execute("UPDATE app.batch SET state = %s, ok_count = %s, quarantined_count = %s, error_count = %s, "
                         "completed_at = now() WHERE id = %s", (final, ok, quarantined, errors, batch_id))
            conn.execute("UPDATE app.work_item SET state = 'done', lease_owner = NULL, lease_until = NULL, "
                         "last_error = NULL, updated_at = now() WHERE id = %s", (item_id,))
            if ok:  # F06: the saved complaints go on to indicator extraction
                conn.execute("INSERT INTO app.work_item (stage, subject_type, subject_id) VALUES ('extract', 'batch', %s) "
                             "ON CONFLICT (stage, subject_type, subject_id) DO NOTHING", (batch_id,))
            record_event(conn, action="batch.processed", entity_type="batch", entity_id=batch_id,
                         payload={"ok": ok, "quarantined": quarantined, "errors": errors, "state": final})
            conn.commit()
            if ok:
                from app import extract

                extract.dispatch(settings, batch_id)
            return "done"
        except BaseException as exc:
            conn.rollback()
            # Keep the lease: the reaper re-queues the batch when it expires. Error text has no row values.
            conn.execute("UPDATE app.work_item SET last_error = %s, updated_at = now() WHERE id = %s",
                         (f"{exc.__class__.__name__}: {str(exc)[:200]}"[:300], item_id))
            conn.commit()
            raise


def reap(settings: Settings) -> list[int]:
    """Re-queue ingest, extraction and role-labelling work whose lease ran out (or that was never picked up);
    give up after max_attempts. A dead ingest fails the batch; a dead extraction or labelling does not (its
    complaints are saved)."""
    from app import extract, roles

    stages = ("ingest", "extract", "llm_label")

    with connect(settings, "thadam-reaper") as conn:
        dead = conn.execute(
            "UPDATE app.work_item SET state = 'dead', lease_owner = NULL, updated_at = now(), "
            "last_error = left('Stopped after ' || attempts || ' attempts: ' || coalesce(last_error, 'no error text'), 300) "
            "WHERE stage = ANY(%s) AND state = 'leased' AND lease_until < now() "
            "AND attempts >= max_attempts RETURNING stage, subject_id", (list(stages),)).fetchall()
        for stage, batch_id in dead:
            if stage == "ingest":
                conn.execute("UPDATE app.batch SET state = 'failed', completed_at = now() WHERE id = %s", (batch_id,))
                record_event(conn, action="batch.failed", entity_type="batch", entity_id=batch_id,
                             payload={"reason": "max_attempts"})
            else:
                record_event(conn, action="extract.failed" if stage == "extract" else "roles.failed",
                             entity_type="batch", entity_id=batch_id, payload={"reason": "max_attempts"})
        again = conn.execute(
            "UPDATE app.work_item SET state = 'queued', lease_owner = NULL, lease_until = NULL, updated_at = now() "
            "WHERE stage = ANY(%s) AND ((state = 'leased' AND lease_until < now()) "
            "OR (state = 'queued' AND updated_at < now() - make_interval(secs => %s))) RETURNING stage, subject_id",
            (list(stages), settings.requeue_after_seconds)).fetchall()
        conn.commit()
    for stage, batch_id in again:
        {"ingest": dispatch, "extract": extract.dispatch, "llm_label": roles.dispatch}[stage](settings, batch_id)
    return [batch_id for _, batch_id in again]
