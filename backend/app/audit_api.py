"""F29 Admin part: read the audit log, check its hash chain, export it. Auditor and Admin read; nobody writes here.

The log itself is written only by record_event and its trigger (F01); this file only reads it. Payloads are small and
carry no complaint text (F01 rule), so they are shown as stored."""

import csv
import io
import json
from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.db import get_db
from app.sheets import safe_cell

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])
readers = require_role("auditor", "admin")
HEAD = ["seq", "occurred_at", "actor", "actor_kind", "action", "entity_type", "entity_id", "payload", "event_hash"]
MAX_EXPORT = 50_000


def _rows(conn, action: str | None, entity_type: str | None, entity_id: str | None, actor: str | None,
          before: int | None, limit: int) -> list[dict]:
    rows = conn.execute(
        "SELECT e.seq, e.occurred_at, u.username, e.actor_kind, e.action, e.entity_type, e.entity_id, e.payload, "
        "encode(e.event_hash, 'hex') FROM audit.event e LEFT JOIN app.app_user u ON u.id = e.actor_id WHERE "
        "(%(a)s::text IS NULL OR e.action LIKE %(a)s || '%%') AND (%(t)s::text IS NULL OR e.entity_type = %(t)s) AND "
        "(%(i)s::text IS NULL OR e.entity_id = %(i)s) AND (%(u)s::text IS NULL OR u.username = %(u)s) AND "
        "(%(b)s::bigint IS NULL OR e.seq < %(b)s) ORDER BY e.seq DESC LIMIT %(n)s",
        {"a": action, "t": entity_type, "i": entity_id, "u": actor, "b": before, "n": limit}).fetchall()
    return [{"seq": r[0], "occurred_at": r[1].isoformat() if isinstance(r[1], datetime) else r[1], "actor": r[2],
             "actor_kind": r[3], "action": r[4], "entity_type": r[5], "entity_id": r[6], "payload": r[7],
             "event_hash": r[8]} for r in rows]


@router.get("/events")
def events(action: str | None = Query(None, max_length=100, pattern=r"^[a-z_.]+$"),
           entity_type: str | None = Query(None, max_length=100), entity_id: str | None = Query(None, max_length=200),
           actor: str | None = Query(None, max_length=100), before_seq: int | None = Query(None, ge=1),
           limit: int = Query(100, ge=1, le=500), user: CurrentUser = Depends(readers),
           conn: psycopg.Connection = Depends(get_db)) -> dict:
    rows = _rows(conn, action, entity_type, entity_id, actor, before_seq, limit)
    return {"events": rows, "older": rows[-1]["seq"] if len(rows) == limit else None,
            "total": conn.execute("SELECT count(*) FROM audit.event").fetchone()[0]}


@router.post("/verify")
def verify(user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    """Recompute every link of the chain in the database (audit.verify_chain). The check itself is logged."""
    valid, checked, broken, problem = conn.execute("SELECT * FROM audit.verify_chain()").fetchone()
    record_event(conn, action="audit.chain_verified", entity_type="audit", entity_id="chain", actor_id=user.id,
                 payload={"valid": valid, "checked": checked, "first_broken_seq": broken})
    conn.commit()
    return {"valid": valid, "checked": checked, "first_broken_seq": broken, "problem": problem}


@router.get("/events.csv")
def export(action: str | None = Query(None, max_length=100, pattern=r"^[a-z_.]+$"),
           entity_type: str | None = Query(None, max_length=100), entity_id: str | None = Query(None, max_length=200),
           actor: str | None = Query(None, max_length=100), user: CurrentUser = Depends(readers),
           conn: psycopg.Connection = Depends(get_db)) -> Response:
    rows = _rows(conn, action, entity_type, entity_id, actor, None, MAX_EXPORT)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HEAD)
    for r in rows:
        w.writerow([safe_cell(json.dumps(r[k], ensure_ascii=False, sort_keys=True) if k == "payload" else r[k]) for k in HEAD])
    record_event(conn, action="audit.exported", entity_type="audit", entity_id="events", actor_id=user.id,
                 payload={"rows": len(rows), "filter": {"action": action, "entity_type": entity_type,
                                                        "entity_id": entity_id, "actor": actor}})
    conn.commit()
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": 'attachment; filename="thadam-audit.csv"', "Cache-Control": "no-store"})
