"""The PS section C record on screen and as files (F21). Read: Analyst, Reviewer, Auditor (C19). Every export is audited."""

import hashlib
from datetime import datetime, timezone
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app import output
from app.audit import record_event
from app.auth_api import CurrentUser, get_settings, require_role
from app.config import Settings
from app.db import get_db
from app.triage_api import ORDER, _like, _work

router = APIRouter(prefix="/api/v1", tags=["output record"])
readers = require_role("analyst", "reviewer", "auditor")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/records/{record_id}/output")
def read_output(record_id: int, response: Response, user: CurrentUser = Depends(readers), settings: Settings = Depends(get_settings),
                conn: psycopg.Connection = Depends(get_db)) -> dict:
    out = output.record(conn, settings, record_id)
    if out is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return {"fields": [{"name": k, "value": v} for k, v in out["fields"].items()], "action": out["action"],
            "synthetic": out["extended"]["Synthetic"] == "Yes"}


@router.get("/output-records.{kind}")
def export(kind: Literal["csv", "xlsx"], step: Literal["to_decide", "to_approve", "done", "all"] = "all",
           level: Literal["critical", "high", "medium", "low", "not_scored"] | None = None, batch_id: int | None = None,
           record_id: int | None = None, find: str | None = Query(default=None, max_length=200),
           user: CurrentUser = Depends(readers), settings: Settings = Depends(get_settings),
           conn: psycopg.Connection = Depends(get_db)) -> Response:
    """The same list as the triage queue shows, with the same filters."""
    args = {"batch": batch_id, "find": _like(find), "level": level, "step": step, "rid": record_id, "n": output.MAX_RECORDS + 1}
    ids = [r[0] for r in conn.execute(
        _work(args["find"] is not None, True) + f" SELECT id FROM q WHERE (%(step)s = 'all' OR step = %(step)s) "
        f"AND (%(rid)s::bigint IS NULL OR id = %(rid)s) ORDER BY {ORDER['risk']} LIMIT %(n)s", args).fetchall()]
    if not ids:
        raise HTTPException(status_code=404, detail="no_records")
    if len(ids) > output.MAX_RECORDS:
        raise HTTPException(status_code=413, detail="too_many_records")
    now = datetime.now(timezone.utc)
    rows = output.records(conn, settings, ids, now)
    synthetic = sum(r["extended"]["Synthetic"] == "Yes" for r in rows)
    if kind == "csv":
        body, mime = output.to_csv(rows), "text/csv; charset=utf-8"
    else:
        body, mime = output.to_xlsx(rows, [
            ("File", "THADAM consolidated records, PS section C (24 fields, exact names and order)"),
            ("Made at (UTC)", f"{now:%Y-%m-%d %H:%M:%S}"), ("Made by", user.username), ("Records", str(len(rows))),
            ("Synthetic records", f"{synthetic} of {len(rows)}"), ("List", step.replace("_", " ")), ("Risk level", level or "any"),
            ("Batch", str(batch_id or "any")), ("Search words used", "yes" if args["find"] else "no"),
            ("Status", "Decision support only. A person decides before any action; THADAM blocks nothing and sends nothing."),
            ("Unknown", "Unknown means it could not be checked. It does not mean No, and it does not mean safe."),
            ("Extended sheet", "PLACEHOLDER - NOT THE OFFICIAL SCHEMA"),
            ("Fraud Type", "PLACEHOLDER - NOT THE OFFICIAL SCHEMA (the owner's list)")]), XLSX
    digest = hashlib.sha256(body).hexdigest()
    record_event(conn, action="output.exported", entity_type="export", entity_id=digest[:16], actor_id=user.id, payload={
        "format": kind, "records": len(rows), "sha256": digest, "step": step, "level": level, "batch_id": batch_id})
    conn.commit()
    name = f"{'SYNTHETIC-' if synthetic == len(rows) else ''}THADAM-records-{now:%Y%m%d-%H%M%S}.{kind}"
    return Response(body, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
