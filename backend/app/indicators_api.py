"""Indicators API (F06): what the rules found in one complaint revision.

Analyst, Reviewer and Auditor (ARCHITECTURE §5). Values are returned as plain text for the screen to show as
text, never as live links. Snippets of complaint text are not returned here: reading complaint text goes
through the narrative endpoint, which is audited.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import extract
from app.auth_api import CurrentUser, require_role
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["indicators"])
readers = require_role("analyst", "reviewer", "auditor")


@router.get("/revisions/{revision_id}/indicators")
def revision_indicators(revision_id: int, response: Response, user: CurrentUser = Depends(readers),
                        conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.complaint_revision WHERE id = %s", (revision_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    extracted = conn.execute("SELECT 1 FROM app.extraction WHERE complaint_revision_id = %s AND rules_version = %s",
                             (revision_id, extract.RULES_VERSION)).fetchone() is not None
    rows = conn.execute(
        "SELECT i.id, i.type::text, i.value_norm, i.value_display, s.source_field, s.span_start, s.span_end, "
        "s.extractor::text, s.role::text FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
        "WHERE s.complaint_revision_id = %s AND s.rules_version = %s "
        "ORDER BY s.source_field <> 'narrative', s.span_start NULLS LAST, s.source_field, i.type",
        (revision_id, extract.RULES_VERSION)).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {
        "revision_id": revision_id, "rules_version": extract.RULES_VERSION, "extracted": extracted,
        "indicators": [{"indicator_id": r[0], "type": r[1], "value": r[2], "display": r[3], "source_field": r[4],
                        "span": [r[5], r[6]] if r[5] is not None else None, "extractor": r[7], "role": r[8]}
                       for r in rows],
    }
