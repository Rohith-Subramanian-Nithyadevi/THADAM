"""What one role needs on entering: the dashboard's facts (redesign, design document 2026-12-22 section 5).

Read-only. Case facts go to Analyst, Reviewer and Auditor; the Admin gets accounts, list ages and times only (C19).
Lab data is hidden by the database outside Lab mode, so nothing here filters it again.
"""

from __future__ import annotations

from datetime import timedelta

import psycopg

from app.triage_api import _work

NEXT = 8       # complaints or approvals shown; the counts beside them always cover all of them
WEEK = timedelta(days=7)
FEW = 3
# Only details said to be the scammer's count as "also in other complaints" (never the complainant's own).
SCAM_ROLES = ("scam_site", "scam_contact", "payment_destination")
_ALL = {"batch": None, "level": None}
# The website a record is about: its registrable domain, or the value as written when there is none.
_SITE = """(SELECT coalesce(max(dm.registrable), i.value_norm) FROM app.domain dm WHERE dm.indicator_id = i.id
            OR dm.indicator_id = (SELECT u.domain_id FROM app.url u WHERE u.indicator_id = i.id))"""


def analyst(conn: psycopg.Connection) -> dict:
    """The complaints to decide first: highest risk, then most money lost, then newest. One line per complaint."""
    rows = conn.execute(_work(False, True) + f""",
        u AS (SELECT DISTINCT ON (r.complaint_id) r.complaint_id, q.id AS record_id, q.ind_id, q.level, q.returned
                FROM q JOIN app.record r ON r.id = q.id WHERE q.step = 'to_decide'
               ORDER BY r.complaint_id, q.level DESC NULLS LAST, q.red_flag_pct DESC NULLS LAST, r.id),
        top AS (SELECT u.*, cr.id AS rev, cr.category, cr.sub_category, cr.fraud_amount, cr.complaint_datetime,
                       cr.incident_datetime, cr.district, count(*) OVER () AS total
                  FROM u JOIN LATERAL (SELECT * FROM app.complaint_revision x WHERE x.complaint_id = u.complaint_id
                                        ORDER BY x.id DESC LIMIT 1) cr ON true
                 ORDER BY u.level DESC NULLS LAST, cr.fraud_amount DESC NULLS LAST, u.complaint_id DESC LIMIT {NEXT})
        SELECT t.record_id, t.rev, c.ncrp_ack_no, t.category, t.sub_category, t.fraud_amount, t.complaint_datetime,
               t.incident_datetime, t.district, {_SITE}, t.level::text, t.returned, t.total
          FROM top t JOIN app.complaint c ON c.id = t.complaint_id JOIN app.indicator i ON i.id = t.ind_id
         ORDER BY t.level DESC NULLS LAST, t.fraud_amount DESC NULLS LAST, t.complaint_id DESC""", _ALL).fetchall()
    keys = ("record_id", "revision_id", "ack_no", "category", "sub_category", "amount", "complaint_at", "incident_at",
            "district", "website", "level", "returned")
    out = [dict(zip(keys, r)) for r in rows]
    for x in out:
        x["amount"] = None if x["amount"] is None else str(x["amount"])
    return {"complaints": rows[0][12] if rows else 0, "next": out,
            "shared": _shared(conn, out[0]["revision_id"]) if out else None}


def _shared(conn, revision_id: int) -> dict | None:
    """The scam detail of this complaint that the most other complaints also name; None when there is none."""
    row = conn.execute(
        "SELECT i.type::text, count(DISTINCT c2.complaint_id) AS n FROM app.sighting s "
        "JOIN app.complaint_revision c1 ON c1.id = s.complaint_revision_id JOIN app.indicator i ON i.id = s.indicator_id "
        "JOIN app.sighting s2 ON s2.indicator_id = i.id JOIN app.complaint_revision c2 ON c2.id = s2.complaint_revision_id "
        "WHERE s.complaint_revision_id = %s AND s.role::text = ANY(%s) AND c2.complaint_id <> c1.complaint_id "
        "GROUP BY i.id, i.type ORDER BY n DESC, i.id LIMIT 1", (revision_id, list(SCAM_ROLES))).fetchone()
    return None if row is None else {"type": row[0], "others": row[1]}


def reviewer(conn: psycopg.Connection, user_id) -> dict:
    """Decisions waiting for a second officer, longest wait first. The same rule as the database's maker-checker
    trigger: whoever decided on the record since its last approval may not approve it."""
    rows = conn.execute(_work(False, True) + f""",
        w AS (SELECT q.id, q.ind_id, q.level, d.id AS did FROM q JOIN d ON d.record_id = q.id WHERE q.step = 'to_approve'),
        m AS (SELECT w.*, EXISTS (SELECT 1 FROM app.review_decision r WHERE r.record_id = w.id
                    AND r.action NOT IN ('add_remark', 'record_evidence') AND r.decided_by = %(me)s
                    AND r.id > coalesce((SELECT max(p.decision_id) FROM app.approval p WHERE p.subject_type = 'record'
                                          AND p.subject_id = w.id AND p.decision = 'approved'), 0)) AS own FROM w),
        n AS (SELECT count(*) FILTER (WHERE NOT own) AS can, count(*) FILTER (WHERE own) AS own FROM m)
        SELECT n.can, n.own, m.id, {_SITE}, us.display_name,
               rd.resulting_state::text, ty.label_ps, ty.label_ta, rd.decided_at, m.level::text
          FROM n LEFT JOIN m ON NOT m.own LEFT JOIN app.review_decision rd ON rd.id = m.did
          LEFT JOIN app.indicator i ON i.id = m.ind_id LEFT JOIN app.app_user us ON us.id = rd.decided_by
          LEFT JOIN gov.website_type ty ON ty.code = rd.website_type_code
         ORDER BY rd.decided_at NULLS LAST, m.id LIMIT {NEXT}""", {**_ALL, "me": user_id}).fetchall()
    keys = ("record_id", "website", "decided_by", "state", "type_ps", "type_ta", "decided_at", "level")
    drafts = conn.execute("SELECT count(*) FROM cfg.rule_config WHERE state = 'draft' AND authored_by IS NOT NULL "
                          "AND authored_by <> %s", (user_id,)).fetchone()[0]
    return {"can_approve": rows[0][0], "own_waiting": rows[0][1],
            "approvals": [dict(zip(keys, r[2:])) for r in rows if r[2] is not None],
            "rule_drafts": drafts, "growing": _growing(conn)}


def _growing(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT c.id, c.created_at, count(*) FILTER (WHERE m.added_at >= now() - %s), count(*) FROM app.campaign c "
        "JOIN app.campaign_member m ON m.campaign_id = c.id AND m.removed_at IS NULL WHERE c.status = 'open' "
        "GROUP BY c.id HAVING count(*) FILTER (WHERE m.added_at >= now() - %s) > 0 ORDER BY 3 DESC, c.id DESC LIMIT %s",
        (WEEK, WEEK, FEW)).fetchall()
    return [{"id": i, "code": f"CMP-{made.year}-{i:04d}", "added": a, "websites": n} for i, made, a, n in rows]


def auditor(conn: psycopg.Connection) -> dict:
    """Counts from the audit log. Opening text is counted per person so that an unusual number stands out; it is a
    count, not an accusation."""
    last = conn.execute("SELECT occurred_at, (payload->>'valid')::boolean, (payload->>'checked')::bigint FROM audit.event "
                        "WHERE action = 'audit.chain_verified' ORDER BY seq DESC LIMIT 1").fetchone()
    week = dict(conn.execute("SELECT action, count(*) FROM audit.event WHERE occurred_at >= now() - %s AND action IN "
                             "('review.decision', 'review.approval', 'narrative.view', 'access.denied', "
                             "'auth.login_failed') GROUP BY 1", (WEEK,)).fetchall())
    most = conn.execute("SELECT u.display_name, count(*) FROM audit.event e JOIN app.app_user u ON u.id = e.actor_id "
                        "WHERE e.action = 'narrative.view' AND e.occurred_at >= now() - %s GROUP BY u.id "
                        "ORDER BY 2 DESC, 1 LIMIT 1", (WEEK,)).fetchone()
    sealed = conn.execute(f"SELECT b.id, b.record_id, b.created_at, {_SITE} FROM app.evidence_bundle b "
                          "JOIN app.record r ON r.id = b.record_id JOIN app.indicator i ON i.id = r.indicator_id "
                          "ORDER BY b.id DESC LIMIT %s", (FEW,)).fetchall()
    return {"chain": None if last is None else {"at": last[0], "valid": last[1], "checked": last[2]},
            "week": {"decisions": week.get("review.decision", 0), "approvals": week.get("review.approval", 0),
                     "text_opened": week.get("narrative.view", 0), "refused": week.get("access.denied", 0),
                     "failed_sign_ins": week.get("auth.login_failed", 0)},
            "most_opened": None if most is None else {"name": most[0], "count": most[1]},
            "bundles": [dict(zip(("id", "record_id", "created_at", "website"), r)) for r in sealed]}


def admin(conn: psycopg.Connection) -> dict:
    locked, unset = conn.execute("SELECT count(*) FILTER (WHERE locked_until > now()), "
                                 "count(*) FILTER (WHERE NOT totp_enabled) FROM app.app_user WHERE is_active").fetchone()
    since = conn.execute("SELECT max(occurred_at) FROM audit.event WHERE action = 'network.switched'").fetchone()[0]
    return {"accounts": {"locked": locked, "not_set_up": unset}, "mode_since": since}
