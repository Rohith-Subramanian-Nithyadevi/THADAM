"""F20: ask the local model for a website type suggestion, store it, and show it (DECISIONS C38).

Runs in the llm-worker, one question at a time. The worker reads the saved page text (read-only evidence folder) and the
complaint text (complainant details already replaced); both go only to the model on this machine.

A record gets a suggestion by itself once its website was scored, and a new one when a newer visit was analysed, unless a
person has already decided. An Analyst or Reviewer can ask again at any time.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime

import psycopg

from app import classify, llm, netmode, pii, score
from app.audit import record_event
from app.blobstore import BlobStore
from app.config import Settings
from app.db import connect
from app.payflow import _site_ids

log = logging.getLogger("thadam.classifyflow")

TICK_LOCK = 0x54484441_4D000020
PER_TICK = 5  # role labelling shares this worker, so it gets a turn in between
UNDECIDED = ("ai_proposed", "under_review", "needs_examination")

DUE = """
WITH last AS (SELECT DISTINCT ON (record_id) record_id, created_at, capture_id, abstained FROM app.classification_proposal
              ORDER BY record_id, id DESC),
     asked AS (SELECT record_id, max(requested_at) AS at FROM app.classify_request GROUP BY record_id),
     seen AS (SELECT j.indicator_id, max(s.capture_id) AS capture_id FROM app.content_scan s JOIN app.capture c ON c.id = s.capture_id
              JOIN app.capture_job j ON j.id = c.job_id WHERE s.status <> 'failed' GROUP BY j.indicator_id)
SELECT r.id FROM app.record r
LEFT JOIN last ON last.record_id = r.id LEFT JOIN asked ON asked.record_id = r.id LEFT JOIN seen ON seen.indicator_id = r.indicator_id
WHERE (asked.at IS NOT NULL AND (last.record_id IS NULL OR last.created_at < asked.at))
   OR (app.record_state(r.id)::text = ANY(%s)
       AND (last.record_id IS NULL OR seen.capture_id > coalesce(last.capture_id, 0)
            OR (last.capture_id IS NULL AND NOT last.abstained))  -- a type named without the page, before C51: replaced once
       AND EXISTS (SELECT 1 FROM app.score_run sr WHERE sr.indicator_id = r.indicator_id)
       AND NOT EXISTS (SELECT 1 FROM app.score_job q WHERE q.indicator_id = r.indicator_id AND q.state IN ('queued', 'leased')))
ORDER BY asked.at IS NULL OR last.created_at >= asked.at, last.record_id IS NOT NULL, r.id DESC LIMIT %s"""


def tick(settings: Settings, client: llm.LlmClient | None = None) -> dict:
    """Answer up to PER_TICK records. When the model runtime is off nothing is stored and the work waits."""
    out = {"done": 0, "abstained": 0, "failed": 0}
    client = client or llm.client_for(settings)
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    with connect(settings, "thadam-classify") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**out, "busy": 1}
        conn.commit()
        try:
            netmode.scope(conn, settings)  # lab records wait for Lab mode, so they never delay an uploaded file (C61)
            rows = conn.execute(DUE, (list(UNDECIDED), PER_TICK)).fetchall()
            conn.commit()
            for (rid,) in rows:
                try:
                    got = suggest_one(conn, settings, store, client, rid)
                    conn.commit()
                    out["done"] += 1
                    out["abstained"] += got.abstained
                except llm.LlmUnavailable:
                    conn.rollback()
                    return {**out, "runtime_unavailable": 1}
                except Exception as exc:
                    conn.rollback()
                    log.warning("suggestion for record %s failed: %s", rid, exc.__class__.__name__)
                    out["failed"] += 1
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return out


def waiting(conn: psycopg.Connection) -> int:
    return len(conn.execute(DUE, (list(UNDECIDED), 1000)).fetchall())


def _known_types(conn, similar: list[dict] | None) -> dict[str, str]:
    """Website -> the type a second person approved for it, for the websites with similar text."""
    out = {}
    for s in similar or []:
        row = conn.execute(
            "SELECT t.label_ps FROM app.record r JOIN LATERAL (SELECT d.id, d.website_type_code FROM app.review_decision d WHERE "
            "d.record_id = r.id AND d.website_type_code IS NOT NULL ORDER BY d.id DESC LIMIT 1) d ON true "
            "JOIN app.approval a ON a.subject_type = 'record' AND a.decision_id = d.id AND a.decision = 'approved' "
            "JOIN gov.website_type t ON t.code = d.website_type_code WHERE r.indicator_id = %s ORDER BY d.id DESC LIMIT 1",
            (s["indicator_id"],)).fetchone()
        if row:
            out[s["website"]] = row[0]
    return out


def material(conn, settings: Settings, store: BlobStore, record_id: int) -> tuple[classify.Material, dict]:
    """What the model may read about this record, and where it came from."""
    ind, rev, enc, synthetic = conn.execute(
        "SELECT r.indicator_id, cr.id, cr.narrative_enc, c.is_synthetic FROM app.record r JOIN app.complaint c ON c.id = r.complaint_id "
        "JOIN LATERAL (SELECT id, narrative_enc FROM app.complaint_revision WHERE complaint_id = c.id ORDER BY id DESC LIMIT 1) cr "
        "ON true WHERE r.id = %s", (record_id,)).fetchone()
    inputs = score.gather(conn, ind, datetime.now(UTC))
    page = inputs.get("content")
    text, capture = "", None
    if page:
        capture = page["capture_id"]
        row = conn.execute("SELECT encode(sha256, 'hex') FROM app.capture_artifact WHERE capture_id = %s AND kind = 'visible_text'",
                           (capture,)).fetchone()
        if row:
            text = b"".join(store.read_verified(row[0])).decode("utf-8", "replace")
        dom = conn.execute("SELECT encode(a.sha256, 'hex'), c.final_url FROM app.capture_artifact a JOIN app.capture c "
                           "ON c.id = a.capture_id WHERE a.capture_id = %s AND a.kind = 'dom_html'", (capture,)).fetchone()
        if dom and text:
            from app import content

            hidden = content._dom(b"".join(store.read_verified(dom[0])), dom[1] or "")["hidden"]
            text, _ = classify.strip_hidden(text, hidden)
    text, orders = classify.cut_orders(text)
    genuine = {r[0]: list(r[1]) for r in conn.execute("SELECT name, legit_domains FROM cfg.brand WHERE active").fetchall()}
    facts, missing = classify.facts_of(inputs, _known_types(conn, (page or {}).get("similar")), genuine)
    latest = score.latest(conn, ind)
    red = frozenset(f["rule_code"] for f in (latest or {}).get("flags", []) if f["result"] is True)
    m = classify.Material(website=inputs["website"]["value"], story=pii.decrypt_narrative(settings, enc) if enc else "", page=text,
                          facts=facts, missing=missing, red=red, orders_removed=orders)
    return m, {"revision_id": rev, "capture_id": capture, "synthetic": synthetic}


def suggest_one(conn, settings: Settings, store: BlobStore, client: llm.LlmClient, record_id: int) -> classify.Suggestion:
    m, src = material(conn, settings, store, record_id)
    conn.commit()  # do not hold a transaction open while the model thinks
    got, attempts = classify.suggest(client, m)
    digest = client.model_digest() if attempts else None
    call = None
    for a in attempts:
        call = conn.execute(
            "INSERT INTO app.llm_call (purpose, record_id, complaint_revision_id, runtime_url, model_name, model_digest, prompt_version, "
            "prompt_sha256, prompt_enc, response_enc, schema_valid, attempt, latency_ms, tokens_in, tokens_out, error_code, "
            "injection_suspected) VALUES ('classify', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (record_id, src["revision_id"], client.base_url[:200], client.model, digest, classify.PROMPT_VERSION,
             hashlib.sha256(a.prompt.encode()).digest(), pii.encrypt_narrative(settings, a.prompt),
             pii.encrypt_narrative(settings, a.reply.text) if a.reply else None, a.schema_valid, a.n,
             a.reply.latency_ms if a.reply else None, a.reply.tokens_in if a.reply else None,
             a.reply.tokens_out if a.reply else None, a.error_code, m.orders_removed > 0)).fetchone()[0]
    facts_sha = hashlib.sha256(json.dumps(m.facts, sort_keys=True).encode()).digest()
    pid = conn.execute(
        "INSERT INTO app.classification_proposal (record_id, website_type_top3, fraud_type_top3, confidence, abstained, signals_used, "
        "llm_call_id, is_synthetic, prompt_version, model_name, revision_id, capture_id, facts_sha256, why_abstained, reasons_enc) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (record_id, json.dumps(got.website), json.dumps(got.fraud), got.confidence, got.abstained,
         json.dumps({"signals": got.signals, "reasons_dropped": got.dropped, "orders_removed": m.orders_removed}), call,
         src["synthetic"], classify.PROMPT_VERSION, client.model, src["revision_id"], src["capture_id"], facts_sha, got.why,
         pii.encrypt_narrative(settings, json.dumps(got.reasons, ensure_ascii=False)))).fetchone()[0]
    record_event(conn, action="record.suggested", entity_type="record", entity_id=record_id, payload={
        "proposal_id": pid, "model": client.model, "prompt_version": classify.PROMPT_VERSION, "website_type": got.website[0]["code"],
        "confidence": f"{got.confidence:.2f}", "abstained": got.abstained, "why": got.why, "attempts": len(attempts)})
    return got


# ------------------------------------------------------------------ the screen

def view(conn, settings: Settings, record_id: int) -> dict | None:
    """The latest suggestion of a record with its reasons and the 12 PS signals. None = no such record."""
    if conn.execute("SELECT 1 FROM app.record WHERE id = %s", (record_id,)).fetchone() is None:
        return None
    asked = conn.execute("SELECT max(requested_at) FROM app.classify_request WHERE record_id = %s", (record_id,)).fetchone()[0]
    p = conn.execute(
        "SELECT id, created_at, website_type_top3, fraud_type_top3, confidence::text, abstained, why_abstained, signals_used, "
        "reasons_enc, model_name, prompt_version, capture_id, is_synthetic FROM app.classification_proposal WHERE record_id = %s "
        "ORDER BY id DESC LIMIT 1", (record_id,)).fetchone()
    waits = asked is not None and (p is None or p[1] < asked)
    if p is None:
        return {"suggestion": None, "requested": waits}
    labels = {r[0]: r for r in conn.execute("SELECT code, label_ps, label_ta FROM gov.website_type").fetchall()}
    frauds = {r[0]: r for r in conn.execute("SELECT code, label, label_ta FROM gov.fraud_type").fetchall()}
    name = lambda rows, names: [{**r, "label": names[r["code"]][1], "label_ta": names[r["code"]][2]} for r in rows or []]  # noqa: E731
    d = p[7] or {}
    return {"requested": waits, "suggestion": {
        "id": p[0], "created_at": p[1], "website_types": name(p[2], labels), "fraud_types": name(p[3], frauds), "confidence": p[4],
        "abstained": p[5], "why_abstained": p[6], "signals": d.get("signals", []), "reasons_dropped": d.get("reasons_dropped", 0),
        "orders_removed": d.get("orders_removed", 0), "reasons": json.loads(pii.decrypt_narrative(settings, p[8])) if p[8] else [],
        "model": p[9], "prompt_version": p[10], "page_read": p[11] is not None, "synthetic": p[12]}}


def request(conn, record_id: int, user_id) -> bool:
    """Ask the model again. False = already waiting."""
    conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (TICK_LOCK % 2**31, record_id % 2**31))
    open_ = conn.execute("SELECT 1 FROM app.classify_request q WHERE q.record_id = %s AND NOT EXISTS (SELECT 1 FROM "
                         "app.classification_proposal p WHERE p.record_id = q.record_id AND p.created_at >= q.requested_at)",
                         (record_id,)).fetchone()
    if open_:
        return False
    conn.execute("INSERT INTO app.classify_request (record_id, requested_by) VALUES (%s, %s)", (record_id, user_id))
    record_event(conn, action="record.suggestion_requested", entity_type="record", entity_id=record_id, actor_id=user_id, payload={})
    return True
