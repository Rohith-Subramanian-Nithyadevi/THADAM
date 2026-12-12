"""Intake API (F05): upload a daily NCRP file, map new column layouts, follow batches, read narratives.

Upload: the file is sent as the raw request body (Content-Type application/octet-stream) with its name in
the X-File-Name header, so no multipart package is needed. Analyst and Reviewer only. The file is never
stored. Narratives: Analyst and Reviewer only; every view writes an audit event before the text is sent.
"""

import os
import re
from urllib.parse import unquote
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import intake, pii
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["intake"])
officers = require_role("analyst", "reviewer")
PLACEHOLDER = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA"
NARRATIVE_WARNING = ("The complainant's own name, mobile number and e-mail were replaced. The text may still "
                     "contain other people's personal data. Do not copy it outside THADAM.")

BATCH_SQL = ("SELECT b.id, b.file_name, encode(b.file_sha256, 'hex'), b.file_size, b.header_list, "
             "b.mapping_profile_id, b.state::text, b.row_count, b.ok_count, b.quarantined_count, b.error_count, "
             "b.uploaded_at, b.completed_at, b.is_synthetic, u.display_name, w.last_error, w.attempts, "
             # Progress while open; the partial index batch_row_pending keeps this count cheap.
             "CASE WHEN b.state IN ('queued', 'processing') THEN (SELECT count(*) FROM app.batch_row r "
             "WHERE r.batch_id = b.id AND r.state = 'pending') END "
             "FROM app.batch b JOIN app.app_user u ON u.id = b.uploaded_by "
             "LEFT JOIN app.work_item w ON w.stage = 'ingest' AND w.subject_type = 'batch' AND w.subject_id = b.id ")
BATCH_KEYS = ("id", "file_name", "file_sha256", "file_size", "header_list", "mapping_profile_id", "state",
              "row_count", "ok_count", "quarantined_count", "error_count", "uploaded_at", "completed_at",
              "is_synthetic", "uploaded_by", "last_error", "attempts", "pending_count")


def _batch(conn: psycopg.Connection, batch_id: int) -> dict | None:
    row = conn.execute(BATCH_SQL + "WHERE b.id = %s", (batch_id,)).fetchone()
    if row is None:
        return None
    out = dict(zip(BATCH_KEYS, row))
    for k in ("uploaded_at", "completed_at"):
        out[k] = out[k].isoformat() if out[k] else None
    # A layout saved after upload (the file has not been sent again yet): the screen then asks for the file,
    # not for a second matching.
    out["layout_known"] = out["state"] == "mapping_required" and intake.find_profile(conn, out["header_list"]) is not None
    return out


def _clean_name(raw: str) -> str:
    # The screen sends the name percent-encoded (a header cannot carry Tamil letters); a plain name decodes to itself
    # unless it contains "%xx", which only changes how the name is displayed.
    name = os.path.basename(unquote(raw, errors="replace").replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if not name:
        raise HTTPException(status_code=422, detail="file_name_missing")
    return name[:200]


@router.post("/batches")
async def upload_batch(
    request: Request,
    x_file_name: str = Header(min_length=1, max_length=400),
    user: CurrentUser = Depends(officers),
    conn: psycopg.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JSONResponse:
    name = _clean_name(x_file_name)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.upload_max_bytes:
        raise HTTPException(status_code=413, detail="file_too_large")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > settings.upload_max_bytes:
            raise HTTPException(status_code=413, detail="file_too_large")
        chunks.append(chunk)
    data = b"".join(chunks)
    try:
        got = intake.receive(conn, settings, user.id, name, data)
    except intake.Refused as refused:
        raise HTTPException(status_code=refused.status, detail=refused.code) from None
    finally:
        del data, chunks  # the file is not kept anywhere
    return JSONResponse({"batch": _batch(conn, got.batch_id), "duplicate": got.duplicate}, status_code=got.status)


class MappingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    columns: dict[str, str | None] = Field(min_length=1, max_length=200)


@router.post("/batches/{batch_id}/mapping")
def save_mapping(batch_id: int, body: MappingIn, user: CurrentUser = Depends(officers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    row = conn.execute("SELECT state, header_list FROM app.batch WHERE id = %s FOR UPDATE", (batch_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    if row[0] != "mapping_required":
        raise HTTPException(status_code=409, detail="batch_not_waiting_for_mapping")
    header = list(row[1])
    problem = intake.check_mapping(conn, header, body.columns)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    by_fold = {k.strip().casefold(): v for k, v in body.columns.items()}
    columns = {h: by_fold[h.casefold()] for h in header}  # keys exactly as in the file
    try:
        profile_id = conn.execute(
            "INSERT INTO gov.mapping_profile (name, header_signature, columns, is_placeholder, created_by) "
            "VALUES (%s, %s, %s, false, %s) RETURNING id",
            (body.name.strip(), intake.header_signature(header), Jsonb(columns), user.id)
        ).fetchone()[0]
    except psycopg.errors.UniqueViolation as exc:
        conn.rollback()
        detail = "mapping_name_taken" if "name" in str(exc.diag.constraint_name or "") else "mapping_exists"
        raise HTTPException(status_code=409, detail=detail) from None
    record_event(conn, action="mapping.create", entity_type="mapping_profile", entity_id=profile_id, actor_id=user.id,
                 payload={"batch_id": batch_id, "columns": len(columns),
                          "mapped": sum(1 for v in columns.values() if v)})
    conn.commit()
    return {"profile": {"id": profile_id, "name": body.name.strip()}, "next": "send_file_again"}


@router.get("/batches")
def list_batches(limit: int = Query(50, ge=1, le=200), user: CurrentUser = Depends(officers),
                 conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    ids = [r[0] for r in conn.execute("SELECT id FROM app.batch ORDER BY uploaded_at DESC, id DESC LIMIT %s",
                                      (limit,))]
    # The screen shows these as they are set, so a changed setting never leaves a wrong sentence on screen.
    limits = {"max_bytes": settings.upload_max_bytes, "max_rows": settings.upload_max_rows,
              "real_data_allowed": settings.real_data_allowed}
    return {"batches": [_batch(conn, i) for i in ids], "limits": limits}


@router.get("/batches/{batch_id}")
def get_batch(batch_id: int, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    b = _batch(conn, batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail="not_found")
    return b


RowState = Literal["pending", "quarantined", "done", "error"]


@router.get("/batches/{batch_id}/rows")
def batch_rows(batch_id: int, state: RowState | None = None, offset: int = Query(0, ge=0),
               limit: int = Query(100, ge=1, le=500), user: CurrentUser = Depends(officers),
               conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.batch WHERE id = %s", (batch_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    rows = conn.execute(
        "SELECT row_no, state::text, quarantine_reason, error, ncrp_ack_no, complainant_mobile_mask, "
        "complaint_revision_id FROM app.batch_row WHERE batch_id = %s AND (%s::text IS NULL OR state::text = %s) "
        "ORDER BY row_no OFFSET %s LIMIT %s", (batch_id, state, state, offset, limit)).fetchall()
    keys = ("row_no", "state", "quarantine_reason", "error", "ack_no", "complainant_mobile_mask",
            "complaint_revision_id")
    return {"rows": [dict(zip(keys, r)) for r in rows]}


@router.get("/ncrp-fields")
def ncrp_fields(user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    keys = ("code", "label", "data_type", "is_pii", "is_placeholder")
    return {"notice": PLACEHOLDER, "fields": [dict(zip(keys, r)) for r in intake.canonical_fields(conn)]}


@router.get("/revisions/{revision_id}/narrative")
def read_narrative(revision_id: int, response: Response, user: CurrentUser = Depends(officers),
                   conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    row = conn.execute("SELECT narrative_enc, narrative_redactions, narrative_lang, narrative_cleared_at "
                       "FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    enc, redactions, lang, cleared_at = row
    record_event(conn, action="narrative.view", entity_type="complaint_revision", entity_id=revision_id,
                 actor_id=user.id, payload={"cleared": cleared_at is not None, "empty": enc is None})
    conn.commit()
    response.headers["Cache-Control"] = "no-store"
    text = pii.decrypt_narrative(settings, enc) if enc is not None else None
    return {"text": text, "redactions": redactions or {}, "lang": lang,
            "cleared_at": cleared_at.isoformat() if cleared_at else None, "warning": NARRATIVE_WARNING}
