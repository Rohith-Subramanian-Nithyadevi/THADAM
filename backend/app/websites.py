"""Frontend Stage 5 reads (DECISIONS C57): websites as people think of them, their links, and every identifier.

A *website* here is one registrable domain (kyc-update-labbank.test) with all its addresses: the URLs and host names
that complaints named under it. Scores, visits and payment analysis stay per address, exactly as F09-F19 store them;
this module only groups and reads. Nothing is written.

- sites():      one row per website that has at least one record (B6).
- overview():   one website: its addresses, records with who acts next, campaign, watch state and a merged history.
- links():      every active link (strong and weak) with an end on this website (B7), read from app.edge (F22).
- indicators(): every extracted identifier with how many complaints named it (B5); sightings(): where each was found.

The step of a record (to_decide / to_approve / done) is worked out the same way as the triage queue (triage_api);
tests/test_websites.py checks both give the same counts.
"""

from datetime import datetime

import psycopg

from app import campaign, scoring

RISKS = ("critical", "high", "medium", "low", "not_scored")
STEPS = ("to_decide", "to_approve", "done")
BLACKLIST_RANK = {"confirmed_blacklisted": 5, "reported": 4, "suspected": 3, "not_found": 2, "unknown": 1}
OPEN_JOB = ("queued", "leased")


class Refused(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


# Which website (registrable domain) every URL or domain indicator belongs to.
SITE = """site AS MATERIALIZED (
    SELECT u.indicator_id AS ind, d.registrable FROM app.url u JOIN app.domain d ON d.indicator_id = u.domain_id
    UNION ALL SELECT indicator_id, registrable FROM app.domain)"""

# Who acts next on each record: the same rule as the triage queue (triage_api._work).
STEP = """d AS (SELECT DISTINCT ON (record_id) record_id, id, resulting_state FROM app.review_decision
          WHERE action NOT IN ('add_remark', 'record_evidence') ORDER BY record_id, id DESC),
a AS (SELECT DISTINCT ON (decision_id) decision_id, decision FROM app.approval WHERE subject_type = 'record'
      ORDER BY decision_id, id DESC),
step AS MATERIALIZED (
    SELECT r.id AS record_id, CASE WHEN d.id IS NULL OR d.resulting_state = 'needs_examination' OR a.decision = 'returned'
           THEN 'to_decide' WHEN a.decision = 'approved' THEN 'done' ELSE 'to_approve' END AS step
      FROM app.record r LEFT JOIN d ON d.record_id = r.id LEFT JOIN a ON a.decision_id = d.id)"""

SCORE = f"""sc AS MATERIALIZED (
    SELECT DISTINCT ON (indicator_id) indicator_id, id, level, red_flag_pct, coverage_pct, payment_risk_pct,
           triggered_count, evaluated_count, applicable_count, computed_at,
           CASE WHEN level = 'low' AND coalesce(coverage_pct, 0) < {scoring.MIN_COVERAGE} THEN NULL ELSE level END AS shown
      FROM app.score_run ORDER BY indicator_id, id DESC)"""

SITES = f"""
WITH {SITE}, {STEP}, {SCORE},
rec AS MATERIALIZED (
    SELECT r.id, r.complaint_id, r.created_at, s.registrable, st.step
      FROM app.record r JOIN site s ON s.ind = r.indicator_id JOIN step st ON st.record_id = r.id),
w AS MATERIALIZED (
    -- One decision covers a website in a complaint, so the steps count complaints: the least finished address decides.
    SELECT registrable, count(*) AS complaints, sum(records)::bigint AS records,
           count(*) FILTER (WHERE deciding) AS to_decide, count(*) FILTER (WHERE approving AND NOT deciding) AS to_approve,
           count(*) FILTER (WHERE NOT approving AND NOT deciding) AS done, min(first_at) AS first_at, max(last_at) AS last_at
      FROM (SELECT registrable, complaint_id, count(*) AS records, bool_or(step = 'to_decide') AS deciding,
                   bool_or(step = 'to_approve') AS approving, min(created_at) AS first_at, max(created_at) AS last_at
              FROM rec GROUP BY registrable, complaint_id) one
     GROUP BY registrable),
lead AS MATERIALIZED (
    SELECT DISTINCT ON (s.registrable) s.registrable, s.ind, sc.id AS run_id, sc.shown, sc.red_flag_pct, sc.coverage_pct,
           sc.payment_risk_pct, sc.triggered_count, sc.evaluated_count, sc.applicable_count
      FROM site s JOIN w USING (registrable) LEFT JOIN sc ON sc.indicator_id = s.ind
     ORDER BY s.registrable, sc.shown DESC NULLS LAST, sc.red_flag_pct DESC NULLS LAST,
              EXISTS (SELECT 1 FROM app.record r WHERE r.indicator_id = s.ind) DESC, s.ind),
n AS (SELECT s.registrable, count(*) AS addresses FROM site s JOIN w USING (registrable) GROUP BY 1),
st AS (SELECT DISTINCT ON (s.registrable) s.registrable, x.status::text AS status
         FROM site s JOIN w USING (registrable) CROSS JOIN LATERAL (SELECT app.primary_status(s.ind) AS status) x
         JOIN cfg.status_precedence p ON p.status = x.status ORDER BY s.registrable, p.rank DESC),
bl AS (SELECT DISTINCT ON (dm.registrable) dm.registrable, c.state::text AS state
         FROM (SELECT DISTINCT ON (indicator_id) indicator_id, state FROM app.intel_check
                ORDER BY indicator_id, checked_at DESC, id DESC) c
         JOIN app.domain dm ON dm.indicator_id = c.indicator_id
        ORDER BY dm.registrable, CASE c.state::text {" ".join(f"WHEN '{k}' THEN {v}" for k, v in BLACKLIST_RANK.items())}
                 ELSE 0 END DESC),
vis AS (SELECT DISTINCT ON (s.registrable) s.registrable, c.outcome::text AS outcome, c.finished_at
          FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id JOIN site s ON s.ind = j.indicator_id
         ORDER BY s.registrable, c.finished_at DESC NULLS LAST, c.id DESC),
waiting AS (SELECT DISTINCT s.registrable FROM app.capture_job j JOIN site s ON s.ind = j.indicator_id
             WHERE j.state::text IN ('queued', 'leased')),
watch AS (SELECT DISTINCT dm.registrable FROM app.monitor_target t JOIN app.domain dm ON dm.indicator_id = t.domain_id
           WHERE t.active),
ai AS (SELECT DISTINCT ON (s.registrable) s.registrable, p.website_type_top3 -> 0 ->> 'code' AS code,
              p.website_type_top3 -> 0 ->> 'confidence' AS confidence
         FROM app.classification_proposal p JOIN app.record r ON r.id = p.record_id JOIN site s ON s.ind = r.indicator_id
        WHERE NOT p.abstained ORDER BY s.registrable, p.id DESC),
wr AS (
    SELECT w.*, n.addresses, lead.ind AS lead_id, lead.run_id, lead.shown::text AS level, lead.red_flag_pct,
           lead.coverage_pct, lead.payment_risk_pct, lead.triggered_count, lead.evaluated_count, lead.applicable_count,
           lead.shown AS shown_rank, st.status, coalesce(bl.state, 'unknown') AS blacklist,
           vis.outcome AS visit, vis.finished_at AS visited_at, waiting.registrable IS NOT NULL AS visit_waiting,
           watch.registrable IS NOT NULL AS watching, ai.code AS ai_type, ai.confidence AS ai_confidence,
           t.label_ps AS ai_label, t.label_ta AS ai_label_ta,
           (SELECT array_agg(i.value_norm ORDER BY i.id) FROM site s2 JOIN app.indicator i ON i.id = s2.ind
             WHERE s2.registrable = w.registrable) AS names
      FROM w JOIN n USING (registrable) JOIN lead USING (registrable) LEFT JOIN st USING (registrable)
      LEFT JOIN bl USING (registrable) LEFT JOIN vis USING (registrable) LEFT JOIN waiting USING (registrable)
      LEFT JOIN watch USING (registrable) LEFT JOIN ai USING (registrable)
      LEFT JOIN gov.website_type t ON t.code = ai.code)
SELECT *, count(*) OVER () AS total FROM wr
 WHERE (%(find)s::text IS NULL OR EXISTS (SELECT 1 FROM unnest(names) x WHERE x ILIKE %(find)s))
   AND (%(level)s::text IS NULL OR level = %(level)s OR (%(level)s = 'not_scored' AND level IS NULL))
   AND (%(status)s::text IS NULL OR status = %(status)s)
   AND (%(blacklist)s::text IS NULL OR blacklist = %(blacklist)s)
   AND (%(visit)s::text IS NULL OR visit = %(visit)s OR (%(visit)s = 'none' AND visit IS NULL)
        OR (%(visit)s = 'waiting' AND visit_waiting))
   AND (%(review)s::text IS NULL OR (%(review)s = 'to_decide' AND to_decide > 0)
        OR (%(review)s = 'to_approve' AND to_approve > 0) OR (%(review)s = 'done' AND done = complaints))
   AND (%(watching)s::boolean IS NULL OR watching = %(watching)s)
 ORDER BY {{order}} LIMIT %(limit)s OFFSET %(offset)s
"""

ORDER = {
    "risk": "shown_rank DESC NULLS LAST, red_flag_pct DESC NULLS LAST, complaints DESC, registrable",
    "complaints": "complaints DESC, shown_rank DESC NULLS LAST, registrable",
    "newest": "last_at DESC, registrable",
    "name": "registrable",
}


def _score(level, pct, coverage, payment, flags, evaluated, applicable) -> dict:
    return {"level": level, "red_flag_pct": None if pct is None else str(pct), "pct_label": scoring.pct_label(pct),
            "coverage_pct": None if coverage is None else str(coverage),
            "payment_risk_pct": None if payment is None else str(payment),
            "red_flags": flags, "evaluated_criteria": evaluated, "applicable_criteria": applicable}


def _iso(x: datetime | None) -> str | None:
    return None if x is None else x.isoformat()


def sites(conn: psycopg.Connection, *, find: str | None = None, level: str | None = None, status: str | None = None,
          blacklist: str | None = None, visit: str | None = None, review: str | None = None,
          watching: bool | None = None, sort: str = "risk", offset: int = 0, limit: int = 50) -> dict:
    conn.execute("SET LOCAL jit = off")
    rows = conn.execute(SITES.replace("{order}", ORDER[sort]), {
        "find": find, "level": level, "status": status, "blacklist": blacklist, "visit": visit, "review": review,
        "watching": watching, "offset": offset, "limit": limit}).fetchall()
    names = [
        "registrable", "complaints", "records", "to_decide", "to_approve", "done", "first_at", "last_at", "addresses",
        "lead_id", "run_id", "level", "red_flag_pct", "coverage_pct", "payment_risk_pct", "triggered_count",
        "evaluated_count", "applicable_count", "shown_rank", "status", "blacklist", "visit", "visited_at",
        "visit_waiting", "watching", "ai_type", "ai_confidence", "ai_label", "ai_label_ta", "names", "total"]
    items = [dict(zip(names, r)) for r in rows]
    return {
        "total": items[0]["total"] if items else 0, "offset": offset, "limit": limit,
        "websites": [{
            "name": x["registrable"], "id": x["lead_id"], "addresses": x["addresses"],
            "other_names": [v for v in x["names"] if v != x["registrable"]][:5],
            "complaints": x["complaints"], "records": x["records"],
            "review": {"to_decide": x["to_decide"], "to_approve": x["to_approve"], "done": x["done"]},
            "first_at": _iso(x["first_at"]), "last_at": _iso(x["last_at"]),
            "score": None if x["run_id"] is None else _score(
                x["level"], x["red_flag_pct"], x["coverage_pct"], x["payment_risk_pct"], x["triggered_count"],
                x["evaluated_count"], x["applicable_count"]),
            "status": x["status"] or "new", "blacklist": x["blacklist"],
            "visit": {"outcome": x["visit"], "at": _iso(x["visited_at"]), "waiting": x["visit_waiting"]},
            "watching": x["watching"],
            "ai_type": None if x["ai_type"] is None else {
                "code": x["ai_type"], "confidence": x["ai_confidence"], "label_ps": x["ai_label"],
                "label_ta": x["ai_label_ta"]},
        } for x in items],
    }


# ------------------------------------------------------------------ one website

def _registrable(conn: psycopg.Connection, indicator_id: int) -> str:
    row = conn.execute(
        "SELECT i.type::text, coalesce(d.registrable, ud.registrable) FROM app.indicator i "
        "LEFT JOIN app.domain d ON d.indicator_id = i.id LEFT JOIN app.url u ON u.indicator_id = i.id "
        "LEFT JOIN app.domain ud ON ud.indicator_id = u.domain_id WHERE i.id = %s", (indicator_id,)).fetchone()
    if row is None:
        raise Refused(404, "not_found")
    if row[0] not in ("url", "domain") or row[1] is None:
        raise Refused(422, "not_a_website")
    return row[1]


def overview(conn: psycopg.Connection, indicator_id: int) -> dict:
    reg = _registrable(conn, indicator_id)
    conn.execute("SET LOCAL jit = off")
    addrs = conn.execute(f"""
        WITH {SITE}, {SCORE}
        SELECT i.id, i.type::text, i.value_norm, app.primary_status(i.id)::text,
               (SELECT count(*) FROM app.record r WHERE r.indicator_id = i.id),
               sc.id, sc.shown::text, sc.red_flag_pct, sc.coverage_pct, sc.payment_risk_pct, sc.triggered_count,
               sc.evaluated_count, sc.applicable_count, sc.computed_at,
               (SELECT c.outcome::text FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id
                 WHERE j.indicator_id = i.id ORDER BY c.finished_at DESC NULLS LAST, c.id DESC LIMIT 1),
               (SELECT c.finished_at FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id
                 WHERE j.indicator_id = i.id ORDER BY c.finished_at DESC NULLS LAST, c.id DESC LIMIT 1)
          FROM site s JOIN app.indicator i ON i.id = s.ind LEFT JOIN sc ON sc.indicator_id = i.id
         WHERE s.registrable = %s
         ORDER BY (SELECT count(*) FROM app.record r WHERE r.indicator_id = i.id) DESC, i.type DESC, i.id""",
                         (reg,)).fetchall()
    ids = [a[0] for a in addrs]
    records = conn.execute(f"""
        WITH {STEP}
        SELECT r.id, c.ncrp_ack_no, c.latest_revision_id, r.indicator_id, i.value_norm, st.step,
               app.record_state(r.id)::text, r.created_at, r.batch_id
          FROM app.record r JOIN app.complaint c ON c.id = r.complaint_id JOIN app.indicator i ON i.id = r.indicator_id
          JOIN step st ON st.record_id = r.id
         WHERE r.indicator_id = ANY(%s) ORDER BY r.id""", (ids,)).fetchall()
    domains = [a[0] for a in addrs if a[1] == "domain"]
    watch = conn.execute("SELECT t.id, t.tier FROM app.monitor_target t WHERE t.active AND t.domain_id = ANY(%s) "
                         "ORDER BY t.id LIMIT 1", (domains,)).fetchone()
    camp = conn.execute(
        "SELECT c.id, c.status, c.created_at FROM app.campaign_member m JOIN app.campaign c ON c.id = m.campaign_id "
        "JOIN app.domain d ON d.indicator_id = m.indicator_id WHERE m.removed_at IS NULL AND d.registrable = %s "
        "ORDER BY c.id LIMIT 1", (reg,)).fetchone()
    ai = conn.execute(
        "SELECT p.record_id, p.website_type_top3, p.fraud_type_top3, p.created_at, p.model_name, p.prompt_version "
        "FROM app.classification_proposal p WHERE p.record_id = ANY(%s) AND NOT p.abstained ORDER BY p.id DESC LIMIT 1",
        ([r[0] for r in records],)).fetchone()
    rank = {"blacklisted": 60, "previously_actioned": 50, "under_monitoring": 40, "previously_reported": 30,
            "whitelisted_benign": 20, "new": 10}
    status = max((a[3] for a in addrs), key=lambda s: rank.get(s, 0), default="new")
    return {
        "website": {"name": reg, "status": status, "addresses": len(addrs),
                    "watching": None if watch is None else {"target_id": watch[0], "tier": watch[1]},
                    "campaign": None if camp is None else {"id": camp[0], "code": campaign.code(camp[0], camp[2]),
                                                           "status": camp[1]}},
        "addresses": [{
            "id": a[0], "type": a[1], "value": a[2], "status": a[3], "records": a[4],
            "score": None if a[5] is None else {**_score(a[6], a[7], a[8], a[9], a[10], a[11], a[12]),
                                                "computed_at": _iso(a[13])},
            "visit": {"outcome": a[14], "at": _iso(a[15])}} for a in addrs],
        "records": [{"id": r[0], "ncrp_ack_no": r[1], "revision_id": r[2], "address": {"id": r[3], "value": r[4]},
                     "step": r[5], "state": r[6], "created_at": _iso(r[7]), "batch_id": r[8]} for r in records],
        # The newest AI suggestion for any of its records (F20): advice only, an officer decides per record.
        "ai": None if ai is None else {"record_id": ai[0], "website_types": ai[1], "fraud_types": ai[2],
                                       "at": _iso(ai[3]), "model": ai[4], "prompt_version": ai[5]},
        "history": history(conn, ids, domains, [r[0] for r in records]),
    }


HISTORY_LIMIT = 300


def history(conn: psycopg.Connection, ids: list[int], domains: list[int], records: list[int]) -> list[dict]:
    """What happened to the website, newest first, from the tables that already hold it. Each line names its kind,
    the address or record it is about, and the stored value (outcome, level, state, action); no free text but the
    officers' own remarks, which officers already see on the case."""
    rows = conn.execute("""
        SELECT 'visit', c.finished_at, j.indicator_id, NULL::bigint, c.outcome::text, NULL::text, NULL::text
          FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id WHERE j.indicator_id = ANY(%(ids)s)
        UNION ALL
        SELECT 'score', s.computed_at, s.indicator_id, NULL::bigint, coalesce(s.level::text, 'not_scored'),
               s.red_flag_pct::text, NULL::text FROM app.score_run s WHERE s.indicator_id = ANY(%(ids)s)
        UNION ALL
        SELECT 'lookup', g.queried_at, g.domain_id, NULL::bigint, coalesce(g.rdap_status::text, g.whois_status::text), NULL::text, NULL::text
          FROM app.registration_snapshot g WHERE g.domain_id = ANY(%(domains)s)
        UNION ALL
        SELECT 'blacklist', b.checked_at, b.indicator_id, NULL::bigint, b.state::text, NULL::text, NULL::text
          FROM app.intel_check b WHERE b.indicator_id = ANY(%(domains)s)
        UNION ALL
        SELECT 'decision', d.decided_at, NULL::bigint, d.record_id, d.action::text, u.username::text, d.remarks::text
          FROM app.review_decision d JOIN app.app_user u ON u.id = d.decided_by WHERE d.record_id = ANY(%(records)s)
        UNION ALL
        SELECT 'approval', a.at, NULL::bigint, d.record_id, a.decision::text, u.username::text, a.remark::text
          FROM app.approval a JOIN app.review_decision d ON d.id = a.decision_id JOIN app.app_user u ON u.id = a.checker_id
         WHERE a.subject_type = 'record' AND d.record_id = ANY(%(records)s)
        UNION ALL
        SELECT 'change', e.detected_at, t.domain_id, NULL::bigint, e.change_type::text, NULL::text, NULL::text
          FROM app.change_event e JOIN app.monitor_target t ON t.id = e.target_id WHERE t.domain_id = ANY(%(domains)s)
        UNION ALL
        SELECT 'bundle', b.created_at, NULL::bigint, b.record_id, NULL::text, u.username, NULL::text
          FROM app.evidence_bundle b JOIN app.app_user u ON u.id = b.created_by WHERE b.record_id = ANY(%(records)s)
        UNION ALL
        SELECT DISTINCT 'notice', n.created_at, NULL::bigint, it.record_id, n.ref_no::text, u.username, NULL::text
          FROM app.notice n JOIN app.notice_item it ON it.notice_id = n.id JOIN app.app_user u ON u.id = n.created_by
         WHERE it.record_id = ANY(%(records)s)
        ORDER BY 2 DESC NULLS LAST LIMIT %(limit)s""",
                        {"ids": ids, "domains": domains, "records": records, "limit": HISTORY_LIMIT}).fetchall()
    return [{"kind": k, "at": _iso(at), "address_id": ind, "record_id": rec, "value": v, "by": by, "remark": remark}
            for k, at, ind, rec, v, by, remark in rows]


# ------------------------------------------------------------------ links (B7)

def links(conn: psycopg.Connection, indicator_id: int) -> dict:
    reg = _registrable(conn, indicator_id)
    mine = [r[0] for r in conn.execute("SELECT indicator_id FROM app.domain WHERE registrable = %s", (reg,))]
    rows = conn.execute(
        "SELECT e.src_id, e.dst_id, e.edge_type, t.strength, t.description_en, t.description_ta, e.evidence, "
        "e.first_seen_at, e.last_seen_at, da.registrable, db.registrable "
        "FROM app.edge e JOIN cfg.edge_type t ON t.code = e.edge_type "
        "JOIN app.domain da ON da.indicator_id = e.src_id JOIN app.domain db ON db.indicator_id = e.dst_id "
        "WHERE e.active AND (e.src_id = ANY(%(m)s) OR e.dst_id = ANY(%(m)s)) "
        "ORDER BY t.strength DESC, e.edge_type, e.id", {"m": mine}).fetchall()
    out = []
    for a, b, kind, strength, en, ta, ev, first, last, name_a, name_b in rows:
        here_is_a = a in mine
        other, other_name = (b, name_b) if here_is_a else (a, name_a)
        if other_name == reg:
            continue  # two host names of this same website
        out.append({"type": kind, "strength": strength, "label_en": en, "label_ta": ta,
                    "other": {"id": other, "name": other_name},
                    "proof_here": ev.get("a" if here_is_a else "b"), "proof_other": ev.get("b" if here_is_a else "a"),
                    "first_seen_at": _iso(first), "last_seen_at": _iso(last)})
    return {"website": reg, "links": out}


# ------------------------------------------------------------------ identifiers (B5)

INDICATORS = """
WITH n AS (SELECT s.indicator_id, count(DISTINCT cr.complaint_id) AS complaints, count(*) AS sightings
             FROM app.sighting s JOIN app.complaint_revision cr ON cr.id = s.complaint_revision_id GROUP BY 1),
ir AS (SELECT i.id, i.type::text AS type, i.value_norm, i.value_display, i.first_seen_at, i.last_seen_at,
               coalesce(n.complaints, 0) AS complaints, coalesce(n.sightings, 0) AS sightings
          FROM app.indicator i LEFT JOIN n ON n.indicator_id = i.id
         WHERE (%(types)s::text[] IS NULL OR i.type::text = ANY(%(types)s::text[]))
           AND (%(find)s::text IS NULL OR i.value_norm ILIKE %(find)s OR i.value_display ILIKE %(find)s))
SELECT *, app.primary_status(id)::text, count(*) OVER () FROM ir
 WHERE NOT %(repeated)s OR complaints > 1
 ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s
"""
INDICATOR_ORDER = {"complaints": "complaints DESC, last_seen_at DESC, id", "newest": "last_seen_at DESC, id DESC",
                   "value": "value_norm, id"}


def indicators(conn: psycopg.Connection, *, types: list[str] | None, find: str | None, repeated: bool, sort: str,
               offset: int, limit: int) -> dict:
    conn.execute("SET LOCAL jit = off")
    rows = conn.execute(INDICATORS.replace("{order}", INDICATOR_ORDER[sort]),
                        {"types": types, "find": find, "repeated": repeated, "offset": offset, "limit": limit}).fetchall()
    kinds = conn.execute("SELECT i.type::text, count(*) FROM app.indicator i GROUP BY 1 ORDER BY 2 DESC, 1").fetchall()
    return {"total": rows[0][9] if rows else 0, "offset": offset, "limit": limit,
            "types": [{"type": t, "count": c} for t, c in kinds],
            "indicators": [{"id": r[0], "type": r[1], "value": r[2], "display": r[3], "first_seen_at": _iso(r[4]),
                            "last_seen_at": _iso(r[5]), "complaints": r[6], "sightings": r[7], "status": r[8]}
                           for r in rows]}


def sightings(conn: psycopg.Connection, indicator_id: int, offset: int, limit: int) -> dict:
    ind = conn.execute("SELECT id, type::text, value_norm, value_display FROM app.indicator WHERE id = %s",
                       (indicator_id,)).fetchone()
    if ind is None:
        raise Refused(404, "not_found")
    rows = conn.execute("""
        SELECT s.id, c.ncrp_ack_no, s.complaint_revision_id, s.source_field, s.extractor::text, s.rule, s.rules_version,
               s.role::text, s.created_at, (SELECT br.batch_id FROM app.batch_row br
                                             WHERE br.complaint_revision_id = s.complaint_revision_id LIMIT 1),
               m.action, m.created_at, u.display_name, count(*) OVER ()
          FROM app.sighting s JOIN app.complaint_revision cr ON cr.id = s.complaint_revision_id
          JOIN app.complaint c ON c.id = cr.complaint_id
          LEFT JOIN LATERAL (SELECT x.action, x.created_at, x.created_by FROM app.sighting_review x
                              WHERE x.sighting_id = s.id ORDER BY x.id DESC LIMIT 1) m ON true
          LEFT JOIN app.app_user u ON u.id = m.created_by
         WHERE s.indicator_id = %s ORDER BY s.id DESC LIMIT %s OFFSET %s""",
                        (indicator_id, limit, offset)).fetchall()
    return {"indicator": {"id": ind[0], "type": ind[1], "value": ind[2], "display": ind[3]},
            "total": rows[0][13] if rows else 0, "offset": offset, "limit": limit,
            "sightings": [{"id": r[0], "ncrp_ack_no": r[1], "revision_id": r[2], "source_field": r[3],
                           "extractor": r[4], "rule": r[5], "rules_version": r[6], "role": r[7],
                           "found_at": _iso(r[8]), "batch_id": r[9],
                           "officer": None if r[10] is None else {"action": r[10], "at": _iso(r[11]), "by": r[12]}}
                          for r in rows]}
