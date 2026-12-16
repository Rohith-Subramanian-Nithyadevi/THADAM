"""AI suggestion API (F20, PS (k)). Read: Analyst, Reviewer, Auditor. Ask again: Analyst, Reviewer."""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import classifyflow
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["AI suggestion"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")


@router.get("/records/{record_id}/suggestion")
def read_suggestion(record_id: int, response: Response, user: CurrentUser = Depends(readers),
                    conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    got = classifyflow.view(conn, settings, record_id)
    if got is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return got


@router.post("/records/{record_id}/suggestion", status_code=202)
def ask_again(record_id: int, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.record WHERE id = %s", (record_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    queued = classifyflow.request(conn, record_id, user.id)
    conn.commit()
    return {"queued": queued}
