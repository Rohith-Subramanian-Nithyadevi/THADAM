"""F28 investigator: ask (Analyst, Reviewer), read the trace (Analyst, Reviewer, Auditor)."""

import psycopg
from fastapi import APIRouter, Depends, HTTPException

from app import investigator
from app.auth_api import CurrentUser, get_settings, require_role
from app.config import Settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["investigator"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")


@router.post("/websites/{website_id}/investigations", status_code=201)
def ask(website_id: int, user: CurrentUser = Depends(officers), settings: Settings = Depends(get_settings),
        conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        inv = investigator.request(conn, website_id, user.id)
    except investigator.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.investigate_tick", args=[settings.postgres_db])
    except Exception:  # pragma: no cover - Redis down: the scheduled tick still runs
        pass
    return {"id": inv, "status": "queued"}


@router.get("/websites/{website_id}/investigations")
def list_(website_id: int, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    return {"investigations": investigator.listing(conn, website_id)}


@router.get("/investigations/{inv_id}")
def read(inv_id: int, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        return investigator.read(conn, inv_id)
    except investigator.Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
