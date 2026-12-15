"""Capture API (F09, ARCHITECTURE §5): ask for a website visit, list a website's visits, read one visit.

Request: Analyst and Reviewer. Read: Analyst, Reviewer and Auditor. Files are read through /blobs/{sha256}
(every read audited, F04); this API returns their hashes only. Addresses are returned as plain text for the screen
to show as text, never as live links.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import capture
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["capture"])
requesters = require_role("analyst", "reviewer")
readers = require_role("analyst", "reviewer", "auditor")


def _website(conn: psycopg.Connection, indicator_id: int) -> tuple:
    row = conn.execute("SELECT id, type::text, value_norm FROM app.indicator WHERE id = %s", (indicator_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    if row[1] not in ("url", "domain"):
        raise HTTPException(status_code=422, detail="not_a_website")
    return row


@router.post("/websites/{indicator_id}/captures")
def request_capture(indicator_id: int, response: Response, user: CurrentUser = Depends(requesters),
                    conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    """Queue a new visit (one per website per hour). The network gate still applies: offline -> recorded as
    "not attempted", never visited."""
    _website(conn, indicator_id)
    job_id, created = capture.request_capture(conn, settings, indicator_id, user.id)
    conn.commit()
    if created:
        capture.dispatch(settings)
    response.status_code = 201 if created else 200
    state, url, outcome = conn.execute(
        "SELECT j.state::text, j.target_url, c.outcome::text FROM app.capture_job j LEFT JOIN app.capture c "
        "ON c.job_id = j.id WHERE j.id = %s", (job_id,)).fetchone()
    return {"job_id": job_id, "state": state, "url": url, "outcome": outcome,
            "outcome_label": capture.OUTCOME_LABELS.get(outcome) if outcome else None}


@router.get("/websites/{indicator_id}/captures")
def list_captures(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                  conn: psycopg.Connection = Depends(get_db)) -> dict:
    ind = _website(conn, indicator_id)
    rows = conn.execute(
        "SELECT j.id, j.reason, j.state::text, j.target_url, j.created_at, c.id, c.outcome::text, "
        "c.outcome_confidence, c.finished_at FROM app.capture_job j LEFT JOIN app.capture c ON c.job_id = j.id "
        "WHERE j.indicator_id = %s ORDER BY j.id DESC LIMIT 200", (indicator_id,)).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {"indicator": {"id": ind[0], "type": ind[1], "value": ind[2]}, "captures": [
        {"job_id": r[0], "reason": r[1], "state": r[2], "url": r[3], "requested_at": r[4], "capture_id": r[5],
         "outcome": r[6], "outcome_label": capture.OUTCOME_LABELS.get(r[6]) if r[6] else None,
         "confidence": r[7], "finished_at": r[8]} for r in rows]}


@router.get("/captures/{capture_id}")
def read_capture(capture_id: int, response: Response, user: CurrentUser = Depends(readers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    row = conn.execute(
        "SELECT c.id, c.job_id, j.indicator_id, c.input_url, c.final_url, c.outcome::text, c.outcome_confidence, "
        "c.outcome_detail, c.http_status, c.scheme, c.started_at, c.finished_at, c.page_title, "
        "encode(c.screenshot_sha256, 'hex'), c.elements, c.third_party_domains, c.tls, c.tool_versions, p.name "
        "FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id JOIN cfg.persona p ON p.id = c.persona_id "
        "WHERE c.id = %s", (capture_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    hops = conn.execute("SELECT hop_no, url, status, location, host(ip) FROM app.capture_hop WHERE capture_id = %s "
                        "ORDER BY hop_no", (capture_id,)).fetchall()
    files = conn.execute("SELECT a.kind::text, encode(a.sha256, 'hex'), b.size_bytes, b.mime FROM app.capture_artifact a "
                         "JOIN app.artifact_blob b ON b.sha256 = a.sha256 WHERE a.capture_id = %s ORDER BY 1",
                         (capture_id,)).fetchall()
    blocked = conn.execute("SELECT method, url, reason, at FROM app.blocked_request WHERE capture_id = %s ORDER BY id",
                           (capture_id,)).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {
        "capture_id": row[0], "job_id": row[1], "indicator_id": row[2], "input_url": row[3], "final_url": row[4],
        "outcome": row[5], "outcome_label": capture.OUTCOME_LABELS[row[5]], "confidence": row[6], "detail": row[7],
        "http_status": row[8], "scheme": row[9], "started_at": row[10], "finished_at": row[11], "page_title": row[12],
        "screenshot_sha256": row[13], "elements": row[14], "third_party_domains": row[15] or [], "tls": row[16],
        "tool_versions": row[17], "persona": row[18],
        "hops": [{"no": h[0], "url": h[1], "status": h[2], "location": h[3], "ip": h[4]} for h in hops],
        "files": [{"kind": f[0], "sha256": f[1], "size": f[2], "mime": f[3]} for f in files],
        "blocked_requests": [{"method": b[0], "url": b[1], "reason": b[2], "at": b[3]} for b in blocked],
    }
