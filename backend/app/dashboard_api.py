"""Frontend Stage 7 (DECISIONS C59): three read-only routes for the Today screen, the global search box and the
Reference lists screen. Nothing here writes, queues work or changes a stored value.

  GET /dashboard         B4  counts for Today. Analyst, Reviewer, Auditor: the case counts (the same rules as the
                             review queue, alerts, notices). Admin: system counts only, no case data (C19).
  GET /search?q=         B8  grouped hits: complaints (acknowledgement number), websites, other identifiers, draft
                             notices, campaigns. Analyst, Reviewer, Auditor; at most 5 hits per group, with the total.
  GET /config/reference  B9  the lists THADAM works from, read only: website types (PS), fraud types (PLACEHOLDER),
                             payment modes (PS), link types, status order, visit outcomes, monitoring change types and
                             levels (PLACEHOLDER), brands and allow list (PLACEHOLDER). Admin, Reviewer, Auditor.
"""

from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app import campaign, desk, roles
from app.auth_api import CurrentUser, require_role
from app.db import get_db
from app.triage_api import _like, _work

router = APIRouter(prefix="/api/v1", tags=["today, search and reference lists"])
everyone = require_role("analyst", "reviewer", "auditor", "admin")
readers = require_role("analyst", "reviewer", "auditor")
reference_readers = require_role("reviewer", "auditor", "admin")

LEVELS = ("critical", "high", "medium", "low", "not_scored")
RECENT_BATCHES = 5
VISIT_WINDOW = timedelta(hours=24)
SEARCH_PER_GROUP = 5
WEBSITE_TYPES = ("url", "domain")


def _visits(conn, since: datetime) -> dict:
    """Visits that ended in the window, by outcome. Anything but success means the site could not be checked:
    that is Unknown, never safe."""
    rows = conn.execute("SELECT outcome::text, count(*) FROM app.capture WHERE finished_at >= %s GROUP BY 1",
                        (since,)).fetchall()
    by = {o: n for o, n in rows}
    ok = by.pop("success", 0)
    return {"since": since.isoformat(), "succeeded": ok, "failed": sum(by.values()),
            "by_outcome": dict(sorted(by.items(), key=lambda kv: (-kv[1], kv[0])))}


def _batches(conn) -> list[dict]:
    rows = conn.execute("SELECT id, file_name, state::text, row_count, ok_count, quarantined_count, error_count, "
                        "uploaded_at, completed_at, is_synthetic FROM app.batch ORDER BY id DESC LIMIT %s",
                        (RECENT_BATCHES,)).fetchall()
    keys = ("id", "file_name", "state", "rows", "ok", "quarantined", "errors", "uploaded_at", "completed_at",
            "synthetic")
    return [dict(zip(keys, r)) for r in rows]


@router.get("/dashboard")
def dashboard(response: Response, user: CurrentUser = Depends(everyone),
              conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(timezone.utc)
    out: dict = {"read_at": now.isoformat(), "view": "system" if user.role == "admin" else "cases",
                 "ai": {"waiting": roles.waiting(conn)}, "visits": _visits(conn, now - VISIT_WINDOW)}
    if user.role == "admin":
        # The Admin keeps the system running and sees no case data (C19): states and times only, no file names.
        states = conn.execute("SELECT state::text, count(*) FROM app.batch GROUP BY 1").fetchall()
        last = conn.execute("SELECT state::text, uploaded_at FROM app.batch ORDER BY id DESC LIMIT 1").fetchone()
        out["batches"] = {"by_state": dict(states),
                          "last": None if last is None else {"state": last[0], "uploaded_at": last[1]}}
        out["desk"] = desk.admin(conn)
        return out

    conn.execute("SET LOCAL jit = off")
    n = conn.execute(_work(False, True) + """
        SELECT count(*) FILTER (WHERE step = 'to_decide'), count(*) FILTER (WHERE step = 'to_approve'),
               count(*) FILTER (WHERE returned), count(*) FILTER (WHERE state = 'needs_examination'),
               count(*) FILTER (WHERE step = 'done'), count(*),
               count(*) FILTER (WHERE step = 'to_decide' AND level = 'critical'),
               count(*) FILTER (WHERE step = 'to_decide' AND level = 'high'),
               count(*) FILTER (WHERE step = 'to_decide' AND level = 'medium'),
               count(*) FILTER (WHERE step = 'to_decide' AND level = 'low'),
               count(*) FILTER (WHERE step = 'to_decide' AND level IS NULL) FROM q""",
                     {"batch": None, "level": None}).fetchone()
    out["review"] = {**dict(zip(("to_decide", "to_approve", "returned", "further", "done", "all"), n[:6])),
                     "to_decide_by_level": dict(zip(LEVELS, n[6:]))}

    alerts = dict(conn.execute("SELECT severity, count(*) FROM app.alert WHERE state = 'open' GROUP BY 1").fetchall())
    watched, due = conn.execute("SELECT count(*), min(next_due_at) FROM app.monitor_target WHERE active").fetchone()
    out["monitoring"] = {"open_alerts": sum(alerts.values()),
                         "by_level": {k: alerts.get(k, 0) for k in ("high", "medium", "low")},
                         "watched": watched, "next_check_at": due}

    # The same rule as the notice view: a draft whose files are written and that has no approval decision yet.
    waiting = conn.execute("SELECT count(*) FROM app.notice n JOIN app.notice_file f ON f.notice_id = n.id "
                           "WHERE f.docx_sha256 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM app.approval a "
                           "WHERE a.subject_type = 'notice' AND a.subject_id = n.id)").fetchone()[0]
    out["notices"] = {"waiting_approval": waiting}
    out["batches"] = _batches(conn)
    out["desk"] = (desk.analyst(conn) if user.role == "analyst" else desk.reviewer(conn, user.id)
                   if user.role == "reviewer" else desk.auditor(conn))
    return out


@router.get("/search")
def search(response: Response, q: str = Query(min_length=2, max_length=200), user: CurrentUser = Depends(readers),
           conn: psycopg.Connection = Depends(get_db)) -> dict:
    """The text is matched as written anywhere in the value (no wildcards). Every group says how many it found in
    all and shows the first few, so a long list is never cut off without saying so."""
    response.headers["Cache-Control"] = "no-store"
    like = _like(q)
    if like is None:  # only spaces
        return {"q": q, "groups": {g: {"total": 0, "hits": []} for g in
                                   ("complaints", "websites", "identifiers", "notices", "campaigns")}}
    args = {"like": like, "n": SEARCH_PER_GROUP, "sites": list(WEBSITE_TYPES)}

    def group(count_sql: str, rows_sql: str, keys: tuple[str, ...], shape=lambda d: d) -> dict:
        total = conn.execute(count_sql, args).fetchone()[0]
        rows = conn.execute(rows_sql, args).fetchall() if total else []
        return {"total": total, "hits": [shape(dict(zip(keys, r))) for r in rows]}

    out = {
        "complaints": group(
            "SELECT count(*) FROM app.complaint WHERE ncrp_ack_no ILIKE %(like)s",
            "SELECT c.ncrp_ack_no, (SELECT max(r.id) FROM app.complaint_revision r WHERE r.complaint_id = c.id), "
            "c.is_synthetic FROM app.complaint c WHERE c.ncrp_ack_no ILIKE %(like)s ORDER BY c.id DESC LIMIT %(n)s",
            ("ncrp_ack_no", "revision_id", "synthetic")),
        "websites": group(
            "SELECT count(*) FROM app.indicator WHERE type::text = ANY(%(sites)s) AND value_norm ILIKE %(like)s",
            "SELECT id, type::text, value_norm FROM app.indicator WHERE type::text = ANY(%(sites)s) "
            "AND value_norm ILIKE %(like)s ORDER BY length(value_norm), value_norm LIMIT %(n)s",
            ("id", "type", "value")),
        "identifiers": group(
            "SELECT count(*) FROM app.indicator WHERE NOT type::text = ANY(%(sites)s) AND value_norm ILIKE %(like)s",
            "SELECT id, type::text, value_norm FROM app.indicator WHERE NOT type::text = ANY(%(sites)s) "
            "AND value_norm ILIKE %(like)s ORDER BY length(value_norm), value_norm LIMIT %(n)s",
            ("id", "type", "value")),
        "notices": group(
            "SELECT count(*) FROM app.notice WHERE ref_no ILIKE %(like)s",
            "SELECT id, ref_no FROM app.notice WHERE ref_no ILIKE %(like)s ORDER BY id DESC LIMIT %(n)s",
            ("id", "ref_no")),
        "campaigns": group(
            "SELECT count(DISTINCT m.campaign_id) FROM app.campaign_member m JOIN app.indicator i "
            "ON i.id = m.indicator_id WHERE m.removed_at IS NULL AND i.value_norm ILIKE %(like)s",
            "SELECT c.id, c.created_at, c.status, (SELECT i.value_norm FROM app.campaign_member m JOIN app.indicator i "
            "ON i.id = m.indicator_id WHERE m.campaign_id = c.id AND m.removed_at IS NULL AND i.value_norm ILIKE "
            "%(like)s ORDER BY i.value_norm LIMIT 1) FROM app.campaign c WHERE c.id IN (SELECT m.campaign_id FROM "
            "app.campaign_member m JOIN app.indicator i ON i.id = m.indicator_id WHERE m.removed_at IS NULL AND "
            "i.value_norm ILIKE %(like)s) ORDER BY c.id DESC LIMIT %(n)s",
            ("id", "created_at", "status", "website"),
            lambda d: {"id": d["id"], "code": campaign.code(d["id"], d["created_at"]), "status": d["status"],
                       "website": d["website"]}),
    }
    return {"q": q, "groups": out}


@router.get("/config/reference")
def reference(response: Response, user: CurrentUser = Depends(reference_readers),
              conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"

    def rows(sql: str, keys: tuple[str, ...]) -> list[dict]:
        return [dict(zip(keys, r)) for r in conn.execute(sql).fetchall()]

    return {
        "website_types": rows("SELECT code, label_ps, label_ta, is_official, active FROM gov.website_type ORDER BY sort",
                              ("code", "label_ps", "label_ta", "official", "active")),
        "fraud_categories": rows("SELECT code, label, label_ta, is_placeholder FROM gov.fraud_category ORDER BY sort",
                                 ("code", "label", "label_ta", "placeholder")),
        "fraud_types": rows("SELECT code, category_code, label, label_ta, is_placeholder, active FROM gov.fraud_type "
                            "ORDER BY sort", ("code", "category", "label", "label_ta", "placeholder", "active")),
        "payment_modes": rows("SELECT code, label_ps, label_ta FROM cfg.payment_mode ORDER BY sort",
                              ("code", "label_ps", "label_ta")),
        "link_types": rows("SELECT code, strength, description_en, description_ta FROM cfg.edge_type "
                           "ORDER BY strength, code", ("code", "strength", "description_en", "description_ta")),
        "status_order": rows("SELECT status::text, rank FROM cfg.status_precedence ORDER BY rank DESC",
                             ("status", "rank")),
        "visit_outcomes": [{"code": c, "sort": i} for i, (c,) in enumerate(conn.execute(
            "SELECT unnest(enum_range(NULL::app.capture_outcome))::text").fetchall(), 1)],
        "change_types": rows("SELECT code, name_en, name_ta, severity, is_placeholder FROM cfg.change_type ORDER BY sort",
                             ("code", "name_en", "name_ta", "level", "placeholder")),
        "brands": rows("SELECT name, sector, legit_domains, keywords, is_synthetic, active FROM cfg.brand ORDER BY name",
                       ("name", "sector", "domains", "keywords", "synthetic", "active")),
        "allow_list": rows("SELECT e.value_norm, b.name, e.source, e.is_synthetic, e.active FROM cfg.allow_list_entry e "
                           "LEFT JOIN cfg.brand b ON b.id = e.brand_id ORDER BY e.value_norm",
                           ("domain", "brand", "source", "synthetic", "active")),
    }
