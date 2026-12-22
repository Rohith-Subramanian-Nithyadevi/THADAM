"""Triage queue API (F15, ARCHITECTURE section 5): the records waiting for a person, highest risk first.

A record = one complaint x one website. `step` says who acts next, worked out from the stored decisions and approvals:
  to_decide   no decision yet, "needs further examination", or the Reviewer returned it
  to_approve  a final decision waits for a different Reviewer
  done        approved
Two more lists for the queue tabs (frontend Stage 6, B14), both part of "to_decide":
  returned    the Reviewer returned the latest decision
  further     the latest decision is "needs further examination"
Read only: Analyst, Reviewer and Auditor. Admin has no access to case data (C19). Websites without a score are listed
last and say so; they are never shown as low risk.
"""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app import scoring
from app.auth_api import CurrentUser, require_role
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["triage queue"])
readers = require_role("analyst", "reviewer", "auditor")
PAGE = 50



def _work(find: bool, score: bool) -> str:
    """Every matching record with who acts next, as the CTE `q`. Scores are read only when the question needs them,
    and once for both the counts and the page (tools/bench_queue.py measures it with 50,000 records)."""
    return f"""
WITH d AS (SELECT DISTINCT ON (record_id) record_id, id, resulting_state, website_type_code FROM app.review_decision
            WHERE action NOT IN ('add_remark', 'record_evidence') ORDER BY record_id, id DESC),
     a AS (SELECT DISTINCT ON (decision_id) decision_id, decision FROM app.approval WHERE subject_type = 'record'
            ORDER BY decision_id, id DESC),
     {"s AS MATERIALIZED (SELECT DISTINCT ON (indicator_id) indicator_id, "
      f"CASE WHEN level = 'low' AND coalesce(coverage_pct, 0) < {scoring.MIN_COVERAGE} THEN NULL ELSE level END AS level, "  # shown_level
      "red_flag_pct FROM app.score_run "
      "ORDER BY indicator_id, id DESC)," if score else ""}
     q AS MATERIALIZED (
    SELECT r.id, r.indicator_id AS ind_id, d.resulting_state::text AS state, d.website_type_code,
           CASE WHEN d.id IS NULL OR d.resulting_state = 'needs_examination' OR a.decision = 'returned'
                THEN 'to_decide' WHEN a.decision = 'approved' THEN 'done' ELSE 'to_approve' END AS step,
           coalesce(a.decision = 'returned', false) AS returned{", s.level, s.red_flag_pct" if score else ""}
      FROM app.record r
      LEFT JOIN d ON d.record_id = r.id
      LEFT JOIN a ON a.decision_id = d.id
      {"LEFT JOIN s ON s.indicator_id = r.indicator_id" if score else ""}
     WHERE (%(batch)s::bigint IS NULL OR r.batch_id = %(batch)s)
       {"AND (r.complaint_id IN (SELECT c.id FROM app.complaint c WHERE c.ncrp_ack_no ILIKE %(find)s) "
        "OR r.indicator_id IN (SELECT i.id FROM app.indicator i WHERE i.value_norm ILIKE %(find)s))" if find else ""}
       {"AND (%(level)s::text IS NULL OR s.level::text = %(level)s OR (%(level)s = 'not_scored' AND s.level IS NULL))"
        if score else ""}
)"""


STEPS = Literal["to_decide", "to_approve", "done", "all", "returned", "further"]
# Which rows of `q` one list holds. The queue and its export use the same words.
STEP_WHERE = ("(%(step)s = 'all' OR step = %(step)s OR (%(step)s = 'returned' AND returned) "
              "OR (%(step)s = 'further' AND state = 'needs_examination'))")

ORDER = {"risk": "level DESC NULLS LAST, red_flag_pct DESC NULLS LAST, id", "newest": "id DESC", "oldest": "id"}


def _like(text: str | None) -> str | None:
    text = (text or "").strip()
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" if text else None


@router.get("/records")
def queue(response: Response, step: STEPS = "to_decide",
          level: Literal["critical", "high", "medium", "low", "not_scored"] | None = None,
          batch_id: int | None = None, find: str | None = Query(default=None, max_length=200),
          sort: Literal["risk", "newest", "oldest"] = "risk", offset: int = Query(default=0, ge=0, le=1_000_000),
          limit: int = Query(default=PAGE, ge=1, le=200), user: CurrentUser = Depends(readers),
          conn: psycopg.Connection = Depends(get_db)) -> dict:
    args = {"batch": batch_id, "find": _like(find), "level": level, "step": step, "offset": offset, "limit": limit}
    conn.execute("SET LOCAL jit = off")  # compiling the query takes longer than running it
    rows = conn.execute(
        _work(args["find"] is not None, level is not None or sort == "risk") + f""",
        n AS (SELECT count(*) FILTER (WHERE step = 'to_decide') AS to_decide, count(*) FILTER (WHERE step = 'to_approve')
                     AS to_approve, count(*) FILTER (WHERE step = 'done') AS done, count(*) AS every,
                     count(*) FILTER (WHERE returned) AS returned,
                     count(*) FILTER (WHERE state = 'needs_examination') AS further FROM q),
        page AS (SELECT *, row_number() OVER (ORDER BY {ORDER[sort]}) AS pos FROM q
                  WHERE {STEP_WHERE} ORDER BY {ORDER[sort]} LIMIT %(limit)s OFFSET %(offset)s)
        SELECT p.id, c.ncrp_ack_no, i.id, i.type::text, i.value_norm, r.batch_id, r.created_at, p.step, p.returned,
               coalesce(p.state, app.record_state(p.id)::text), t.code, t.label_ps, t.label_ta, z.id, z.level::text,
               z.red_flag_pct, z.coverage_pct, z.triggered_count, z.evaluated_count, z.applicable_count,
               app.primary_status(i.id)::text, n.to_decide, n.to_approve, n.done, n.every, n.returned, n.further
          FROM n LEFT JOIN page p ON true LEFT JOIN app.record r ON r.id = p.id
          LEFT JOIN app.complaint c ON c.id = r.complaint_id LEFT JOIN app.indicator i ON i.id = r.indicator_id
          LEFT JOIN gov.website_type t ON t.code = p.website_type_code
          LEFT JOIN LATERAL (SELECT x.* FROM app.score_run x WHERE x.indicator_id = i.id ORDER BY x.id DESC LIMIT 1) z ON true
         ORDER BY p.pos""", args).fetchall()
    counts = dict(zip(("to_decide", "to_approve", "done", "all", "returned", "further"), rows[0][21:]))
    rows = [r for r in rows if r[0] is not None]  # no record matches: one row with the counts only
    response.headers["Cache-Control"] = "no-store"
    return {
        "counts": counts, "offset": offset, "limit": limit,
        "records": [{
            "id": r[0], "ncrp_ack_no": r[1], "website": {"id": r[2], "type": r[3], "value": r[4]},
            "batch_id": r[5], "created_at": r[6], "step": r[7], "returned": r[8], "state": r[9],
            "website_type": None if r[10] is None else {"code": r[10], "label_ps": r[11], "label_ta": r[12]},
            "score": None if r[13] is None else {
                "level": scoring.shown_level(r[14], r[16]), "red_flag_pct": None if r[15] is None else str(r[15]),
                "pct_label": scoring.pct_label(r[15]), "coverage_pct": None if r[16] is None else str(r[16]),
                "red_flags": r[17], "evaluated_criteria": r[18], "applicable_criteria": r[19]},
            "status": r[20]} for r in rows],
    }
