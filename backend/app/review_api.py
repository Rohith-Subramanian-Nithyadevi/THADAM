"""Human verification API (F12, PS (l), ARCHITECTURE §5, DECISIONS C15, C27).

Read records: Analyst, Reviewer, Auditor. Decide (the 8 record actions) and confirm red flags: Analyst and Reviewer.
Approve or return: a Reviewer who made no decision on the record since its last approval (also enforced by a
database trigger). Admin has no access to case data (C19). Evidence files: Analyst and Reviewer upload PNG, JPEG or
PDF (type read from the bytes); the file is stored once in the blob store and can then be named in a decision.
"""

import re
from typing import Literal
from urllib.parse import unquote

import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import review
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.blobstore import BlobStore, sniff
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["human verification"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")
checkers = require_role("reviewer")
everyone = require_role("analyst", "reviewer", "auditor", "admin")
EVIDENCE_TYPES = ("image/png", "image/jpeg", "application/pdf")
SHA = r"^[0-9a-f]{64}$"


def _refused(exc: review.Refused):
    return HTTPException(status_code=exc.status, detail=exc.code)


@router.get("/website-types")
def website_types(user: CurrentUser = Depends(everyone), conn: psycopg.Connection = Depends(get_db)) -> dict:
    rows = conn.execute("SELECT code, label_ps, label_ta, is_official FROM gov.website_type WHERE active "
                        "ORDER BY sort").fetchall()
    return {"website_types": [dict(zip(("code", "label_ps", "label_ta", "official"), r)) for r in rows]}


@router.get("/records/{record_id}")
def read_record(record_id: int, user: CurrentUser = Depends(readers),
                conn: psycopg.Connection = Depends(get_db)) -> JSONResponse:
    rec = review.view(conn, record_id)
    if rec is None:
        raise HTTPException(status_code=404, detail="not_found")
    return JSONResponse(_jsonable({"record": rec}), headers={"Cache-Control": "no-store"})


@router.get("/websites/{indicator_id}/records")
def website_records(indicator_id: int, user: CurrentUser = Depends(readers),
                    conn: psycopg.Connection = Depends(get_db)) -> dict:
    rows = conn.execute("SELECT r.id, c.ncrp_ack_no, app.record_state(r.id)::text FROM app.record r "
                        "JOIN app.complaint c ON c.id = r.complaint_id WHERE r.indicator_id = %s ORDER BY r.id",
                        (indicator_id,)).fetchall()
    return {"records": [{"id": r[0], "ncrp_ack_no": r[1], "state": r[2]} for r in rows]}


FRAUD_NOTE = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA. The owner's list (13 Dec 2026), based on NCRP category names."


@router.get("/fraud-types")
def fraud_types(user: CurrentUser = Depends(everyone), conn: psycopg.Connection = Depends(get_db)) -> dict:
    cats = conn.execute("SELECT code, label, label_ta FROM gov.fraud_category ORDER BY sort").fetchall()
    types = conn.execute("SELECT code, category_code, label, label_ta, is_placeholder FROM gov.fraud_type "
                         "WHERE active ORDER BY sort").fetchall()
    return {"note": FRAUD_NOTE,
            "categories": [dict(zip(("code", "label", "label_ta"), c)) for c in cats],
            "fraud_types": [dict(zip(("code", "category", "label", "label_ta", "placeholder"), t))
                            for t in types]}


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal[review.ACTIONS]  # type: ignore[valid-type]
    website_type: str | None = Field(default=None, max_length=40)
    fraud_type: str | None = Field(default=None, max_length=40)
    remarks: str | None = Field(default=None, min_length=1, max_length=2000)
    evidence: list[str] = Field(default_factory=list, max_length=20)


@router.post("/records/{record_id}/decisions", status_code=201)
def decide(record_id: int, body: DecisionIn, user: CurrentUser = Depends(officers),
           conn: psycopg.Connection = Depends(get_db)) -> dict:
    if any(not re.match(SHA, e) for e in body.evidence):
        raise HTTPException(status_code=422, detail="evidence_not_a_sha256")
    try:
        did, state = review.decide(conn, record_id, user.id, body.action, body.website_type, body.remarks,
                                   body.evidence, body.fraud_type)
    except review.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"decision_id": did, "record_id": record_id, "state": state}


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "returned"]
    remark: str | None = Field(default=None, min_length=1, max_length=2000)


@router.post("/records/{record_id}/approval", status_code=201)
def approve(record_id: int, body: ApprovalIn, user: CurrentUser = Depends(checkers),
            conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        aid = review.approve(conn, record_id, user.id, body.decision, body.remark)
    except review.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"approval_id": aid, "record_id": record_id, "decision": body.decision}


class FlagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["confirmed", "rejected"]
    remark: str | None = Field(default=None, min_length=1, max_length=2000)


@router.post("/flags/{flag_id}/confirmation", status_code=201)
def confirm_flag(flag_id: int, body: FlagIn, user: CurrentUser = Depends(officers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        cid = review.confirm_flag(conn, flag_id, user.id, body.state, body.remark)
    except review.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"confirmation_id": cid, "flag_id": flag_id, "state": body.state}


@router.post("/evidence-files", status_code=201)
async def upload_evidence(request: Request, x_file_name: str = Header(min_length=1, max_length=400),
                          user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db),
                          settings: Settings = Depends(get_settings)) -> dict:
    name = re.sub(r"[\x00-\x1f\x7f]", "", unquote(x_file_name, errors="replace")).replace("\\", "/")
    name = name.rsplit("/", 1)[-1].strip()[:200] or "evidence"
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.evidence_max_bytes:
        raise HTTPException(status_code=413, detail="file_too_large")
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > settings.evidence_max_bytes:
            raise HTTPException(status_code=413, detail="file_too_large")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(status_code=422, detail="empty_file")
    mime = sniff(data[:4096])
    if mime not in EVIDENCE_TYPES:
        raise HTTPException(status_code=415, detail="only_png_jpeg_or_pdf")
    ref = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes).put(conn, data, component="evidence")
    record_event(conn, action="review.evidence_file", entity_type="blob", entity_id=ref.sha256, actor_id=user.id,
                 payload={"sha256": ref.sha256, "mime": mime, "size": size, "file_name": name})
    conn.commit()
    return {"sha256": ref.sha256, "mime": mime, "size": size}


def _jsonable(v):
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v
