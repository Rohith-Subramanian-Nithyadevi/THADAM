"""Payment risk panel API (F18, PS (h)): the 11 parameters of one website, on screen and as a CSV file.

Read: Analyst, Reviewer, Auditor (C19: no case data for Admin). An export is written to the audit log.
"""

from datetime import datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, Response

from app import payreport
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.db import get_db
from app.score_api import _website

router = APIRouter(prefix="/api/v1", tags=["payments"])
readers = require_role("analyst", "reviewer", "auditor")


@router.get("/websites/{indicator_id}/payment")
def read_payment(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    ind, _, _ = _website(conn, indicator_id)
    response.headers["Cache-Control"] = "no-store"
    return payreport.view(conn, ind)


@router.get("/websites/{indicator_id}/payment.csv")
def export_payment(indicator_id: int, user: CurrentUser = Depends(readers),
                   conn: psycopg.Connection = Depends(get_db)) -> Response:
    ind, _, value = _website(conn, indicator_id)
    body = payreport.to_csv(value, payreport.row(conn, ind))
    record_event(conn, action="payment.exported", entity_type="indicator", entity_id=ind, actor_id=user.id,
                 payload={"format": "csv", "bytes": len(body)})
    conn.commit()
    name = f"payment-risk-{ind}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.csv"
    return Response(body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})
