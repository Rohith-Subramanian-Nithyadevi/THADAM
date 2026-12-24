"""The officer's list of complaints, and one decision per website (redesign, design document 2026-12-22 sections 7, 10).

A complaint naming https://shop.example/offer has two PS records: the address and its domain. The records stay as they
are and exports still list each one. Here, records of one complaint that share a registrable domain are one website, and
a decision or approval on it is stored for each of those records in one transaction: all or none, each one audited.
Nothing here weakens review.py: every row goes through its checks and the database's maker-checker trigger.
"""

from __future__ import annotations

import psycopg

from app import review, scoring
from app.triage_api import _like, _work

LEVELS = ("low", "medium", "high", "critical")
# Which complaints one filter holds. A complaint is finished only when every website in it is.
SHOW = {
    "all": "true",
    "to_decide": "status = 'to_decide'",
    "returned": "returned",
    "to_approve": "status = 'to_approve'",
    "further": "further",
    "done": "status = 'done'",
    "no_website": "status = 'no_website'",
}
# The website a record belongs to: its registrable domain, or the value as written when there is none (an IP address).
SITE = """(SELECT coalesce(max(dm.registrable), i.value_norm) FROM app.domain dm WHERE dm.indicator_id = i.id
           OR dm.indicator_id = (SELECT u.domain_id FROM app.url u WHERE u.indicator_id = i.id))"""

LIST = _work(False, False) + """,
    p AS (SELECT DISTINCT ON (cr.complaint_id) cr.complaint_id, br.batch_id, br.row_no, br.complaint_revision_id AS rev
            FROM app.batch_row br JOIN app.complaint_revision cr ON cr.id = br.complaint_revision_id
            JOIN app.batch bf ON bf.id = br.batch_id  -- leaves out the files hidden outside Lab mode (C64)
           WHERE (%(batch)s::bigint IS NULL OR br.batch_id = %(batch)s) ORDER BY cr.complaint_id, br.id DESC),
    g AS (SELECT r.complaint_id, count(*) AS records, bool_or(q.step = 'to_decide') AS open,
                 bool_or(q.step = 'to_approve') AS wait, bool_or(q.returned) AS returned,
                 bool_or(q.state = 'needs_examination') AS further
            FROM q JOIN app.record r ON r.id = q.id GROUP BY 1),
    x AS (SELECT p.*, coalesce(g.returned, false) AS returned, coalesce(g.further, false) AS further,
                 CASE WHEN g.open THEN 'to_decide' WHEN g.wait THEN 'to_approve' WHEN g.records > 0 THEN 'done'
                      WHEN EXISTS (SELECT 1 FROM app.work_item w WHERE w.subject_type = 'batch' AND w.subject_id = p.batch_id
                                    AND w.stage = 'correlate' AND w.state = 'done') THEN 'no_website'
                      ELSE 'reading' END AS status
            FROM p LEFT JOIN g ON g.complaint_id = p.complaint_id
           WHERE %(find)s::text IS NULL
              OR p.complaint_id IN (SELECT c.id FROM app.complaint c WHERE c.ncrp_ack_no ILIKE %(find)s)
              OR p.rev IN (SELECT s.complaint_revision_id FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id
                            WHERE i.value_norm ILIKE %(find)s))"""


# Complaints with a website that nobody has decided and whose latest check says high or critical.
HIGH = """p.complaint_id IN (SELECT r.complaint_id FROM q JOIN app.record r ON r.id = q.id
             JOIN (SELECT DISTINCT ON (indicator_id) indicator_id, level FROM app.score_run ORDER BY indicator_id, id DESC) z
               ON z.indicator_id = r.indicator_id WHERE q.step = 'to_decide' AND z.level::text IN ('high', 'critical'))"""


def _listed(show: str, batch: int | None, find: str | None, high: bool) -> tuple[str, dict]:
    """The list `x` of every complaint that fits the file, the search and the high-risk tick."""
    if show not in SHOW:
        raise ValueError(show)
    # The records of a complaint count wherever they were first named, so only the file list `p` is narrowed.
    sql = LIST.replace("(%(batch)s::bigint IS NULL OR r.batch_id = %(batch)s)", "true", 1)
    if high:
        sql = sql.replace("WHERE %(find)s::text IS NULL", f"WHERE {HIGH} AND (%(find)s::text IS NULL", 1)[:-1] + "))"
    return sql, {"batch": batch, "find": _like(find)}


def chosen(conn: psycopg.Connection, show: str, batch: int | None, find: str | None, high: bool, most: int) -> list[int]:
    """The latest version of every complaint one filter holds, in the order of the list; at most `most` (F30b)."""
    sql, args = _listed(show, batch, find, high)
    conn.execute("SET LOCAL jit = off")
    return [r[0] for r in conn.execute(sql + f""" SELECT coalesce(v.id, x.rev) FROM x JOIN app.complaint c ON c.id = x.complaint_id
        LEFT JOIN app.complaint_revision v ON v.id = c.latest_revision_id  -- not there when only Lab mode shows it
        WHERE {SHOW[show]} ORDER BY x.batch_id DESC, x.row_no LIMIT %(lim)s""", {**args, "lim": most}).fetchall()]


def page(conn: psycopg.Connection, show: str, batch: int | None, find: str | None, offset: int, limit: int,
         high: bool = False, user_id=None) -> dict:
    """Newest file first, then the order of the file. The counts cover every filter for the same file and search.
    `latest_report`: the newest report this person made of the latest version (F30b), so that a row never offers a colleague's."""
    sql, args = _listed(show, batch, find, high)
    args |= {"off": offset, "lim": limit, "me": user_id}
    conn.execute("SET LOCAL jit = off")
    rows = conn.execute(sql + ", n AS (SELECT " + ", ".join(
        f"count(*) FILTER (WHERE {cond}) AS n_{key}" for key, cond in SHOW.items()) + f""" FROM x),
        o AS (SELECT * FROM x WHERE {SHOW[show]} ORDER BY batch_id DESC, row_no OFFSET %(off)s LIMIT %(lim)s)
        SELECT {", ".join("n.n_" + k for k in SHOW)}, o.complaint_id, o.rev, c.ncrp_ack_no, o.batch_id, b.file_name, o.row_no,
               o.status, o.returned, o.further, cr.category, cr.sub_category, cr.fraud_amount, cr.complaint_datetime,
               cr.incident_datetime, cr.district, c.is_synthetic, coalesce(lr.id, o.rev),
               (CASE WHEN lr.id IS NULL THEN cr.narrative_enc ELSE lr.narrative_enc END) IS NOT NULL,
               CASE WHEN rp.id IS NOT NULL THEN jsonb_build_object('id', rp.id, 'state', rp.state, 'created_at', rp.created_at) END
          FROM n LEFT JOIN o ON true LEFT JOIN app.complaint c ON c.id = o.complaint_id
          LEFT JOIN app.complaint_revision cr ON cr.id = o.rev LEFT JOIN app.batch b ON b.id = o.batch_id
          LEFT JOIN app.complaint_revision lr ON lr.id = c.latest_revision_id
          LEFT JOIN LATERAL (SELECT r.id, r.state, r.created_at FROM app.report r WHERE r.complaint_id = c.id
                               AND r.revision_id = coalesce(lr.id, o.rev) AND r.created_by = %(me)s AND r.state <> 'cancelled'
                              ORDER BY r.id DESC LIMIT 1) rp ON true
         ORDER BY o.batch_id DESC, o.row_no""", args).fetchall()
    k = len(SHOW)
    keys = ("id", "revision_id", "ack_no", "batch_id", "file_name", "row_no", "status", "returned", "further", "category",
            "sub_category", "amount", "complaint_at", "incident_at", "district", "synthetic", "latest_revision_id", "has_text",
            "latest_report")
    out = [dict(zip(keys, r[k:])) for r in rows if r[k] is not None]
    sites = websites(conn, [c["id"] for c in out])
    for c in out:
        c["number"] = c["row_no"] - 1  # row 1 of the file holds the column headings
        c["amount"] = None if c["amount"] is None else str(c["amount"])
        c["websites"] = sites.get(c["id"], [])
    return {"counts": dict(zip(SHOW, rows[0][:k])), "offset": offset, "limit": limit, "complaints": out}


def websites(conn: psycopg.Connection, complaints: list[int]) -> dict[int, list[dict]]:
    """Per complaint, each website once with the records behind it. `level` is the highest shown level of its records;
    None means not enough was checked, never "safe"."""
    rows = conn.execute(f"""
        SELECT r.complaint_id, r.id, i.id, i.type::text, i.value_norm, {SITE}, app.record_state(r.id)::text, d.id, a.decision::text,
               d.resulting_state::text, d.website_type_code, d.fraud_type_code,
               CASE WHEN z.level = 'low' AND coalesce(z.coverage_pct, 0) < {scoring.MIN_COVERAGE} THEN NULL
                    ELSE z.level::text END, z.red_flag_pct
          FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id
          LEFT JOIN LATERAL (SELECT * FROM app.review_decision v WHERE v.record_id = r.id
                               AND v.action NOT IN ('add_remark', 'record_evidence') ORDER BY v.id DESC LIMIT 1) d ON true
          LEFT JOIN LATERAL (SELECT decision FROM app.approval p WHERE p.subject_type = 'record' AND p.decision_id = d.id
                              ORDER BY p.id DESC LIMIT 1) a ON true
          LEFT JOIN LATERAL (SELECT level, coverage_pct, red_flag_pct FROM app.score_run x WHERE x.indicator_id = i.id
                              ORDER BY x.id DESC LIMIT 1) z ON true
         WHERE r.complaint_id = ANY(%s) ORDER BY r.complaint_id, r.id""", (complaints,)).fetchall()
    out: dict[int, dict[str, dict]] = {}
    for cid, rid, ind, type_, value, site, state, did, approval, deciding, wtype, ftype, level, pct in rows:
        step = ("to_decide" if did is None or deciding == "needs_examination" or approval == "returned"
                else "done" if approval == "approved" else "to_approve")
        w = out.setdefault(cid, {}).setdefault(site, {"site": site, "level": None, "records": []})
        w["records"].append({"id": rid, "website_id": ind, "type": type_, "value": value, "state": state, "step": step,
                             "returned": approval == "returned", "website_type": wtype, "fraud_type": ftype,
                             "level": level, "red_flag_pct": None if pct is None else str(pct)})
    for by_site in out.values():
        for w in by_site.values():
            recs = w["records"]
            # The record to open: the one with the most to show (highest risk, then the full address).
            best = max(recs, key=lambda r: (LEVELS.index(r["level"]) if r["level"] in LEVELS else -1, r["type"] == "url"))
            w["level"], w["record_id"] = best["level"], best["id"]
            w["same"] = len({(r["step"], r["state"], r["website_type"], r["fraud_type"]) for r in recs}) == 1
            steps = {r["step"] for r in recs}
            w["step"] = next(s for s in ("to_decide", "to_approve", "done") if s in steps)
    return {cid: list(by_site.values()) for cid, by_site in out.items()}


def _group(conn: psycopg.Connection, complaint_id: int, record_id: int) -> list[int]:
    """The records of the website that `record_id` belongs to, all locked, always in the same order."""
    for w in websites(conn, [complaint_id]).get(complaint_id, []):
        ids = sorted(r["id"] for r in w["records"])
        if record_id in ids:
            for rid in ids:
                review._lock(conn, rid)
            return ids
    raise review.Refused(404, "not_found")


def decide(conn: psycopg.Connection, complaint_id: int, record_id: int, user_id, action: str, website_type: str | None,
           remarks: str | None, evidence: list[str], fraud_type: str | None) -> list[dict]:
    """One officer decision for every record of the website. The chosen record takes the action as given. The AI may have
    suggested something else, or nothing, for another record of it: that one gets the PS action that is true for it, with
    the same types, so "accept" is only ever stored where the AI really said the same."""
    ids = _group(conn, complaint_id, record_id)
    did, state = review.decide(conn, record_id, user_id, action, website_type, remarks, evidence, fraud_type)
    out = [{"record_id": record_id, "decision_id": did, "state": state, "action": action}]
    types = conn.execute("SELECT website_type_code, fraud_type_code FROM app.review_decision WHERE id = %s", (did,)).fetchone()
    for rid in ids:
        if rid == record_id:
            continue
        act, wt, ft = action, website_type, fraud_type
        if action in ("accept", "modify", "select_other_category"):
            prop = review._proposal(conn, rid)
            ai = (review._top(prop[1]), review._top(prop[2])) if prop else None
            wt, ft = types
            if ai and ai[0] and ai == types and action != "select_other_category":
                act, wt, ft = "accept", None, None
            elif ai and ai[0] and ai[0] != wt and action != "select_other_category":
                act = "modify"
            else:
                act = "select_other_category"
        did, state = review.decide(conn, rid, user_id, act, wt, remarks, evidence, ft)
        out.append({"record_id": rid, "decision_id": did, "state": state, "action": act})
    return out


def approve(conn: psycopg.Connection, complaint_id: int, record_id: int, user_id, decision: str, remark: str | None) -> list[dict]:
    """Approve or send back every record of the website that waits. If this Reviewer may not approve one of them, the
    refusal is raised and the caller rolls all of them back."""
    out, nothing = [], None
    for rid in _group(conn, complaint_id, record_id):
        try:
            out.append({"record_id": rid, "approval_id": review.approve(conn, rid, user_id, decision, remark)})
        except review.Refused as exc:
            if exc.code != "nothing_to_approve":
                raise
            nothing = exc
    if not out:
        raise nothing
    return out


def approvals(conn: psycopg.Connection, user_id, offset: int = 0, limit: int = 25) -> dict:
    """Websites with a decision waiting for a second officer: first those this Reviewer may approve, longest wait first,
    then those they decided themself. The same rule as the database's maker-checker trigger: whoever decided on a record
    since its last approval may not approve it. A website is one line, and `own` if that holds for any record of it."""
    rows = conn.execute(_work(False, True) + f""",
        m AS (SELECT q.id, q.level, d.id AS did, r.complaint_id, i.type::text = 'url' AS is_url, {SITE} AS site,
                     EXISTS (SELECT 1 FROM app.review_decision v WHERE v.record_id = q.id
                        AND v.action NOT IN ('add_remark', 'record_evidence') AND v.decided_by = %(me)s
                        AND v.id > coalesce((SELECT max(p.decision_id) FROM app.approval p WHERE p.subject_type = 'record'
                                              AND p.subject_id = q.id AND p.decision = 'approved'), 0)) AS own
                FROM q JOIN d ON d.record_id = q.id JOIN app.record r ON r.id = q.id JOIN app.indicator i ON i.id = q.ind_id
               WHERE q.step = 'to_approve'),
        g AS (SELECT complaint_id, site, bool_or(own) AS own, max(level) AS level, max(did) AS did, count(*) AS records,
                     (array_agg(id ORDER BY level DESC NULLS LAST, is_url DESC, id))[1] AS rid FROM m GROUP BY 1, 2),
        n AS (SELECT count(*) FILTER (WHERE NOT own) AS can, count(*) FILTER (WHERE own) AS own FROM g)
        SELECT n.can, n.own, g.rid, g.complaint_id, c.latest_revision_id, c.ncrp_ack_no, g.site, g.records, g.own,
               us.display_name, rd.resulting_state::text, ty.label_ps, ty.label_ta, rd.decided_at, rd.remarks, g.level::text
          FROM n LEFT JOIN g ON true LEFT JOIN app.review_decision rd ON rd.id = g.did
          LEFT JOIN app.complaint c ON c.id = g.complaint_id LEFT JOIN app.app_user us ON us.id = rd.decided_by
          LEFT JOIN gov.website_type ty ON ty.code = rd.website_type_code
         ORDER BY g.own NULLS LAST, rd.decided_at, g.rid OFFSET %(off)s LIMIT %(lim)s""",
        {"batch": None, "level": None, "me": user_id, "off": offset, "lim": limit}).fetchall()
    keys = ("record_id", "complaint_id", "revision_id", "ack_no", "website", "records", "own", "decided_by", "state", "type_ps",
            "type_ta", "decided_at", "remarks", "level")
    return {"can_approve": rows[0][0] if rows else 0, "own_waiting": rows[0][1] if rows else 0, "offset": offset, "limit": limit,
            "approvals": [dict(zip(keys, r[2:])) for r in rows if r[2] is not None]}
