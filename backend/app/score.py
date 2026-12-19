"""Website scoring, database side (F11, PS (j), DECISIONS C14, C26).

gather() reads every fact the rules use into one input snapshot (canonical JSON). The snapshot is stored as a file
in the blob store, then app.scoring.score() (pure) turns it and the active rule config into the PS (j) numbers. Each
run keeps the config, its hash, the input file and the scorer version, so verify_run() can recompute it exactly.

Queue: a website (URL or bare domain) is scored when first seen in a batch, when its domain lookup (F10) or its
capture (F09) finishes, when an analyst asks, and after a new rule config is activated. At most one queued job per
website. The model never computes a score.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from urllib.parse import urlsplit

import psycopg

from app import scoring
from app.audit import record_event
from app.blobstore import BlobError
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.score")

TICK_LOCK = 0x7468_6164_0011
CONFIG_LOCK = 0x7468_6164_0012
MAX_DNS = 100
MAX_NEIGHBOURS = 50
NUMBERS = ("applicable_weight", "evaluated_weight", "triggered_weight", "applicable_count", "evaluated_count",
           "triggered_count", "payment_flag_count", "website_flag_count", "weighted_score", "red_flag_pct",
           "payment_risk_pct", "coverage_pct", "level", "hard_rule_code")


class ConfigInvalid(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class ConfigExists(ValueError):
    pass


class ConfigState(ValueError):
    pass


class MakerChecker(PermissionError):
    pass


# ------------------------------------------------------------------ queue

BATCH_WEBSITES = (
    "SELECT s.indicator_id FROM app.sighting s JOIN app.batch_row br ON br.complaint_revision_id = "
    "s.complaint_revision_id JOIN app.indicator i ON i.id = s.indicator_id WHERE br.batch_id = %(b)s "
    "AND i.type IN ('url', 'domain') "
    "UNION SELECT u.domain_id FROM app.sighting s JOIN app.batch_row br ON br.complaint_revision_id = "
    "s.complaint_revision_id JOIN app.url u ON u.indicator_id = s.indicator_id WHERE br.batch_id = %(b)s "
    "AND u.domain_id IS NOT NULL ORDER BY 1")


def queue_websites(conn: psycopg.Connection, ids, reason: str, user_id=None, key: str | None = None) -> int:
    """Queue a scoring per website; a website that already has a queued job is left alone. Returns jobs added."""
    added = 0
    for ind in sorted(set(ids)):
        row = conn.execute("INSERT INTO app.score_job (indicator_id, reason, requested_by, idempotency_key) "
                           "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
                           (ind, reason, user_id, key)).fetchone()
        added += row is not None
    return added


def queue_batch(conn: psycopg.Connection, settings: Settings, batch_id: int) -> int:
    ids = [r[0] for r in conn.execute(BATCH_WEBSITES, {"b": batch_id}).fetchall()]
    new = queue_websites(conn, ids, "first_seen")
    if new:
        record_event(conn, action="score.queued", entity_type="batch", entity_id=batch_id,
                     payload={"queued": new, "reason": "first_seen"})
    return new


def queue_for_domain(conn: psycopg.Connection, domain_id: int, reason: str = "inputs_changed") -> int:
    """A domain's facts changed (lookup): the domain and every URL on it."""
    ids = [domain_id] + [r[0] for r in conn.execute("SELECT indicator_id FROM app.url WHERE domain_id = %s",
                                                    (domain_id,)).fetchall()]
    return queue_websites(conn, ids, reason)


def queue_for_website(conn: psycopg.Connection, indicator_id: int, reason: str = "inputs_changed") -> int:
    """A website was captured: it, and its domain when it is a URL (a domain also reads its URLs' captures)."""
    row = conn.execute("SELECT domain_id FROM app.url WHERE indicator_id = %s", (indicator_id,)).fetchone()
    return queue_websites(conn, [indicator_id] + ([row[0]] if row and row[0] else []), reason)


def request_score(conn: psycopg.Connection, settings: Settings, ind_id: int, user_id) -> tuple[int, bool]:
    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    key = f"{ind_id}:analyst_request:{hour}"
    if queue_websites(conn, [ind_id], "analyst_request", user_id, key):
        job_id = conn.execute("SELECT id FROM app.score_job WHERE idempotency_key = %s", (key,)).fetchone()[0]
        record_event(conn, action="score.requested", entity_type="score_job", entity_id=job_id, actor_id=user_id,
                     payload={"indicator_id": ind_id})
        return job_id, True
    row = conn.execute("SELECT id FROM app.score_job WHERE idempotency_key = %s", (key,)).fetchone() or \
        conn.execute("SELECT id FROM app.score_job WHERE indicator_id = %s AND state IN ('queued', 'leased') "
                     "ORDER BY id DESC LIMIT 1", (ind_id,)).fetchone() or \
        conn.execute("SELECT id FROM app.score_job WHERE indicator_id = %s ORDER BY id DESC LIMIT 1",
                     (ind_id,)).fetchone()
    return row[0], False


def dispatch(settings: Settings) -> None:
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.score_tick", args=[settings.postgres_db])
    except Exception as exc:  # pragma: no cover - Redis down; the scheduled tick still runs
        log.warning("could not queue a score tick now (%s)", exc.__class__.__name__)


# ------------------------------------------------------------------ gathering the input snapshot

def _iso(v) -> str | None:
    return v.isoformat() if hasattr(v, "isoformat") else None


def _registrable(host: str | None) -> str | None:
    if not host:
        return None
    from app.correlate import domain_parts

    try:
        p = domain_parts(host)
    except Exception:
        p = None
    return p.registrable if p else host.lower()


def _statuses(conn, ids: list[int]) -> list[dict]:
    rows = conn.execute("SELECT DISTINCT status::text, source FROM app.indicator_status_fact "
                        "WHERE indicator_id = ANY(%s) AND valid_to IS NULL ORDER BY 1, 2", (ids,)).fetchall()
    return [{"status": r[0], "source": r[1]} for r in rows]


def gather(conn: psycopg.Connection, ind_id: int, as_of: datetime) -> dict:
    """Every fact the rules read, for one website, as plain JSON values (sorted, so the file is reproducible)."""
    from app import contentflow, enrich, payflow

    typ, value = conn.execute("SELECT type::text, value_norm FROM app.indicator WHERE id = %s", (ind_id,)).fetchone()
    if typ == "domain":
        domain_id = ind_id
    else:
        domain_id = (conn.execute("SELECT domain_id FROM app.url WHERE indicator_id = %s", (ind_id,)).fetchone()
                     or (None,))[0]
    registrable = None
    if domain_id is not None:
        registrable = conn.execute("SELECT registrable FROM app.domain WHERE indicator_id = %s",
                                   (domain_id,)).fetchone()[0]
    family = [ind_id] + ([domain_id] if domain_id and domain_id != ind_id else [])
    if domain_id is not None:
        family += [r[0] for r in conn.execute("SELECT indicator_id FROM app.url WHERE domain_id = %s AND "
                                              "indicator_id <> %s", (domain_id, ind_id)).fetchall()]

    registration, dns, cdn, neighbours, lookalikes = None, [], "unknown", None, []
    if domain_id is not None:
        r = conn.execute("SELECT rdap_status::text, whois_status::text, created_on, registrant, privacy_protected, "
                         "queried_at FROM app.registration_snapshot WHERE domain_id = %s ORDER BY id DESC LIMIT 1",
                         (domain_id,)).fetchone()
        if r:
            registration = {"rdap_status": r[0], "whois_status": r[1], "created_on": _iso(r[2]), "registrant": r[3],
                            "privacy_protected": r[4], "at": _iso(r[5])}
        rows = conn.execute(
            "SELECT status::text, queried_at, ARRAY(SELECT host(x) FROM unnest(a) x ORDER BY 1), "
            "ARRAY(SELECT host(x) FROM unnest(aaaa) x ORDER BY 1), ARRAY(SELECT x FROM unnest(ns) x ORDER BY 1), "
            "cname FROM app.dns_snapshot WHERE domain_id = %s ORDER BY queried_at DESC, id DESC LIMIT %s",
            (domain_id, MAX_DNS)).fetchall()[::-1]
        dns = [{"status": d[0], "at": _iso(d[1]), "a": list(d[2]), "aaaa": list(d[3]), "ns": list(d[4])} for d in rows]
        latest = rows[-1] if rows else None
        if latest is not None and latest[0] == "ok":
            addrs = list(latest[2]) + list(latest[3])
            orgs = [o[0] for o in conn.execute(
                "SELECT DISTINCT ON (ip) org FROM app.ip_snapshot WHERE ip = ANY(%s::inet[]) AND status = 'ok' "
                "ORDER BY ip, id DESC", (addrs,)).fetchall() if o[0]]
            markers = [tuple(m) for m in conn.execute(
                "SELECT kind, value, cdn_name FROM cfg.cdn_marker WHERE active ORDER BY id").fetchall()]
            cdn = "yes" if enrich.detect_cdn(list(latest[5] or []), orgs, markers)[0] == "yes" else "none"
            neighbours = []
            if addrs:
                near = conn.execute(
                    "WITH latest AS (SELECT DISTINCT ON (domain_id) domain_id, a, aaaa FROM app.dns_snapshot "
                    " WHERE status = 'ok' ORDER BY domain_id, queried_at DESC, id DESC) "
                    "SELECT l.domain_id, i.value_norm FROM latest l JOIN app.indicator i ON i.id = l.domain_id "
                    "JOIN app.domain d ON d.indicator_id = l.domain_id "
                    "WHERE l.domain_id <> %s AND d.registrable <> %s AND (l.a || l.aaaa) && %s::inet[] "
                    "ORDER BY i.value_norm LIMIT %s", (domain_id, registrable, addrs, MAX_NEIGHBOURS)).fetchall()
                for nid, nname in near:
                    neighbours.append({"domain": nname,
                                       "statuses": sorted({s["status"] for s in _statuses(conn, [nid])})})
        lookalikes = [{"matched_domain": m[0], "method": m[1], "score": m[2], "brand": m[3],
                       "known_bad": bool(contentflow.KNOWN_BAD & set(contentflow.known_as(conn, m[4]))) if m[4] else False} for m in conn.execute(
            "SELECT DISTINCT l.matched_domain, l.method::text, l.score::text, b.name, l.matched_indicator_id FROM app.lookalike_current l "
            "LEFT JOIN cfg.brand b ON b.id = l.brand_id WHERE l.indicator_id = %s ORDER BY 1, 2, 3",
            (domain_id,)).fetchall()]

    complaints = conn.execute(
        "SELECT count(DISTINCT cr.complaint_id) FROM app.sighting s JOIN app.complaint_revision cr "
        "ON cr.id = s.complaint_revision_id WHERE s.indicator_id = ANY(%s)", (family,)).fetchone()[0]

    intel = None  # F16: the latest stored blacklist check of the domain
    if domain_id is not None:
        c = conn.execute("SELECT state::text, checked_at, sources FROM app.intel_check WHERE indicator_id = %s "
                         "ORDER BY id DESC LIMIT 1", (domain_id,)).fetchone()
        if c:
            intel = {"state": c[0], "checked_at": _iso(c[1]), "sources": [
                {k: s.get(k) for k in ("source", "current", "listed")} for s in c[2]]}

    capture_ids = [ind_id] if typ == "url" else family
    cap = conn.execute(
        "SELECT c.id, c.outcome::text, c.scheme, c.tls FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
        "WHERE j.indicator_id = ANY(%s) ORDER BY c.id DESC LIMIT 1", (capture_ids,)).fetchone()
    capture = None
    if cap:
        hops = []
        for (url,) in conn.execute("SELECT url FROM app.capture_hop WHERE capture_id = %s ORDER BY hop_no",
                                   (cap[0],)).fetchall():
            try:
                host = urlsplit(url).hostname
            except ValueError:
                host = None
            hops.append({"host": host, "registrable": _registrable(host)})
        capture = {"id": cap[0], "outcome": cap[1], "scheme": cap[2], "tls": cap[3], "hops": hops}

    pay, page = payflow.facts(conn, ind_id), contentflow.facts(conn, ind_id)  # None = not analysed yet
    return {
        "schema": scoring.INPUTS_SCHEMA, "as_of": as_of.isoformat(),
        "website": {"id": ind_id, "type": typ, "value": value, "registrable": registrable},
        "registration": registration, "dns": dns, "cdn": cdn, "neighbours": neighbours, "lookalikes": lookalikes,
        "statuses": _statuses(conn, family), "complaints": complaints, "capture": capture,
        "intel": intel,
        "payment": pay,  # F17
        "content": page,  # F19
        "leads_to": contentflow.leads_to(conn, capture, page, pay, registrable),
    }


# ------------------------------------------------------------------ one run

def active_config(conn: psycopg.Connection) -> tuple[int, dict, str]:
    cid, body, sha = conn.execute("SELECT id, body, encode(sha256, 'hex') FROM cfg.rule_config "
                                  "WHERE state = 'active'").fetchone()
    return cid, json.loads(body), sha


def _str(v):
    return None if v is None else str(v)


def score_one(conn: psycopg.Connection, store, ind_id: int, job_id: int | None = None,
              as_of: datetime | None = None) -> int:
    as_of = as_of or datetime.now(timezone.utc)
    config_id, config, config_sha = active_config(conn)
    inputs = gather(conn, ind_id, as_of)
    raw = scoring.canonical(inputs).encode("utf-8")
    inputs_sha = store.put(conn, raw, component="score").sha256
    r = scoring.score(json.loads(raw), config)
    run_id = conn.execute(
        "INSERT INTO app.score_run (indicator_id, job_id, config_id, config_sha256, inputs_sha256, scorer_version, "
        "as_of, applicable_weight, evaluated_weight, triggered_weight, applicable_count, evaluated_count, "
        "triggered_count, payment_flag_count, website_flag_count, weighted_score, red_flag_pct, payment_risk_pct, "
        "coverage_pct, level, hard_rule_code) VALUES (%s, %s, %s, decode(%s, 'hex'), decode(%s, 'hex'), %s, %s, "
        "%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (ind_id, job_id, config_id, config_sha, inputs_sha, scoring.SCORER_VERSION, as_of,
         *[r[k] for k in NUMBERS])).fetchone()[0]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO app.flag_result (score_run_id, rule_code, family, applicable, result, weight, evidence, "
            "reason_en, reason_ta) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [(run_id, f["rule_code"], f["family"], f["applicable"], f["result"], f["weight"],
              json.dumps(f["evidence"]), f["reason_en"][:1000], f["reason_ta"][:1000]) for f in r["flags"]])
    record_event(conn, action="score.run", entity_type="score_run", entity_id=run_id, payload={
        "indicator_id": ind_id, "red_flag_pct": _str(r["red_flag_pct"]), "coverage_pct": _str(r["coverage_pct"]),
        "level": r["level"], "hard_rule_code": r["hard_rule_code"], "red_flags": r["triggered_count"],
        "applicable_criteria": r["applicable_count"], "config_id": config_id, "config_sha256": config_sha,
        "inputs_sha256": inputs_sha, "scorer_version": scoring.SCORER_VERSION})
    return run_id


def tick(settings: Settings, store) -> dict:
    """Expire stuck jobs, then score queued websites. One tick at a time (advisory lock)."""
    counts = {"done": 0, "retried": 0, "failed": 0}
    with connect(settings, "thadam-score") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**counts, "busy": 1}
        conn.commit()
        try:
            conn.execute("UPDATE app.score_job SET state = CASE WHEN attempts < %s THEN 'queued' ELSE 'failed' END::"
                         "app.work_state, last_error = coalesce(last_error, 'lease expired') WHERE state = 'leased' "
                         "AND lease_until < now() AND NOT EXISTS (SELECT 1 FROM app.score_job q WHERE q.state = "
                         "'queued' AND q.indicator_id = app.score_job.indicator_id)", (settings.score_max_attempts,))
            conn.commit()
            jobs = conn.execute(
                "UPDATE app.score_job SET state = 'leased', attempts = attempts + 1, "
                "lease_until = now() + make_interval(secs => %s) WHERE id IN (SELECT id FROM app.score_job "
                "WHERE state = 'queued' ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED) RETURNING id, indicator_id",
                (settings.lease_seconds, settings.score_batch_size)).fetchall()
            conn.commit()
            for job_id, ind_id in sorted(jobs):
                try:
                    score_one(conn, store, ind_id, job_id)
                    conn.execute("UPDATE app.score_job SET state = 'done', completed_at = now(), lease_until = NULL, "
                                 "last_error = NULL WHERE id = %s", (job_id,))
                    conn.commit()
                    counts["done"] += 1
                except Exception as exc:
                    conn.rollback()
                    err = f"{exc.__class__.__name__}: {str(exc)[:200]}"[:300]
                    retry = conn.execute("SELECT attempts < %s AND NOT EXISTS (SELECT 1 FROM app.score_job q "
                                         "WHERE q.state = 'queued' AND q.indicator_id = %s) FROM app.score_job "
                                         "WHERE id = %s", (settings.score_max_attempts, ind_id, job_id)).fetchone()[0]
                    conn.execute("UPDATE app.score_job SET state = %s, lease_until = NULL, last_error = %s "
                                 "WHERE id = %s", ("queued" if retry else "failed", err, job_id))
                    conn.commit()
                    counts["retried" if retry else "failed"] += 1
                    log.warning("score job %s: %s", job_id, exc.__class__.__name__)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return counts


# ------------------------------------------------------------------ recompute a stored run

def verify_run(conn: psycopg.Connection, store, run_id: int) -> dict:
    """Recompute one stored run from its input file + its config text with this scorer; list every difference."""
    row = conn.execute(
        "SELECT encode(r.inputs_sha256, 'hex'), r.scorer_version, c.body, encode(c.sha256, 'hex'), "
        "encode(r.config_sha256, 'hex'), " + ", ".join(f"r.{k}" + ("::text" if k == "level" else "") for k in NUMBERS)
        + " FROM app.score_run r JOIN cfg.rule_config c ON c.id = r.config_id WHERE r.id = %s", (run_id,)).fetchone()
    if row is None:
        return {"run_id": run_id, "ok": False, "problems": ["no such score run"]}
    inputs_sha, version, body, config_sha, run_config_sha = row[:5]
    stored = dict(zip(NUMBERS, row[5:]))
    problems = []
    if config_sha != run_config_sha:
        problems.append("the run's config hash differs from its config")
    if version != scoring.SCORER_VERSION:
        problems.append(f"scored by {version}; this code is {scoring.SCORER_VERSION}: replay needs that version")
    try:
        raw = b"".join(store.read_verified(inputs_sha))
    except BlobError as exc:
        problems.append(f"input file {inputs_sha[:12]}: {exc.__class__.__name__}")
        raw = None
    if raw is not None and not problems:
        again = scoring.score(json.loads(raw), json.loads(body))
        for k in NUMBERS:
            if again[k] != stored[k]:
                problems.append(f"{k}: stored {stored[k]}, recomputed {again[k]}")
        flags = {r[0]: r[1:] for r in conn.execute(
            "SELECT rule_code, applicable, result, weight FROM app.flag_result WHERE score_run_id = %s", (run_id,))}
        for f in again["flags"]:
            if flags.get(f["rule_code"]) != (f["applicable"], f["result"], f["weight"]):
                problems.append(f"rule {f['rule_code']}: stored {flags.get(f['rule_code'])}, recomputed "
                                f"{(f['applicable'], f['result'], f['weight'])}")
        if len(flags) != len(again["flags"]):
            problems.append(f"{len(flags)} rule rows stored, {len(again['flags'])} recomputed")
    return {"run_id": run_id, "ok": not problems, "problems": problems}


# ------------------------------------------------------------------ rule configs

def create_config(conn: psycopg.Connection, config, user_id, note: str) -> tuple[int, int]:
    errors = scoring.validate_config(config)
    if not isinstance(note, str) or not 1 <= len(note.strip()) <= 1000:
        errors.append("note: say why the rules change (1 to 1000 characters)")
    if errors:
        raise ConfigInvalid(errors)
    body = scoring.canonical(config)
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (CONFIG_LOCK,))
    if conn.execute("SELECT version FROM cfg.rule_config WHERE body = %s", (body,)).fetchone():
        raise ConfigExists("the same rules are already saved")
    version = conn.execute("SELECT coalesce(max(version), 0) + 1 FROM cfg.rule_config").fetchone()[0]
    cid = conn.execute("INSERT INTO cfg.rule_config (version, body, authored_by, note) VALUES (%s, %s, %s, %s) "
                       "RETURNING id", (version, body, user_id, note.strip())).fetchone()[0]
    record_event(conn, action="rule_config.draft", entity_type="rule_config", entity_id=cid, actor_id=user_id,
                 payload={"version": version, "sha256": scoring.config_hash(config), "note": note.strip()[:200]})
    return cid, version


def activate_config(conn: psycopg.Connection, config_id: int, user_id) -> int:
    """Maker-checker: the activator is not the author (also a CHECK in the database). Returns rescorings queued."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (CONFIG_LOCK,))
    row = conn.execute("SELECT state::text, authored_by, version, encode(sha256, 'hex') FROM cfg.rule_config "
                       "WHERE id = %s FOR UPDATE", (config_id,)).fetchone()
    if row is None:
        raise LookupError(config_id)
    state, author, version, sha = row
    if state != "draft":
        raise ConfigState(f"version {version} is {state}, not a draft")
    if author is not None and str(author) == str(user_id):
        raise MakerChecker("the author of a rule config cannot activate it")
    from app import whatif  # F27: no action of the fixed Action Recommended rules may become impossible

    body = conn.execute("SELECT body FROM cfg.rule_config WHERE id = %s", (config_id,)).fetchone()[0]
    if reasons := whatif.unreachable_actions(json.loads(body)):
        raise whatif.Unreachable(reasons)
    from app import review  # F12: the same maker-checker trigger as records (maker = the config's author)

    review.approve_rule_config(conn, config_id, user_id)
    old = conn.execute("UPDATE cfg.rule_config SET state = 'retired' WHERE state = 'active' RETURNING version"
                       ).fetchone()
    conn.execute("UPDATE cfg.rule_config SET state = 'active', activated_by = %s, activated_at = now() WHERE id = %s",
                 (user_id, config_id))
    ids = [r[0] for r in conn.execute("SELECT DISTINCT indicator_id FROM app.score_run").fetchall()]
    queued = queue_websites(conn, ids, "config_changed")
    record_event(conn, action="rule_config.activated", entity_type="rule_config", entity_id=config_id,
                 actor_id=user_id, payload={"version": version, "sha256": sha, "retired_version": old[0] if old else None,
                                            "rescore_queued": queued})
    return queued


# ------------------------------------------------------------------ reading

def latest(conn: psycopg.Connection, ind_id: int) -> dict | None:
    row = conn.execute(
        "SELECT r.id, r.computed_at, r.as_of, r.triggered_count, r.applicable_count, r.evaluated_count, "
        "r.weighted_score, r.red_flag_pct, r.coverage_pct, r.payment_risk_pct, r.payment_flag_count, "
        "r.website_flag_count, r.level::text, r.hard_rule_code, r.config_id, c.version, encode(c.sha256, 'hex'), "
        "c.state::text, r.scorer_version, encode(r.inputs_sha256, 'hex') FROM app.score_run r "
        "JOIN cfg.rule_config c ON c.id = r.config_id WHERE r.indicator_id = %s ORDER BY r.id DESC LIMIT 1",
        (ind_id,)).fetchone()
    if row is None:
        return None
    flags = conn.execute(
        "SELECT f.rule_code, ru.title_en, ru.title_ta, ru.ps_reference, f.family, f.weight, f.applicable, f.result, "
        "f.reason_en, f.reason_ta, f.evidence, f.id FROM app.flag_result f JOIN cfg.rule ru ON ru.config_id = %s "
        "AND ru.rule_code = f.rule_code WHERE f.score_run_id = %s ORDER BY ru.position", (row[14], row[0])).fetchall()
    from app import review  # F12: what a person said about each rule outcome (never changes the numbers)

    human = review.human_states(conn, ind_id, row[0])
    return {
        "run_id": row[0], "computed_at": row[1], "as_of": row[2], "red_flags": row[3], "applicable_criteria": row[4],
        "evaluated_criteria": row[5], "weighted_score": _str(row[6]), "red_flag_pct": _str(row[7]),
        "pct_label": scoring.pct_label(row[7]), "coverage_pct": _str(row[8]), "payment_risk_pct": _str(row[9]),
        "payment_flag_count": row[10], "website_flag_count": row[11], "level": scoring.shown_level(row[12], row[8]), "hard_rule_code": row[13],
        "config": {"id": row[14], "version": row[15], "sha256": row[16], "active": row[17] == "active"},
        "scorer_version": row[18], "inputs_sha256": row[19],
        "flags": [dict(zip(("rule_code", "title_en", "title_ta", "ps_reference", "family", "weight", "applicable",
                            "result", "reason_en", "reason_ta", "evidence", "id"), f)) | {"human": human.get(f[0])}
                  for f in flags],
    }
