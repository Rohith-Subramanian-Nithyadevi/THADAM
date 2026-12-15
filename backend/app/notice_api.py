"""Draft notice API (F14, PS (o), ARCHITECTURE section 5, DECISIONS C32).

Draft: Analyst or Reviewer. Approve or return: a Reviewer who did not write the notice and did not decide on or
approve any of its records (database trigger). Read and download: also the Auditor. Admin: no access (C19).
THADAM makes drafts only; it sends nothing to anybody.
"""

from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app import notice
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1/notices", tags=["draft notices"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")
checkers = require_role("reviewer")
MIME = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf"}


class NoticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_ids: list[int] = Field(min_length=1, max_length=notice.MAX_RECORDS)
    addressee_name: str = Field(default="", max_length=1000)
    addressee_email: str = Field(default="", max_length=1000)
    officer_name: str = Field(default="", max_length=1000)
    officer_rank: str = Field(default="", max_length=1000)
    authorisation_order_no: str = Field(default="", max_length=1000)
    authorisation_order_date: date | None = None
    provisions: str | None = Field(default=None, max_length=4000)


class ApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "returned"]
    remark: str | None = Field(default=None, min_length=1, max_length=2000)


@router.get("/prepare")
def prepare(record_id: list[int] = Query(min_length=1, max_length=notice.MAX_RECORDS),
            user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        return notice.prepare(conn, record_id)
    except notice.Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.code) from None


@router.post("", status_code=201)
def draft(body: NoticeIn, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db),
          settings: Settings = Depends(get_settings)) -> dict:
    try:
        nid = notice.create(conn, settings, user.id, **body.model_dump())
    except notice.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    notice.dispatch(settings)
    return notice.view(conn, settings, nid)


@router.get("")
def list_notices(record_id: int | None = None, user: CurrentUser = Depends(readers),
                 conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    ids = conn.execute("SELECT DISTINCT n.id FROM app.notice n JOIN app.notice_item i ON i.notice_id = n.id "
                       "WHERE %s::bigint IS NULL OR i.record_id = %s ORDER BY n.id DESC LIMIT 200",
                       (record_id, record_id)).fetchall()
    keep = ("id", "ref_no", "created_at", "created_by", "template", "state", "records")
    return {"notices": [{k: v[k] for k in keep} for (i,) in ids if (v := notice.view(conn, settings, i))]}


@router.get("/{notice_id}")
def read(notice_id: int, response: Response, user: CurrentUser = Depends(readers),
         conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    v = notice.view(conn, settings, notice_id)
    if v is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return v


@router.post("/{notice_id}/approval", status_code=201)
def approve(notice_id: int, body: ApprovalIn, user: CurrentUser = Depends(checkers),
            conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        aid = notice.approve(conn, notice_id, user.id, body.decision, body.remark)
    except notice.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    return {"approval_id": aid, "notice_id": notice_id, "decision": body.decision}


@router.get("/{notice_id}/{kind}")
def download(notice_id: int, kind: Literal["docx", "pdf"], user: CurrentUser = Depends(readers),
             conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> Response:
    v = notice.view(conn, settings, notice_id)
    if v is None:
        raise HTTPException(status_code=404, detail="not_found")
    sha = v[f"{kind}_sha256"]
    if sha is None:
        raise HTTPException(status_code=409, detail="files_not_ready")
    try:
        data = b"".join(BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes).read_verified(sha))
    except (BlobMissing, BlobCorrupt):
        raise HTTPException(status_code=500, detail="stored_notice_damaged") from None
    record_event(conn, action="notice.download", entity_type="notice", entity_id=notice_id, actor_id=user.id,
                 payload={"kind": kind, "sha256": sha, "state": v["state"]})
    conn.commit()
    return Response(data, media_type=MIME[kind], headers={
        "Content-Disposition": f'attachment; filename="{v["ref_no"]}.{kind}"', "Cache-Control": "no-store",
        "X-Thadam-Sha256": sha})
