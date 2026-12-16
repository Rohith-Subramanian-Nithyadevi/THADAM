"""Blacklist check API (F16, PS (f)): the five-state answer for a domain, the sources, and loading a list from a file.

Read: Analyst, Reviewer, Auditor (sources also Admin). Load a list and switch a source on or off: Admin only.
"""

from datetime import datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app import intel
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.blobstore import BlobStore
from app.config import Settings, get_settings
from app.db import get_db
from app.enrich_api import _domain

router = APIRouter(prefix="/api/v1", tags=["blacklist"])
readers = require_role("analyst", "reviewer", "auditor")
source_readers = require_role("analyst", "reviewer", "auditor", "admin")
admins = require_role("admin")


class Switch(BaseModel):
    enabled: bool


@router.get("/domains/{indicator_id}/blacklist")
def read_blacklist(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                   conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return intel.view(conn, settings, _domain(conn, indicator_id))


@router.get("/intel-sources")
def list_sources(response: Response, user: CurrentUser = Depends(source_readers),
                 conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    live = {s["code"]: s for s in intel.sources(conn, settings, datetime.now(timezone.utc))}
    rows = conn.execute(
        "SELECT s.code, s.name, s.kind, s.reliability, s.ttl_hours, s.licence_note, s.authorised, s.enabled, "
        "s.lab_only, s.is_placeholder, (SELECT count(*) FROM app.intel_feed_entry e WHERE e.source_code = s.code AND "
        "e.removed_at IS NULL) FROM cfg.intel_source s ORDER BY s.code").fetchall()
    keys = ("code", "name", "kind", "reliability", "ttl_hours", "licence_note", "authorised", "enabled", "lab_only",
            "is_placeholder", "entries")
    return {"sources": [{**dict(zip(keys, r)), "in_use": r[0] in live, **(
        {k: live[r[0]][k] for k in ("current", "refreshed_at", "last_status", "last_detail")} if r[0] in live else
        {"current": False, "refreshed_at": None, "last_status": None, "last_detail": None})} for r in rows]}


def _source(conn: psycopg.Connection, code: str) -> tuple:
    row = conn.execute("SELECT kind, authorised, enabled FROM cfg.intel_source WHERE code = %s", (code,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    return row


@router.post("/intel-sources/{code}/enabled")
def switch_source(code: str, body: Switch, user: CurrentUser = Depends(admins),
                  conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    kind, authorised, enabled = _source(conn, code)
    if body.enabled and not authorised:
        raise HTTPException(status_code=409, detail="source_not_authorised")
    if body.enabled != enabled:
        conn.execute("UPDATE cfg.intel_source SET enabled = %s, switched_at = now() WHERE code = %s", (body.enabled, code))
        record_event(conn, action="intel.source_switched", entity_type="intel_source", entity_id=code,
                     actor_id=user.id, payload={"enabled": body.enabled})
        conn.commit()
        intel.dispatch(settings)
    return {"code": code, "enabled": body.enabled}


@router.post("/intel-sources/{code}/list", status_code=201)
async def load_list(code: str, request: Request, user: CurrentUser = Depends(admins),
                    conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    """Replace a file-based list. The body is the file: CSV, UTF-8, header value,category,listed_at. The file is kept as evidence."""
    kind, _, _ = _source(conn, code)
    if kind != "file_list":
        raise HTTPException(status_code=409, detail="source_is_not_a_file_list")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > intel.MAX_LIST_BYTES:
            raise HTTPException(status_code=413, detail="file_too_large")
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    try:
        rid = intel.store_list(conn, store, code, bytes(raw), datetime.now(timezone.utc), user.id)
    except ValueError as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail={"code": "list_refused", "reason": str(exc)}) from None
    conn.commit()
    intel.dispatch(settings)
    n, bad = conn.execute("SELECT entry_count, bad_rows FROM app.intel_source_refresh WHERE id = %s", (rid,)).fetchone()
    return {"refresh_id": rid, "entries": n, "bad_rows": bad}
