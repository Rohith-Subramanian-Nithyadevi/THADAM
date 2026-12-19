"""Indicators API (F06): what the rules found in one complaint revision.

Analyst, Reviewer and Auditor (ARCHITECTURE §5). Values are returned as plain text for the screen to show as
text, never as live links. Snippets of complaint text are not returned here: reading complaint text goes
through the narrative endpoint, which is audited.

F07: each indicator says who proposed its role (`role_source`: "model", "form" = fixed by code from the portal or
suspect field it was typed into (14 Dec 2026), or "none"); a model's role is a
suggestion for a person to check. `role_pass` says whether the model has read this revision and how it went.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response

from app import extract, roles
from app.auth_api import CurrentUser, require_role
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["indicators"])
readers = require_role("analyst", "reviewer", "auditor")


@router.get("/indicators/{indicator_id}/correlation")
def indicator_correlation(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                          conn: psycopg.Connection = Depends(get_db)) -> dict:
    """F08: one primary status by precedence plus secondary tags, the facts behind them, how often complaints
    mentioned it, its domain parts, and every look-alike with the similarity that fired and its score."""
    ind = conn.execute("SELECT id, type::text, value_norm, value_display FROM app.indicator WHERE id = %s",
                       (indicator_id,)).fetchone()
    if ind is None:
        raise HTTPException(status_code=404, detail="not_found")
    primary, tags = conn.execute("SELECT app.primary_status(%s)::text, app.status_tags(%s)::text[]",
                                 (indicator_id, indicator_id)).fetchone()
    facts = conn.execute(
        "SELECT f.status::text, f.source, f.reason, f.valid_from FROM app.indicator_status_fact f "
        "JOIN cfg.status_precedence p ON p.status = f.status WHERE f.indicator_id = %s AND f.valid_to IS NULL "
        "ORDER BY p.rank DESC, f.valid_from", (indicator_id,)).fetchall()
    reports = conn.execute(
        "SELECT count(DISTINCT cr.complaint_id), count(DISTINCT br.batch_id), min(b.uploaded_at), max(b.uploaded_at) "
        "FROM app.sighting s JOIN app.complaint_revision cr ON cr.id = s.complaint_revision_id "
        "JOIN app.batch_row br ON br.complaint_revision_id = s.complaint_revision_id "
        "JOIN app.batch b ON b.id = br.batch_id WHERE s.indicator_id = %s", (indicator_id,)).fetchone()
    dom = conn.execute("SELECT registrable, label, suffix, unicode_form, skeleton, label_len FROM app.domain "
                       "WHERE indicator_id = %s", (indicator_id,)).fetchone()
    url = conn.execute("SELECT scheme, host, path, query_kept, domain_id FROM app.url WHERE indicator_id = %s",
                       (indicator_id,)).fetchone()
    looks = conn.execute(
        "SELECT m.matched_domain, m.method::text, m.score, b.name, 'resembles' FROM app.lookalike_current m "
        "LEFT JOIN cfg.brand b ON b.id = m.brand_id WHERE m.indicator_id = %(id)s "
        "UNION ALL "
        "SELECT d.registrable, m.method::text, m.score, NULL, 'resembled_by' FROM app.lookalike_current m "
        "JOIN app.domain d ON d.indicator_id = m.indicator_id WHERE m.matched_indicator_id = %(id)s "
        "ORDER BY 3 DESC, 1, 2", {"id": indicator_id}).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {
        "indicator": {"id": ind[0], "type": ind[1], "value": ind[2], "display": ind[3]},
        "status": {"primary": primary, "secondary": list(tags),
                   "facts": [{"status": f[0], "source": f[1], "reason": f[2], "since": f[3].isoformat()}
                             for f in facts]},
        "reports": {"complaints": reports[0], "batches": reports[1],
                    "first": reports[2].isoformat() if reports[2] else None,
                    "last": reports[3].isoformat() if reports[3] else None},
        "domain": None if dom is None else {"registrable": dom[0], "label": dom[1], "suffix": dom[2],
                                            "unicode_form": dom[3], "skeleton": dom[4], "label_len": dom[5]},
        "url": None if url is None else {"scheme": url[0], "host": url[1], "path": url[2], "query": url[3],
                                         "domain_indicator_id": url[4]},
        "lookalikes": [{"domain": r[0], "method": r[1], "score": float(r[2]), "brand": r[3], "direction": r[4]}
                       for r in looks],
    }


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
                        "role_source": "model" if r[9] else ("form" if r[8] != "unknown" else "none")}
                       for r in rows],
    }
