"""F17: run the payment analysis on finished website visits, keep the findings, and give the scorer and the screens the
payment facts of a website. The analysis itself is app/payments.py; it runs in the doc-worker (no internet)."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

import psycopg

from app import capture, payments
from app.audit import record_event
from app.blobstore import BlobStore
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.payflow")

SCANS_PER_TICK = 5
MAX_HISTORY = 10
EVIDENCE_FILE = {"text": "visible_text", "dom": "dom_html", "request": "har", "ocr": "screenshot"}
BUILT_OUT = ("success", "login_required", "private_profile", "account_suspended", "access_denied")


def tool_versions() -> dict:
    import subprocess
    from importlib.metadata import version

    out = {"analyser": payments.ANALYSER_VERSION, "zxing-cpp": version("zxing-cpp"), "pillow": version("pillow")}
    try:
        out["tesseract"] = subprocess.run(["tesseract", "--version"], capture_output=True, timeout=10,
                                          text=True).stdout.splitlines()[0].split()[-1]
    except (OSError, subprocess.SubprocessError, IndexError):
        out["tesseract"] = "not available"
    return out


# ------------------------------------------------------------------ one tick

DUE = (
    "SELECT c.id FROM app.capture c WHERE NOT EXISTS (SELECT 1 FROM app.payment_scan s WHERE s.capture_id = c.id) "
    "AND c.outcome = ANY(%s::app.capture_outcome[]) AND EXISTS (SELECT 1 FROM app.capture_artifact a WHERE "
    "a.capture_id = c.id AND a.kind = 'dom_html') ORDER BY c.id LIMIT %s")


def tick(settings: Settings, analyse=payments.analyse, versions=tool_versions) -> dict:
    """Analyse visits that have no analysis yet. One tick at a time; a visit that cannot be read is recorded as failed
    (its payment facts stay Unknown) and is not tried again."""
    out = {"done": 0, "failed": 0}
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    with connect(settings, "thadam-payment") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (payments.TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**out, "busy": 1}
        conn.commit()
        try:
            ids = [r[0] for r in conn.execute(DUE, (list(BUILT_OUT), SCANS_PER_TICK)).fetchall()]
            tools = versions() if ids else {}
            for cap in ids:
                try:
                    scan_one(conn, settings, store, cap, tools, analyse)
                    conn.commit()
                    out["done"] += 1
                except Exception as exc:
                    conn.rollback()
                    log.warning("payment analysis of visit %s failed: %s", cap, exc.__class__.__name__)
                    conn.execute("INSERT INTO app.payment_scan (capture_id, status, detail, analyser_version, "
                                 "tool_versions) VALUES (%s, 'failed', %s, %s, %s) ON CONFLICT DO NOTHING",
                                 (cap, exc.__class__.__name__, payments.ANALYSER_VERSION, json.dumps(tools)))
                    record_event(conn, action="payment.scan_failed", entity_type="capture", entity_id=cap,
                                 payload={"why": exc.__class__.__name__})
                    conn.commit()
                    out["failed"] += 1
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (payments.TICK_LOCK,))
            conn.commit()
    return out


def _gateways(conn) -> list[payments.Gateway]:
    return [payments.Gateway(r[0], r[1], tuple(r[2]), r[3]) for r in conn.execute(
        "SELECT id, name, domains, rbi_status FROM cfg.gateway WHERE active ORDER BY id").fetchall()]


def _indicator(conn, typ: str, value: str, synthetic: bool) -> int:
    row = conn.execute("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) VALUES (%s, %s, %s, %s) "
                       "ON CONFLICT (type, value_norm) DO NOTHING RETURNING id", (typ, value, value, synthetic)).fetchone()
    return row[0] if row else conn.execute("SELECT id FROM app.indicator WHERE type = %s AND value_norm = %s",
                                           (typ, value)).fetchone()[0]


def scan_one(conn: psycopg.Connection, settings: Settings, store: BlobStore, cap: int, tools: dict,
             analyse=payments.analyse) -> payments.Scan:
    from app import correlate, score

    job_reason, ind, synthetic, input_url, final_url, elements = conn.execute(
        "SELECT j.reason, j.indicator_id, i.is_synthetic, c.input_url, c.final_url, c.elements FROM app.capture c "
        "JOIN app.capture_job j ON j.id = c.job_id JOIN app.indicator i ON i.id = j.indicator_id WHERE c.id = %s",
        (cap,)).fetchone()
    files = dict(conn.execute("SELECT kind::text, encode(sha256, 'hex') FROM app.capture_artifact WHERE capture_id = %s",
                              (cap,)).fetchall())

    def read(kind: str) -> bytes | None:
        return b"".join(store.read_verified(files[kind])) if kind in files else None

    scan = analyse(dom=read("dom_html") or b"", text=(read("visible_text") or b"").decode("utf-8", "replace"),
                   screenshot=read("screenshot"), requests=payments.har_urls(read("har") or b""),
                   final_url=final_url or input_url, elements=elements, gateways=_gateways(conn))
    conn.execute("INSERT INTO app.payment_scan (capture_id, status, detail, analyser_version, tool_versions, ocr_ran, "
                 "qr_seen, claims) VALUES (%s, 'ok', %s, %s, %s, %s, %s, %s)",
                 (cap, "; ".join(scan.problems)[:300] or None, payments.ANALYSER_VERSION, json.dumps(tools),
                  scan.ocr_ran, scan.qr_seen, json.dumps(scan.claims)))
    for f in scan.findings:
        if f.qr_png:
            sha = store.put(conn, f.qr_png, component="payment").sha256
        else:
            sha = files.get(EVIDENCE_FILE.get(f.extractor, ""), files.get("dom_html"))
        ident = _indicator(conn, f.value_type, f.value[:2048], synthetic) if f.value_type and f.value else None
        conn.execute(
            "INSERT INTO app.payment_finding (capture_id, mode, extractor, identifier_id, beneficiary_name, gateway_id, "
            "gateway_domain, qr_fields, evidence_sha256, quote, confidence) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, "
            "decode(%s, 'hex'), %s, %s)",
            (cap, f.mode, f.extractor, ident, (f.beneficiary or "").strip()[:200] or None, f.gateway_id,
             (f.gateway_domain or "")[:253] or None, json.dumps(f.qr_fields) if f.qr_fields else None, sha,
             (f.quote or "").replace("\x00", "")[:200] or None, f.confidence))
    # One visit of each payment link's landing page. Never from a page that was itself reached through such a link.
    if job_reason != "payment_link" and scan.links:
        pid = capture._persona(conn)[0]
        for url in scan.links:
            link_ind = _indicator(conn, "url", url, synthetic)
            correlate._insert_url(conn, link_ind, url)
            key = f"paylink:{cap}:{hashlib.sha256(url.encode()).hexdigest()[:24]}"
            seen = conn.execute("SELECT id FROM app.capture_job WHERE indicator_id = %s AND reason = 'payment_link' AND "
                                "created_at > now() - interval '1 day' ORDER BY id DESC LIMIT 1", (link_ind,)).fetchone()
            # Many sites can carry the same link: one visit a day is enough for all of them.
            job = seen[0] if seen else capture._create_job(conn, settings, link_ind, url, pid, "payment_link", key)[0]
            conn.execute("INSERT INTO app.payment_link_visit (capture_id, link_url, capture_job_id) VALUES (%s, %s, %s) "
                         "ON CONFLICT DO NOTHING", (cap, url, job))
    record_event(conn, action="payment.scanned", entity_type="capture", entity_id=cap, payload={
        "modes": sorted({f.mode for f in scan.findings}), "findings": len(scan.findings), "links": len(scan.links),
        "ocr_ran": scan.ocr_ran, "qr_codes": scan.qr_seen})
    score.queue_for_website(conn, ind)
    # A landing page was analysed: the site that carried the link changes too.
    for (site,) in conn.execute("SELECT DISTINCT j.indicator_id FROM app.payment_link_visit v JOIN app.capture c ON c.id = "
                                "v.capture_id JOIN app.capture_job j ON j.id = c.job_id JOIN app.capture mine ON "
                                "mine.job_id = v.capture_job_id WHERE mine.id = %s", (cap,)).fetchall():
        score.queue_for_website(conn, site)
    return scan


def dispatch(settings: Settings) -> None:
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.payment_tick", args=[settings.postgres_db])
    except Exception as exc:  # pragma: no cover - Redis down; the scheduled tick still runs
        log.warning("could not queue a payment tick now (%s)", exc.__class__.__name__)


# ------------------------------------------------------------------ facts for the scorer and the screens

def _site_ids(conn, ind_id: int) -> list[int]:
    """The website itself; for a domain also its URLs (same rule as the score's capture facts)."""
    typ = conn.execute("SELECT type::text FROM app.indicator WHERE id = %s", (ind_id,)).fetchone()[0]
    ids = [ind_id]
    if typ == "domain":
        ids += [r[0] for r in conn.execute("SELECT indicator_id FROM app.url WHERE domain_id = %s", (ind_id,)).fetchall()]
    return ids


FINDINGS = (
    "SELECT f.id, f.mode, f.extractor::text, i.type::text, i.value_norm, f.beneficiary_name, f.gateway_domain, g.name, "
    "g.rbi_status, f.qr_fields, encode(f.evidence_sha256, 'hex'), f.quote, f.confidence::text, f.identifier_id "
    "FROM app.payment_finding f LEFT JOIN app.indicator i ON i.id = f.identifier_id "
    "LEFT JOIN cfg.gateway g ON g.id = f.gateway_id WHERE f.capture_id = %s ORDER BY f.id")
F_KEYS = ("id", "mode", "extractor", "value_type", "value", "beneficiary", "gateway_domain", "gateway_name",
          "gateway_status", "qr_fields", "evidence_sha256", "quote", "confidence", "identifier_id")


def findings(conn, cap: int) -> list[dict]:
    return [dict(zip(F_KEYS, r)) for r in conn.execute(FINDINGS, (cap,)).fetchall()]


def facts(conn: psycopg.Connection, ind_id: int, as_of: datetime | None = None) -> dict | None:
    """Payment facts of a website from its latest analysed visit, or None when no visit was analysed (= Unknown)."""
    ids = _site_ids(conn, ind_id)
    scans = conn.execute(
        "SELECT s.capture_id, c.finished_at, s.claims, s.ocr_ran, s.qr_seen, s.detail, c.elements FROM app.payment_scan s "
        "JOIN app.capture c ON c.id = s.capture_id JOIN app.capture_job j ON j.id = c.job_id WHERE s.status = 'ok' AND "
        "j.indicator_id = ANY(%s) ORDER BY s.capture_id DESC LIMIT %s", (ids, MAX_HISTORY)).fetchall()
    if not scans:
        return None
    cap, at, claims_, ocr, qr_seen, problems, elements = scans[0]
    found = findings(conn, cap)
    links = []
    jobs = dict(conn.execute("SELECT link_url, capture_job_id FROM app.payment_link_visit WHERE capture_id = %s",
                             (cap,)).fetchall())
    for url in sorted({f["value"] for f in found if f["mode"] == "payment_link" and (f["value"] or "").startswith("http")}):
        v = conn.execute("SELECT id, outcome::text, final_url FROM app.capture WHERE job_id = %s",
                         (jobs.get(url),)).fetchone()
        landed = payments._host(v[2]) if v and v[2] else None
        known = payments.gateway_of(landed or payments._host(url), _gateways(conn))
        links.append({"url": url, "host": payments._host(url), "capture_id": v[0] if v else None,
                      "outcome": v[1] if v else None, "landed_host": landed,
                      "landed_registrable": payments._registrable(landed), "gateway": known.name if known else None,
                      "landed_suspicious": _suspicious(conn, landed) if landed else [],
                      "gateways": sorted({(f["gateway_domain"], f["gateway_name"], f["gateway_status"]) for f in
                                          (findings(conn, v[0]) if v else []) if f["mode"] == "gateway"},
                                         key=lambda g: tuple(x or "" for x in g))})
    id_list = sorted({(f["value_type"], f["value"], f["identifier_id"]) for f in found
                      if f["value_type"] in ("upi_vpa", "bank_account", "crypto_wallet")}, key=lambda x: x[:2])
    used = []
    for typ, value, iid in id_list:
        n = conn.execute("SELECT count(DISTINCT cr.complaint_id) FROM app.sighting s JOIN app.complaint_revision cr ON "
                         "cr.id = s.complaint_revision_id WHERE s.indicator_id = %s", (iid,)).fetchone()[0]
        sites = [r[0] for r in conn.execute(
            "SELECT DISTINCT i.value_norm FROM app.payment_finding f JOIN app.capture c ON c.id = f.capture_id JOIN "
            "app.capture_job j ON j.id = c.job_id JOIN app.indicator i ON i.id = j.indicator_id WHERE f.identifier_id = "
            "%s AND NOT j.indicator_id = ANY(%s) AND j.reason <> 'payment_link' ORDER BY 1 LIMIT 20", (iid, ids)).fetchall()]
        used.append({"type": typ, "value": value, "complaints": n, "other_websites": _other_sites(sites, claims_)})
    history = []
    for c, when, *_ in scans[::-1]:
        vals = sorted({f["value"] for f in (found if c == cap else findings(conn, c))
                       if f["value_type"] in ("upi_vpa", "bank_account", "crypto_wallet")})
        history.append({"capture_id": c, "at": when.isoformat(), "identifiers": vals})
    return {"capture_id": cap, "at": at.isoformat(), "site": payments._registrable(claims_.get("host")),
            "modes": [m for m in payments.MODE_CODES if any(f["mode"] == m for f in found)],
            "findings": [{k: v for k, v in f.items() if k not in ("id", "identifier_id")} for f in found],
            "claims": claims_, "gateways_named": claims_.get("gateways_named"), "links": [{**x, "gateways": [list(g) for g in x["gateways"]]} for x in links],
            "used_elsewhere": used, "history": history, "ocr_ran": ocr, "qr_seen": qr_seen,
            "qr_like_images": (elements or {}).get("qr_like_images") if isinstance(elements, dict) else None,
            "problems": problems}


def _other_sites(values: list[str], claims_: dict) -> list[str]:
    own = payments._registrable(claims_.get("host"))
    return [v for v in values if payments._registrable(payments._host(v) if "://" in v else v) != own]


def _suspicious(conn, host: str) -> list[str]:
    """Why a landing domain is suspicious: its own status facts and look-alike matches. [] = nothing known."""
    name = host.removeprefix("www.")
    row = conn.execute("SELECT id FROM app.indicator WHERE type = 'domain' AND value_norm = ANY(%s) ORDER BY "
                       "length(value_norm) DESC LIMIT 1", ([name, payments._registrable(name)],)).fetchone()
    if row is None:
        return []
    out = [r[0] for r in conn.execute("SELECT DISTINCT status::text FROM app.indicator_status_fact WHERE indicator_id = %s "
                                      "AND valid_to IS NULL AND status <> 'whitelisted_benign' ORDER BY 1", row).fetchall()]
    if conn.execute("SELECT 1 FROM app.lookalike_current WHERE indicator_id = %s LIMIT 1", row).fetchone():
        out.append("lookalike")
    return out


def bundle_facts(conn, cap: int | None) -> dict | None:
    """PS (n) items 7 to 10 for one visit (F13 bundle). None = this visit was not analysed."""
    if cap is None or conn.execute("SELECT 1 FROM app.payment_scan WHERE capture_id = %s AND status = 'ok'",
                                   (cap,)).fetchone() is None:
        return None
    labels = dict((m[0], m[1]) for m in payments.MODES)
    found = findings(conn, cap)
    return {
        "methods": [labels[m] for m in payments.MODE_CODES if any(f["mode"] == m for f in found)],
        "gateways": sorted({f"{f['gateway_name'] or 'Not identified'} ({f['gateway_domain']})" for f in found
                            if f["mode"] == "gateway"}),
        "identifiers": sorted({f"{f['value_type']}: {f['value']}" + (f" ({f['beneficiary']})" if f["beneficiary"] else "")
                               + (f" [read from a picture, {f['confidence']}]" if f["extractor"] == "ocr" else "")
                               for f in found if f["value"] and f["value_type"] != "payment_link"}),
        "qr_files": sorted({f["evidence_sha256"] for f in found if f["qr_fields"]}),
        "findings": found}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
