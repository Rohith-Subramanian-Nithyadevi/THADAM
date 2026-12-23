"""Blacklist and threat-intelligence checks with local mirrors (F16, PS (f), DECISIONS C34).

Each source is copied into a local mirror; a domain is checked against the mirrors and THADAM's own records only, so
no domain name from a complaint is ever sent to an outside service. Five PS states:

  Confirmed Blacklisted  a current, authorised source lists the domain (or a parent name up to the registrable one)
  Reported               THADAM's own records: named in an earlier batch, under monitoring, or a recorded action
  Suspected              only a sign: look-alike, a listed address on the domain, tied to a blacklisted domain, or
                         listed by a source whose local copy is out of date
  Unknown                no source is switched on, or at least one has no current copy
  Not Found              every source was current and none lists it

A match is an intelligence indicator and not, by itself, a finding of fraud (PS (f)).
"""

from __future__ import annotations

import csv
import io
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import psycopg

from app import netmode
from app.audit import record_event
from app.config import Settings
from app.correlate import domain_parts
from app.db import connect

log = logging.getLogger("thadam.intel")

TICK_LOCK = 0x7468_6164_0016
MAX_LIST_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 500_000
CHECKS_PER_TICK = 200
RELATED_MAX = 50
STATES = {  # exact PS (f) words
    "confirmed_blacklisted": "Confirmed Blacklisted", "reported": "Reported", "suspected": "Suspected",
    "not_found": "Not Found", "unknown": "Unknown"}
NOTE = "A blacklist match is an intelligence indicator and not, by itself, a final determination of fraud."


def yes_no(state: str) -> str:
    """PS output column "Blacklist Status". Reported and Suspected are not a listing, and not a clear No either."""
    return {"confirmed_blacklisted": "Yes", "not_found": "No"}.get(state, "Unknown")


# ------------------------------------------------------------------ reading a list

@dataclass(frozen=True)
class Entry:
    value_type: str
    value: str
    registrable: str
    category: str | None
    listed_at: datetime | None


def _when(text: str) -> datetime | None:
    try:
        at = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _entry(value: str, category: str, listed: str) -> Entry | None:
    from app.extract import extract_text, norm_host

    value = value.strip()
    if "/" in value:  # a full address: normalised by the same code as addresses found in complaints (F06)
        found = {f.type: f.value for f in extract_text(value)[:4]}
        kind, norm, host = "url", found.get("url"), found.get("domain")
    else:
        host = norm_host(value)
        host = host.removeprefix("www.") if host else None
        kind, norm = "domain", host
    p = domain_parts(host) if host else None
    if norm is None or p is None:
        return None
    return Entry(kind, norm, p.registrable, category.strip()[:120] or None, _when(listed))


def parse_list(raw: bytes) -> tuple[list[Entry], int]:
    """CSV with the header `value[,category][,listed_at]`. Returns (entries, rows that could not be read).

    An empty list, a file without the header, or one with more bad rows than good ones is refused: a broken download
    must never look like "nobody is blacklisted"."""
    if len(raw) > MAX_LIST_BYTES:
        raise ValueError("list is larger than 20 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("list is not UTF-8 text") from None
    found: dict[tuple[str, str], Entry] = {}
    bad = 0
    try:
        rows = csv.DictReader(io.StringIO(text))
        if "value" not in (rows.fieldnames or []):
            raise ValueError("list has no 'value' column")
        for row in rows:
            e = _entry(row.get("value") or "", row.get("category") or "", row.get("listed_at") or "")
            if e is None:
                bad += 1
                continue
            found[(e.value_type, e.value)] = e
            if len(found) > MAX_ENTRIES:
                raise ValueError("list has more than 500,000 entries")
    except csv.Error as exc:
        raise ValueError(f"list is not readable CSV ({exc})"[:200]) from None
    if not found:
        raise ValueError("list has no usable entry")
    if bad > len(found):
        raise ValueError(f"{bad} of {bad + len(found)} rows could not be read")
    return list(found.values()), bad


# ------------------------------------------------------------------ refreshing a mirror

def store_list(conn: psycopg.Connection, store, code: str, raw: bytes, started: datetime, user_id=None) -> int:
    """Replace the mirror of one source with this list. Raises ValueError when the list cannot be used."""
    entries, bad = parse_list(raw)
    sha = store.put(conn, raw, component="intel").sha256
    rid = conn.execute("INSERT INTO app.intel_source_refresh (source_code, started_at, finished_at, status, "
                       "entry_count, bad_rows, file_sha256, requested_by) VALUES (%s, %s, %s, 'ok', %s, %s, "
                       "decode(%s, 'hex'), %s) RETURNING id",
                       (code, started, started, len(entries), bad, sha, user_id)).fetchone()[0]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO app.intel_feed_entry (source_code, value_type, value_norm, registrable, category, listed_at, "
            "last_refresh_id) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source_code, value_type, value_norm) "
            "DO UPDATE SET category = EXCLUDED.category, listed_at = EXCLUDED.listed_at, "
            "last_refresh_id = EXCLUDED.last_refresh_id, removed_at = NULL",
            [(code, e.value_type, e.value, e.registrable, e.category, e.listed_at, rid) for e in entries])
    gone = conn.execute("UPDATE app.intel_feed_entry SET removed_at = now() WHERE source_code = %s "
                        "AND removed_at IS NULL AND last_refresh_id <> %s", (code, rid)).rowcount
    record_event(conn, action="intel.refreshed", entity_type="intel_source_refresh", entity_id=rid, actor_id=user_id,
                 payload={"source": code, "entries": len(entries), "bad_rows": bad, "removed": gone, "sha256": sha})
    return rid


def record_failure(conn: psycopg.Connection, code: str, status: str, detail: str, started: datetime) -> None:
    rid = conn.execute("INSERT INTO app.intel_source_refresh (source_code, started_at, finished_at, status, detail) "
                       "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                       (code, started, started, status, detail[:300])).fetchone()[0]
    record_event(conn, action="intel.refresh_failed", entity_type="intel_source_refresh", entity_id=rid,
                 payload={"source": code, "status": status})


def fetch(settings: Settings, url: str, refresh_no: int) -> tuple[str, str | None, bytes | None]:
    """(lookup status, plain reason, bytes). Through the egress-proxy, like every other lookup."""
    import httpx

    proxy = f"http://feed-job{refresh_no:08d}:x@{settings.lookup_proxy_host}:{settings.lookup_proxy_port}"
    try:
        with httpx.Client(proxy=proxy, timeout=settings.lookup_timeout, follow_redirects=False) as c, \
                c.stream("GET", url) as resp:
            parts, size = [], 0
            for chunk in resp.iter_bytes():
                parts.append(chunk)
                size += len(chunk)
                if size > MAX_LIST_BYTES:
                    return "error", "list is larger than 20 MB", None
            refused = resp.headers.get("x-thadam-refused")
    except httpx.TimeoutException:
        return "timeout", f"no answer in {settings.lookup_timeout:g} s", None
    except httpx.HTTPError as exc:
        return "error", f"connection failed ({exc.__class__.__name__})", None
    if refused:
        return "refused", f"egress-proxy: {refused}"[:300], None
    if resp.status_code != 200:
        return "error", f"HTTP {resp.status_code}", None
    return "ok", None, b"".join(parts)


SOURCES = (
    "SELECT s.code, s.name, s.kind, s.endpoint, s.reliability, s.ttl_hours, s.lab_only, g.finished_at, l.finished_at, "
    "l.status::text, l.detail FROM cfg.intel_source s "
    "LEFT JOIN LATERAL (SELECT finished_at FROM app.intel_source_refresh r WHERE r.source_code = s.code AND "
    "r.status = 'ok' ORDER BY id DESC LIMIT 1) g ON true "
    "LEFT JOIN LATERAL (SELECT finished_at, status, detail FROM app.intel_source_refresh r WHERE "
    "r.source_code = s.code ORDER BY id DESC LIMIT 1) l ON true "
    "WHERE s.authorised AND s.enabled ORDER BY s.code")


def sources(conn: psycopg.Connection, settings: Settings, now: datetime) -> list[dict]:
    """Sources that count right now, with the age of their local copy. The lab feed counts only in lab mode."""
    settings = netmode.effective(conn, settings)
    out = []
    for r in conn.execute(SOURCES).fetchall():
        if r[6] and settings.network_mode != "lab":
            continue
        good = r[7]
        out.append({"code": r[0], "name": r[1], "kind": r[2], "endpoint": r[3], "reliability": r[4],
                    "ttl_hours": r[5], "refreshed_at": good, "last_try": r[8], "last_status": r[9],
                    "last_detail": r[10], "current": good is not None and now - good <= timedelta(hours=r[5])})
    return out


def refresh_due(conn: psycopg.Connection, settings: Settings, store, now: datetime, fetcher=fetch) -> dict:
    """Refresh feeds whose copy is older than half its lifetime; after a failure wait 10 minutes."""
    out = {"refreshed": 0, "failed": 0}
    for s in sources(conn, settings, now):
        if s["kind"] != "lab_feed":
            continue
        if s["refreshed_at"] and now - s["refreshed_at"] < timedelta(hours=s["ttl_hours"] / 2):
            continue
        if s["last_status"] not in (None, "ok") and now - s["last_try"] < timedelta(minutes=10):
            continue
        n = conn.execute("SELECT coalesce(max(id), 0) + 1 FROM app.intel_source_refresh").fetchone()[0]
        status, detail, raw = fetcher(settings, s["endpoint"], n)
        if status == "ok":
            try:
                store_list(conn, store, s["code"], raw, now)
                conn.commit()
                out["refreshed"] += 1
                continue
            except ValueError as exc:
                conn.rollback()
                status, detail = "error", str(exc)
        record_failure(conn, s["code"], status, detail or status, now)
        conn.commit()
        out["failed"] += 1
    return out


# ------------------------------------------------------------------ checking one domain

def _names(host: str, registrable: str) -> list[str]:
    """The host and each parent down to the registrable name: a listed parent covers its sub-names, never the reverse."""
    out, name = [host], host
    while name != registrable and name.count(".") > 1:
        name = name.split(".", 1)[1]
        out.append(name)
    return out


def _iso(v):
    return v.isoformat() if v else None


BLACKLISTED = ("EXISTS (SELECT 1 FROM app.indicator_status_fact f WHERE f.indicator_id = i.id AND "
               "f.status = 'blacklisted' AND f.valid_to IS NULL)")


def related_blacklisted(conn: psycopg.Connection, domain_id: int, host: str, registrable: str,
                        usable: list[str]) -> list[dict]:
    """Blacklisted names tied to this domain, each with the link. A shared CDN address is no link."""
    from app import enrich

    out: dict[tuple[str, str], dict] = {}

    def add(value, link, why):
        out.setdefault((value, link), {"domain": value, "link": link, "why": why[:200]})

    for value, kind, src in conn.execute(
            "SELECT value_norm, value_type, source_code FROM app.intel_feed_entry WHERE registrable = %s AND "
            "removed_at IS NULL AND source_code = ANY(%s) AND NOT (value_type = 'domain' AND value_norm = ANY(%s)) "
            "ORDER BY 1 LIMIT %s", (registrable, usable, _names(host, registrable), RELATED_MAX)).fetchall():
        add(value, "same_site" if kind == "domain" else "listed_address", f"On {registrable}, listed by {src}")
    for value, method in conn.execute(
            "SELECT DISTINCT i.value_norm, l.method::text FROM app.lookalike_current l JOIN app.indicator i ON i.id = "
            "CASE WHEN l.indicator_id = %(d)s THEN l.matched_indicator_id ELSE l.indicator_id END "
            "WHERE (l.indicator_id = %(d)s OR l.matched_indicator_id = %(d)s) AND " + BLACKLISTED
            + " ORDER BY 1, 2 LIMIT 50", {"d": domain_id}).fetchall():
        add(value, "lookalike", f"Look-alike names ({method})")
    dns = conn.execute("SELECT ARRAY(SELECT host(x) FROM unnest(a || aaaa) x), cname FROM app.dns_snapshot WHERE "
                       "domain_id = %s AND status = 'ok' ORDER BY queried_at DESC, id DESC LIMIT 1",
                       (domain_id,)).fetchone()
    if dns and dns[0]:
        orgs = [o[0] for o in conn.execute("SELECT DISTINCT org FROM app.ip_snapshot WHERE ip = ANY(%s::inet[]) AND "
                                           "status = 'ok' AND org IS NOT NULL", (dns[0],)).fetchall()]
        markers = [tuple(m) for m in conn.execute("SELECT kind, value, cdn_name FROM cfg.cdn_marker WHERE active "
                                                  "ORDER BY id").fetchall()]
        if enrich.detect_cdn(list(dns[1] or []), orgs, markers)[0] != "yes":
            for (value,) in conn.execute(
                    "SELECT i.value_norm FROM (SELECT DISTINCT ON (domain_id) domain_id, a || aaaa AS ips FROM "
                    "app.dns_snapshot WHERE status = 'ok' ORDER BY domain_id, queried_at DESC, id DESC) l "
                    "JOIN app.indicator i ON i.id = l.domain_id JOIN app.domain d ON d.indicator_id = i.id "
                    "WHERE l.domain_id <> %s AND d.registrable <> %s AND l.ips && %s::inet[] AND " + BLACKLISTED
                    + " ORDER BY 1 LIMIT %s", (domain_id, registrable, dns[0], RELATED_MAX)).fetchall():
                add(value, "same_address", "Uses the same internet address")
    return [out[k] for k in sorted(out)][:RELATED_MAX]


def evaluate(conn: psycopg.Connection, settings: Settings, domain_id: int, now: datetime) -> dict:
    """The PS (f) answer for one domain at `now`, from the local mirrors and THADAM's own records."""
    host, registrable = conn.execute(
        "SELECT i.value_norm, d.registrable FROM app.domain d JOIN app.indicator i ON i.id = d.indicator_id "
        "WHERE d.indicator_id = %s", (domain_id,)).fetchone()
    srcs = sources(conn, settings, now)
    by_code = {s["code"]: s for s in srcs}
    codes = list(by_code)
    hits = [{"entry_id": h[0], "source": h[1], "value": h[2], "category": h[3], "listed_at": h[4],
             "reliability": by_code[h[1]]["reliability"], "current": by_code[h[1]]["current"],
             "source_name": by_code[h[1]]["name"], "refreshed_at": by_code[h[1]]["refreshed_at"]}
            for h in conn.execute(
                "SELECT id, source_code, value_norm, category, listed_at FROM app.intel_feed_entry WHERE "
                "value_type = 'domain' AND value_norm = ANY(%s) AND removed_at IS NULL AND source_code = ANY(%s) "
                "ORDER BY source_code, length(value_norm) DESC", (_names(host, registrable), codes)).fetchall()]
    listed_by = {h["source"] for h in hits}
    asked = [{"source": s["code"], "name": s["name"], "reliability": str(s["reliability"]), "current": s["current"],
              "refreshed_at": _iso(s["refreshed_at"]), "last_status": s["last_status"], "last_detail": s["last_detail"],
              "listed": s["code"] in listed_by} for s in srcs]
    # Being watched is not in this list: it is our own action, not a report about the site (DECISIONS C65).
    facts = conn.execute("SELECT status::text, source, reason FROM app.indicator_status_fact WHERE indicator_id = %s "
                         "AND valid_to IS NULL AND status IN ('previously_reported', 'previously_actioned') "
                         "ORDER BY id", (domain_id,)).fetchall()
    complaints = conn.execute(
        "SELECT count(DISTINCT cr.complaint_id) FROM app.sighting s JOIN app.complaint_revision cr ON cr.id = "
        "s.complaint_revision_id WHERE s.indicator_id = %(d)s OR s.indicator_id IN (SELECT indicator_id FROM app.url "
        "WHERE domain_id = %(d)s)", {"d": domain_id}).fetchone()[0]
    related = related_blacklisted(conn, domain_id, host, registrable, codes)
    looks = [r[0] for r in conn.execute("SELECT DISTINCT matched_domain FROM app.lookalike_current WHERE indicator_id = %s "
                                        "ORDER BY 1 LIMIT 5", (domain_id,)).fetchall()]
    confirmed = [h for h in hits if h["current"]]
    stale = [s for s in srcs if not s["current"]]
    if confirmed:
        h = confirmed[0]
        cat = h["category"]
        state = "confirmed_blacklisted"
        en = f"{h['value']} is listed by {h['source_name']}" + (f" as {cat}." if cat else ".")
        ta = f"{h['value']} - {h['source_name']} பட்டியலில் உள்ளது" + (f" ({cat})." if cat else ".")
    elif facts:
        state = "reported"
        en, ta = f"In THADAM's own records: {facts[0][2]}", f"THADAM பதிவுகளில் உள்ளது: {facts[0][2]}"
    elif hits:
        state = "suspected"
        en = f"Listed by {hits[0]['source_name']}, but the local copy is out of date."
        ta = f"{hits[0]['source_name']} பட்டியலில் உள்ளது, ஆனால் உள்ளூர் நகல் காலாவதியானது."
    elif related:
        state = "suspected"
        en = f"Not listed itself; tied to blacklisted {related[0]['domain']} ({related[0]['why']})."
        ta = f"நேரடியாகப் பட்டியலில் இல்லை; கருப்புப் பட்டியலில் உள்ள {related[0]['domain']} உடன் தொடர்பு."
    elif looks:
        state = "suspected"
        en = f"No listing found; the name looks like {', '.join(looks)}."
        ta = f"பட்டியலில் காணப்படவில்லை; பெயர் {', '.join(looks)} போல் உள்ளது."
    elif not srcs:
        state = "unknown"
        en = "No blacklist source is switched on, so nothing can be said."
        ta = "எந்தக் கருப்புப் பட்டியல் மூலமும் இயக்கப்படவில்லை; எதுவும் சொல்ல முடியாது."
    elif stale:
        state = "unknown"
        names = ", ".join(s["name"] for s in stale)
        en = f"No usable answer from {names}: the local copy is missing or out of date."
        ta = f"{names}: உள்ளூர் நகல் இல்லை அல்லது காலாவதியானது; பதில் இல்லை."
    else:
        state = "not_found"
        en = f"Not listed in {len(srcs)} current source(s)."
        ta = f"தற்போதைய {len(srcs)} மூலங்களில் பட்டியலிடப்படவில்லை."
    return {"state": state, "reason_en": en[:1000], "reason_ta": ta[:1000], "sources": asked, "hits": hits,
            "related": related, "prior_complaints": complaints,
            "prior_actions": sum(f[0] == "previously_actioned" for f in facts), "checked_at": now}


def _sync_fact(conn: psycopg.Connection, domain_id: int, res: dict) -> bool:
    """Keep the Blacklisted status fact (F08) in step with current listings. A fact from a source that is now out of
    date is left as it is: an old copy neither confirms nor clears anybody."""
    want: dict[str, dict] = {}
    for h in res["hits"]:
        if h["current"]:
            want.setdefault(h["source"], h)
    current = {s["source"] for s in res["sources"] if s["current"]}
    changed = False
    for fid, src in conn.execute("SELECT id, source FROM app.indicator_status_fact WHERE indicator_id = %s AND "
                                 "status = 'blacklisted' AND valid_to IS NULL AND source LIKE 'intel:%%'",
                                 (domain_id,)).fetchall():
        code = src.removeprefix("intel:")
        if code in want:
            want.pop(code)
        elif code in current:
            conn.execute("UPDATE app.indicator_status_fact SET valid_to = now() WHERE id = %s", (fid,))
            changed = True
    for code, h in want.items():
        when = f", listed {h['listed_at']:%Y-%m-%d}" if h["listed_at"] else ""
        conn.execute("INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES "
                     "(%s, 'blacklisted', %s, %s)",
                     (domain_id, f"intel:{code}",
                      f"Listed by {h['source_name']}: {h['category'] or 'no category given'}{when}"[:300]))
        changed = True
    return changed


def check_one(conn: psycopg.Connection, settings: Settings, domain_id: int, now: datetime) -> int:
    """Store one check, keep the status fact in step, and ask for a new score when the answer changed."""
    from app import score

    before = conn.execute("SELECT state::text FROM app.intel_check WHERE indicator_id = %s ORDER BY id DESC LIMIT 1",
                          (domain_id,)).fetchone()
    res = evaluate(conn, settings, domain_id, now)
    cid = conn.execute(
        "INSERT INTO app.intel_check (indicator_id, checked_at, state, reason_en, reason_ta, sources, related, "
        "prior_complaints, prior_actions) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (domain_id, now, res["state"], res["reason_en"], res["reason_ta"], json.dumps(res["sources"]),
         json.dumps(res["related"]), res["prior_complaints"], res["prior_actions"])).fetchone()[0]
    for h in res["hits"]:
        conn.execute("INSERT INTO app.intel_hit (intel_check_id, feed_entry_id, source_code, matched_value, listed_at, "
                     "category, reliability) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                     (cid, h["entry_id"], h["source"], h["value"], h["listed_at"], h["category"], h["reliability"]))
    if _sync_fact(conn, domain_id, res) or before is None or before[0] != res["state"]:
        score.queue_for_domain(conn, domain_id)
        record_event(conn, action="intel.checked", entity_type="intel_check", entity_id=cid, payload={
            "indicator_id": domain_id, "state": res["state"], "sources": [s["source"] for s in res["sources"]]})
    return cid


# A domain is due when it was never checked, when a local copy, a source's switch, its own status facts or its addresses
# changed since, or after a day (so a copy going out of date turns Not Found into Unknown without anybody asking).
DUE = (
    "SELECT d.indicator_id FROM app.domain d LEFT JOIN LATERAL (SELECT checked_at FROM app.intel_check c WHERE "
    "c.indicator_id = d.indicator_id ORDER BY id DESC LIMIT 1) c ON true WHERE c.checked_at IS NULL "
    "OR c.checked_at < %(now)s - interval '24 hours' "
    "OR c.checked_at < (SELECT max(finished_at) FROM app.intel_source_refresh WHERE status = 'ok') "
    "OR c.checked_at < (SELECT max(switched_at) FROM cfg.intel_source) "
    "OR EXISTS (SELECT 1 FROM app.indicator_status_fact f WHERE f.indicator_id = d.indicator_id AND "
    "f.source NOT LIKE 'intel:%%' AND f.valid_from > c.checked_at) "
    "OR EXISTS (SELECT 1 FROM app.dns_snapshot s WHERE s.domain_id = d.indicator_id AND s.queried_at > c.checked_at) "
    "ORDER BY c.checked_at NULLS FIRST, d.indicator_id LIMIT %(n)s")


def tick(settings: Settings, store, fetcher=fetch, now: datetime | None = None) -> dict:
    """Refresh due mirrors, then check due domains. One tick at a time (advisory lock)."""
    with connect(settings, "thadam-intel") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {"busy": 1}
        conn.commit()
        try:
            out = refresh_due(conn, settings, store, now or datetime.now(timezone.utc), fetcher)
            at = now or datetime.now(timezone.utc)
            ids = [r[0] for r in conn.execute(DUE, {"now": at, "n": CHECKS_PER_TICK}).fetchall()]
            for did in ids:
                check_one(conn, settings, did, at)
                conn.commit()
            out["checked"] = len(ids)
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return out


def dispatch(settings: Settings) -> None:
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.intel_tick", args=[settings.postgres_db])
    except Exception as exc:  # pragma: no cover - Redis down; the scheduled tick still runs
        log.warning("could not queue an intel tick now (%s)", exc.__class__.__name__)


# ------------------------------------------------------------------ reading

def view(conn: psycopg.Connection, settings: Settings, domain_id: int, now: datetime | None = None) -> dict:
    """PS (f): the 8 items and the state, worked out now from the local copies, plus the stored history."""
    res = evaluate(conn, settings, domain_id, now or datetime.now(timezone.utc))
    best = next((h for h in res["hits"] if h["current"]), res["hits"][0] if res["hits"] else None)
    hist = conn.execute("SELECT id, checked_at, state::text, reason_en FROM app.intel_check WHERE indicator_id = %s "
                        "ORDER BY id DESC LIMIT 20", (domain_id,)).fetchall()
    return {
        "domain_id": domain_id, "state": res["state"], "state_label": STATES[res["state"]],
        "blacklist_status": yes_no(res["state"]), "reason": {"en": res["reason_en"], "ta": res["reason_ta"]},
        "note": NOTE, "checked_at": res["checked_at"],
        "items": {  # the PS (f) list, in its order
            "blacklisted_domain": best["value"] if best else None,
            "source": best["source_name"] if best else None,
            "blacklist_time": {"listed_at": best["listed_at"], "copy_refreshed_at": best["refreshed_at"]}
            if best else None,
            "category": best["category"] if best else None,
            "reliability": best["reliability"] if best else None,
            "previous_complaints": res["prior_complaints"],
            "previous_actions": res["prior_actions"],
            "related_blacklisted": res["related"],
        },
        "hits": [{k: h[k] for k in ("source", "source_name", "value", "category", "listed_at", "refreshed_at",
                                    "reliability", "current")} for h in res["hits"]],
        "sources": res["sources"],
        "history": [{"id": h[0], "checked_at": h[1], "state": h[2], "reason": h[3]} for h in hist]}
