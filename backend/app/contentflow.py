"""F19: run the content analysis on finished website visits, keep the findings, and give the scorer and the risk profile
the content facts of a website. The analysis is app/content.py; it runs in the doc-worker (no internet)."""

from __future__ import annotations

import json
import logging

import psycopg

from app import content
from app.audit import record_event
from app.blobstore import BlobStore
from app.config import Settings
from app.db import connect
from app.payflow import BUILT_OUT, _site_ids

log = logging.getLogger("thadam.contentflow")

SCANS_PER_TICK = 20
MAX_CANDIDATES = 200   # websites whose text is compared in full with this one
MIN_PERCENT = 30       # less alike than this is not worth listing
KNOWN_BAD = {"blacklisted", "previously_actioned", "confirmed_fraud"}
MAX_SIMILAR = 10

DUE = (
    "SELECT c.id FROM app.capture c WHERE NOT EXISTS (SELECT 1 FROM app.content_scan s WHERE s.capture_id = c.id) "
    "AND c.outcome = ANY(%s::app.capture_outcome[]) AND EXISTS (SELECT 1 FROM app.capture_artifact a WHERE "
    "a.capture_id = c.id AND a.kind = 'dom_html') ORDER BY c.id LIMIT %s")


def tick(settings: Settings, analyse=content.analyse) -> dict:
    """Analyse visits that have no content analysis yet. A visit that cannot be read is recorded as failed (its content
    facts stay Unknown) and is not tried again."""
    out = {"done": 0, "failed": 0}
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    with connect(settings, "thadam-content") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (content.TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**out, "busy": 1}
        conn.commit()
        try:
            for (cap,) in conn.execute(DUE, (list(BUILT_OUT), SCANS_PER_TICK)).fetchall():
                try:
                    scan_one(conn, store, cap, analyse)
                    conn.commit()
                    out["done"] += 1
                except Exception as exc:
                    conn.rollback()
                    log.warning("content analysis of visit %s failed: %s", cap, exc.__class__.__name__)
                    conn.execute("INSERT INTO app.content_scan (capture_id, status, analyser_version) VALUES (%s, 'failed', %s) "
                                 "ON CONFLICT DO NOTHING", (cap, content.ANALYSER_VERSION))
                    record_event(conn, action="content.scan_failed", entity_type="capture", entity_id=cap,
                                 payload={"why": exc.__class__.__name__})
                    conn.commit()
                    out["failed"] += 1
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (content.TICK_LOCK,))
            conn.commit()
    return out


def _brands(conn) -> list[dict]:
    return [{"name": r[0], "keywords": list(r[1]), "legit_domains": list(r[2]), "sector": r[3]} for r in conn.execute(
        "SELECT name, keywords, legit_domains, sector FROM cfg.brand WHERE active ORDER BY id").fetchall()]


def scan_one(conn: psycopg.Connection, store: BlobStore, cap: int, analyse=content.analyse) -> content.Content:
    from app import score

    ind, final_url, input_url = conn.execute(
        "SELECT j.indicator_id, c.final_url, c.input_url FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
        "WHERE c.id = %s", (cap,)).fetchone()
    files = dict(conn.execute("SELECT kind::text, encode(sha256, 'hex') FROM app.capture_artifact WHERE capture_id = %s",
                              (cap,)).fetchall())

    def read(kind: str) -> bytes:
        return b"".join(store.read_verified(files[kind])) if kind in files else b""

    found = analyse(dom=read("dom_html"), text=read("visible_text").decode("utf-8", "replace"),
                    final_url=final_url or input_url, brands=_brands(conn))
    conn.execute("INSERT INTO app.content_scan (capture_id, status, analyser_version, facts, sketch) VALUES (%s, %s, %s, %s, %s)",
                 (cap, found.status, content.ANALYSER_VERSION, json.dumps(found.facts()).replace("\\u0000", ""), found.sketch))
    record_event(conn, action="content.scanned", entity_type="capture", entity_id=cap, payload={
        "status": found.status, "words": found.words, "signs": sorted(found.signs),
        "fields": sorted({f["kind"] for f in found.fields})})
    score.queue_for_website(conn, ind)
    for other in _similar_sites(conn, found.sketch, _site_ids(conn, ind), final_url or input_url):
        if other["percent"] >= 50:  # the copy is known now: the earlier website's answer may change too
            score.queue_for_website(conn, other["indicator_id"])
    return found


# ------------------------------------------------------------------ what THADAM knows about another website

def known_as(conn, ind_id: int) -> list[str]:
    """Why a website counts as known: its own and its domain's status facts, and a person's approved fraud decision."""
    row = conn.execute("SELECT domain_id FROM app.url WHERE indicator_id = %s", (ind_id,)).fetchone()
    ids = [ind_id] + ([row[0]] if row and row[0] else [])
    out = {r[0] for r in conn.execute("SELECT DISTINCT status::text FROM app.indicator_status_fact WHERE indicator_id = ANY(%s) "
                                      "AND valid_to IS NULL AND status <> 'new'", (ids,)).fetchall()}
    if conn.execute(
            "SELECT 1 FROM app.record r JOIN LATERAL (SELECT a.decision FROM app.approval a WHERE a.subject_type = 'record' "
            "AND a.subject_id = r.id ORDER BY a.id DESC LIMIT 1) a ON a.decision = 'approved' WHERE r.indicator_id = ANY(%s) "
            "AND app.record_state(r.id)::text IN ('confirmed', 'modified') LIMIT 1", (ids,)).fetchone():
        out.add("confirmed_fraud")
    return sorted(out)


def _similar_sites(conn, sketch: list[int], own: list[int], url: str) -> list[dict]:
    if not sketch:
        return []
    mine = content._registrable(content._host(url))
    rows = conn.execute(
        "SELECT j.indicator_id, i.value_norm, s.sketch, c.id, c.final_url FROM app.content_scan s JOIN app.capture c ON "
        "c.id = s.capture_id JOIN app.capture_job j ON j.id = c.job_id JOIN app.indicator i ON i.id = j.indicator_id "
        "WHERE s.sketch && %s::bigint[] AND NOT j.indicator_id = ANY(%s) ORDER BY c.id DESC LIMIT %s",
        (sketch, own, MAX_CANDIDATES)).fetchall()
    best: dict[str, dict] = {}
    for ind, value, other, cap, final in rows:
        site = content._registrable(content._host(final or value) or value)
        percent = int(content.similarity(sketch, list(other)) * 100)
        if site != mine and percent >= MIN_PERCENT and percent > best.get(site, {"percent": 0})["percent"]:
            best[site] = {"indicator_id": ind, "website": value, "percent": percent, "capture_id": cap}
    return sorted(best.values(), key=lambda x: (-x["percent"], x["website"]))[:MAX_SIMILAR]


# ------------------------------------------------------------------ facts for the scorer and the screens

def facts(conn: psycopg.Connection, ind_id: int) -> dict | None:
    """Content facts of a website from its latest analysed visit, or None when no visit was analysed (= Unknown)."""
    ids = _site_ids(conn, ind_id)
    row = conn.execute(
        "SELECT s.capture_id, c.finished_at, s.facts, s.sketch, coalesce(c.final_url, c.input_url) FROM app.content_scan s "
        "JOIN app.capture c ON c.id = s.capture_id JOIN app.capture_job j ON j.id = c.job_id WHERE s.status <> 'failed' AND "
        "j.indicator_id = ANY(%s) ORDER BY s.capture_id DESC LIMIT 1", (ids,)).fetchone()
    if row is None:
        return None
    similar = None
    if row[3]:
        similar = [{**x, "why": known_as(conn, x["indicator_id"])} for x in _similar_sites(conn, list(row[3]), ids, row[4])]
    return {"capture_id": row[0], "at": row[1].isoformat(), **row[2], "similar": similar}


def leads_to(conn, capture: dict | None, page: dict | None, pay: dict | None, own: str | None) -> list[dict] | None:
    """Other domains this website sends its visitors to, with what THADAM knows about them. None = not visited yet."""
    if capture is None and page is None and pay is None:
        return None
    found: dict[tuple[str, str], None] = {}
    for h in (capture or {}).get("hops") or []:
        found[(h.get("registrable") or "", "redirect")] = None
    for f in (page or {}).get("forms") or []:
        if f.get("offsite"):
            found[(content._registrable(f.get("target")) or "", "form")] = None
    for x in (pay or {}).get("links") or []:
        found[(x.get("landed_registrable") or "", "payment link")] = None
    out = []
    for domain, how in sorted(found):
        if not domain or domain == own:
            continue
        row = conn.execute("SELECT id FROM app.indicator WHERE type = 'domain' AND value_norm = %s", (domain,)).fetchone()
        out.append({"domain": domain, "how": how, "statuses": known_as(conn, row[0]) if row else []})
    return out[:50]
