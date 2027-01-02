"""Routes for the Complaint Intelligence layer and the batch views (frontend upgrade Stage 4, DECISIONS C56).

All additive; no existing route changes.
- GET /revisions/{id}/details           Analyst, Reviewer, Auditor: the complaint's own facts, revisions and records.
- GET /revisions/{id}/suspect-details   Analyst, Reviewer: suspect and money fields as the file gave them. Audited before
                                        anything is sent, like the complaint text (they are other people's personal data).
- GET /revisions/{id}/identifiers       Analyst, Reviewer, Auditor: F06's list plus officer-added identifiers, the newest
                                        officer mark and how many other complaints named each one.
- POST /revisions/{id}/identifier-marks Analyst, Reviewer: confirm, reject (reason) or set the role of one identifier.
- POST /revisions/{id}/identifiers      Analyst, Reviewer: add a missed identifier, or a corrected value for a wrong one.
- GET /batches/{id}/complaints          Analyst, Reviewer: what was found in each complaint of a batch (counts, no text).
- GET /complaint-types                 Analyst, Reviewer, Auditor: what the complaints are about, for the Filter window.
- GET /complaint-files                 Analyst, Reviewer, Auditor: the Excel files with their counts (no text).
- GET /batches/{id}/progress            Analyst, Reviewer: how far each step is; the screen polls it while work waits.
- GET/POST /revisions/{id}/reading      Analyst, Reviewer: the local model's reading of the complaint (B11), asked for
                                        with the POST. It quotes the complaint text, so it is audited and kept from
                                        Auditors like the text itself.
- GET /complaints                       Analyst, Reviewer, Auditor: the complaints of every file, with a status.
- GET /complaints/{id}/websites         Analyst, Reviewer, Auditor: each website once, with the records behind it.
- POST /complaints/{id}/websites/{record}/decision   Analyst, Reviewer: one decision for every record of that website.
- POST /complaints/{id}/websites/{record}/approval   Reviewer: the same for an approval. All records or none.
"""

import re
from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app import complaint, correlate, intake, reading, report, review, worklist
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db
from app.review_api import SHA, ApprovalIn, DecisionIn

router = APIRouter(prefix="/api/v1", tags=["complaints"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")
checkers = require_role("reviewer")
SUSPECT_WARNING = ("These are the suspect and payment details as the complaint file gave them. They may be wrong or name "
                   "people who did nothing. Do not copy them outside THADAM.")


def _refused(exc: complaint.Refused):
    return HTTPException(status_code=exc.status, detail=exc.code)


@router.get("/revisions/{revision_id}/details")
def revision_details(revision_id: int, response: Response, user: CurrentUser = Depends(readers),
                     conn: psycopg.Connection = Depends(get_db)) -> dict:
    got = complaint.details(conn, revision_id)
    if got is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return got


@router.get("/revisions/{revision_id}/suspect-details")
def revision_suspect_details(revision_id: int, response: Response, user: CurrentUser = Depends(officers),
                             conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    record_event(conn, action="suspect.view", entity_type="complaint_revision", entity_id=revision_id,
                 actor_id=user.id, payload={})
    conn.commit()  # the view is on record before the details leave the server
    response.headers["Cache-Control"] = "no-store"
    return {**complaint.suspect_details(conn, revision_id), "warning": SUSPECT_WARNING}


@router.get("/revisions/{revision_id}/identifiers")
def revision_identifiers(revision_id: int, response: Response, user: CurrentUser = Depends(readers),
                         conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return {"revision_id": revision_id, "identifiers": complaint.identifiers(conn, revision_id)}


class MarkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sighting_id: int = Field(ge=1)
    action: Literal["confirm", "reject", "role"]
    role: str | None = Field(default=None, max_length=40)
    reason: str | None = Field(default=None, max_length=500)


@router.post("/revisions/{revision_id}/identifier-marks", status_code=201)
def mark_identifier(revision_id: int, body: MarkIn, user: CurrentUser = Depends(officers),
                    conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        rid = complaint.mark(conn, user.id, revision_id, body.sighting_id, body.action, body.role, body.reason)
    except complaint.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"review_id": rid}


class AddIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: str = Field(min_length=1, max_length=40)
    value: str = Field(min_length=1, max_length=2048)
    role: str = Field(min_length=1, max_length=40)
    reason: str | None = Field(default=None, max_length=500)
    span: tuple[int, int] | None = None
    replaces: int | None = Field(default=None, ge=1)


@router.post("/revisions/{revision_id}/identifiers", status_code=201)
def add_identifier(revision_id: int, body: AddIn, user: CurrentUser = Depends(officers),
                   conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    try:
        got = complaint.add_identifier(conn, settings, user.id, revision_id, body.type, body.value, body.role,
                                       body.reason, body.span, body.replaces)
    except complaint.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    correlate.dispatch(settings, got["batch_id"])
    return {**got, "next": "correlation_queued"}


Show = Literal["all", "nothing_found", "ai_unsure", "waiting", "new", "updated", "reviewed"]


@router.get("/batches/{batch_id}/complaints")
def batch_complaints(batch_id: int, response: Response, show: Show = "all",
                     find: str | None = Query(None, max_length=100), offset: int = Query(0, ge=0),
                     limit: int = Query(50, ge=1, le=200), user: CurrentUser = Depends(officers),
                     conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.batch WHERE id = %s", (batch_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return complaint.batch_complaints(conn, batch_id, show, find, offset, limit)


@router.get("/batches/{batch_id}/progress")
def batch_progress(batch_id: int, response: Response, user: CurrentUser = Depends(officers),
                   conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    got = complaint.batch_progress(conn, settings, batch_id)
    if got is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return got


@router.get("/revisions/{revision_id}/reading")
def get_reading(revision_id: int, response: Response, user: CurrentUser = Depends(officers),
                conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    got = reading.view(conn, settings, revision_id)
    if got["reading"] is not None:
        record_event(conn, action="reading.view", entity_type="complaint_revision", entity_id=revision_id,
                     actor_id=user.id, payload={"reading_id": got["reading"]["id"]})
        conn.commit()
    response.headers["Cache-Control"] = "no-store"
    return {**got, "prompt_version": reading.PROMPT_VERSION, "advice_only": True}


@router.post("/revisions/{revision_id}/reading", status_code=202)
def ask_reading(revision_id: int, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db),
                settings: Settings = Depends(get_settings)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    new = reading.request(conn, revision_id, user.id)
    conn.commit()
    if new:
        reading.dispatch(settings)
    return {"requested": True, "already_waiting": not new}


@router.get("/complaints")
def complaints(response: Response, show: Literal[tuple(worklist.SHOW)] = "all",  # type: ignore[valid-type]
               batch_id: int | None = Query(None, ge=1), find: str | None = Query(None, max_length=200),
               offset: int = Query(0, ge=0, le=1_000_000), limit: int = Query(25, ge=1, le=100), high: bool = False,
               risk: Literal[worklist.RISKS] | None = None, money: Literal[tuple(worklist.MONEY)] | None = None,  # type: ignore[valid-type]
               about: str | None = Query(None, max_length=300), date_from: date | None = None, date_to: date | None = None,
               sort: Literal[tuple(worklist.SORTS)] = "file",  # type: ignore[valid-type]
               user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    more = {"risk": risk, "money": money, "about": about, "date_from": date_from, "date_to": date_to, "sort": sort}
    got = worklist.page(conn, show, batch_id, find, offset, limit, high, user.id, more)
    # F30b: the same answer says how far this person's newest "all reports" is, so the page asks one question, not one per row
    return {**got, "report_limit": report.MAX_BATCH, "report_batch": next(iter(report.batches(conn, user, mine=True, limit=1)), None)}


@router.get("/complaint-files")
def complaint_files(response: Response, find: str | None = Query(None, max_length=200), limit: int = Query(12, ge=1, le=500),
                    batch_id: int | None = Query(None, ge=1), show: Literal["all", "left"] = "all",
                    month: str | None = Query(None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), user: CurrentUser = Depends(readers),
                    conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    got = worklist.files(conn, find, limit, batch_id, show, month)
    for f in got["files"]:
        # The columns were matched after the upload: the officer only has to send the file again.
        f["layout_known"] = f["state"] == "mapping_required" and intake.find_profile(conn, f["header_list"]) is not None
        del f["header_list"]
    return got


@router.get("/complaint-types")
def complaint_types(response: Response, batch_id: int | None = Query(None, ge=1), user: CurrentUser = Depends(readers),
                    conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"types": worklist.kinds(conn, batch_id)}


@router.get("/approvals")
def approvals(response: Response, offset: int = Query(0, ge=0, le=1_000_000), limit: int = Query(25, ge=1, le=100),
              user: CurrentUser = Depends(checkers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return worklist.approvals(conn, user.id, offset, limit)


@router.get("/complaints/{complaint_id}/websites")
def complaint_websites(complaint_id: int, response: Response, user: CurrentUser = Depends(readers),
                       conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint WHERE id = %s", (complaint_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return {"complaint_id": complaint_id, "websites": worklist.websites(conn, [complaint_id]).get(complaint_id, [])}


@router.post("/complaints/{complaint_id}/websites/{record_id}/decision", status_code=201)
def decide_website(complaint_id: int, record_id: int, body: DecisionIn, user: CurrentUser = Depends(officers),
                   conn: psycopg.Connection = Depends(get_db)) -> dict:
    if any(not re.match(SHA, e) for e in body.evidence):
        raise HTTPException(status_code=422, detail="evidence_not_a_sha256")
    try:
        got = worklist.decide(conn, complaint_id, record_id, user.id, body.action, body.website_type, body.remarks,
                              body.evidence, body.fraud_type)
    except review.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"complaint_id": complaint_id, "records": got}


@router.post("/complaints/{complaint_id}/websites/{record_id}/approval", status_code=201)
def approve_website(complaint_id: int, record_id: int, body: ApprovalIn, user: CurrentUser = Depends(checkers),
                    conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        got = worklist.approve(conn, complaint_id, record_id, user.id, body.decision, body.remark)
    except review.Refused as exc:
        conn.rollback()
        raise _refused(exc) from None
    conn.commit()
    return {"complaint_id": complaint_id, "decision": body.decision, "records": got}
