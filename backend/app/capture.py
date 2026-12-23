"""Website capture, worker side (F09, ARCHITECTURE steps S4 safety gate, S5 capture, S5b collect).

The capture service (its own container, no database, no internet route except the egress-proxy) only visits and
collects. Everything that needs judgement or the database happens here:
- queue: after correlation, every website (URL, or bare domain not already covered by a URL) found in a batch gets a
  visit, unless it is allow-listed (recorded "skipped_allow_listed") or the network gate says no (recorded
  "not_attempted_offline", never "success");
- send: jobs go to the capture-bus with only what the browser needs (address, visitor profile, a random token);
  at most N out at once and one site at a time (rate limit);
- collect: the service's files are re-hashed here and refused when anything is off (not a regular file, too large,
  hash differs from what the service claimed); then the outcome is decided by classify() from what the browser saw
  and from the egress-proxy's connection log.

Outcomes: success, the 10 PS (d) failure types, and 4 honest system outcomes. Geo-blocking is only ever "suspected"
(we visit from one place), and a parking page is "domain_expired (suspected)" until RDAP confirms (F10).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import psycopg

from app import netmode
from app.audit import record_event
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.capture")

RESULT_SCHEMA = "thadam.capture.v1"
JOB_SCHEMA = "thadam.capture-job.v1"
JOBS_KEY = "capture:jobs"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
LOGIN_PATH = re.compile(r"/(log-?in|sign-?in|auth|accounts?/log-?in|session/new)\b", re.I)
TICK_LOCK = 0x7468_6164_0009  # advisory lock: one tick at a time

# kind -> (fixed file name in the outbox, largest accepted size)
FILES = {"screenshot": ("screenshot.png", 40 * 1024 * 1024), "dom_html": ("dom.html", 20 * 1024 * 1024),
         "visible_text": ("text.txt", 5 * 1024 * 1024), "har": ("har.json", 50 * 1024 * 1024)}
RESULT_MAX = 2 * 1024 * 1024

PS_FAILURES = ("page_unavailable", "login_required", "private_profile", "account_suspended", "access_denied",
               "captcha_bot_protection", "geo_blocked", "timeout", "domain_expired", "dns_resolution_failure")
OUTCOME_LABELS = {
    "success": "Success", "page_unavailable": "Page unavailable", "login_required": "Login required",
    "private_profile": "Private profile", "account_suspended": "Account suspended", "access_denied": "Access denied",
    "captcha_bot_protection": "CAPTCHA/bot protection", "geo_blocked": "Geo-blocked (suspected)",
    "timeout": "Timeout", "domain_expired": "Domain expired", "dns_resolution_failure": "DNS resolution failure",
    "blocked_by_safety_guard": "Blocked by the safety guard", "skipped_allow_listed": "Skipped (allow-listed)",
    "not_attempted_offline": "Not attempted (offline)", "error_other": "Other error",
}


def results_key(db: str) -> str:
    return f"capture:results:{db}"


# ------------------------------------------------------------------ outcome rules

@dataclass(frozen=True)
class Pattern:
    outcome: str
    field: str
    regex: re.Pattern
    hosts: tuple[str, ...] | None = None

    @staticmethod
    def make(outcome: str, field_: str, pattern: str, hosts=None) -> "Pattern":
        return Pattern(outcome, field_, re.compile(pattern, re.I), tuple(hosts) if hosts else None)


# Same rows as the migration 0008 seed (a test keeps them equal). PLACEHOLDER: owner/Wing to review.
_SEED = [
    ("captcha_bot_protection", "title", r"^\s*just a moment", None),
    ("captcha_bot_protection", "text", r"verify (that )?you are (a )?human", None),
    ("captcha_bot_protection", "text", r"i am not a robot", None),
    ("captcha_bot_protection", "text", r"checking (if the site connection is secure|your browser)", None),
    ("captcha_bot_protection", "text", r"\bcaptcha\b", None),
    ("geo_blocked", "text", r"(not|isn't) available in your (region|country|location)", None),
    ("domain_expired", "text", r"domain (name )?has expired", None),
    ("domain_expired", "text", r"this domain is parked|parked (free )?(by|courtesy of)", None),
    ("private_profile", "text", r"(this|the) (account|profile) is private", ["social-private.test"]),
    ("account_suspended", "text", r"(this )?account (has been|is) suspended", ["social-suspended.test"]),
]
DEFAULT_PATTERNS = [Pattern.make(*row) for row in _SEED]


@dataclass
class Signals:
    input_url: str
    final_url: str | None
    http_status: int | None
    title: str | None
    text: str
    nav_error: str | None
    has_password_field: bool
    hops: list = field(default_factory=list)       # [(url, status, location)]
    proxy_log: list = field(default_factory=list)  # egress-proxy entries for this job


@dataclass(frozen=True)
class Verdict:
    outcome: str
    confidence: str
    detail: str


def _host(url: str | None) -> str | None:
    if not url:
        return None
    try:
        h = urlsplit(url).hostname
    except ValueError:
        return None
    return h.lower() if h else None


def _bare(host: str | None) -> str | None:
    return host.removeprefix("www.") if host else host


def _main_hosts(s: Signals) -> set[str]:
    hosts = {_host(s.input_url), _host(s.final_url)}
    for url, _status, location in s.hops:
        hosts.add(_host(url))
        if location:
            hosts.add(_host(urljoin(url, location)))
    return {h for h in hosts if h}


def _matches(s: Signals, patterns: list[Pattern], outcome: str) -> bool:
    host = _host(s.final_url) or _host(s.input_url) or ""
    for p in patterns:
        if p.outcome != outcome:
            continue
        if p.hosts and not any(host == h or host.endswith("." + h) for h in p.hosts):
            continue
        value = (s.title or "") if p.field == "title" else (s.text or "")[:200_000]
        if p.regex.search(value):
            return True
    return False


def classify(s: Signals, patterns: list[Pattern]) -> Verdict:
    """Decide the outcome of one visit. First rule that applies wins; the order is part of the design."""
    main = _main_hosts(s)
    mine = [e for e in s.proxy_log if (e.get("host") or "").lower() in main]
    no_page = s.http_status is None

    refused = next((e for e in mine if e.get("outcome") == "refused"), None)
    if refused:
        return Verdict("blocked_by_safety_guard", "confirmed",
                       f"The safety proxy refused {refused.get('host')}: {refused.get('reason')}")
    if no_page:
        dns = next((e for e in mine if e.get("outcome") in ("dns_nxdomain", "dns_error")), None)
        if dns:
            return Verdict("dns_resolution_failure", "confirmed", f"{dns.get('host')}: {dns.get('reason')}")
        slow = next((e for e in mine if e.get("outcome") in ("connect_timeout", "idle_timeout", "total_timeout")), None)
        if slow or (s.nav_error and ("Timeout" in s.nav_error or "ERR_TIMED_OUT" in s.nav_error
                                     or "ERR_CONNECTION_TIMED_OUT" in s.nav_error)):
            why = slow.get("reason") if slow else s.nav_error
            return Verdict("timeout", "confirmed", f"No complete answer in time ({why})")
        failed = next((e for e in mine if e.get("outcome") == "connect_failed"), None)
        if failed:
            return Verdict("page_unavailable", "confirmed", f"The site did not accept the connection ({failed.get('reason')})")
        err = s.nav_error or ""
        if any(code in err for code in ("ERR_CONNECTION_REFUSED", "ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED",
                                        "ERR_EMPTY_RESPONSE", "ERR_ADDRESS_UNREACHABLE")):
            return Verdict("page_unavailable", "confirmed", f"The site did not answer properly ({err[:200]})")
        return Verdict("error_other", "confirmed", f"The browser could not open the page: {err[:300] or 'no response'}")

    status = s.http_status
    if status == 451 or _matches(s, patterns, "geo_blocked"):
        why = "HTTP 451" if status == 451 else "the page says it is not available in this region"
        return Verdict("geo_blocked", "suspected",
                       f"Geo-blocked (suspected): {why}. Only suspected: we visit from one place only.")
    if _matches(s, patterns, "captcha_bot_protection"):
        return Verdict("captcha_bot_protection", "confirmed", f"Challenge page (HTTP {status}): {(s.title or '')[:80]}")
    if _matches(s, patterns, "account_suspended"):
        return Verdict("account_suspended", "confirmed", "The page says the account is suspended")
    if _matches(s, patterns, "private_profile"):
        return Verdict("private_profile", "confirmed", "The page says the profile is private")
    if _matches(s, patterns, "domain_expired"):
        return Verdict("domain_expired", "suspected",
                       "Parking or expiry page (suspected until registration data confirms it)")
    in_path, out_path = urlsplit(s.input_url).path or "/", urlsplit(s.final_url or s.input_url).path or "/"
    sent_to_login = (s.has_password_field and LOGIN_PATH.search(out_path) and not LOGIN_PATH.search(in_path)
                     and _bare(_host(s.final_url)) == _bare(_host(s.input_url)))
    if status in (401, 407) or sent_to_login:
        return Verdict("login_required", "confirmed",
                       f"HTTP {status}" if status in (401, 407) else f"Sent to the sign-in page {out_path[:200]}")
    if status == 403:
        return Verdict("access_denied", "confirmed", f"HTTP 403: {(s.title or '')[:80]}")
    if status >= 400:
        return Verdict("page_unavailable", "confirmed", f"HTTP {status}: {(s.title or '')[:80]}")
    return Verdict("success", "confirmed", f"HTTP {status}")


# ------------------------------------------------------------------ what is visited, and the network gate

def target_url(type_: str, value: str) -> str:
    if type_ == "domain":
        return f"https://{value}/"
    parts = urlsplit(value)
    return parts._replace(path=parts.path or "/").geturl()


def gate(settings: Settings, url: str) -> str | None:
    """None when this address may be visited now; otherwise the plain reason it is not (DECISIONS C11, ARCH §6)."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "Only http and https addresses are visited"
    if settings.network_mode == "lab":
        return None if parts.hostname.endswith(".test") else "Lab mode: only scam-lab (.test) sites are visited"
    if settings.network_mode == "online":
        return None if settings.capture_online else "Live website visits are switched off (CAPTURE_ONLINE)"
    return "Network mode is offline: no website visits"


# ------------------------------------------------------------------ queueing

def dispatch(settings: Settings) -> None:
    """Ask the worker to run a capture tick soon (the scheduler also runs one every few seconds)."""
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.capture_tick", args=[settings.postgres_db])
    except Exception as exc:  # pragma: no cover - Redis down; the scheduled tick still runs
        log.warning("could not queue a capture tick now (%s)", exc.__class__.__name__)


def _persona(conn) -> tuple[int, str, str, str, str]:
    return conn.execute("SELECT id, name, device, locale, timezone FROM cfg.persona WHERE is_default AND active"
                        ).fetchone()


def _new_token() -> str:
    return "cap_" + secrets.token_urlsafe(18)


def _record_without_visit(conn, job_id: int, url: str, persona_id: int, outcome: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO app.capture (job_id, input_url, outcome, outcome_confidence, outcome_detail, started_at, "
        "finished_at, tool_versions, persona_id, scheme) VALUES (%s, %s, %s, 'confirmed', %s, now(), now(), %s, %s, %s)",
        (job_id, url, outcome, detail[:1000], json.dumps({"visit": "none"}), persona_id, urlsplit(url).scheme or None))
    conn.execute("UPDATE app.capture_job SET state = 'done', completed_at = now() WHERE id = %s", (job_id,))


def _create_job(conn, settings: Settings, ind_id: int, url: str, persona_id: int, reason: str, key: str,
                user_id=None, allow_listed: str | None = None) -> tuple[int, bool]:
    settings = netmode.effective(conn, settings)
    row = conn.execute(
        "INSERT INTO app.capture_job (indicator_id, target_url, persona_id, reason, requested_by, idempotency_key, "
        "token) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
        (ind_id, url, persona_id, reason, user_id, key, _new_token())).fetchone()
    if row is None:
        return conn.execute("SELECT id FROM app.capture_job WHERE idempotency_key = %s", (key,)).fetchone()[0], False
    job_id = row[0]
    if allow_listed:
        _record_without_visit(conn, job_id, url, persona_id, "skipped_allow_listed", allow_listed)
    elif (why := gate(settings, url)) is not None:
        _record_without_visit(conn, job_id, url, persona_id, "not_attempted_offline", why)
    return job_id, True


BATCH_WEBSITES = (
    "SELECT DISTINCT i.id, i.type::text, i.value_norm, "
    " (SELECT f.reason FROM app.indicator_status_fact f WHERE f.indicator_id = i.id AND f.valid_to IS NULL "
    "  AND f.status = 'whitelisted_benign' LIMIT 1) "
    "FROM app.sighting s JOIN app.batch_row br ON br.complaint_revision_id = s.complaint_revision_id "
    "JOIN app.indicator i ON i.id = s.indicator_id WHERE br.batch_id = %s AND i.type IN ('url', 'domain') ORDER BY i.id")


def queue_batch(conn: psycopg.Connection, settings: Settings, batch_id: int) -> int:
    """Create a first-seen visit for each website of a batch. Returns how many new jobs. Safe to run again."""
    rows = conn.execute(BATCH_WEBSITES, (batch_id,)).fetchall()
    url_hosts = {_bare(_host(v)) for _, t, v, _ in rows if t == "url"}
    pid = _persona(conn)[0]
    settings = netmode.effective(conn, settings)
    made = {"queued": 0, "skipped_allow_listed": 0, "not_attempted_offline": 0}
    new = 0
    for ind_id, type_, value, allow in rows:
        if type_ == "domain" and _bare(value) in url_hosts:
            continue  # the URL visit covers this site
        url = target_url(type_, value)
        job_id, created = _create_job(conn, settings, ind_id, url, pid, "first_seen", f"{ind_id}:{pid}:first_seen",
                                      allow_listed=allow)
        if created:
            new += 1
            state = conn.execute("SELECT coalesce(c.outcome::text, 'queued') FROM app.capture_job j LEFT JOIN "
                                 "app.capture c ON c.job_id = j.id WHERE j.id = %s", (job_id,)).fetchone()[0]
            made[state] = made.get(state, 0) + 1
    if new:
        record_event(conn, action="capture.queued", entity_type="batch", entity_id=batch_id,
                     payload={**made, "network_mode": settings.network_mode})
    return new


def request_capture(conn: psycopg.Connection, settings: Settings, ind_id: int, user_id) -> tuple[int, bool]:
    """An analyst or reviewer asks for a (new) visit. One job per website per hour; the allow-list does not stop an
    explicit request, the network gate does."""
    type_, value = conn.execute("SELECT type::text, value_norm FROM app.indicator WHERE id = %s", (ind_id,)).fetchone()
    pid = _persona(conn)[0]
    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    job_id, created = _create_job(conn, settings, ind_id, target_url(type_, value), pid, "analyst_request",
                                  f"{ind_id}:{pid}:analyst_request:{hour}{netmode.request_key(conn, settings)}", user_id=user_id)
    if created:
        record_event(conn, action="capture.requested", entity_type="capture_job", entity_id=job_id,
                     actor_id=user_id, payload={"indicator_id": ind_id})
    return job_id, created


# ------------------------------------------------------------------ the capture-bus

class RedisBus:
    """Jobs out on one list; results back on a list per database (so tests never take the real worker's results)."""

    def __init__(self, settings: Settings):
        import redis

        pw = settings.capture_bus_worker_password
        self.r = redis.Redis(host=settings.capture_bus_host, port=settings.capture_bus_port, username="worker",
                             password=pw.get_secret_value() if pw else None, socket_timeout=5, decode_responses=True)

    def push_job(self, payload: dict) -> None:
        self.r.rpush(JOBS_KEY, json.dumps(payload, separators=(",", ":")))

    def pop_result(self, db: str) -> str | None:
        return self.r.lpop(results_key(db))


# ------------------------------------------------------------------ one tick: collect, expire, send

def tick(settings: Settings, bus, store) -> dict:
    counts = {"collected": 0, "expired": 0, "sent": 0}
    with connect(settings, "thadam-capture") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**counts, "busy": 1}
        conn.commit()
        try:
            for _ in range(200):
                token = bus.pop_result(settings.postgres_db)
                if token is None:
                    break
                counts["collected"] += int(collect_one(conn, settings, store, str(token)))
            counts["expired"] = _expire(conn, settings)
            counts["sent"] = _send(conn, settings, bus)
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return counts


def _expire(conn, settings: Settings) -> int:
    rows = conn.execute(
        "SELECT id, attempts, target_url, persona_id FROM app.capture_job WHERE state = 'leased' "
        "AND sent_at < now() - make_interval(secs => %s) FOR UPDATE SKIP LOCKED",
        (settings.capture_result_seconds,)).fetchall()
    for job_id, attempts, url, pid in rows:
        if attempts < settings.capture_max_attempts:
            conn.execute("UPDATE app.capture_job SET state = 'queued', last_error = 'no result in time; sent again' "
                         "WHERE id = %s", (job_id,))
        else:
            conn.execute(
                "INSERT INTO app.capture (job_id, input_url, outcome, outcome_confidence, outcome_detail, started_at, "
                "finished_at, tool_versions, persona_id) SELECT id, target_url, 'error_other', 'confirmed', %s, "
                "sent_at, now(), %s, persona_id FROM app.capture_job WHERE id = %s",
                (f"No result from the capture service after {attempts} attempt(s) "
                 f"({settings.capture_result_seconds} s each)", json.dumps({"visit": "no result"}), job_id))
            conn.execute("UPDATE app.capture_job SET state = 'failed', completed_at = now() WHERE id = %s", (job_id,))
            record_event(conn, action="capture.failed", entity_type="capture_job", entity_id=job_id,
                         payload={"reason": "no_result", "attempts": attempts})
    conn.commit()
    return len(rows)


def _send(conn, settings: Settings, bus) -> int:
    settings = netmode.effective(conn, settings)
    if settings.network_mode == "offline":
        return 0  # the switch is on Offline (C54): queued visits wait
    out = conn.execute("SELECT count(*) FROM app.capture_job WHERE state = 'leased'").fetchone()[0]
    room = settings.capture_max_in_flight - out
    if room <= 0:
        return 0
    gap = settings.capture_host_gap_seconds
    # site -> jobs sent to it within the gap (a job being sent again does not block itself)
    busy: dict[str, set[int]] = {}
    if gap > 0:
        for other_id, u in conn.execute("SELECT id, target_url FROM app.capture_job WHERE sent_at > now() - "
                                        "make_interval(secs => %s)", (gap,)).fetchall():
            busy.setdefault(_host(u), set()).add(other_id)
    persona = {r[0]: r for r in conn.execute("SELECT id, name, device, locale, timezone FROM cfg.persona").fetchall()}
    sent = 0
    for job_id, token, url, pid in conn.execute(
            "SELECT id, token, target_url, persona_id FROM app.capture_job WHERE state = 'queued' AND CASE WHEN %s "
            "THEN target_url ~* '^https?://[^/?#]*[.]test(:[0-9]+)?([/?#]|$)' "
            "ELSE indicator_id NOT IN (SELECT indicator_id FROM app.lab_indicator) END ORDER BY id LIMIT 500",
            (settings.network_mode == "lab",)).fetchall():  # visits of the other mode wait for it (C64)
        if sent >= room:
            break
        host = _host(url)
        if busy.get(host, set()) - {job_id}:
            continue
        locked = conn.execute("UPDATE app.capture_job SET state = 'leased', attempts = attempts + 1, sent_at = now() "
                              "WHERE id = %s AND state = 'queued' RETURNING id", (job_id,)).fetchone()
        conn.commit()
        if locked is None:
            continue
        _, name, device, locale, tz = persona[pid]
        payload = {"schema": JOB_SCHEMA, "token": token, "url": url, "db": settings.postgres_db,
                   "persona": {"name": name, "device": device, "locale": locale, "timezone": tz},
                   "lab": settings.network_mode == "lab"}
        try:
            bus.push_job(payload)
        except Exception as exc:
            conn.execute("UPDATE app.capture_job SET state = 'queued', attempts = attempts - 1, sent_at = NULL, "
                         "last_error = %s WHERE id = %s", (f"capture-bus: {exc.__class__.__name__}"[:300], job_id))
            conn.commit()
            log.warning("capture-bus not reachable (%s); job %s stays queued", exc.__class__.__name__, job_id)
            break
        sent += 1
        if gap > 0:
            busy.setdefault(host, set()).add(job_id)
    return sent


# ------------------------------------------------------------------ collect one result

def _str(v, n: int) -> str | None:
    return v[:n] if isinstance(v, str) else None


def _validate(r) -> str | None:
    if not isinstance(r, dict) or r.get("schema") != RESULT_SCHEMA:
        return "unknown schema"
    for key, kind in (("input_url", str), ("files", dict), ("hops", list), ("blocked", list), ("proxy_log", list),
                      ("third_party_hosts", list), ("tool_versions", dict), ("started_at", str), ("finished_at", str)):
        if not isinstance(r.get(key), kind):
            return f"{key} missing or wrong type"
    if r.get("http_status") is not None and not (isinstance(r["http_status"], int) and 100 <= r["http_status"] <= 599):
        return "http_status out of range"
    if len(r["hops"]) > 30 or len(r["blocked"]) > 500 or len(r["proxy_log"]) > 2000 or len(r["third_party_hosts"]) > 500:
        return "too many entries"
    for h in r["hops"]:
        if not isinstance(h, dict) or not isinstance(h.get("url"), str):
            return "bad hop"
    for b in r["blocked"]:
        if not isinstance(b, dict) or not all(isinstance(b.get(k), str) for k in ("method", "url", "reason")):
            return "bad blocked request"
    for e in r["proxy_log"]:
        if not isinstance(e, dict):
            return "bad proxy log entry"
    for k in ("elements", "tls"):
        if r.get(k) is not None and (not isinstance(r[k], dict) or len(json.dumps(r[k])) > 50_000):
            return f"{k} not an object or too large"
    try:
        for k in ("started_at", "finished_at"):
            datetime.fromisoformat(r[k])
    except ValueError:
        return "bad time"
    return None


def _read_regular(path: str, limit: int) -> tuple[bytes | None, str | None]:
    """Read a file only if it is a plain file (no link, no device) no larger than limit."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None, "missing"
    if not stat.S_ISREG(st.st_mode):
        return None, "not a regular file"
    if st.st_size > limit:
        return None, f"larger than {limit} bytes"
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        return None, f"larger than {limit} bytes"
    return data, None


def _remove_dir(path: str) -> None:
    try:
        if os.path.islink(path):
            os.unlink(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
    except OSError as exc:
        log.warning("could not clean outbox %s (%s)", os.path.basename(path), exc.__class__.__name__)


def _patterns(conn) -> list[Pattern]:
    rows = conn.execute("SELECT outcome::text, field, pattern, host_suffixes FROM cfg.capture_pattern WHERE active "
                        "ORDER BY id").fetchall()
    return [Pattern.make(*r) for r in rows]


def _proxy_url(e: dict) -> str:
    host, port = e.get("host") or "?", e.get("port")
    if e.get("method") == "CONNECT":
        return f"https://{host}{'' if port in (None, 443) else f':{port}'}/"
    return f"http://{host}{'' if port in (None, 80) else f':{port}'}/"


def _queue_score(conn: psycopg.Connection, job_id: int) -> None:
    """F11: a capture changes the website's facts (certificate, redirects): score it again."""
    from app import score

    ind = conn.execute("SELECT indicator_id FROM app.capture_job WHERE id = %s", (job_id,)).fetchone()[0]
    score.queue_for_website(conn, ind)


def collect_one(conn: psycopg.Connection, settings: Settings, store, token: str) -> bool:
    if not TOKEN_RE.match(token):
        return False
    folder = os.path.join(settings.capture_outbox, token)
    job = conn.execute("SELECT id, target_url, persona_id, sent_at FROM app.capture_job WHERE token = %s "
                       "AND state = 'leased' FOR UPDATE", (token,)).fetchone()
    if job is None:
        conn.rollback()
        _remove_dir(folder)
        return False
    job_id, url, pid, sent_at = job
    problems: list[str] = []
    raw, err = (None, "folder is a link") if os.path.islink(folder) else \
        _read_regular(os.path.join(folder, "result.json"), RESULT_MAX)
    result, why = None, err
    if raw is not None:
        try:
            result = json.loads(raw.decode("utf-8"))
            why = _validate(result)
        except (UnicodeDecodeError, json.JSONDecodeError):
            why = "not JSON"
        if why is None and result.get("token") != token:
            why = "token does not match"
    if why is not None:
        conn.execute(
            "INSERT INTO app.capture (job_id, input_url, outcome, outcome_confidence, outcome_detail, started_at, "
            "finished_at, tool_versions, persona_id) VALUES (%s, %s, 'error_other', 'confirmed', %s, %s, now(), %s, %s) "
            "RETURNING id", (job_id, url, f"Capture result not readable: {why}", sent_at or datetime.now(timezone.utc),
                             json.dumps({"visit": "unreadable result"}), pid))
        conn.execute("UPDATE app.capture_job SET state = 'done', completed_at = now() WHERE id = %s", (job_id,))
        record_event(conn, action="capture.collected", entity_type="capture_job", entity_id=job_id,
                     payload={"outcome": "error_other", "reason": "unreadable_result"})
        _queue_score(conn, job_id)
        conn.commit()
        _remove_dir(folder)
        return True

    # files: re-hash, compare with the claim, then store
    stored: dict[str, str] = {}
    text = ""
    if not os.path.islink(folder):
        for kind, (name, limit) in FILES.items():
            claim = result["files"].get(kind)
            if not isinstance(claim, dict):
                continue
            data, ferr = _read_regular(os.path.join(folder, name), limit)
            if ferr == "missing":
                continue
            if ferr:
                problems.append(f"{kind} refused: {ferr}")
                continue
            sha = hashlib.sha256(data).hexdigest()
            if sha != claim.get("sha256"):
                problems.append(f"{kind} refused: hash does not match the capture service's record")
                continue
            ref = store.put(conn, data, component="capture")
            if ref.sha256 != sha:  # the store hashed the same bytes; this cannot differ unless storage is broken
                problems.append(f"{kind} refused: stored hash differs")
                continue
            stored[kind] = sha
            if kind == "visible_text":
                text = data.decode("utf-8", "replace")

    hops = [(_str(h.get("url"), 4000), h.get("status") if isinstance(h.get("status"), int) else None,
             _str(h.get("location"), 4000)) for h in result["hops"]]
    elements = result.get("elements") or {}
    sig = Signals(input_url=result["input_url"][:4000], final_url=_str(result.get("final_url"), 4000),
                  http_status=result.get("http_status"), title=_str(result.get("title"), 500), text=text,
                  nav_error=_str(result.get("nav_error"), 500),
                  has_password_field=bool(elements.get("password")) if isinstance(elements, dict) else False,
                  hops=hops, proxy_log=result["proxy_log"])
    v = classify(sig, _patterns(conn))
    detail = "; ".join([v.detail] + problems)[:1000]
    final = sig.final_url or sig.input_url
    cap_id = conn.execute(
        "INSERT INTO app.capture (job_id, input_url, final_url, outcome, outcome_confidence, outcome_detail, "
        "http_status, scheme, started_at, finished_at, page_title, screenshot_sha256, elements, third_party_domains, "
        "tls, tool_versions, persona_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
        "RETURNING id",
        (job_id, url, sig.final_url, v.outcome, v.confidence, detail, sig.http_status, urlsplit(final).scheme or None,
         result["started_at"], result["finished_at"], sig.title,
         bytes.fromhex(stored["screenshot"]) if "screenshot" in stored else None,
         json.dumps(elements) if result.get("elements") is not None else None,
         [h[:253] for h in result["third_party_hosts"] if isinstance(h, str)][:500],
         json.dumps(result["tls"]) if result.get("tls") is not None else None,
         json.dumps({**{k: str(val)[:100] for k, val in result["tool_versions"].items()},
                     "user_agent": _str(result.get("user_agent"), 300)}), pid)).fetchone()[0]
    ips = {}
    for e in result["proxy_log"]:
        if e.get("outcome") == "ok" and e.get("ip") and e.get("host") not in ips:
            ips[e.get("host")] = e.get("ip")
    for n, (h_url, h_status, h_loc) in enumerate(hops):
        conn.execute("INSERT INTO app.capture_hop (capture_id, hop_no, url, status, location, ip) VALUES "
                     "(%s, %s, %s, %s, %s, %s)", (cap_id, n, h_url or "?", h_status, h_loc, ips.get(_host(h_url))))
    for kind, sha in stored.items():
        conn.execute("INSERT INTO app.capture_artifact (capture_id, kind, sha256) VALUES (%s, %s, %s)",
                     (cap_id, kind, bytes.fromhex(sha)))
    blocked = [(b["method"][:16], b["url"][:4000], b["reason"][:300]) for b in result["blocked"]]
    blocked += [((e.get("method") or "?")[:16], _proxy_url(e)[:4000], f"{e.get('reason')} (egress-proxy)"[:300])
                for e in result["proxy_log"] if e.get("outcome") == "refused"]
    for method, b_url, reason in blocked:
        conn.execute("INSERT INTO app.blocked_request (capture_id, method, url, reason) VALUES (%s, %s, %s, %s)",
                     (cap_id, method, b_url, reason))
    conn.execute("UPDATE app.capture_job SET state = 'done', completed_at = now() WHERE id = %s", (job_id,))
    record_event(conn, action="capture.collected", entity_type="capture", entity_id=cap_id, payload={
        "job_id": job_id, "outcome": v.outcome, "confidence": v.confidence, "files": len(stored),
        "screenshot_sha256": stored.get("screenshot"), "blocked_requests": len(blocked), "problems": len(problems)})
    _queue_score(conn, job_id)
    conn.commit()
    _remove_dir(folder)
    return True
