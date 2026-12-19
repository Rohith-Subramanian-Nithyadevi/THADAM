"""Domain intelligence API (F10, PS (e), ARCHITECTURE §5): read the 18 PS (e) fields of a domain, ask for a fresh
lookup.

Read: Analyst, Reviewer and Auditor. Ask: Analyst and Reviewer (one per domain per hour). A URL id is answered for
its host's domain. Every field is available, none (a source answered: there is none) or unknown (with the reason);
values are untrusted text from the internet, returned for the screen to show as text only.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import enrich, netmode
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["domain intelligence"])
requesters = require_role("analyst", "reviewer")
readers = require_role("analyst", "reviewer", "auditor")


def _domain(conn: psycopg.Connection, indicator_id: int) -> int:
    row = conn.execute("SELECT i.type::text, d.indicator_id, u.domain_id FROM app.indicator i "
                       "LEFT JOIN app.domain d ON d.indicator_id = i.id LEFT JOIN app.url u ON u.indicator_id = i.id "
                       "WHERE i.id = %s", (indicator_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    domain_id = row[1] if row[0] == "domain" else row[2] if row[0] == "url" else None
    if domain_id is None:
        raise HTTPException(status_code=422, detail="not_a_domain")
    return domain_id


@router.get("/domains/{indicator_id}/intel")
def read_intel(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
               conn: psycopg.Connection = Depends(get_db)) -> dict:
    domain_id = _domain(conn, indicator_id)
    response.headers["Cache-Control"] = "no-store"
    jobs = conn.execute("SELECT id, reason, state::text, created_at, completed_at, last_error FROM app.enrich_job "
                        "WHERE indicator_id = %s ORDER BY id DESC LIMIT 20", (domain_id,)).fetchall()
    return {"domain_id": domain_id, **enrich.profile_for(conn, domain_id), "jobs": [
        {"job_id": j[0], "reason": j[1], "state": j[2], "requested_at": j[3], "completed_at": j[4], "error": j[5]}
        for j in jobs]}


@router.post("/domains/{indicator_id}/intel")
def request_intel(indicator_id: int, response: Response, user: CurrentUser = Depends(requesters),
                  conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    """Queue a fresh lookup (one per domain per hour). The network gate still applies when it runs."""
    domain_id = _domain(conn, indicator_id)
    job_id, created = enrich.request_lookup(conn, settings, domain_id, user.id)
    conn.commit()
    if created:
        enrich.dispatch(settings)
    response.status_code = 201 if created else 200
    state = conn.execute("SELECT state::text FROM app.enrich_job WHERE id = %s", (job_id,)).fetchone()[0]
    return {"job_id": job_id, "domain_id": domain_id, "state": state,
            "network_mode": netmode.effective(conn, settings).network_mode}
