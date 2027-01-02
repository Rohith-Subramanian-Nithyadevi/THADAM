"""Complaint report API (F30, DECISIONS C68). A report is one PDF about one version of one complaint.

- POST /revisions/{id}/reports   Analyst, Reviewer, Auditor: ask for a report; answers at once with its number.
- GET  /revisions/{id}/reports   the reports made for that complaint
- GET  /reports                  the newest reports of every complaint
- GET  /reports/{id}             how far it is
- POST /reports/{id}/cancel      only the person who asked
- GET  /reports/{id}/pdf         the file. A report made by an Analyst or Reviewer holds suspect details, which an Auditor may not open.

F30b (C69), the same roles:
- POST /report-batches                a separate report for every complaint of the list's filters; `expected` = the number shown to the officer
- GET  /report-batches, /{id}         newest first / one: how many are ready, failed, cancelled
- POST /report-batches/{id}/cancel    only the person who asked; finished reports stay
- GET  /report-batches/{id}/zip       the finished PDFs and INDEX.csv, written while it is sent
"""

from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app import report, worklist
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["complaint reports"])
readers = require_role("analyst", "reviewer", "auditor")


class ReportIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Literal["en", "ta"]
    include_narrative: StrictBool = False
    include_screenshots: StrictBool = True
    full_links: StrictBool = False


class BatchIn(ReportIn):
    show: Literal[tuple(worklist.SHOW)] = "all"  # type: ignore[valid-type]
    batch_id: int | None = Field(None, ge=1)     # the uploaded file, as in the list
    find: str | None = Field(None, max_length=200)
    high: StrictBool = False
    risk: Literal[worklist.RISKS] | None = None                 # type: ignore[valid-type]
    money: Literal[tuple(worklist.MONEY)] | None = None         # type: ignore[valid-type]
    about: str | None = Field(None, max_length=300)
    date_from: date | None = None
    date_to: date | None = None
    sort: Literal[tuple(worklist.SORTS)] = "file"               # type: ignore[valid-type]
    expected: int = Field(ge=0)


def _refuse(conn: psycopg.Connection, request: Request, user: CurrentUser, exc: report.Refused) -> HTTPException:
    conn.rollback()
    if exc.status == 403:
        record_event(conn, action="access.denied", entity_type="endpoint", entity_id=f"{request.method} {request.url.path}"[:200],
                     actor_id=user.id, payload={"role": user.role, "why": exc.code})
        conn.commit()
    return HTTPException(status_code=exc.status, detail=exc.code)


@router.post("/revisions/{revision_id}/reports", status_code=201)
def ask(revision_id: int, body: ReportIn, request: Request, response: Response, user: CurrentUser = Depends(readers),
        conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    options = body.model_dump()
    try:
        rid, new = report.create(conn, user, revision_id, options.pop("language"), options)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()
    if new:
        report.dispatch(settings)
    else:
        response.status_code = 200
    return report.view(conn, rid, user)


@router.get("/revisions/{revision_id}/reports")
def of_complaint(revision_id: int, response: Response, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return {"reports": report.listing(conn, user, revision_id)}


@router.get("/reports")
def newest(response: Response, limit: int = Query(default=50, ge=1, le=200), user: CurrentUser = Depends(readers),
           conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"reports": report.listing(conn, user, limit=limit)}


@router.get("/reports/{report_id}")
def read(report_id: int, response: Response, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    got = report.view(conn, report_id, user)
    if got is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return got


@router.post("/reports/{report_id}/cancel")
def stop(report_id: int, request: Request, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
         settings: Settings = Depends(get_settings)) -> dict:
    try:
        report.cancel(conn, report_id, user.id)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()
    report.dispatch(settings)  # the next one may start now
    return report.view(conn, report_id, user)


@router.get("/reports/{report_id}/pdf")
def download(report_id: int, request: Request, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
             settings: Settings = Depends(get_settings)) -> Response:
    try:
        data, name = report.open_pdf(conn, settings, report_id, user)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()  # the download is on record before the file leaves the server
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ all reports of a list (F30b)

@router.post("/report-batches", status_code=201)
def ask_all(body: BatchIn, request: Request, response: Response, user: CurrentUser = Depends(readers),
            conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    where = {"show": body.show, "batch": body.batch_id, "find": body.find, "high": body.high,
             "more": body.model_dump(include={"risk", "money", "about", "date_from", "date_to", "sort"})}
    options = body.model_dump(include={"include_narrative", "include_screenshots", "full_links"})
    try:
        bid, new = report.create_batch(conn, user, where, body.expected, body.language, options)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()
    if new:
        report.dispatch(settings)
    else:
        response.status_code = 200
    return report.batches(conn, user, batch_id=bid)[0]


@router.get("/report-batches")
def newest_batches(response: Response, mine: bool = False, limit: int = Query(default=20, ge=1, le=100), user: CurrentUser = Depends(readers),
                   conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"batches": report.batches(conn, user, mine=mine, limit=limit)}


@router.get("/report-batches/{batch_id}")
def read_batch(batch_id: int, response: Response, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    got = report.batches(conn, user, batch_id=batch_id)
    if not got:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return got[0]


@router.post("/report-batches/{batch_id}/cancel")
def stop_all(batch_id: int, request: Request, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
             settings: Settings = Depends(get_settings)) -> dict:
    try:
        report.cancel_batch(conn, batch_id, user.id)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()
    report.dispatch(settings)
    return report.batches(conn, user, batch_id=batch_id)[0]


@router.get("/report-batches/{batch_id}/zip")
def download_all(batch_id: int, request: Request, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
                 settings: Settings = Depends(get_settings)) -> StreamingResponse:
    try:
        parts, name = report.open_zip(conn, settings, batch_id, user)
    except report.Refused as exc:
        raise _refuse(conn, request, user, exc) from None
    conn.commit()  # the download is on record before the first byte leaves
    return StreamingResponse(parts, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
