"""What THADAM made of each complaint, and the officer's corrections (frontend upgrade Stage 4, DECISIONS C56).

Read-only views for the new screens (B1-B3, all built on read, no stored copy):
- details(): the complaint's own facts and its revisions; suspect_details(): what the file said about the suspect and the
  money (audited by the route, like the complaint text);
- batch_complaints(): per complaint of a batch, what was found, so "nothing found" and "AI unsure" can be looked at first;
- batch_progress(): how far each pipeline step is for a batch. An empty step never means "clean": each count says what it
  counts, and work not done yet is "waiting".

Officer review of extraction (B10, owner approved 21 Dec): confirm, reject with a reason, set the role, or add a missed
identifier. Every mark is a new row (insert-only); an added identifier is an ordinary sighting with extractor 'analyst' and
the batch's correlation step runs again, which queues the normal visit, lookup, scoring and record steps for it.
"""

from __future__ import annotations

import psycopg

from app import classifyflow, extract, netmode, pii, roles
from app.audit import record_event
from app.config import Settings

OFFICER_RULES = "officer"   # rules_version of identifiers officers add (sighting.rules_version)
ROLES = roles.ROLES
ADDABLE = ("url", "domain", "phone", "email", "upi_vpa", "bank_account", "ifsc", "crypto_wallet", "payment_link",
           "social_profile_url", "telegram_handle", "instagram_handle", "whatsapp", "facebook_profile")
# Which suspect-field reader checks and normalises a value of each type (the same code as at intake, F06).
FIELD_FOR = {"phone": "suspect_mobile", "whatsapp": "suspect_mobile", "email": "suspect_email",
             "bank_account": "suspect_bank_account", "ifsc": "suspect_ifsc", "upi_vpa": "suspect_upi_id",
             "payment_link": "suspect_upi_id", "crypto_wallet": "suspect_wallet_id", "url": "suspect_website_url",
             "domain": "suspect_website_url", "social_profile_url": "suspect_social_handle",
             "telegram_handle": "suspect_social_handle", "instagram_handle": "suspect_social_handle",
             "facebook_profile": "suspect_social_handle"}


class Refused(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _iso(v):
    return v.isoformat() if v is not None else None


def _num(v):
    return None if v is None else str(v)


# ------------------------------------------------------------------ B1: one complaint

# The file a complaint came from. The same row can be in a lab file and in an ordinary one: outside Lab mode the ordinary
# file is named, because the lab file is hidden (C64).
SHOWN_FILE = ("JOIN LATERAL (SELECT br.batch_id, b.file_name, br.row_no FROM app.batch_row br JOIN app.batch b ON b.id = br.batch_id "
              "WHERE br.complaint_revision_id = cr.id ORDER BY (br.id = cr.batch_row_id) DESC, br.id LIMIT 1) f ON true")


def details(conn: psycopg.Connection, rev: int) -> dict | None:
    row = conn.execute(
        "SELECT cr.id, cr.complaint_id, c.ncrp_ack_no, c.is_synthetic, c.latest_revision_id, cr.complaint_datetime, "
        "cr.incident_datetime, cr.category, cr.sub_category, cr.sub_sub_category, cr.state_name, cr.district, "
        "cr.police_station, cr.complainant_mobile_mask, cr.fraud_amount, cr.fraud_amount_raw, cr.lost_money, "
        "cr.lost_crypto, cr.reported_by, cr.ncrp_status, cr.narrative_lang, cr.narrative_enc IS NOT NULL, cr.created_at, "
        "f.batch_id, f.file_name, f.row_no, cr.narrative_cleared_at "
        "FROM app.complaint_revision cr JOIN app.complaint c ON c.id = cr.complaint_id "
        f"{SHOWN_FILE} WHERE cr.id = %s",
        (rev,)).fetchone()
    if row is None:
        return None
    keys = ("revision_id", "complaint_id", "ack_no", "is_synthetic", "latest_revision_id", "complaint_at", "incident_at",
            "category", "sub_category", "sub_sub_category", "state", "district", "police_station",
            "complainant_mobile_mask", "amount", "amount_raw", "lost_money", "lost_crypto", "reported_by", "ncrp_status",
            "narrative_lang", "has_narrative", "saved_at", "batch_id", "file_name", "row_no", "narrative_cleared_at")
    out = dict(zip(keys, row))
    for k in ("complaint_at", "incident_at", "saved_at", "narrative_cleared_at"):
        out[k] = _iso(out[k])
    out["amount"] = _num(out["amount"])
    out["revisions"] = [
        {"revision_id": r[0], "saved_at": _iso(r[1]), "batch_id": r[2], "file_name": r[3]}
        for r in conn.execute(
            "SELECT cr.id, cr.created_at, f.batch_id, f.file_name FROM app.complaint_revision cr "
            f"{SHOWN_FILE} "
            "WHERE cr.complaint_id = %s ORDER BY cr.id", (out["complaint_id"],)).fetchall()]
    out["first_seen"] = _iso(conn.execute(
        "SELECT min(b.uploaded_at) FROM app.batch_row br JOIN app.complaint_revision cr ON cr.id = br.complaint_revision_id "
        "JOIN app.batch b ON b.id = br.batch_id WHERE cr.complaint_id = %s", (out["complaint_id"],)).fetchone()[0])
    out["records"] = [
        {"record_id": r[0], "indicator_id": r[1], "website": r[2]}
        for r in conn.execute(
            "SELECT r.id, r.indicator_id, i.value_norm FROM app.record r JOIN app.indicator i ON i.id = r.indicator_id "
            "WHERE r.complaint_id = %s ORDER BY r.id", (out["complaint_id"],)).fetchall()]
    return out


SUSPECT_FIELDS = ("suspect_name", "suspect_mobile", "suspect_email", "suspect_website_url", "suspect_social_handle",
                  "suspect_bank_account", "suspect_ifsc", "suspect_upi_id", "suspect_wallet_id", "transaction_id",
                  "transaction_date_raw")


def suspect_details(conn: psycopg.Connection, rev: int) -> dict | None:
    """The suspect and money fields as the file gave them. The victim's own account details were hashed at intake;
    only the masked parts kept then are shown (F05, C29)."""
    row = conn.execute("SELECT " + ", ".join(SUSPECT_FIELDS) + " FROM app.complaint_revision WHERE id = %s",
                       (rev,)).fetchone()
    if row is None:
        return None
    fields = [{"field": f, "value": v} for f, v in zip(SUSPECT_FIELDS, row)]

    def rows(sql: str, keys: tuple[str, ...]) -> list[dict]:
        return [{k: (_num(v) if k.endswith("amount") or k.endswith("_inr") else v) for k, v in zip(keys, r)}
                for r in conn.execute(sql, (rev,)).fetchall()]

    return {
        "fields": fields,
        "suspects": rows("SELECT n, suspect_name, document_type, country_code, id_number FROM app.revision_suspect "
                         "WHERE complaint_revision_id = %s ORDER BY n", ("n", "name", "document_type", "country_code",
                                                                          "id_number")),
        "platforms": rows("SELECT n, platform, identifier, platform_date_raw FROM app.revision_platform "
                          "WHERE complaint_revision_id = %s ORDER BY n", ("n", "platform", "identifier", "date")),
        "payments": rows("SELECT n, mode, bank, wallet, account_last4, vpa_handle, transaction_id, amount, "
                         "transaction_date_raw, reference_no, card_first_six, card_last_four FROM app.revision_payment "
                         "WHERE complaint_revision_id = %s ORDER BY n",
                         ("n", "mode", "bank", "wallet", "account_last4", "vpa_handle", "transaction_id", "amount",
                          "date", "reference_no", "card_first_six", "card_last_four")),
        "crypto": rows("SELECT n, asset, asset_quantity_raw, current_value_inr, network, victim_exchange, suspect_exchange, "
                       "sender_wallet_last4, receiver_wallet, transaction_hash, transfer_amount_inr, transfer_date_raw "
                       "FROM app.revision_crypto WHERE complaint_revision_id = %s ORDER BY n",
                       ("n", "asset", "quantity", "current_value_inr", "network", "victim_exchange", "suspect_exchange",
                        "sender_wallet_last4", "receiver_wallet", "transaction_hash", "transfer_amount_inr", "date")),
    }


# ------------------------------------------------------------------ what was found in one complaint (extends F06's list)

def identifiers(conn: psycopg.Connection, rev: int) -> list[dict]:
    """Every identifier of the revision with how it was found, the newest officer mark, and how often other complaints
    named it. Officer-added identifiers are included (rules_version 'officer')."""
    rows = conn.execute(
        "SELECT s.id, i.id, i.type::text, i.value_norm, i.value_display, s.source_field, s.span_start, s.span_end, "
        "s.extractor::text, s.role::text, s.llm_call_id IS NOT NULL, app.primary_status(i.id)::text, "
        " (SELECT count(DISTINCT cr2.complaint_id) FROM app.sighting s2 JOIN app.complaint_revision cr2 "
        "  ON cr2.id = s2.complaint_revision_id WHERE s2.indicator_id = i.id AND cr2.complaint_id <> cr.complaint_id), "
        " sr.action, sr.role::text, sr.reason, u.display_name, sr.created_at "
        "FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
        "JOIN app.complaint_revision cr ON cr.id = s.complaint_revision_id "
        "LEFT JOIN LATERAL (SELECT * FROM app.sighting_review r WHERE r.sighting_id = s.id ORDER BY r.id DESC LIMIT 1) sr "
        " ON true LEFT JOIN app.app_user u ON u.id = sr.created_by "
        "WHERE s.complaint_revision_id = %s AND s.rules_version IN (%s, %s, %s) "
        "ORDER BY s.source_field <> 'narrative', s.span_start NULLS LAST, s.source_field, i.type, s.id",
        (rev, extract.RULES_VERSION, roles.PROMPT_VERSION, OFFICER_RULES)).fetchall()
    out = []
    for r in rows:
        source = "officer" if r[8] == "analyst" else ("model" if r[10] else ("form" if r[9] != "unknown" else "none"))
        out.append({
            "sighting_id": r[0], "indicator_id": r[1], "type": r[2], "value": r[3], "display": r[4], "source_field": r[5],
            "span": [r[6], r[7]] if r[6] is not None else None, "extractor": r[8], "role": r[9], "role_source": source,
            "status": r[11], "other_complaints": r[12],
            "review": None if r[13] is None else {"action": r[13], "role": r[14], "reason": r[15], "by": r[16],
                                                  "at": _iso(r[17])},
        })
    return out


# ------------------------------------------------------------------ B2: the complaints of a batch

FILTERS = {
    "all": "true",
    "nothing_found": "x.extracted AND x.total = 0",
    "ai_unsure": "x.role = 'needs_human'",
    "waiting": "(NOT x.extracted OR x.role IS NULL)",
    "new": "x.kind = 'new'",
    "updated": "x.kind = 'updated'",
    "reviewed": "x.reviewed",
}

BATCH_COMPLAINTS = """
WITH r AS (
    SELECT br.row_no, cr.id AS rev, cr.complaint_id, c.ncrp_ack_no AS ack,
           CASE WHEN cr.batch_row_id <> br.id THEN 'unchanged'
                WHEN EXISTS (SELECT 1 FROM app.complaint_revision o WHERE o.complaint_id = cr.complaint_id AND o.id < cr.id)
                THEN 'updated' ELSE 'new' END AS kind
    FROM app.batch_row br JOIN app.complaint_revision cr ON cr.id = br.complaint_revision_id
    JOIN app.complaint c ON c.id = cr.complaint_id WHERE br.batch_id = %(b)s),
k AS (SELECT s.complaint_revision_id AS rev, i.type::text AS t, count(DISTINCT i.id) AS n
      FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id
      WHERE s.complaint_revision_id IN (SELECT rev FROM r) GROUP BY 1, 2),
kk AS (SELECT rev, jsonb_object_agg(t, n) AS types, sum(n)::int AS total,
              coalesce(sum(n) FILTER (WHERE t IN ('url', 'domain')), 0)::int AS sites FROM k GROUP BY rev),
seen AS (SELECT s.complaint_revision_id AS rev, count(DISTINCT s.indicator_id) AS n
         FROM app.sighting s JOIN app.complaint_revision cr ON cr.id = s.complaint_revision_id
         WHERE s.complaint_revision_id IN (SELECT rev FROM r) AND EXISTS (
             SELECT 1 FROM app.sighting s2 JOIN app.complaint_revision c2 ON c2.id = s2.complaint_revision_id
             WHERE s2.indicator_id = s.indicator_id AND c2.complaint_id <> cr.complaint_id) GROUP BY 1),
x AS (SELECT r.*, coalesce(kk.types, '{}'::jsonb) AS types, coalesce(kk.total, 0) AS total, coalesce(kk.sites, 0) AS sites,
             EXISTS (SELECT 1 FROM app.extraction e WHERE e.complaint_revision_id = r.rev AND e.rules_version = %(rv)s)
               AS extracted,
             (SELECT p.outcome FROM app.role_pass p WHERE p.complaint_revision_id = r.rev AND p.prompt_version = %(pv)s)
               AS role,
             coalesce(seen.n, 0) AS seen,
             EXISTS (SELECT 1 FROM app.sighting_review v WHERE v.complaint_revision_id = r.rev) AS reviewed
      FROM r LEFT JOIN kk ON kk.rev = r.rev LEFT JOIN seen ON seen.rev = r.rev),
y AS (SELECT * FROM x WHERE %(find)s::text IS NULL OR x.ack ILIKE '%%' || %(find)s || '%%' OR EXISTS (
          SELECT 1 FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id
          WHERE s.complaint_revision_id = x.rev AND i.value_norm ILIKE '%%' || %(find)s || '%%'))
"""


def batch_complaints(conn: psycopg.Connection, batch_id: int, show: str, find: str | None, offset: int,
                     limit: int) -> dict:
    find = (find or "").strip()[:100] or None
    params = {"b": batch_id, "rv": extract.RULES_VERSION, "pv": roles.PROMPT_VERSION, "find": find}
    counts = conn.execute(BATCH_COMPLAINTS + "SELECT " + ", ".join(
        f"count(*) FILTER (WHERE {cond})" for cond in FILTERS.values()) + " FROM y x", params).fetchone()
    rows = conn.execute(
        BATCH_COMPLAINTS + "SELECT row_no, rev, ack, kind, types, total, sites, extracted, role, seen, reviewed "
        f"FROM y x WHERE {FILTERS[show]} ORDER BY row_no OFFSET %(off)s LIMIT %(lim)s",
        {**params, "off": offset, "lim": limit}).fetchall()
    keys = ("row_no", "revision_id", "ack_no", "kind", "types", "total", "websites", "extracted", "role_pass",
            "seen_before", "reviewed")
    return {"counts": dict(zip(FILTERS, counts)), "complaints": [dict(zip(keys, r)) for r in rows],
            "rules_version": extract.RULES_VERSION, "prompt_version": roles.PROMPT_VERSION}


# ------------------------------------------------------------------ B3: progress of a batch

def batch_progress(conn: psycopg.Connection, settings: Settings, batch_id: int) -> dict | None:
    b = conn.execute("SELECT state::text, row_count FROM app.batch WHERE id = %s", (batch_id,)).fetchone()
    if b is None:
        return None
    rows = dict(conn.execute("SELECT state::text, count(*) FROM app.batch_row WHERE batch_id = %s GROUP BY 1",
                             (batch_id,)).fetchall())
    revs = [r[0] for r in conn.execute("SELECT DISTINCT complaint_revision_id FROM app.batch_row WHERE batch_id = %s "
                                       "AND complaint_revision_id IS NOT NULL", (batch_id,)).fetchall()]
    ex = conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM app.sighting s "
        "WHERE s.complaint_revision_id = e.complaint_revision_id)) FROM app.extraction e "
        "WHERE e.complaint_revision_id = ANY(%s) AND e.rules_version = %s", (revs, extract.RULES_VERSION)).fetchone()
    passes = dict(conn.execute("SELECT outcome, count(*) FROM app.role_pass WHERE complaint_revision_id = ANY(%s) "
                               "AND prompt_version = %s GROUP BY 1", (revs, roles.PROMPT_VERSION)).fetchall())
    stages = dict(conn.execute("SELECT stage, state::text FROM app.work_item WHERE subject_type = 'batch' "
                               "AND subject_id = %s", (batch_id,)).fetchall())
    sites = [r[0] for r in conn.execute(
        "SELECT DISTINCT s.indicator_id FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
        "WHERE s.complaint_revision_id = ANY(%s) AND i.type IN ('url', 'domain')", (revs,)).fetchall()]
    domains = [r[0] for r in conn.execute(
        "SELECT DISTINCT d.indicator_id FROM unnest(%s::bigint[]) AS x(id) LEFT JOIN app.url u ON u.indicator_id = x.id "
        "JOIN app.domain d ON d.indicator_id = coalesce(u.domain_id, x.id)", (sites,)).fetchall()]
    scored_ids = sorted(set(sites) | set(domains))

    visits = conn.execute(
        "SELECT count(*) FILTER (WHERE j.state IN ('queued', 'leased') AND c.id IS NULL), count(c.id), "
        "count(*) FILTER (WHERE j.state IN ('failed', 'dead') AND c.id IS NULL), count(*) "
        "FROM (SELECT DISTINCT ON (indicator_id) * FROM app.capture_job WHERE indicator_id = ANY(%s) "
        "      ORDER BY indicator_id, id DESC) j LEFT JOIN app.capture c ON c.job_id = j.id", (sites,)).fetchone()
    outcomes = dict(conn.execute(
        "SELECT c.outcome::text, count(*) FROM (SELECT DISTINCT ON (indicator_id) * FROM app.capture_job "
        "WHERE indicator_id = ANY(%s) ORDER BY indicator_id, id DESC) j JOIN app.capture c ON c.job_id = j.id GROUP BY 1",
        (sites,)).fetchall())

    def jobs(table: str, ids: list[int]) -> dict:
        r = conn.execute(
            f"SELECT count(*) FILTER (WHERE state IN ('queued', 'leased')), count(*) FILTER (WHERE state = 'done'), "
            f"count(*) FILTER (WHERE state IN ('failed', 'dead')), count(*) FROM (SELECT DISTINCT ON (indicator_id) state "
            f"FROM app.{table} WHERE indicator_id = ANY(%s) ORDER BY indicator_id, id DESC) j", (ids,)).fetchone()
        return {"waiting": r[0], "done": r[1], "failed": r[2], "planned": r[3]}

    scored = conn.execute("SELECT count(DISTINCT indicator_id) FROM app.score_run WHERE indicator_id = ANY(%s)",
                          (scored_ids,)).fetchone()[0]
    score_jobs = jobs("score_job", scored_ids)
    recs = conn.execute(
        # A case an officer decided first is never put to the model by itself (classifyflow.DUE), so it is not waiting.
        "SELECT count(*), count(p.record_id), count(*) FILTER (WHERE p.abstained), count(*) FILTER (WHERE p.record_id IS NULL "
        "AND app.record_state(r.id)::text <> ALL(%s) AND NOT EXISTS (SELECT 1 FROM app.classify_request q "
        "WHERE q.record_id = r.id)) FROM app.record r "
        "LEFT JOIN LATERAL (SELECT record_id, abstained FROM app.classification_proposal WHERE record_id = r.id "
        "ORDER BY id DESC LIMIT 1) p ON true WHERE r.batch_id = %s",
        (list(classifyflow.UNDECIDED), batch_id)).fetchone()
    n_rev = len(revs)
    labelled = sum(passes.values())
    steps = {
        "rows": {"total": b[1], "done": rows.get("done", 0), "quarantined": rows.get("quarantined", 0),
                 "error": rows.get("error", 0),
                 "waiting": sum(v for k, v in rows.items() if k in ("pending", "parsed", "extracted"))},
        "extracted": {"total": n_rev, "done": ex[0], "nothing_found": ex[1], "waiting": n_rev - ex[0],
                      "state": stages.get("extract")},
        "roles": {"total": ex[0], "labelled": passes.get("labelled", 0), "needs_human": passes.get("needs_human", 0),
                  "no_text": passes.get("no_text", 0), "waiting": max(ex[0] - labelled, 0),
                  "state": stages.get("llm_label")},
        "compared": {"state": stages.get("correlate"), "identifiers": conn.execute(
            "SELECT count(DISTINCT indicator_id) FROM app.sighting WHERE complaint_revision_id = ANY(%s)",
            (revs,)).fetchone()[0]},
        "visits": {"websites": len(sites), "planned": visits[3], "waiting": visits[0], "done": visits[1],
                   "failed": visits[2], "outcomes": outcomes},
        "lookups": {"domains": len(domains), **jobs("enrich_job", domains)},
        "scored": {"websites": len(scored_ids), "done": scored, "waiting": score_jobs["waiting"],
                   "failed": score_jobs["failed"]},
        "suggestions": {"records": recs[0], "done": recs[1], "abstained": recs[2], "decided_first": recs[3],
                        "waiting": recs[0] - recs[1] - recs[3]},
    }
    open_batch = b[0] in ("received", "queued", "processing")
    open_stage = any(v in ("queued", "leased") for v in stages.values())
    waiting = any((s.get("waiting") or 0) > 0 for s in steps.values())
    return {"batch_id": batch_id, "batch_state": b[0], "network_mode": netmode.effective(conn, settings).network_mode,
            "active": open_batch or open_stage or waiting, "steps": steps}


# ------------------------------------------------------------------ B10: officer marks and added identifiers

def _rev_batch(conn: psycopg.Connection, rev: int) -> tuple[int, bool] | None:
    row = conn.execute("SELECT br.batch_id, c.is_synthetic FROM app.complaint_revision cr "
                       "JOIN app.batch_row br ON br.id = cr.batch_row_id JOIN app.complaint c ON c.id = cr.complaint_id "
                       "WHERE cr.id = %s", (rev,)).fetchone()
    return None if row is None else (row[0], row[1])


def mark(conn: psycopg.Connection, user_id, rev: int, sighting_id: int, action: str, role: str | None,
         reason: str | None) -> int:
    if _rev_batch(conn, rev) is None:
        raise Refused(404, "not_found")
    reason = (reason or "").strip() or None
    if action == "reject" and reason is None:
        raise Refused(422, "reason_required")
    if action == "role" and role not in ROLES:
        raise Refused(422, "role_required")
    if action != "role":
        role = None
    if conn.execute("SELECT 1 FROM app.sighting WHERE id = %s AND complaint_revision_id = %s",
                    (sighting_id, rev)).fetchone() is None:
        raise Refused(404, "identifier_not_in_complaint")
    rid = conn.execute(
        "INSERT INTO app.sighting_review (complaint_revision_id, sighting_id, action, role, reason, created_by) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id", (rev, sighting_id, action, role, reason, user_id)).fetchone()[0]
    record_event(conn, action=f"identifier.{action}", entity_type="complaint_revision", entity_id=rev, actor_id=user_id,
                 payload={"sighting_id": sighting_id, "review_id": rid, "role": role, "has_reason": reason is not None})
    return rid


def normalise(type_: str, value: str) -> tuple[str, str] | None:
    """(value_norm, display) for a typed value, by the same readers intake uses; None when it is not that type."""
    value = (value or "").strip()
    if not value or len(value) > 2048:
        return None
    field = FIELD_FOR.get(type_)
    found = extract.extract_field(field, value) if field else []
    if not any(f.type == type_ for f in found):
        found = [f for f in extract.extract_text(value) if f.type == type_]
    if type_ == "whatsapp" and not found:
        phone = extract._phone_e164(value)
        found = [extract.Found("whatsapp", phone, value, None, None, "officer")] if phone else []
    hit = next((f for f in found if f.type == type_), None)
    return None if hit is None else (hit.value, value)


def _span_holds(settings: Settings, conn: psycopg.Connection, rev: int, type_: str, value_norm: str,
                span: tuple[int, int]) -> bool:
    enc = conn.execute("SELECT narrative_enc FROM app.complaint_revision WHERE id = %s", (rev,)).fetchone()[0]
    if enc is None:
        return False
    text = pii.decrypt_narrative(settings, enc)
    s, e = span
    if not (0 <= s < e <= len(text)) or e - s > 2048:
        return False
    got = normalise(type_, text[s:e])
    return got is not None and got[0] == value_norm


def add_identifier(conn: psycopg.Connection, settings: Settings, user_id, rev: int, type_: str, value: str, role: str,
                   reason: str | None, span: tuple[int, int] | None, replaces: int | None) -> dict:
    """Add a missed identifier (or a corrected value that replaces a wrong one). Returns the new sighting and the
    batch whose correlation was queued again; the caller commits and then dispatches the correlation task."""
    got = _rev_batch(conn, rev)
    if got is None:
        raise Refused(404, "not_found")
    netmode.show_all(conn)  # the same value may exist as lab data; adding it here makes it ordinary data (C64)
    batch_id, synthetic = got
    if type_ not in ADDABLE:
        raise Refused(422, "type_not_addable")
    if role not in ROLES:
        raise Refused(422, "role_required")
    reason = (reason or "").strip() or None
    if replaces is not None and reason is None:
        raise Refused(422, "reason_required")
    norm = normalise(type_, value)
    if norm is None:
        raise Refused(422, "value_not_recognised")
    if span is not None and not _span_holds(settings, conn, rev, type_, norm[0], span):
        raise Refused(422, "span_does_not_hold_value")
    if replaces is not None and conn.execute("SELECT 1 FROM app.sighting WHERE id = %s AND complaint_revision_id = %s",
                                             (replaces, rev)).fetchone() is None:
        raise Refused(404, "identifier_not_in_complaint")
    stage = conn.execute("SELECT state::text FROM app.work_item WHERE stage = 'correlate' AND subject_type = 'batch' "
                         "AND subject_id = %s FOR UPDATE", (batch_id,)).fetchone()
    if stage is None or stage[0] not in ("done", "failed", "dead"):
        raise Refused(409, "batch_still_processing")   # its own run will pick the identifier up only if it starts later
    if conn.execute("SELECT 1 FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
                    "WHERE s.complaint_revision_id = %s AND i.type = %s AND i.value_norm = %s",
                    (rev, type_, norm[0])).fetchone():
        raise Refused(409, "already_in_complaint")
    ind = conn.execute(extract.UPSERT_SQL, (synthetic, [type_], [norm[0]], [norm[1][:2048]])).fetchone()[0]
    sid = conn.execute(
        "INSERT INTO app.sighting (indicator_id, complaint_revision_id, source_field, span_start, span_end, extractor, "
        "rule, rules_version, role) VALUES (%s, %s, 'officer', %s, %s, 'analyst', 'officer.add', %s, %s) RETURNING id",
        (ind, rev, span[0] if span else None, span[1] if span else None, OFFICER_RULES, role)).fetchone()[0]
    conn.execute("INSERT INTO app.sighting_review (complaint_revision_id, sighting_id, action, role, reason, created_by) "
                 "VALUES (%s, %s, 'add', %s, %s, %s)", (rev, sid, role, reason, user_id))
    if replaces is not None:
        conn.execute("INSERT INTO app.sighting_review (complaint_revision_id, sighting_id, action, reason, created_by) "
                     "VALUES (%s, %s, 'reject', %s, %s)", (rev, replaces, reason, user_id))
    # The batch's correlation runs again: every write there skips what exists, so only the new identifier is new work.
    conn.execute("UPDATE app.work_item SET state = 'queued', attempts = 0, lease_owner = NULL, lease_until = NULL, "
                 "last_error = NULL, updated_at = now() WHERE stage = 'correlate' AND subject_type = 'batch' "
                 "AND subject_id = %s", (batch_id,))
    record_event(conn, action="identifier.add", entity_type="complaint_revision", entity_id=rev, actor_id=user_id,
                 payload={"sighting_id": sid, "indicator_id": ind, "type": type_, "role": role, "replaces": replaces,
                          "from_text": span is not None, "batch_id": batch_id})
    return {"sighting_id": sid, "indicator_id": ind, "batch_id": batch_id}
