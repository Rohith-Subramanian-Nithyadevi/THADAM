"""Indicators API (F06): what the rules found in one complaint revision.

Analyst, Reviewer and Auditor (ARCHITECTURE §5). Values are returned as plain text for the screen to show as
text, never as live links. Snippets of complaint text are not returned here: reading complaint text goes
through the narrative endpoint, which is audited.

F07: each indicator says who proposed its role (`role_source`: "model" or "none"); a model's role is a
suggestion for a person to check. `role_pass` says whether the model has read this revision and how it went.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import extract, roles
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
        "s.extractor::text, s.role::text, s.llm_call_id IS NOT NULL FROM app.sighting s "
        "JOIN app.indicator i ON i.id = s.indicator_id "
        "WHERE s.complaint_revision_id = %s AND s.rules_version IN (%s, %s) "
        "ORDER BY s.source_field <> 'narrative', s.span_start NULLS LAST, s.source_field, i.type",
        (revision_id, extract.RULES_VERSION, roles.PROMPT_VERSION)).fetchall()
    rp = conn.execute("SELECT outcome, model_name, prompt_version, created_at FROM app.role_pass "
                      "WHERE complaint_revision_id = %s AND prompt_version = %s",
                      (revision_id, roles.PROMPT_VERSION)).fetchone()
    response.headers["Cache-Control"] = "no-store"
    return {
        "revision_id": revision_id, "rules_version": extract.RULES_VERSION, "extracted": extracted,
        "role_pass": None if rp is None else {"outcome": rp[0], "model": rp[1], "prompt_version": rp[2],
                                              "at": rp[3].isoformat()},
        "indicators": [{"indicator_id": r[0], "type": r[1], "value": r[2], "display": r[3], "source_field": r[4],
                        "span": [r[5], r[6]] if r[5] is not None else None, "extractor": r[7], "role": r[8],
                        "role_source": "model" if r[9] else "none"}
                       for r in rows],
    }
