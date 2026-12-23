"""Periodic monitoring of watched websites (F23, PS (p)).

A run asks for a new visit and a new lookup of the website, waits for them, checks the blacklists again and then reads
the 11 PS (p) values. Each value that was known in the previous run and is known now, and differs, is a change and raises
an alert. A value that could not be read is Unknown and never counts as a change. Monitoring only visits and looks up:
it never posts, logs in or downloads (the capture service is read-only).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import random
from datetime import datetime, timedelta, timezone

import psycopg

from app import capture, enrich, netmode
from app.audit import record_event
from app.config import Settings
from app.db import connect
from app.sheets import safe_cell

TIERS = {"hourly": timedelta(hours=1), "daily": timedelta(days=1), "weekly": timedelta(days=7)}
JITTER = 0.1                       # +/- 10 % of the interval, so runs never line up [ESTIMATED]
WAIT = timedelta(minutes=30)       # a run that is still missing something after this is finished as incomplete
TICK_LOCK = 770023
TYPES = ("ip_change", "dns_change", "hosting_change", "registrar_change", "ssl_certificate_change",
         "website_content_change", "payment_gateway_change", "payment_identifier_change", "new_related_domain",
         "blacklist_status_change", "availability_status_change")


class Refused(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


def next_due(tier: str, now: datetime, rnd: random.Random | None = None) -> datetime:
    """Interval for the tier, moved by up to +/- 10 % (scheduling only; nothing is scored with it)."""
    step = TIERS[tier]
    return now + step * (1 + (rnd or random).uniform(-JITTER, JITTER))


# ------------------------------------------------------------------ comparing two runs

def compare(before: dict, after: dict) -> list[tuple[str, object, object]]:
    """The changes between two states. A type missing on either side (Unknown) is never a change.
    new_related_domain counts only domains that were not related before."""
    out = []
    for t in TYPES:
        if t not in before or t not in after:
            continue
        b, a = before[t], after[t]
        if t == "new_related_domain":
            added = sorted(set(a) - set(b))
            if added:
                out.append((t, b, added))
        elif a != b:
            out.append((t, b, a))
    return out


# ------------------------------------------------------------------ reading the state of one run

def _job_done(conn, table: str, job_id: int | None) -> bool:
    if job_id is None:
        return True
    row = conn.execute(f"SELECT state::text FROM app.{table} WHERE id = %s", (job_id,)).fetchone()
    return row is not None and row[0] in ("done", "failed", "dead")


def _capture(conn, job_id: int | None):
    if job_id is None:
        return None
    return conn.execute("SELECT id, outcome::text, tls, (SELECT encode(sha256, 'hex') FROM app.capture_artifact a "
                        "WHERE a.capture_id = c.id AND a.kind = 'visible_text' LIMIT 1), scheme "
                        "FROM app.capture c WHERE job_id = %s", (job_id,)).fetchone()


def ready(conn, run) -> bool:
    """Everything the run asked for has an answer (the payment analysis too, after a successful visit)."""
    _, _, cap_job, enr_job, _ = run
    if not (_job_done(conn, "capture_job", cap_job) and _job_done(conn, "enrich_job", enr_job)):
        return False
    cap = _capture(conn, cap_job)
    if cap is None and cap_job is not None:
        return False
    if cap is not None and cap[1] == "success":
        return conn.execute("SELECT 1 FROM app.payment_scan WHERE capture_id = %s", (cap[0],)).fetchone() is not None
    return True


def read_state(conn, domain_id: int, cap_job: int | None, since: datetime) -> dict:
    """The 11 values as this run saw them. Only answers obtained since the run started are used."""
    st: dict = {}
    cap = _capture(conn, cap_job)
    if cap is not None and cap[1] not in ("not_attempted_offline", "skipped_allow_listed", "error_other"):
        st["availability_status_change"] = cap[1]
    if cap is not None and cap[1] == "success":
        cid, _, tls, text_sha, scheme = cap
        if text_sha:
            st["website_content_change"] = text_sha
        if scheme == "http":
            st["ssl_certificate_change"] = "none"
        elif tls and tls.get("checked", True) and tls.get("issuer") is not None:
            issuer = tls["issuer"] if isinstance(tls["issuer"], str) else json.dumps(tls["issuer"], sort_keys=True)
            st["ssl_certificate_change"] = "|".join(str(x) for x in (issuer, tls.get("serial"), tls.get("not_after")))
        scan = conn.execute("SELECT status FROM app.payment_scan WHERE capture_id = %s", (cid,)).fetchone()
        if scan and scan[0] == "ok":
            rows = conn.execute(
                "SELECT i.type::text, i.value_display, p.gateway_domain FROM app.payment_finding p "
                "LEFT JOIN app.indicator i ON i.id = p.identifier_id WHERE p.capture_id = %s", (cid,)).fetchall()
            st["payment_identifier_change"] = sorted({f"{t}:{v}" for t, v, _ in rows if v})
            st["payment_gateway_change"] = sorted({g for _, _, g in rows if g})
    dns = conn.execute("SELECT status::text, a, aaaa, ns, cname, mx FROM app.dns_snapshot WHERE domain_id = %s "
                       "AND queried_at >= %s ORDER BY id DESC LIMIT 1", (domain_id, since)).fetchone()
    if dns and dns[0] in ("ok", "no_record"):
        ips = sorted(str(x).split("/")[0] for x in list(dns[1] or []) + list(dns[2] or []))
        st["ip_change"] = ips
        st["dns_change"] = {"ns": sorted(n.lower().rstrip(".") for n in dns[3] or []),
                            "cname": sorted(dns[4] or []), "mx": dns[5] or []}
        hosts = []
        for ip in ips:
            row = conn.execute("SELECT asn, org FROM app.ip_snapshot WHERE ip = %s AND status = 'ok' "
                               "ORDER BY id DESC LIMIT 1", (ip,)).fetchone()
            if row is None:
                hosts = None
                break
            hosts.append(f"AS{row[0]} {row[1] or ''}".strip())
        if hosts is not None:
            st["hosting_change"] = sorted(set(hosts))
    reg = conn.execute("SELECT registrar FROM app.registration_snapshot WHERE domain_id = %s AND queried_at >= %s "
                       "AND (rdap_status = 'ok' OR whois_status = 'ok') ORDER BY id DESC LIMIT 1",
                       (domain_id, since)).fetchone()
    if reg and reg[0]:
        st["registrar_change"] = reg[0]
    bl = conn.execute("SELECT state::text FROM app.intel_check WHERE indicator_id = %s AND checked_at >= %s "
                      "ORDER BY id DESC LIMIT 1", (domain_id, since)).fetchone()
    if bl and bl[0] != "unknown":
        st["blacklist_status_change"] = bl[0]
    st["new_related_domain"] = [r[0] for r in conn.execute(
        "SELECT d.registrable FROM app.campaign_member m JOIN app.domain d USING (indicator_id) "
        "WHERE m.removed_at IS NULL AND m.indicator_id <> %(d)s AND m.campaign_id = (SELECT campaign_id FROM "
        "app.campaign_member WHERE indicator_id = %(d)s AND removed_at IS NULL) ORDER BY 1", {"d": domain_id}).fetchall()]
    return st


# ------------------------------------------------------------------ targets and runs

def domain_of(conn, website_id: int) -> int:
    row = conn.execute("SELECT coalesce((SELECT domain_id FROM app.url WHERE indicator_id = %(w)s), "
                       "(SELECT indicator_id FROM app.domain WHERE indicator_id = %(w)s))", {"w": website_id}).fetchone()
    if row is None or row[0] is None:
        raise Refused("not_a_website", 404)
    return row[0]


def start_run(conn, settings: Settings, target_id: int, reason: str, user_id=None) -> int:
    """Ask for a new visit and a new lookup, and open a run that waits for them."""
    dom, value = conn.execute("SELECT t.domain_id, i.value_norm FROM app.monitor_target t JOIN app.indicator i "
                              "ON i.id = t.domain_id WHERE t.id = %s", (target_id,)).fetchone()
    if conn.execute("SELECT 1 FROM app.monitor_run WHERE target_id = %s AND status = 'collecting'",
                    (target_id,)).fetchone():
        raise Refused("run_in_progress")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    pid = conn.execute("SELECT id FROM cfg.persona ORDER BY id LIMIT 1").fetchone()[0]
    cap, _ = capture._create_job(conn, settings, dom, capture.target_url("domain", value), pid, "monitoring",
                                 f"{dom}:{pid}:monitoring:{stamp}", user_id=user_id)
    enr, _ = enrich.create_job(conn, dom, "monitoring", f"{dom}:monitoring:{stamp}", user_id)
    return conn.execute("INSERT INTO app.monitor_run (target_id, reason, requested_by, capture_job_id, enrich_job_id) "
                        "VALUES (%s, %s, %s, %s, %s) RETURNING id", (target_id, reason, user_id, cap, enr)).fetchone()[0]


def watch(conn, settings: Settings, website_id: int, tier: str, user_id) -> int:
    dom = domain_of(conn, website_id)
    now = datetime.now(timezone.utc)
    row = conn.execute("SELECT id, active FROM app.monitor_target WHERE domain_id = %s FOR UPDATE", (dom,)).fetchone()
    if row and row[1]:
        raise Refused("already_watched")
    if row:
        tid = row[0]
        conn.execute("UPDATE app.monitor_target SET active = true, tier = %s, next_due_at = %s, changed_by = %s, "
                     "changed_at = now() WHERE id = %s", (tier, next_due(tier, now), user_id, tid))
    else:
        tid = conn.execute("INSERT INTO app.monitor_target (domain_id, tier, next_due_at, created_by) VALUES "
                           "(%s, %s, %s, %s) RETURNING id", (dom, tier, next_due(tier, now), user_id)).fetchone()[0]
    conn.execute("INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason, created_by) VALUES "
                 "(%s, 'under_monitoring', 'monitoring', %s, %s) ON CONFLICT (indicator_id, status, source) "
                 "WHERE valid_to IS NULL DO NOTHING", (dom, f"Watched {tier} by an officer", user_id))
    record_event(conn, action="monitor.watch", entity_type="monitor_target", entity_id=tid, actor_id=user_id,
                 payload={"domain_id": dom, "tier": tier})
    start_run(conn, settings, tid, "first", user_id)
    return tid


def change(conn, target_id: int, user_id, tier: str | None = None, active: bool | None = None) -> None:
    row = conn.execute("SELECT domain_id, tier, active FROM app.monitor_target WHERE id = %s FOR UPDATE",
                       (target_id,)).fetchone()
    if row is None:
        raise Refused("not_found", 404)
    dom, old_tier, was = row
    tier = tier or old_tier
    active = was if active is None else active
    if active and not was:
        raise Refused("use_watch_to_start_again")
    conn.execute("UPDATE app.monitor_target SET tier = %s, active = %s, next_due_at = %s, changed_by = %s, "
                 "changed_at = now() WHERE id = %s",
                 (tier, active, next_due(tier, datetime.now(timezone.utc)), user_id, target_id))
    if was and not active:
        conn.execute("UPDATE app.indicator_status_fact SET valid_to = now() WHERE indicator_id = %s AND "
                     "status = 'under_monitoring' AND source = 'monitoring' AND valid_to IS NULL", (dom,))
    record_event(conn, action="monitor.changed", entity_type="monitor_target", entity_id=target_id, actor_id=user_id,
                 payload={"tier": tier, "active": active})


def check_now(conn, settings: Settings, target_id: int, user_id) -> int:
    row = conn.execute("SELECT active FROM app.monitor_target WHERE id = %s", (target_id,)).fetchone()
    if row is None:
        raise Refused("not_found", 404)
    if not row[0]:
        raise Refused("not_watched")
    run = start_run(conn, settings, target_id, "analyst_request", user_id)
    record_event(conn, action="monitor.check_now", entity_type="monitor_run", entity_id=run, actor_id=user_id)
    return run


def finish(conn, settings: Settings, run_id: int, now: datetime) -> list[int]:
    """Check the blacklists, read the state, compare with the last finished run and raise the alerts."""
    from app import intel

    target_id, started, cap_job, enr_job, dom = conn.execute(
        "SELECT r.target_id, r.started_at, r.capture_job_id, r.enrich_job_id, t.domain_id FROM app.monitor_run r "
        "JOIN app.monitor_target t ON t.id = r.target_id WHERE r.id = %s", (run_id,)).fetchone()
    complete = ready(conn, (run_id, target_id, cap_job, enr_job, started))
    intel.check_one(conn, settings, dom, now)
    state = read_state(conn, dom, cap_job, started)
    prev = conn.execute("SELECT id, state FROM app.monitor_run WHERE target_id = %s AND status <> 'collecting' "
                        "AND id < %s ORDER BY id DESC LIMIT 1", (target_id, run_id)).fetchone()
    alerts = []
    if prev is not None:
        for t, b, a in compare(prev[1] or {}, state):
            ev = conn.execute("INSERT INTO app.change_event (target_id, run_id, prev_run_id, change_type, before, "
                              "after) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                              (target_id, run_id, prev[0], t, json.dumps(b), json.dumps(a))).fetchone()[0]
            alerts.append(conn.execute(
                "INSERT INTO app.alert (change_event_id, severity) SELECT %s, severity FROM cfg.change_type "
                "WHERE code = %s RETURNING id", (ev, t)).fetchone()[0])
    conn.execute("UPDATE app.monitor_run SET status = %s, finished_at = %s, state = %s WHERE id = %s",
                 ("done" if complete else "incomplete", now, json.dumps(state), run_id))
    record_event(conn, action="monitor.run", entity_type="monitor_run", entity_id=run_id, payload={
        "target_id": target_id, "complete": complete, "known": sorted(state),
        "alerts": len(alerts)})
    return alerts


def tick(settings: Settings, now: datetime | None = None) -> dict:
    out = {"started": 0, "finished": 0, "alerts": 0}
    with connect(settings, "thadam-monitor") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**out, "busy": 1}
        conn.commit()
        try:
            at = now or datetime.now(timezone.utc)
            netmode.scope(conn, settings)  # lab websites are checked only in Lab mode (C64)
            due = conn.execute("SELECT t.id, t.tier FROM app.monitor_target t WHERE t.active AND t.next_due_at <= %s "
                               "AND NOT EXISTS (SELECT 1 FROM app.monitor_run r WHERE r.target_id = t.id AND "
                               "r.status = 'collecting') ORDER BY t.next_due_at LIMIT 20", (at,)).fetchall()
            netmode.show_all(conn)
            conn.commit()
            for tid, tier in due:
                start_run(conn, settings, tid, "scheduled")
                conn.execute("UPDATE app.monitor_target SET next_due_at = %s WHERE id = %s", (next_due(tier, at), tid))
                conn.commit()
                out["started"] += 1
            for run_id, tid, cap_job, enr_job, started in conn.execute(
                    "SELECT id, target_id, capture_job_id, enrich_job_id, started_at FROM app.monitor_run "
                    "WHERE status = 'collecting' ORDER BY id").fetchall():
                if ready(conn, (run_id, tid, cap_job, enr_job, started)) or at - started > WAIT:
                    out["alerts"] += len(finish(conn, settings, run_id, at))
                    out["finished"] += 1
                    conn.commit()
            if out["started"]:
                capture.dispatch(settings)
                enrich.dispatch(settings)
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return out


# ------------------------------------------------------------------ reading and exporting

TARGETS = """
SELECT t.id, t.domain_id, i.value_norm, t.tier, t.active, t.next_due_at,
       (SELECT max(finished_at) FROM app.monitor_run r WHERE r.target_id = t.id),
       (SELECT count(*) FROM app.monitor_run r WHERE r.target_id = t.id AND r.status = 'collecting'),
       (SELECT count(*) FROM app.change_event e JOIN app.alert a ON a.change_event_id = e.id
        WHERE e.target_id = t.id AND a.state = 'open')
FROM app.monitor_target t JOIN app.indicator i ON i.id = t.domain_id ORDER BY t.active DESC, i.value_norm
"""


def targets(conn) -> list[dict]:
    return [{"id": i, "website_id": d, "website": v, "tier": tier, "active": act, "next_due_at": due.isoformat(),
             "last_run_at": last.isoformat() if last else None, "checking": bool(chk), "open_alerts": n}
            for i, d, v, tier, act, due, last, chk, n in conn.execute(TARGETS).fetchall()]


ALERTS = """
SELECT a.id, i.value_norm, e.change_type, c.name_en, c.name_ta, a.severity, e.before, e.after, e.detected_at,
       a.state, u.username, a.acknowledged_at, a.note, t.domain_id
FROM app.alert a JOIN app.change_event e ON e.id = a.change_event_id JOIN cfg.change_type c ON c.code = e.change_type
JOIN app.monitor_target t ON t.id = e.target_id JOIN app.indicator i ON i.id = t.domain_id
LEFT JOIN app.app_user u ON u.id = a.acknowledged_by
WHERE (%(state)s::text IS NULL OR a.state = %(state)s) AND (%(target)s::bigint IS NULL OR t.id = %(target)s)
ORDER BY a.id DESC LIMIT %(n)s
"""
MAX_ALERTS = 5000


def alerts(conn, state: str | None = None, target: int | None = None, n: int = 500) -> list[dict]:
    return [{"id": i, "website": w, "website_id": d, "type": t, "name_en": en, "name_ta": ta, "severity": s,
             "before": b, "after": a, "detected_at": at.isoformat(), "state": st, "acknowledged_by": by,
             "acknowledged_at": ack.isoformat() if ack else None, "note": note}
            for i, w, t, en, ta, s, b, a, at, st, by, ack, note, d in conn.execute(
                ALERTS, {"state": state, "target": target, "n": n}).fetchall()]


def acknowledge(conn, alert_id: int, user_id, note: str | None) -> None:
    row = conn.execute("SELECT state FROM app.alert WHERE id = %s FOR UPDATE", (alert_id,)).fetchone()
    if row is None:
        raise Refused("not_found", 404)
    if row[0] != "open":
        raise Refused("already_acknowledged")
    conn.execute("UPDATE app.alert SET state = 'acknowledged', acknowledged_by = %s, acknowledged_at = now(), "
                 "note = %s WHERE id = %s", (user_id, note, alert_id))
    record_event(conn, action="alert.acknowledged", entity_type="alert", entity_id=alert_id, actor_id=user_id)


HEAD = ("Alert ID", "Website", "Change Type", "Severity", "Before", "After", "Detected At (UTC)", "State",
        "Acknowledged By", "Acknowledged At (UTC)", "Note")


def _line(a: dict) -> list[str]:
    show = lambda v: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)  # noqa: E731
    return [str(a["id"]), a["website"], a["name_en"], a["severity"].capitalize(), show(a["before"]), show(a["after"]),
            a["detected_at"][:19].replace("T", " "), a["state"].capitalize(), a["acknowledged_by"] or "",
            (a["acknowledged_at"] or "")[:19].replace("T", " "), a["note"] or ""]


def to_csv(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HEAD)
    w.writerows([[safe_cell(v) for v in _line(a)] for a in rows])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(rows: list[dict], about: list[tuple[str, str]]) -> bytes:
    from openpyxl import Workbook

    book = Workbook(write_only=True)
    ws = book.create_sheet("Alerts")
    ws.append(list(HEAD))
    for a in rows:
        ws.append([safe_cell(v) for v in _line(a)])
    info = book.create_sheet("About")
    for k, v in about:
        info.append([safe_cell(k), safe_cell(v)])
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()
