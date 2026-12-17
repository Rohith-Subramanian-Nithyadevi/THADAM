"""Monitoring and alerts (F23). Read: Analyst, Reviewer, Auditor. Watch, stop, check now, acknowledge: Analyst or
Reviewer. Exports are audited."""

from datetime import datetime, timezone
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app import monitor
from app.audit import record_event
from app.auth_api import CurrentUser, get_settings, require_role
from app.config import Settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["monitoring"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Tier = Literal["hourly", "daily", "weekly"]


class WatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    website_id: int
    tier: Tier = "daily"


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tier: Tier | None = None
    active: bool | None = None


class AckIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str | None = Field(default=None, min_length=1, max_length=1000)


def _run(conn, action):
    try:
        out = action()
    except monitor.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    return out


@router.get("/monitor/targets")
def list_targets(response: Response, website_id: int | None = None, user: CurrentUser = Depends(readers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    """All watched websites, or only the one a website (URL or domain) belongs to."""
    response.headers["Cache-Control"] = "no-store"
    dom = _run(conn, lambda: monitor.domain_of(conn, website_id)) if website_id is not None else None
    return {"targets": [t for t in monitor.targets(conn) if dom is None or t["website_id"] == dom]}


@router.post("/monitor/targets", status_code=201)
def watch(body: WatchIn, user: CurrentUser = Depends(officers), settings: Settings = Depends(get_settings),
          conn: psycopg.Connection = Depends(get_db)) -> dict:
    tid = _run(conn, lambda: monitor.watch(conn, settings, body.website_id, body.tier, user.id))
    monitor_dispatch(settings)
    return {"id": tid}


@router.patch("/monitor/targets/{target_id}", status_code=204)
def change(target_id: int, body: ChangeIn, user: CurrentUser = Depends(officers),
           conn: psycopg.Connection = Depends(get_db)) -> None:
    _run(conn, lambda: monitor.change(conn, target_id, user.id, body.tier, body.active))


@router.post("/monitor/targets/{target_id}/check", status_code=202)
def check_now(target_id: int, user: CurrentUser = Depends(officers), settings: Settings = Depends(get_settings),
              conn: psycopg.Connection = Depends(get_db)) -> dict:
    run = _run(conn, lambda: monitor.check_now(conn, settings, target_id, user.id))
    monitor_dispatch(settings)
    return {"run_id": run}


@router.get("/alerts")
def list_alerts(response: Response, state: Literal["open", "acknowledged"] | None = None, target_id: int | None = None,
                user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"alerts": monitor.alerts(conn, state, target_id)}


@router.post("/alerts/{alert_id}/acknowledge", status_code=204)
def acknowledge(alert_id: int, body: AckIn, user: CurrentUser = Depends(officers),
                conn: psycopg.Connection = Depends(get_db)) -> None:
    _run(conn, lambda: monitor.acknowledge(conn, alert_id, user.id, body.note))


@router.get("/alerts.{kind}")
def export(kind: Literal["csv", "xlsx"], state: Literal["open", "acknowledged"] | None = None,
           target_id: int | None = None, user: CurrentUser = Depends(readers),
           conn: psycopg.Connection = Depends(get_db)) -> Response:
    rows = monitor.alerts(conn, state, target_id, monitor.MAX_ALERTS + 1)
    if len(rows) > monitor.MAX_ALERTS:
        raise HTTPException(status_code=413, detail="too_many_alerts")
    now = datetime.now(timezone.utc)
    if kind == "csv":
        body, mime = monitor.to_csv(rows), "text/csv; charset=utf-8"
    else:
        body, mime = monitor.to_xlsx(rows, [
            ("File", "THADAM monitoring alert history (PS (p))"), ("Made at (UTC)", f"{now:%Y-%m-%d %H:%M:%S}"),
            ("Made by", user.username), ("Alerts", str(len(rows))), ("State", state or "all"),
            ("Severity", "PLACEHOLDER - NOT THE OFFICIAL SCHEMA (levels set by THADAM, not the PS)"),
            ("Unknown", "A value that could not be read is Unknown and is never reported as a change.")]), XLSX
    digest = monitor.digest(body)
    record_event(conn, action="alerts.exported", entity_type="export", entity_id=digest[:16], actor_id=user.id,
                 payload={"format": kind, "alerts": len(rows), "sha256": digest, "state": state})
    conn.commit()
    return Response(body, media_type=mime, headers={
        "Content-Disposition": f'attachment; filename="THADAM-alerts-{now:%Y%m%d-%H%M%S}.{kind}"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def monitor_dispatch(settings: Settings) -> None:
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.monitor_tick", args=[settings.postgres_db])
    except Exception:  # pragma: no cover - Redis down; the scheduled tick still runs
        pass
