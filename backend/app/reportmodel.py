"""What a complaint report (F30) says: plain, JSON-ready data read from the database, one small builder per section.

- Stored data only. Nothing here calls the model, visits a website or asks the internet.
- A value that is absent is never blank: it is "Not available" or "Unknown" with the reason. A check that was not done is Unknown,
  never Clear.
- A label is {"t": key} (words in app/reporttext.py), so one model serves English and Tamil. The layout is app/reportdoc.py.
- "volatile" marks what changes although the case did not (the time of this report, hash checks made now, the activity log, a domain's
  age in days). It is printed but left out of the data fingerprint.

Blocks: h (heading), p (paragraph), kv (label and value rows), table, img, sign.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import psycopg

from app import (campaign, classifyflow, complaint, enrich, evidence, extract, intel, monitor, notice, output, payreport,
                 pii, reading, reporttext, review, riskprofile, score, worklist)
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore

SCHEMA = "thadam.complaint-report.v1"
PLACEHOLDER = reporttext.PLACEHOLDER
IST = output.IST
MAX_PAGE_TEXT = 3000        # characters of a page's visible text
MAX_STORY = 20000           # characters of the complaint text
MAX_CELL = 600              # one value in a table
MAX_ROWS = 60               # links, alerts, hops
MAX_EVENTS = 400            # activity log lines
MAX_FRONT_SITES = 3
ELEMENTS = ("forms", "password", "otp", "card", "aadhaar", "pan", "upi")
NOT_TRIED = ("skipped_allow_listed", "not_attempted_offline", "blocked_by_safety_guard")  # THADAM chose not to visit
RANK = {"critical": 4, "high": 3, "medium": 2, "low": 1}


# ------------------------------------------------------------------ small values

def T(key: str, **params) -> dict:
    if not reporttext.has(key):
        raise KeyError(f"no words for {key}")
    return {"t": key, **({"p": params} if params else {})}


def UI(key: str, **params) -> dict:
    return T(f"ui.{key}", **params)


def both(en, ta) -> dict:
    return {"en": str(en), "ta": str(ta or en)}


def style(s: str, v, **more) -> dict:
    return {"s": s, "v": v, **more}


def mono(v) -> dict:
    return style("mono", v)


def na(why: str) -> dict:
    return style("muted", T("na", why=T(f"why.{why}")))


def unknown(why) -> dict:
    return style("muted", T("unknown", why=why if not isinstance(why, str) or " " in why else T(f"why.{why}")))


def or_na(v, why: str):
    return na(why) if v is None or v == "" or v == [] else v


def yes_no(v, why: str = "file"):
    return na(why) if v is None else T("yes" if v else "no")


def level(code: str | None):
    return style(f"level-{code}", UI(f"risk.level.{code}")) if code in RANK else style("level-unknown", T("no_level"))


def _dt(v) -> datetime | None:
    if v is None or isinstance(v, datetime):
        return v
    got = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return got if got.tzinfo else got.replace(tzinfo=timezone.utc)


def clock(at: datetime) -> str:
    """19/12/2026, 9:45:00 am - the way the screens write a time."""
    return f"{at:%d/%m/%Y}, {at.hour % 12 or 12}:{at:%M:%S} {'am' if at.hour < 12 else 'pm'}"


def ist(v, why: str = "not_recorded"):
    at = _dt(v)
    return na(why) if at is None else clock(at.astimezone(IST))


def day_and_time(v):
    """On two lines, for a narrow column."""
    at = ist(v)
    return at.split(" ", 1) if isinstance(at, str) else at


def both_times(v, why: str = "not_recorded"):
    """A time that is evidence: IST and UTC."""
    at = _dt(v)
    return na(why) if at is None else [T("ist", at=clock(at.astimezone(IST))), T("utc", at=clock(at.astimezone(timezone.utc)))]


def rupees(v) -> str | None:
    """₹ 1,25,000 - Indian grouping."""
    if v is None or v == "":
        return None
    try:
        whole, _, part = f"{abs(float(v)):.2f}".partition(".")
    except ValueError:
        return str(v)
    head, tail = whole[:-3], whole[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return ("-" if float(v) < 0 else "") + "₹ " + (head + "," if head else "") + tail + ("" if part == "00" else f".{part}")


def pct(v) -> str | None:
    return None if v is None else f"{round(float(v) * 100)}%"


def short(v: str, n: int = MAX_CELL) -> str:
    return v if len(v) <= n else v[:n] + " …"


URL = re.compile(r"\bhttp(s?)://([^/\s?#]*)", re.IGNORECASE)
NAME = re.compile(r"(?<![@\w.\-/\[\]=])((?:[\w-]+\.)+)([^\W\d_]{2,})(?![\w@-]|\.\w)", re.UNICODE)


def defang(text: str) -> str:
    """Suspect web addresses nobody can open by mistake: hxxps://name[.]test. E-mail addresses, UPI IDs, IP addresses stay exact."""
    tlds = extract.tlds()
    text = URL.sub(lambda m: f"hxxp{'s' if m[1] else ''}://" + m[2].replace(".", "[.]"), text)
    return NAME.sub(lambda m: (m[1] + m[2]).replace(".", "[.]") if m[2].lower() in tlds else m[0], text)


def canonical(data) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _stable(node):
    if isinstance(node, dict):
        return None if node.get("volatile") else {k: _stable(v) for k, v in node.items() if k != "now"}
    return [_stable(v) for v in node] if isinstance(node, list) else node


def fingerprint(model: dict) -> str:
    """SHA-256 of the case data in canonical JSON (sorted keys, no spaces), without what changes by itself."""
    return hashlib.sha256(canonical(_stable(model))).hexdigest()


# ------------------------------------------------------------------ blocks

def heading(text, n: int = 2) -> dict:
    return {"k": "h", "level": n, "text": text}


def para(text, look: str = "normal", **more) -> dict:
    return {"k": "p", "text": text, "look": look, **more}


def kv(rows: list, **more) -> dict:
    return {"k": "kv", "rows": rows, **more}


def table(head: list, widths, rows: list, **more) -> dict:
    """`widths` in cm, 17 in all. A dict gives each language its own: Tamil words are longer and must not break."""
    return {"k": "table", "head": head, "widths": widths, "rows": rows, **more}


# ------------------------------------------------------------------ what the builders share

class Case:
    def __init__(self, conn: psycopg.Connection, settings, rev: int, options: dict, officer: bool, now: datetime) -> None:
        self.conn, self.settings, self.rev, self.now, self.officer = conn, settings, rev, now, officer
        self.text_ok = officer and bool(options.get("include_narrative"))
        self.pictures, self.full = bool(options.get("include_screenshots")), bool(options.get("full_links"))
        self.options = options
        self.store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
        self.d = complaint.details(conn, rev)
        self.files: dict[str, dict] = {}        # sha -> {"names": [...], "state": ok | failed | missing, "size": n}
        self.models: dict[str, None] = {}
        self.tools: dict[str, None] = {}
        self.events: list[tuple[str, str]] = []  # what the activity log is searched for

    def load(self) -> None:
        cid = self.d["complaint_id"]
        found = worklist.websites(self.conn, [cid])
        self.sites = found.get(cid) or found.get(str(cid)) or []
        cache: dict = {}
        for site in self.sites:
            for r in site["records"]:
                r["out"] = output.record(self.conn, self.settings, r["id"], self.now, cache)
                r["review"] = review.view(self.conn, r["id"])
                self.events.append(("record", str(r["id"])))
            site["main"] = next(r for r in site["records"] if r["id"] == site["record_id"])
            typ, value, domain, ids = evidence.website_family(self.conn, site["main"]["website_id"])
            site.update(domain=domain, ids=ids, value=value)
            best, latest = evidence.best_capture(self.conn, ids)
            site["visit"] = evidence.capture_facts(self.conn, best) if best else None
            site["latest"] = evidence.capture_facts(self.conn, latest) if latest and latest != best else None
            site["ai"] = (classifyflow.view(self.conn, self.settings, site["main"]["id"]) or {}).get("suggestion")
            site["score"] = score.latest(self.conn, site["main"]["website_id"])
            site["intel"] = intel.view(self.conn, self.settings, domain, self.now) if domain else None
            for table_, entity in (("capture_job", "capture_job"), ("score_job", "score_job")):
                self.events += [(entity, str(i)) for (i,) in self.conn.execute(
                    f"SELECT id FROM app.{table_} WHERE indicator_id = ANY(%s)", (ids,)).fetchall()]
            self.events += [("capture", str(i)) for (i,) in self.conn.execute(
                "SELECT c.id FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id WHERE j.indicator_id = ANY(%s)", (ids,)).fetchall()]
            self.events += [("score_run", str(i)) for (i,) in self.conn.execute(
                "SELECT id FROM app.score_run WHERE indicator_id = ANY(%s)", (ids,)).fetchall()]
            if domain:
                for sql, entity in (("SELECT id FROM app.enrich_job WHERE indicator_id = %s", "enrich_job"),
                                    ("SELECT id FROM app.intel_check WHERE indicator_id = %s", "intel_check")):
                    self.events += [(entity, str(i)) for (i,) in self.conn.execute(sql, (domain,)).fetchall()]
        self.sites.sort(key=lambda s: -RANK.get(s["level"], 0))
        self.domains = [s["domain"] for s in self.sites if s["domain"]]
        self.records = [r["id"] for s in self.sites for r in s["records"]]

    # ---- web addresses and free text
    def web(self, v: str | None, why: str = "visit_unanswered"):
        return na(why) if not v else mono(short(v if self.full else defang(v), 2000))

    def free(self, v: str | None, why: str = "not_recorded", n: int = MAX_CELL):
        if v is None or str(v).strip() == "":
            return na(why)
        return short(str(v) if self.full else defang(str(v)), n)

    def two(self, en, ta) -> dict:
        return both(self.free(en), self.free(ta or en)) if en else na("no_reason")

    # ---- stored files
    def file(self, sha: str, name) -> str:
        """Name a stored file for Annex B, hash it again (once), and say how that went."""
        f = self.files.get(sha)
        if f is None:
            row = self.conn.execute("SELECT size_bytes FROM app.artifact_blob WHERE sha256 = decode(%s, 'hex')", (sha,)).fetchone()
            f = self.files[sha] = {"names": [], "state": "ok", "size": row[0] if row else 0}
            try:
                self.store.check(sha)
            except BlobMissing:
                f["state"] = "missing"
            except BlobCorrupt:
                f["state"] = "failed"
        if name not in f["names"]:
            f["names"].append(name)
        return f["state"]

    def read(self, sha: str) -> bytes:
        return b"".join(self.store.read_verified(sha))

    def picture(self, sha: str, name, kind: str, caption) -> list[dict]:
        state = self.file(sha, name)
        if state != "ok":
            return [para(caption, "caption"), para(T("na", why=T("why.damaged")), "bad")]
        if not self.pictures:
            return [para(caption, "caption"), para(na("option"))]
        return [{"k": "img", "sha": sha, "kind": kind, "caption": caption}]


# ------------------------------------------------------------------ 1 What happened

def happened(c: Case) -> list[dict]:
    d = c.d
    out = [heading(T("d.title")), kv([
        [T("complaint_id"), d["ack_no"]], [UI("ci.facts.category"), or_na(d["category"], "file")],
        [T("d.sub"), or_na(d["sub_category"], "file")], [T("d.subsub"), or_na(d["sub_sub_category"], "file")],
        [T("d.complaint_at"), ist(d["complaint_at"], "file")], [T("d.incident_at"), ist(d["incident_at"], "file")],
        [UI("ci.facts.place"), or_na(d["police_station"], "file")], [T("d.district"), or_na(d["district"], "file")],
        [T("d.state"), or_na(d["state"], "file")], [UI("ci.facts.amount"), or_na(rupees(d["amount"]) or d["amount_raw"], "file")],
        [T("d.lost_money"), yes_no(d["lost_money"])], [T("d.lost_crypto"), yes_no(d["lost_crypto"])],
        [T("d.reported_by"), or_na(d["reported_by"], "file")], [UI("ci.facts.mobile"), or_na(d["complainant_mobile_mask"], "file")],
        [UI("ci.facts.status"), or_na(d["ncrp_status"], "file")], [T("d.lang"), or_na(d["narrative_lang"], "file")],
        [UI("ci.facts.first"), ist(d["first_seen"])]])]
    out += _story(c) + _reading(c)
    out += [heading(T("ver.title")), table(
        [T("h.version"), T("h.file"), T("h.received")], [3.5, 8, 5.5],
        [[T("ver.this", n=str(n)) if r["revision_id"] == c.rev else str(n), or_na(r["file_name"], "not_recorded"), ist(r["saved_at"])]
         for n, r in enumerate(d["revisions"], 1)])]
    c.events += [("complaint_revision", str(r["revision_id"])) for r in d["revisions"]]
    c.events += [("batch", str(r["batch_id"])) for r in d["revisions"] if r["batch_id"]]
    return out + _suspects(c)


def _story(c: Case) -> list[dict]:
    enc, redactions, cleared = c.conn.execute("SELECT narrative_enc, narrative_redactions, narrative_cleared_at FROM app.complaint_revision "
                                              "WHERE id = %s", (c.rev,)).fetchone()
    head = heading(T("text.title"))
    if not c.text_ok:
        return [head, para(na("option" if c.officer else "auditor"))]
    if enc is None:
        return [head, para(na("cleared" if cleared else "no_text"))]
    replaced = [f"{k} ({n})" for k, n in sorted((redactions or {}).items()) if isinstance(n, int) and n]
    return [head, para(T("text.note"), "note"), para(c.free(pii.decrypt_narrative(c.settings, enc), "no_text", MAX_STORY), "quote"),
            para(T("text.replaced", what=replaced or T("none")), "note")]


def _reading(c: Case) -> list[dict]:
    head = heading(T("read.title"))
    if not c.text_ok:
        return [head, para(na("option" if c.officer else "auditor"))]
    r = reading.view(c.conn, c.settings, c.rev)["reading"]
    if r is None:
        return [head, para(na("no_reading"))]
    c.models[f"{r['model']} ({r['prompt_version']})"] = None
    if r["abstained"]:
        return [head, para(T("read.none"))]
    types = [both(f"{f['label']} ({pct(f['confidence'])})", f"{f['label_ta']} ({pct(f['confidence'])})") for f in r["fraud_types"] or []]
    return [head, para(T("ai.state", state=T("flag.pending")), "ai"), kv([
        [T("read.summary"), c.free(r["summary"], "no_reason")],
        [T("read.points"), or_na([f"“{c.free(p['words'])}”" for p in r["points"] or []], "no_reason")],
        [T("read.fraud"), or_na(types, "no_reason")]])]


def _suspects(c: Case) -> list[dict]:
    head = heading(UI("ci.sus.title"))
    if not c.officer:
        return [head, para(na("auditor")), para(T("sus.pii"), "note")]
    s = complaint.suspect_details(c.conn, c.rev)
    given = [[UI(f"ci.sus.f.{f['field']}"), c.free(f["value"])] for f in s["fields"] if f["value"]]
    out = [head, para(UI("ci.sus.warning"), "note")]
    if given:
        out.append(kv(given))
    for group in ("suspects", "platforms", "payments", "crypto"):
        for item in s[group]:
            rows = [[UI(f"ci.sus.k.{k}"), c.free(v)] for k, v in item.items() if v not in (None, "") and reporttext.has(f"ui.ci.sus.k.{k}")]
            if rows:
                out += [heading(UI(f"ci.sus.{group}"), 3), kv(rows)]
    return out if len(out) > 2 else [head, para(T("sus.none"))]


# ------------------------------------------------------------------ 2 Scam details found

def found(c: Case) -> list[dict]:
    c.idents = complaint.identifiers(c.conn, c.rev)
    if not c.idents:
        return [para(T("ind.none"))]
    ids = [i["indicator_id"] for i in c.idents]
    c.events += [("indicator", str(i)) for i in sorted(set(ids))]
    first = dict(c.conn.execute("SELECT id, first_seen_at FROM app.indicator WHERE id = ANY(%s)", (ids,)).fetchall())
    conf = dict(c.conn.execute("SELECT id, role_confidence FROM app.sighting WHERE id = ANY(%s)", ([i["sighting_id"] for i in c.idents],)).fetchall())
    tags = {i: c.conn.execute("SELECT app.status_tags(%s)::text[]", (i,)).fetchone()[0] for i in set(ids)}
    rows = []
    for i in c.idents:
        where = T("ind.src.narrative") if i["source_field"] == "narrative" else \
            UI(f"ci.sus.f.{i['source_field']}") if reporttext.has(f"ui.ci.sus.f.{i['source_field']}") else T("ind.src.field")
        rv = i["review"]
        role = [UI(f"role_of.{rv['role']}" if rv and rv["role"] else f"role_of.{i['role']}"), style("muted", T(f"ind.by.{i['role_source']}"))]
        if rv:
            role.append(T(f"ind.review.{rv['action']}", by=str(rv["by"] or "-")) if reporttext.has(f"ind.review.{rv['action']}") else str(rv["action"]))
        status = [UI(f"status_label.{i['status']}")] + [style("muted", UI(f"status_label.{t}")) for t in tags[i["indicator_id"]] or [] if t != i["status"]]
        rows.append([[UI(f"indicator.{i['type']}"), c.web(i["value"]) if i["type"] in ("url", "domain", "payment_link", "social_profile_url") else
                      mono(c.free(i["value"]))], [where, style("muted", T(f"ind.how.{i['extractor']}") if reporttext.has(f"ind.how.{i['extractor']}") else i["extractor"]),
                             style("muted", [[T("h.confidence"), T("ind.conf", pct=pct(conf[i["sighting_id"]])) if conf.get(i["sighting_id"]) is not None
                                              else T("ind.rule")]])], role,
                     status + [T("ind.others", n=str(i["other_complaints"])) if i["other_complaints"] else T("ind.first")],
                     day_and_time(first[i["indicator_id"]])])
    out = [table([T("h.item"), T("h.how"), T("h.role"), T("h.status"), T("h.first")], [4.8, 3.5, 3.3, 3.2, 2.2], rows),
           heading(T("look.title"))]
    looks = c.conn.execute(
        "SELECT i.value_norm, m.matched_domain, m.method::text, m.score FROM app.lookalike_current m JOIN app.indicator i ON i.id = m.indicator_id "
        "WHERE m.indicator_id = ANY(%s) ORDER BY 1, m.score DESC, 2 LIMIT %s", (sorted(set(ids) | set(c.domains)), MAX_ROWS)).fetchall()
    out.append(table([T("h.website"), T("h.match"), T("h.method"), T("h.score")], [6, 5, 3.5, 2.5],
                     [[c.web(a), c.web(b), m.replace("_", " "), f"{s:.2f}"] for a, b, m, s in looks]) if looks else para(T("look.none")))
    return out


# ------------------------------------------------------------------ 3 Website check

def check(c: Case) -> list[dict]:
    if not c.sites:
        return [para(na("no_website"))]
    out = []
    for n, s in enumerate(c.sites, 1):
        out.append(heading(T("site.no", n=str(n), site=c.free(s["site"])), 2))
        out.append(kv([[T("site.shown"), c.web(s["value"])]]))
        for part in (_visit, _domain, _blacklist, _payment, _risk, _suggestion, _others):
            out += part(c, s)
    return out


def _visit(c: Case, s: dict) -> list[dict]:
    head, v = heading(T("v.title"), 3), s["visit"]
    if v is None:
        waits = c.conn.execute("SELECT 1 FROM app.capture_job WHERE indicator_id = ANY(%s) AND state IN ('queued', 'leased')", (s["ids"],)).fetchone()
        return [head, para(T("v.waiting") if waits else na("not_visited"))]
    started = _dt(v["started_at"])
    reached = v["outcome"] == "success"
    miss = "visit_unanswered" if reached else "no_page"
    asks = [T(f"el.{k}", n=str(v["elements"][k])) for k in ELEMENTS if (v["elements"] or {}).get(k)] if v["elements"] else None
    mode = c.conn.execute("SELECT mode FROM app.network_switch WHERE switched_at <= %s ORDER BY id DESC LIMIT 1", (started,)).fetchone()
    tls = v["tls"] or {}
    who = c.conn.execute("SELECT device, locale FROM cfg.persona WHERE name = %s", (v["persona"],)).fetchone()
    persona = f"{v['persona']} ({who[0]}, {who[1]})" if who else or_na(v["persona"], "not_recorded")
    for name, ver in sorted((v["tool_versions"] or {}).items()):
        if ver not in (None, "none"):                       # a skipped visit used no tool
            c.tools[f"{name} {ver}"] = None
    out = [head, kv([
        [UI("case.visit.asked"), c.web(v["input_url"])], [UI("case.visit.final"), c.web(v["final_url"], miss)],
        [UI("case.visit.outcome"), [style("good" if reached else "warn", UI(f"outcome.{v['outcome']}"))]
         + ([style("muted", T(f"sure.{v['outcome_confidence']}") if reporttext.has(f"sure.{v['outcome_confidence']}") else str(v["outcome_confidence"]))] if v["outcome_confidence"] else [])],
        [T("v.detail"), c.free(v["outcome_detail"])], [UI("case.visit.http"), str(v["http_status"]) if v["http_status"] else na(miss)],
        [T("v.start"), both_times(v["started_at"])], [T("v.end"), both_times(v["finished_at"])],
        [UI("case.visit.page_title"), c.free(v["page_title"], miss)], [T("v.persona"), persona],
        [T("v.mode"), mode[0] if mode else na("not_recorded")],
        [T("v.elements"), na(miss) if asks is None else asks or T("v.none_asked")],
        [T("v.third"), [c.web(h) for h in v["third_party_hosts"][:20]] if v["third_party_hosts"] else T("none") if reached else na(miss)],
        ["TLS", [f"{k.replace('_', ' ')}: {_flat(c, x)[0]}" for k, x in sorted(tls.items()) if x is not None and not isinstance(x, (dict, list))] or na(miss)],
        [UI("case.visit.blocked"), [f"{b['method']} {c.web(b['url'])['v']} ({str(b['reason']).replace('_', ' ')})" for b in v["blocked_requests"][:10]] or T("none")]])]
    if not reached:
        out.append(para(T("v.fail_normal"), "note"))
    if s["latest"]:
        out.append(para(T("v.newer", at=T("ist", at=ist(s["latest"]["finished_at"])), result=UI(f"outcome.{s['latest']['outcome']}")), "note"))
    if v["redirect_steps"]:
        out += [heading(UI("case.visit.hops"), 3), table([T("h.step"), T("h.address"), T("h.http"), "IP"], [1.3, 11, 1.6, 3.1], [
            [str(h["no"] + 1), c.web(h["url"]), str(h["status"]) if h["status"] else na("visit_unanswered"), or_na(h["ip"], "not_recorded")]
            for h in v["redirect_steps"][:MAX_ROWS]])]
    files = {k: a for k, a in c.conn.execute("SELECT kind::text, encode(sha256, 'hex') FROM app.capture_artifact WHERE capture_id = %s "
                                             "ORDER BY 1, 2", (v["capture_id"],)).fetchall()}
    where = c.free(s["site"])
    for kind, sha in files.items():
        name = UI(f"case.visit.kind.{kind}") if reporttext.has(f"ui.case.visit.kind.{kind}") else kind
        c.file(sha, {"en": f"{reporttext.words(name, 'en')} - {where}", "ta": f"{reporttext.words(name, 'ta')} - {where}"})
    if "screenshot" in files:  # also when the visit failed: an "access denied" page is evidence too
        sha = files["screenshot"]
        out += [heading(T("v.shot_h"), 3)] + c.picture(sha, c.files[sha]["names"][0], "shot", T("v.shot", sha=sha))
    if "visible_text" in files:
        out.append(heading(T("v.text"), 3))
        sha = files["visible_text"]
        if c.files[sha]["state"] != "ok":
            return out + [para(T("na", why=T("why.damaged")), "bad")]
        text = c.read(sha).decode("utf-8", "replace").strip()
        whole = text if c.full else defang(text)
        out.append(para(whole[:MAX_PAGE_TEXT], "quote") if whole else para(T("v.empty")))
        if len(whole) > MAX_PAGE_TEXT:
            out.append(para(T("v.cut", n=f"{MAX_PAGE_TEXT:,}", sha=sha), "note"))
    return out


def _flat(c: Case, v) -> list:
    """An answer from RDAP, WHOIS or DNS as readable lines."""
    if isinstance(v, dict):
        return [f"{k.replace('_', ' ')}: {', '.join(str(x) for x in _flat(c, x))}" for k, x in v.items() if x not in (None, "", [])]
    if isinstance(v, (list, tuple)):
        return [", ".join(str(y) for y in _flat(c, x)) for x in v[:12]] + ([f"… (+{len(v) - 12})"] if len(v) > 12 else [])
    if isinstance(v, bool):
        return ["yes" if v else "no"]
    text = str(v)
    if re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:?\d\d)", text):
        return [f"{ist(text)} IST"]
    if re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        return ["/".join(reversed(text.split("-")))]
    return [c.free(text)]


def _domain(c: Case, s: dict) -> list[dict]:
    head = heading(T("dom.title"), 3)
    if not s["domain"]:
        return [head, para(na("no_domain"))]
    p = enrich.profile_for(c.conn, s["domain"])
    if all(f["at"] is None and f["state"] == "unknown" for f in p["fields"]):
        lead = [para(na("not_looked_up"))]
    else:
        lead = []
    rows = []
    for f in p["fields"]:
        name = [f["field"], style("ta", UI(f"ps_field.{f['field']}"))]
        if f["state"] == "available":
            value = _flat(c, f["value"])
        elif f["state"] == "none":
            value = [T("none")] + ([style("muted", c.free(f["reason"]))] if f["reason"] else [])
        else:
            value = [unknown(str(f["reason"])) if f["reason"] else unknown("not_looked_up")]
        rows.append([name, value, str(f["source"]).upper() if f["source"] in ("rdap", "whois", "dns") else f["source"] or style("muted", T("short.none")),
                     ist(f["at"]) if f["at"] else style("muted", T("short.none"))])
    out = [head, *lead, table([T("h.item"), T("h.value"), T("h.source"), T("h.time")], [4.4, 7, 2.6, 3], rows)]
    for name, d in sorted(p["disagreements"].items()):
        out.append(para(T("dom.differ", what=f"{name.replace('_', ' ')}: {'; '.join(_flat(c, d))}"), "warn"))
    snap = c.conn.execute("SELECT encode(raw_rdap_sha256, 'hex'), encode(raw_whois_sha256, 'hex') FROM app.registration_snapshot WHERE domain_id = %s "
                          "ORDER BY id DESC LIMIT 1", (s["domain"],)).fetchone() or (None, None)
    for sha, key in zip(snap, ("f.raw_rdap", "f.raw_whois")):
        if sha:
            c.file(sha, both(f"{reporttext.words(T(key), 'en')} - {c.free(s['site'])}", f"{reporttext.words(T(key), 'ta')} - {c.free(s['site'])}"))
    return out + [para(T("dom.cdn"), "note")]


def _blacklist(c: Case, s: dict) -> list[dict]:
    head, v = heading(T("bl.title"), 3), s["intel"]
    if v is None:
        return [head, para(na("no_domain"))]
    state = v["state"]
    look = {"confirmed_blacklisted": "bad", "reported": "warn", "suspected": "warn", "not_found": "good"}.get(state, "muted")
    i = v["items"] or {}
    listed = (i.get("blacklist_time") or {}).get("listed_at")
    out = [head, kv([
        [T("h.result"), style(look, UI(f"blacklist.state.{state}"))],
        [T("bl.reason"), c.two(v["reason"]["en"], v["reason"]["ta"])] if v["reason"] else [T("bl.reason"), na("not_checked")],
        [T("bl.checked"), style("normal", ist(v["checked_at"], "not_checked"), volatile=True)],
        [UI("blacklist.domain"), c.web(i.get("blacklisted_domain"), "not_recorded") if i.get("blacklisted_domain") else T("none")],
        [UI("blacklist.time"), ist(listed, "no_source_time") if i.get("blacklisted_domain") else T("none")],
        [UI("blacklist.category"), c.free(i.get("category")) if i.get("category") else T("none")],
        [UI("blacklist.reliability"), str(i["reliability"]) if i.get("reliability") else T("none")],
        [UI("blacklist.complaints"), str(i.get("previous_complaints") or 0)], [UI("blacklist.actions"), str(i.get("previous_actions") or 0)],
        [UI("blacklist.related"), [c.free(str(r.get("domain") or r.get("value") or r)) if isinstance(r, dict) else c.free(str(r))
                                   for r in (i.get("related_blacklisted") or [])[:20]] or T("none")]])]
    if v["sources"]:
        out.append(table([T("h.source"), T("h.result"), T("h.reliability"), T("h.time")], [5.2, 4.2, 3.2, 4.4], [
            [x["name"], unknown(UI("blacklist.src_old")) if not x["current"] else
             style("bad", UI("blacklist.src_listed")) if x["listed"] else UI("blacklist.src_clear"),
             str(x["reliability"]), ist(x["refreshed_at"])] for x in v["sources"]]))
    else:
        out.append(para(T("bl.none")))
    return out + [para(both(v["note"], reporttext.words(T("m.indicator"), "ta")), "note")]


def _pointer(c: Case, items) -> list[str]:
    """Where a rule's proof is: short names of what it saw, and the first 12 characters of the file's SHA-256."""
    out = []
    for e in (items or [])[:4]:
        if not isinstance(e, dict):
            out.append(c.free(str(e), n=120))
            continue
        bits = [str(e[k]) for k in ("value", "matched_domain", "ip", "source", "extractor") if e.get(k) not in (None, "", [])]
        if e.get("sets"):
            bits += [" / ".join(", ".join(map(str, x[:3])) for x in e["sets"][:2])]
        if e.get("evidence_sha256"):
            bits.append(f"SHA-256 {str(e['evidence_sha256'])[:12]}…")
        if not bits:
            bits = [f"{k}: {v}" for k, v in e.items() if isinstance(v, (str, int, float)) and not isinstance(v, bool)][:3]
        if bits:
            out.append(c.free(", ".join(bits), n=220))
    return list(dict.fromkeys(out)) + ([f"+{len(items) - 4}"] if len(items or []) > 4 else [])


def _flags(c: Case, flags: list[dict]) -> dict:
    rows = []
    for f in flags:
        if not f["applicable"]:
            result = style("muted", T("flag.na"))
        else:
            result = {True: style("bad", T("flag.yes")), False: T("flag.no"), None: style("unknown", T("flag.unknown"))}[f["result"]]
        proof = _pointer(c, f["evidence"])
        h = f["human"]
        human = style("muted", T("flag.pending")) if not h else [T(f"flag.{h['state']}", by=str(h["by"]))] + ([] if h["current"] else [T("flag.old")])
        rows.append([both(f"{f['rule_code']} {f['title_en']}", f"{f['rule_code']} {f['title_ta']}"), str(f["weight"]), result,
                     [c.two(f["reason_en"], f["reason_ta"])] + ([style("muted", T("flag.evidence", what="; ".join(proof)))] if proof else []), human])
    return table([T("h.rule"), T("h.weight"), T("h.result"), T("h.reason"), T("h.human")], {"en": [4.0, 1.7, 2.2, 6.4, 2.7],
                                                                                                "ta": [3.5, 1.3, 3.6, 4.6, 4.0]}, rows, id="flags")


def _payment(c: Case, s: dict) -> list[dict]:
    head = heading(T("pay.title"), 3)
    v = payreport.view(c.conn, s["main"]["website_id"])
    word = lambda x: UI(f"payment.value.{x}") if reporttext.has(f"ui.payment.value.{x}") else c.free(str(x))  # noqa: E731
    pay_flags = [f for f in (s["score"] or {}).get("flags", []) if f["family"] == "payment"]
    out = [head]
    if not v["analysed"]:
        out.append(para(unknown("not_analysed")))
    else:
        out.append(kv([[UI(f"payment.p.{p['code']}"), [word(p["value"])] + [style("muted", word(d)) for d in p["detail"][:8] if d != p["value"]]]
                       for p in v["parameters"]]))
        out.append(para(T("pay.passive"), "note"))
        out.append(heading(T("pay.seen"), 3))
        if v["findings"]:
            out.append(table([T("h.type"), T("h.what"), T("h.how"), T("h.file")], [2.6, 7.4, 3, 4], [[
                both(f["mode_label"]["en"], f["mode_label"]["ta"]),
                [x for x in (mono(c.free(f["value"])) if f["value"] else None,
                             [T("pay.to"), f["beneficiary"]] if f["beneficiary"] else None,
                             [T("pay.gateway"), c.free(f["gateway_name"] or f["gateway_domain"])] if f["gateway_name"] or f["gateway_domain"] else None) if x]
                or [style("muted", c.free(f["quote"], "no_reason", 160))],
                [UI(f"payment.by.{f['extractor']}") if reporttext.has(f"ui.payment.by.{f['extractor']}") else f["extractor"]]
                + ([pct(f["confidence"])] if f["confidence"] is not None else []),
                mono(f"SHA-256 {f['evidence_sha256'][:16]}…")] for f in v["findings"][:MAX_ROWS]]))
        else:
            out.append(para(T("pay.none")))
        done = set()
        for f in v["findings"]:
            if not f["qr_fields"] or f["evidence_sha256"] in done:
                continue
            done.add(f["evidence_sha256"])
            q = f["qr_fields"]
            out += [heading(T("pay.qr"), 3), kv([
                [T(f"qr.{k}") if reporttext.has(f"qr.{k}") else T("qr.other", k=str(k)),
                 rupees(x) if k == "am" and re.fullmatch(r"\d+(\.\d+)?", str(x)) else c.free(str(x))] for k, x in q.items() if x not in (None, "")])]
            out += c.picture(f["evidence_sha256"], T("f.qr"), "qr", T("pay.qrimg", sha=f["evidence_sha256"]))
        if v["links"]:
            out += [heading(T("pay.links"), 3), table([T("h.address"), T("h.result")], [10, 7], [
                [c.web(x["url"]), T("pay.led", host=c.free(x["landed_host"])) if x["landed_host"] else T("pay.led_unknown")] for x in v["links"][:MAX_ROWS]])]
    out.append(heading(T("pay.flags"), 3))
    return out + ([_flags(c, pay_flags)] if pay_flags else [para(unknown("not_scored"))])


def _risk(c: Case, s: dict) -> list[dict]:
    head, r = heading(T("risk.title"), 3), s["score"]
    if r is None:
        return [head, para(unknown("not_scored"))]
    c.tools[r["scorer_version"]] = None
    out = [head, kv([
        [T("risk.level"), level(r["level"])], [T("risk.pct"), r["pct_label"] or unknown("not_scored")],
        [T("risk.coverage"), f"{r['coverage_pct']}%"], [T("risk.count"), str(r["red_flags"])],
        [T("risk.criteria"), f"{r['applicable_criteria']} / {r['evaluated_criteria']}"], [T("risk.score"), or_na(r["weighted_score"], "not_scored")],
        [T("pay.risk"), f"{r['payment_risk_pct']}%" if r["payment_risk_pct"] is not None else unknown("not_analysed")],
        [T("risk.at"), both_times(r["computed_at"])],
        [T("risk.config"), [T("risk.config_v", v=str(r["config"]["version"]), sha=r["config"]["sha256"]), PLACEHOLDER]],
        [T("m.scorer"), r["scorer_version"]]])]
    if r["hard_rule_code"]:
        out.append(para(T("risk.hard", code=r["hard_rule_code"]), "note"))
    rows = []
    for fam in riskprofile.view(c.conn, s["main"]["website_id"])["families"]:
        rows.append([both(f"{fam['name']} ({fam['found']} / {len(fam['parameters'])})", f"{fam['name_ta']} ({fam['found']} / {len(fam['parameters'])})")])
        for p in fam["parameters"]:
            look = {"found": "bad", "unknown": "unknown"}.get(p["state"], "normal")
            rows.append([both(p["name"], p["name_ta"]), style(look, UI(f"profile.state.{p['state']}")), ", ".join(p["rules"])])
    out += [heading(T("risk.families"), 3), table([T("h.item"), T("h.result"), T("h.rule")], [10.5, 4, 2.5], rows, id="families"),
            heading(T("risk.rules"), 3), para(T("risk.pay_above"), "note"), _flags(c, [f for f in r["flags"] if f["family"] != "payment"])]
    return out


def _human(c: Case, r: dict) -> dict:
    return UI(f"case.state.{r['review']['state']}")


def _suggestion(c: Case, s: dict) -> list[dict]:
    head = heading(T("cls.title"), 3)
    p = s["ai"]
    if p is None:
        return [head, para(na("no_ai"))]
    c.models[f"{p['model']} ({p['prompt_version']})"] = None
    name = lambda xs: [both(f"{x['label']}: {pct(x['confidence'])}", f"{x['label_ta']}: {pct(x['confidence'])}") for x in xs[:3]]  # noqa: E731
    out = [head, para(T("ai.state", state=_human(c, s["main"])), "ai")]
    if p["abstained"]:
        why = f"ai.why.{p['why_abstained']}"
        out.append(para(T("cls.abstained", why=UI(why) if reporttext.has(f"ui.{why}") else T("why.no_reason"))))
    out.append(kv([[T("cls.types"), name(p["website_types"]) or na("no_reason")], [T("cls.frauds"), name(p["fraud_types"]) or na("no_reason")],
                   [T("h.time"), ist(p["created_at"])], [T("cls.model"), f"{p['model']}, {p['prompt_version']}"]]))
    shown = [r for r in p["reasons"] if r.get("source") != "complaint" or c.text_ok]
    if shown:
        out += [heading(T("cls.reasons"), 3), kv([[UI(f"ai.from.{r['source']}") if reporttext.has(f"ui.ai.from.{r['source']}") else str(r["source"]),
                                                   f"“{c.free(r['words'])}”"] for r in shown[:20]])]
    if len(shown) < len(p["reasons"]):
        out.append(para(T("cls.hidden", n=str(len(p["reasons"]) - len(shown))), "note"))
    if p["signals"]:
        out += [heading(T("cls.signals"), 3), table([T("h.signal"), T("h.status"), T("h.used"), T("h.what")], {"en": [5.2, 2.6, 1.8, 7.4], "ta": [4.8, 3.4, 3.4, 5.4]}, [
            [both(x["name"], reporttext.words(UI(f"ai.signal.{x['code']}"), "ta") if reporttext.has(f"ui.ai.signal.{x['code']}") else x["name"]),
             T("cls.given" if x["state"] == "given" else "cls.not_given"), T("yes" if x["used"] else "no"),
             c.free("; ".join(map(str, x.get("facts") or [])) or x.get("why") or reporttext.words(T("cls.given"), "en"), n=400)
             if x.get("facts") or x.get("why") else T("cls.given" if x["state"] == "given" else "cls.not_given")] for x in p["signals"]])]
    return out + [para(T("cls.fraud_list"), "note")]


def _others(c: Case, s: dict) -> list[dict]:
    rest = [r for r in s["records"] if r["id"] != s["record_id"]]
    if not rest:
        return []
    rows = []
    for r in rest:
        run = score.latest(c.conn, r["website_id"])
        hit = [f["rule_code"] for f in (run or {}).get("flags", []) if f["result"]]
        rows.append([c.web(r["value"]), [level(run["level"]), f"{run['pct_label']}"] if run and run["pct_label"] else [level(run and run["level"])],
                     ", ".join(hit) or T("none") if run else na("not_scored"), _human(c, r)])
    return [heading(T("other.title"), 3), para(T("other.note"), "note"),
            table([T("h.address"), T("h.risk"), T("h.flags"), T("h.human")], [6, 3, 4.5, 3.5], rows)]


# ------------------------------------------------------------------ 4 Officer's decision

def decide(c: Case) -> list[dict]:
    if not c.sites:
        return [para(na("no_website"))]
    out = []
    for s in c.sites:
        for r in s["records"]:
            v, a = r["review"], r["review"]["approval"]
            appr = [T("dec.approved" if a["state"] == "approved" else "dec.returned"), f"{a['by']}, {ist(a['at'])}"] if a.get("by") else \
                T("dec.pending") if a["state"] == "pending" and v["decisions"] else T("dec.nothing")
            kind, fraud = v["website_type"], v["fraud_type"]
            facts = kv([
                [T("dec.state"), _human(c, r)],
                [T("dec.type"), both(kind["label_ps"], kind["label_ta"]) if kind else na("no_reason") if v["decisions"] else T("dec.none")],
                [T("dec.fraud"), [both(fraud["label"], fraud["label_ta"]), PLACEHOLDER] if fraud else T("none")],
                [T("dec.approval"), appr],
                [T("h.action"), [UI_ACTION(r["out"]), both(c.free(r["out"]["action"]["reason"]), c.free(r["out"]["action"]["reason_ta"]))]]])
            out += [heading(T("dec.record", id=str(r["id"]), site=c.free(r["value"])), 2), facts]
            steps = [(d["at"], d["by"], d["by_role"], [UI(f"case.action.{d['action']}"), *(
                [T("dec.files", n=str(len(d["evidence"])))] if d["evidence"] else [])], c.free(d["remarks"], "no_remark")) for d in v["decisions"]]
            steps += [(x["at"], x["by"], "reviewer", T("dec.approved" if x["decision"] == "approved" else "dec.returned"),
                       c.free(x["remark"], "no_remark")) for x in v["approvals"]]
            for d in v["decisions"]:
                for sha in d["evidence"]:
                    c.file(sha, T("f.officer"))
            if steps:
                out.append(table([T("h.time"), T("h.who"), T("h.what"), T("h.remarks")], [4.7, 3.1, 4.2, 5.0], [
                    [both_times(at), [str(by), style("muted", str(role))], what, remark] for at, by, role, what, remark in sorted(steps, key=lambda x: str(x[0]))]))
            marks = c.conn.execute(
                "SELECT f.rule_code, ru.title_en, ru.title_ta, fc.state::text, u.username, fc.at, fc.remark FROM app.flag_confirmation fc JOIN "
                "app.flag_result f ON f.id = fc.flag_result_id JOIN app.score_run sr ON sr.id = f.score_run_id JOIN cfg.rule ru ON ru.config_id = "
                "sr.config_id AND ru.rule_code = f.rule_code JOIN app.app_user u ON u.id = fc.confirmed_by WHERE sr.indicator_id = %s ORDER BY fc.id",
                (r["website_id"],)).fetchall()
            if not marks:
                facts["rows"].append([T("dec.flags"), T("dec.no_flags")])
                continue
            out.append(heading(T("dec.flags"), 3))
            out.append(table([T("h.rule"), T("h.result"), T("h.time"), T("h.remarks")], [5.4, 4, 3.6, 4], [
                [both(f"{m[0]} {m[1]}", f"{m[0]} {m[2]}"), T(f"flag.{m[3]}", by=m[4]), ist(m[5]), c.free(m[6], "no_remark")] for m in marks]))
    return out


ACTION_TA = {"Monitor": "கண்காணிக்கவும்", "Verify": "சரிபார்க்கவும்", "Block": "தடுக்கவும்", "Notice": "அறிவிப்பு", "Other": "பிற"}


def UI_ACTION(out: dict) -> dict:
    v = out["action"]["value"]
    return style("strong", both(v, f"{ACTION_TA.get(v, v)} ({v})"))


# ------------------------------------------------------------------ 5, 6, 7

def linked(c: Case) -> list[dict]:
    ids = [i for (i,) in c.conn.execute("SELECT DISTINCT campaign_id FROM app.campaign_member WHERE indicator_id = ANY(%s) AND removed_at IS NULL "
                                        "ORDER BY 1", (c.domains,)).fetchall()] if c.domains else []
    c.codes, out = [], []
    for i in ids:
        g = campaign.detail(c.conn, i)
        if g is None:
            continue
        c.codes.append(g["code"])
        c.events.append(("campaign", str(i)))
        out += [heading(g["code"]), kv([
            [T("h.status"), UI(f"campaigns.status.{g['status']}")],
            [T("h.what"), T("camp.size", w=str(g["websites"]), c=str(g["complaints"]), amount=rupees(g["reported_amount"] or 0))],
            [T("camp.members"), [c.web(m["name"]) for m in g["members"][:MAX_ROWS]]],
            [T("camp.back"), [f"{c.free(str(x.get('website') or x.get('name') or x))}" if isinstance(x, dict) else str(x) for x in g["leads"]] or T("camp.back_none")]])]
        inside = {m["id"] for m in g["members"]}
        links = sorted((x for x in g["links"] if x["a"]["id"] in inside or x["b"]["id"] in inside), key=lambda x: x["strength"] != "strong")
        if links:
            out += [heading(T("camp.links"), 3), table([T("h.website"), T("h.link"), T("h.strength"), T("h.item")], {"en": [5.2, 4.6, 2, 5.2], "ta": [5.2, 4.4, 3.0, 4.4]}, [
                [[c.web(x["a"]["name"]), c.web(x["b"]["name"])], both(x["label_en"], x["label_ta"]),
                 style("strong", T("camp.strong")) if x["strength"] == "strong" else T("camp.weak"),
                 c.free((x["a"].get("proof") or {}).get("value"), "not_recorded", 200)] for x in links[:MAX_ROWS]])]
            if len(links) > MAX_ROWS:
                out.append(para(T("more", n=str(len(links) - MAX_ROWS)), "note"))
    return out + [para(T("camp.note"), "note")] if out else [para(T("camp.none"))]


def _seen(c: Case, v):
    """What a watched value was: "upi_vpa:x@y" gets the screen's word for its kind, a file's hash its first characters."""
    if v in (None, "", [], {}):
        return T("none")
    out = []
    for x in _flat(c, v):
        kind, _, rest = x.partition(":")
        if re.fullmatch(r"[0-9a-f]{64}", x):
            out.append(f"SHA-256 {x[:16]}…")
        elif rest and reporttext.has(f"ui.indicator.{kind}"):
            out.append([UI(f"indicator.{kind}"), rest])
        else:
            out.append(x)
    return out


def watch(c: Case) -> list[dict]:
    out = []
    for t in monitor.targets(c.conn):
        if t["website_id"] not in c.domains:
            continue
        c.events.append(("monitor_target", str(t["id"])))
        c.events += [("monitor_run", str(i)) for (i,) in c.conn.execute("SELECT id FROM app.monitor_run WHERE target_id = %s", (t["id"],)).fetchall()]
        out += [heading(c.web(t["website"])["v"]), kv([
            [T("h.status"), T("watch.on" if t["active"] else "watch.off")], [T("watch.how"), UI(f"monitoring.tier.{t['tier']}")],
            [T("watch.last"), ist(t["last_run_at"]) if t["last_run_at"] else T("watch.never")]]), heading(T("watch.changes"), 3)]
        seen = monitor.alerts(c.conn, target=t["id"], n=MAX_ROWS)
        if not seen:
            out.append(para(T("watch.no_change")))
            continue
        c.events += [("alert", str(a["id"])) for a in seen]
        out += [table([T("h.time"), T("h.change"), T("h.level"), T("h.before"), T("h.after"), T("h.status")], {"en": [2.4, 3.0, 1.6, 3.6, 4.0, 2.4], "ta": [2.4, 3.0, 1.8, 3.5, 3.9, 2.4]}, [
            [ist(a["detected_at"]), both(a["name_en"], a["name_ta"]), UI(f"monitoring.level.{a['severity']}"), _seen(c, a["before"]), _seen(c, a["after"]),
             T("watch.seen", by=str(a["acknowledged_by"])) if a["acknowledged_by"] else T("watch.new")] for a in seen]), para(T("watch.levels"), "note")]
    return out or [para(T("watch.none"))]


def notices(c: Case) -> list[dict]:
    out = [heading(T("ntc.title"))]
    ids = [i for (i,) in c.conn.execute("SELECT DISTINCT notice_id FROM app.notice_item WHERE record_id = ANY(%s) ORDER BY 1", (c.records,)).fetchall()]
    rows = []
    for i in ids:
        v = notice.view(c.conn, c.settings, i)
        c.events.append(("notice", str(i)))
        a = v["approval"]
        rows.append([v["ref_no"], style("bad", T("ntc.draft")), [T(f"ntc.{v['state']}")] + ([f"{a['by']}, {ist(a['at'])}"] if a else []),
                     [str(v["created_by"]), ist(v["created_at"])]])
    out += [table([T("h.notice"), T("h.status"), T("h.step"), T("h.when")], {"en": [5, 3.8, 4, 4.2], "ta": [4.4, 4.6, 4, 4]}, rows), para(T("ntc.note"), "note")] if rows else [para(T("ntc.none"))]
    out.append(heading(T("ev.title")))
    bundles = [b for (b,) in c.conn.execute("SELECT id FROM app.evidence_bundle WHERE record_id = ANY(%s) ORDER BY id", (c.records,)).fetchall()]
    for b in bundles:
        c.events.append(("evidence_bundle", str(b)))
        rec, made, who, sha = c.conn.execute(
            "SELECT b.record_id, b.created_at, u.username, encode(b.manifest_sha256, 'hex') FROM app.evidence_bundle b JOIN app.app_user u ON "
            "u.id = b.created_by WHERE b.id = %s", (b,)).fetchone()
        got = evidence.verify_stored(c.conn, c.settings, b)
        for path, f in c.conn.execute("SELECT path_in_bundle, encode(sha256, 'hex') FROM app.bundle_file WHERE bundle_id = %s ORDER BY 1", (b,)).fetchall():
            c.file(f, T("f.bundle", id=str(b), path=path))
        c.file(sha, T("f.bundle", id=str(b), path="manifest.json"))
        bad = "; ".join(f"{p['file']} {p['problem']}" for p in got["problems"][:5])
        out += [heading(T("ev.no", id=str(b)), 3), kv([
            [T("h.website"), c.web(next(r["value"] for s in c.sites for r in s["records"] if r["id"] == rec))],
            [T("h.when"), [T("ist", at=ist(made)), str(who)]], [T("ev.manifest"), mono(sha)], [T("ev.files"), str(got["files_checked"])],
            [T("ev.verify"), style("good", T("ev.ok")) if got["valid"] else style("bad", T("ev.bad", what=bad))]])]
    if not bundles:
        out.append(para(T("ev.none")))
    return out + [heading(T("s63")), para([T("s63.v"), PLACEHOLDER] if bundles else na_text("s63.none"))]


def na_text(key: str) -> dict:
    return style("muted", T("na", why=T(key)))


def sign(c: Case) -> list[dict]:
    return [para(T("sign.note"), "note"), {"k": "sign", "text": T("sign.officer"), "rows": [[T(f"sign.{x}")] for x in ("name", "rank", "sign", "date")]}]


# ------------------------------------------------------------------ annexes

WEB_FIELDS = ("URL", "Final URL", "Domain")


def record(c: Case) -> list[dict]:
    if not c.records:
        return [para(na("no_website"))]
    out = [para(T("a.record"), "note")]
    for s in c.sites:
        for r in s["records"]:
            rows = []
            for n, name in enumerate(output.FIELDS, 1):
                v = r["out"]["fields"][name]
                cell = c.web(v) if name in WEB_FIELDS and v and " " not in v and "." in v else c.free(v, "not_recorded", 1500)
                rows.append([str(n), name, style("normal", cell, volatile=True) if name == "Domain Age" else cell])
            out += [heading(T("dec.record", id=str(r["id"]), site=c.free(r["value"])), 2),
                    table([T("h.no"), T("h.item"), T("h.value")], [1.2, 5.2, 10.6], rows, id="record"),
                    para([[T("a.why"), both(c.free(r["out"]["action"]["reason"]), c.free(r["out"]["action"]["reason_ta"]))]], "note")]
    return out


def files(c: Case) -> list[dict]:
    if not c.files:
        return [para(T("b.none"))]
    out = {"ok": style("good", T("b.ok")), "failed": style("bad", T("b.failed")), "missing": style("bad", T("b.missing"))}
    rows = [[str(n), f["names"][:6] + ([T("more", n=str(len(f["names"]) - 6))] if len(f["names"]) > 6 else []),
             [mono(sha), style("muted", T("b.size", n=f"{f['size']:,}"))], style("normal", out[f["state"]], volatile=True) if f["state"] == "ok" else out[f["state"]]]
            for n, (sha, f) in enumerate(c.files.items(), 1)]
    return [para(T("b.note"), "note"), table([T("h.no"), T("h.file"), "SHA-256", T("h.check")], [1.2, 5.4, 7, 3.4], rows)]


def audit_log(c: Case) -> list[dict]:
    kinds: dict[str, list[str]] = {}
    for kind, i in dict.fromkeys(c.events):
        kinds.setdefault(kind, []).append(i)
    reports = [str(i) for (i,) in c.conn.execute("SELECT id FROM app.report WHERE complaint_id = %s", (c.d["complaint_id"],)).fetchall()]
    if reports:
        kinds["report"] = reports
    where = " OR ".join(["(e.entity_type = %s AND e.entity_id = ANY(%s))"] * len(kinds))
    args = [x for k, v in kinds.items() for x in (k, v)]
    total = c.conn.execute(f"SELECT count(*) FROM audit.event e WHERE {where}", args).fetchone()[0]
    rows = c.conn.execute(f"SELECT e.seq, e.occurred_at, u.username, e.action, e.entity_type, e.entity_id FROM audit.event e LEFT JOIN "
                          f"app.app_user u ON u.id = e.actor_id WHERE {where} ORDER BY e.seq DESC LIMIT {MAX_EVENTS}", args).fetchall()[::-1]
    out = [para(T("c.note", n=str(len(rows))), "note")]
    if total > len(rows):
        out.append(para(T("c.cut", n=str(MAX_EVENTS), of=str(total)), "note"))
    return out + [table([T("h.no"), T("h.time"), T("h.who"), T("h.what"), T("h.item")], [1.3, 4.5, 3.0, 5.0, 3.2], [
        [str(seq), T("ist", at=ist(at)), who or T("c.system"), action, f"{kind.replace('_', ' ')} {i if len(i) < 20 else i[:8]}"] for seq, at, who, action, kind, i in rows])]


def method(c: Case) -> list[dict]:
    v = lambda x: T("yes" if x else "no")  # noqa: E731
    return [para(T(f"m.{k}")) for k in ("unknown", "score", "weights", "ai", "indicator", "sources")] + [
        heading(T("m.versions")), kv([
            [T("m.software"), evidence.SOFTWARE], [T("m.models"), list(c.models) or na_text("m.no_models")],
            [T("m.capture"), list(c.tools) or na("not_visited")],
            [T("m.options"), [T("opt.text", v=v(c.text_ok)), T("opt.shots", v=v(c.pictures)), T("opt.links", v=v(c.full))]]]), para(T("fingerprint.note"), "note")]


# ------------------------------------------------------------------ the first page

def front(c: Case, most: int = MAX_FRONT_SITES) -> list[dict]:
    d = c.d
    ids = [r["revision_id"] for r in d["revisions"]]
    out = [heading(T("front.facts")), kv([
        [T("complaint_id"), [style("strong", d["ack_no"]), T("version", n=str(ids.index(c.rev) + 1), of=str(len(ids)))]
         + ([style("warn", T("older"))] if c.rev != ids[-1] else [])],
        [UI("ci.facts.category"), or_na(" / ".join(x for x in (d["category"], d["sub_category"]) if x), "file")],
        [UI("ci.facts.amount"), style("strong", or_na(rupees(d["amount"]) or d["amount_raw"], "file"))],
        [UI("ci.facts.place"), or_na(d["police_station"], "file")], [UI("ci.facts.status"), or_na(d["ncrp_status"], "file")],
        [T("front.highest"), level(max((s["level"] for s in c.sites if s["level"] in RANK), key=RANK.get, default=None)) if c.sites else na("no_website")]], pairs=True),
        heading(T("front.short"))]
    out += [para(x, "bullet") for x in _sentences(c)]
    if c.sites:
        rows = []
        for s in c.sites[:most]:
            r = s["main"]
            run, state, p = s["score"], r["review"]["state"], s["ai"]
            decided = state in ("confirmed", "modified")
            if decided:
                w, f = r["review"]["website_type"], r["review"]["fraud_type"]
                kinds = [both(w["label_ps"], w["label_ta"]) if w else T("none"), both(f["label"], f["label_ta"]) if f else T("none"),
                         style("muted", T("confirmed"))]
                if state == "modified":
                    kinds.append(style("muted", _human(c, r)))
            elif p is None:
                kinds = [na("no_ai"), style("muted", _human(c, r))]
            elif p["abstained"]:
                kinds = [T("ai.undecided"), style("muted", _human(c, r))]
            else:
                kinds = [both(x["label"], x["label_ta"]) for x in (p["website_types"][:1] + p["fraud_types"][:1])] + [style("muted", [[T("ai.recommended"), _human(c, r)]])]
            rows.append([c.web(s["site"]), [level(run["level"] if run else None)] + ([run["pct_label"]] if run and run["pct_label"] else []),
                         f"{run['coverage_pct']}%" if run else style("muted", T("no_score")), kinds, UI_ACTION(r["out"])])
        out += [heading(T("front.sites")), table([T("h.website"), T("h.risk"), T("h.coverage"), T("h.kind"), T("h.action_front")],
                                                 {"en": [3.5, 2.5, 2.2, 5.9, 2.9], "ta": [3.5, 2.2, 2.7, 5.5, 3.1]}, rows)]
        if len(c.sites) > most:
            out.append(para(T("front.many", n=str(len(c.sites) - most)), "note"))
    return out


def _sentences(c: Case) -> list:
    """Fixed sentences filled with counts. No model writes any of this."""
    if not c.sites:
        out = [T("say.no_site")]
    else:
        got = [(s["visit"] or {}).get("outcome") for s in c.sites]
        skipped = [o for o in got if o is None or o in NOT_TRIED]
        bad = [o for o in got if o != "success" and o not in skipped]
        why = lambda codes: T("say.why", list=[UI(f"outcome.{o}") for o in codes]) if codes else ""  # noqa: E731
        out = [T("say.sites", found=str(len(got)), ok=str(got.count("success")), bad=str(len(bad)), none=str(len(skipped)),
                 why=why(list(dict.fromkeys(bad))), why_none=why([o for o in dict.fromkeys(skipped) if o]))]
        for s in [s for s in c.sites if s["score"]][:1]:
            r = s["score"]
            out.append(T("say.flags", n=str(r["red_flags"]), site=c.free(s["site"]), done=str(r["evaluated_criteria"])))
            if left := r["applicable_criteria"] - r["evaluated_criteria"]:
                out.append(T("say.unknown", n=str(left), site=c.free(s["site"])))
        listed = sum(1 for s in c.sites if (s["intel"] or {}).get("state") == "confirmed_blacklisted")
        if listed:
            out.append(T("say.blacklist", n=str(listed)))
        done = [r for s in c.sites for r in s["records"]]
        out.append(T("say.decided", n=str(sum(1 for r in done if r["review"]["state"] not in classifyflow.UNDECIDED)), of=str(len(done))))
    shared = len({i["indicator_id"] for i in c.idents if i["other_complaints"]})
    if shared:
        out.append(T("say.shared", n=str(shared)))
    if c.codes:
        out.append(T("say.campaign", codes=c.codes))
    return out


# ------------------------------------------------------------------ putting it together

SECTIONS = (("happened", "1", happened), ("found", "2", found), ("check", "3", check), ("decide", "4", decide), ("linked", "5", linked),
            ("watch", "6", watch), ("notices", "7", notices), ("sign", "8", sign), ("record", "A", record), ("files", "B", files),
            ("audit", "C", audit_log), ("method", "D", method))
MOVES = {"audit"}  # changes whenever anybody looks at the case, also when a report is made


def _no_gaps(node, path: str) -> None:
    if node is None:
        raise ValueError(f"empty value in the report at {path}")
    for k, v in node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ():
        _no_gaps(v, f"{path}.{k}")


def build_report_model(conn: psycopg.Connection, settings, revision_id: int, options: dict, *, officer: bool,
                       now: datetime | None = None) -> dict | None:
    """Everything one report prints. `officer` = the person is an Analyst or Reviewer. None = no such complaint."""
    c = Case(conn, settings, revision_id, options, officer, now or datetime.now(timezone.utc))
    if c.d is None:
        return None
    c.load()
    parts = [{"id": sid, "no": no, "title": T(f"s.{sid}"), "blocks": build(c), **({"volatile": True} if sid in MOVES else {})}
             for sid, no, build in SECTIONS]
    ids = [r["revision_id"] for r in c.d["revisions"]]
    failed = sorted(sha for sha, f in c.files.items() if f["state"] != "ok")
    model = {
        "schema": SCHEMA, "meta": {"ack": c.d["ack_no"], "revision_id": revision_id, "version": ids.index(revision_id) + 1, "versions": len(ids),
                                   "synthetic": bool(c.d["is_synthetic"]), "full_links": c.full},
        "integrity_failed": failed, "front": ([para(T("banner.integrity", n=str(len(failed))), "bad")] if failed else []) + front(c, MAX_FRONT_SITES - 1 if failed else MAX_FRONT_SITES)   # the red banner needs the room
        + [para(T("legend.full" if c.full else "legend.defanged"), "note")], "sections": parts}
    _no_gaps(model, "report")
    return model
