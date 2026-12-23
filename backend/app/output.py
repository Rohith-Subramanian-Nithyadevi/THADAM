"""The consolidated record of PS section C (F21, DECISIONS C39): 24 fields with the exact PS names and order, built on
read from what F05-F20 stored. Nothing is stored twice, and nothing is worked out by a model here.

Anything THADAM could not check is written as "Unknown" (master prompt section 4), although the PS lists only Yes / No for
some fields. The sheet "Extended" adds working columns; its names are PLACEHOLDER - NOT THE OFFICIAL SCHEMA.

"Action Recommended" comes from a fixed, ordered list: the first rule that fits wins (DECISIONS A13). It is advice; a
person decides, and THADAM never blocks or sends anything.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

import psycopg

from app import enrich, evidence, intel, notice, payflow, payreport, review, score, scoring
from app.config import Settings
from app.sheets import safe_cell

FIELDS = (  # PS section C, exact words and order
    "Complaint ID", "URL", "Final URL", "Domain", "Website Type", "Fraud Type", "Blacklist Status", "Blacklist Source",
    "Domain Age", "Hosting/IP", "Payment Mode", "Payment Gateway", "Anonymous Transfer", "Suspicious Payment Indicator",
    "Payment Red Flags", "Website Red Flags", "Red-Flag Percentage", "Risk Level", "AI Confidence", "Evidence Available",
    "Human Verification", "Reviewer Remarks", "Action Recommended", "Date/Time")
EXTENDED = ("Record", "Batch", "Action reason", "Review state", "Second person's approval", "Known before", "Other status tags",
            "Coverage", "Red flags", "Criteria checked", "Score time (UTC)", "Rule set", "Captured (UTC)", "Visit result",
            "Synthetic")
ACTIONS = ("Monitor", "Verify", "Block", "Notice", "Other")
UNKNOWN = "Unknown"
IST = timezone(timedelta(hours=5, minutes=30), "IST")
HUMAN = {"ai_proposed": "Pending", "under_review": "Pending", "needs_examination": "Pending", "confirmed": "Confirmed",
         "modified": "Confirmed", "rejected": "Rejected", "benign_false_positive": "Rejected"}  # DECISIONS A15
WALLS = {"login_required": "a sign-in page", "private_profile": "a private profile", "account_suspended": "a suspended account",
         "access_denied": "an access-denied page", "captcha_bot_protection": "a CAPTCHA", "geo_blocked": "a suspected country block"}
MIN_COVERAGE = scoring.MIN_COVERAGE
MAX_RECORDS = 2000


# ------------------------------------------------------------------ Action Recommended

def recommend(f: dict) -> tuple[str, int, str]:
    """(action, rule number, why). `f`: status, statuses, state, wall, coverage, level, abstained, listed, illegal_gateway,
    contact. The first rule that fits wins; every rule has a condition the ones before it do not cover."""
    if f["state"] in ("rejected", "benign_false_positive"):
        return "Other", 1, "An officer found no fraud category to act on."
    if f["status"] == "whitelisted_benign":
        return "Other", 1, "The website is on the allow list."
    if "previously_actioned" in f["statuses"]:
        return "Other", 1, "Action was already taken on this website: check whether it is still needed."
    if f["wall"]:
        return "Verify", 2, f"The visit met {f['wall']}: an officer must look at the website."
    if f["coverage"] is None or f["coverage"] < MIN_COVERAGE:
        return "Verify", 2, "Too little could be checked to recommend more." if f["coverage"] is not None else "Not scored yet."
    if f["abstained"] and f["state"] not in ("confirmed", "modified"):
        return "Verify", 2, "The AI could not name a type: an officer must decide."
    high = f["level"] in ("high", "critical")
    if high and (f["listed"] or f["illegal_gateway"]):
        return "Block", 3, f"{f['level'].title()} risk and " + ("on a blacklist." if f["listed"] else "an unauthorised payment gateway.")
    if high and f["state"] in ("confirmed", "modified") and f["contact"]:
        return "Notice", 4, f"{f['level'].title()} risk, decided by an officer, and an address for a notice is known."
    if high:
        return "Verify", 5, f"{f['level'].title()} risk: " + (
            "no address for a notice is known." if f["state"] in ("confirmed", "modified") else "an officer must decide first.")
    if f["level"] == "medium":
        return "Verify", 5, "Medium risk."
    if f["level"] == "low":
        return "Monitor", 6, "Low risk."
    return "Verify", 2, "Too little could be checked to give a risk level."


_TA = {
    "An officer found no fraud category to act on.": "நடவடிக்கை எடுக்க வேண்டிய மோசடி வகை இல்லை என ஒரு அதிகாரி கண்டறிந்தார்.",
    "The website is on the allow list.": "இந்த இணையதளம் அனுமதிப் பட்டியலில் உள்ளது.",
    "Action was already taken on this website: check whether it is still needed.":
        "இந்த இணையதளத்தின் மீது ஏற்கெனவே நடவடிக்கை எடுக்கப்பட்டது: இன்னும் தேவையா எனச் சரிபார்க்கவும்.",
    "Too little could be checked to recommend more.": "மேலும் பரிந்துரைக்கப் போதுமான அளவு சரிபார்க்க முடியவில்லை.",
    "Not scored yet.": "இன்னும் மதிப்பிடப்படவில்லை.",
    "The AI could not name a type: an officer must decide.": "AI ஆல் வகையைக் கூற முடியவில்லை: ஒரு அதிகாரி முடிவு செய்ய வேண்டும்.",
    "Medium risk.": "நடுத்தர ஆபத்து.", "Low risk.": "குறைந்த ஆபத்து.",
    "Too little could be checked to give a risk level.": "ஆபத்து நிலையைக் கூறப் போதுமான அளவு சரிபார்க்க முடியவில்லை.",
    " risk and on a blacklist.": "; கருப்புப் பட்டியலிலும் உள்ளது.",
    " risk and an unauthorised payment gateway.": "; அங்கீகரிக்கப்படாத கட்டண வழியும் உள்ளது.",
    " risk, decided by an officer, and an address for a notice is known.":
        "; ஒரு அதிகாரி முடிவு செய்துள்ளார்; அறிவிப்பு அனுப்பும் முகவரி தெரியும்.",
    " risk: no address for a notice is known.": "; அறிவிப்பு அனுப்பும் முகவரி தெரியவில்லை.",
    " risk: an officer must decide first.": "; முதலில் ஒரு அதிகாரி முடிவு செய்ய வேண்டும்.",
}
_TA_LEVEL = {"High": "அதிக ஆபத்து", "Critical": "மிக அதிக ஆபத்து"}
_TA_WALL = {"a sign-in page": "உள்நுழைவுப் பக்கம்", "a private profile": "தனிப்பட்ட சுயவிவரம்", "a suspended account": "இடைநிறுத்தப்பட்ட கணக்கு",
            "an access-denied page": "அனுமதி மறுக்கும் பக்கம்", "a CAPTCHA": "CAPTCHA", "a suspected country block": "நாடு சார்ந்த தடை (சந்தேகம்)"}


def reason_ta(why: str) -> str:
    """The same reason in Tamil, for the screen. A reason without a translation stays in English, never blank."""
    if why in _TA:
        return _TA[why]
    for level, ta in _TA_LEVEL.items():
        if why.startswith(level) and why[len(level):] in _TA:
            return ta + _TA[why[len(level):]]
    for wall, ta in _TA_WALL.items():
        if why == f"The visit met {wall}: an officer must look at the website.":
            return f"வருகையின்போது எதிர்கொண்டது: {ta}. ஒரு அதிகாரி இணையதளத்தைப் பார்க்க வேண்டும்."
    return why


# ------------------------------------------------------------------ facts of one website (shared by its records)

def _age(value, now: datetime) -> str:
    try:
        day = datetime.fromisoformat(str(value)).replace(tzinfo=timezone.utc)
    except ValueError:
        return UNKNOWN
    days = (now - day).days
    return UNKNOWN if days < 0 else f"{days} day{'' if days == 1 else 's'} (registered {day:%Y-%m-%d})"


def _flag_list(flags: list[dict]) -> str:
    return str(len(flags)) + (": " + "; ".join(f"{f['rule_code']} {f['title_en']}" for f in flags) if flags else "")


def website(conn: psycopg.Connection, settings: Settings, ind: int, now: datetime) -> dict:
    """Everything in the record that belongs to the website, not to the complaint."""
    _, _, domain_id, ids = evidence.website_family(conn, ind)
    run, pay = score.latest(conn, ind), payflow.facts(conn, ind)
    pr = {p["name"]: p["value"] for p in payreport.report(pay, run)["parameters"]}
    caps = conn.execute(
        "SELECT c.outcome::text, c.final_url, c.finished_at FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
        "WHERE j.indicator_id = ANY(%s) ORDER BY (c.outcome = 'success') DESC, c.id DESC LIMIT 1", (ids,)).fetchall()
    last = conn.execute("SELECT c.outcome::text FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id WHERE "
                        "j.indicator_id = ANY(%s) ORDER BY c.id DESC LIMIT 1", (ids,)).fetchone()
    cap = caps[0] if caps else None
    shot = conn.execute("SELECT EXISTS (SELECT 1 FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id WHERE "
                        "j.indicator_id = ANY(%s) AND c.screenshot_sha256 IS NOT NULL)", (ids,)).fetchone()[0]
    domain, age, hosting, listed, sources, state = UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN, "Not available", None
    if domain_id is not None:
        prof = enrich.profile_for(conn, domain_id)
        field = {f["field"]: f for f in prof["fields"]}
        get = lambda i: field[enrich.PS_E_FIELDS[i]].get("value") if field[enrich.PS_E_FIELDS[i]]["state"] == "available" else None  # noqa: E731
        domain = prof["registrable"] or prof["domain"]
        age = _age(get(2), now) if get(2) else UNKNOWN
        parts = [", ".join(get(10) or []), "; ".join(get(11) or []), ", ".join(get(12) or []),
                 f"behind {get(13)['cdn']}" if get(13) else ""]
        hosting = " | ".join(p for p in parts if p) or UNKNOWN
        bl = intel.view(conn, settings, domain_id, now)
        state, listed = bl["state"], bl["blacklist_status"]
        sources = ", ".join(dict.fromkeys(h["source_name"] for h in bl["hits"] if h["current"])) or (
            "THADAM's own reports" if state in ("reported", "suspected") else "Not available")
    red = [f for f in (run or {}).get("flags", []) if f["applicable"] and f["result"] is True]
    facts = [r[0] for r in conn.execute(
        "SELECT DISTINCT status::text FROM app.indicator_status_fact WHERE indicator_id = ANY(%s) AND valid_to IS NULL",
        ([ind] + ([domain_id] if domain_id else []),)).fetchall()]
    primary = conn.execute("SELECT app.primary_status(%s)::text", (domain_id or ind,)).fetchone()[0]
    return {
        "Final URL": (cap[1] if cap and cap[1] else None) or (f"Not reached: {cap[0].replace('_', ' ')}" if cap else "Not visited yet"),
        "Domain": domain, "Blacklist Status": listed, "Blacklist Source": sources, "Domain Age": age, "Hosting/IP": hosting,
        "Payment Mode": pr["Payment Mode"], "Payment Gateway": pr["Payment Gateway"],
        "Anonymous Transfer": pr["Anonymous Payment Indicator"],
        "Suspicious Payment Indicator": pr["Suspicious Payment Indicator"],
        "Payment Red Flags": _flag_list([f for f in red if f["family"] == "payment"]) if run and pay is not None else UNKNOWN,
        "Website Red Flags": _flag_list([f for f in red if f["family"] != "payment"]) if run else UNKNOWN,
        "Red-Flag Percentage": run["pct_label"] if run else UNKNOWN,
        "Risk Level": (run["level"] or UNKNOWN).title() if run else UNKNOWN,
        "Date/Time": f"{cap[2].astimezone(IST):%Y-%m-%d %H:%M:%S} IST" if cap else "Not captured yet",
        "_": {
            "run": run, "red": red, "shot": shot, "cap_at": cap[2] if cap else None,
            "outcome": last[0] if last else None, "parameters": pr,
            "action": {"status": primary, "statuses": facts, "wall": WALLS.get(last[0]) if last else None,
                       "coverage": float(run["coverage_pct"]) if run and run["coverage_pct"] is not None else None,
                       "level": run["level"] if run else None, "listed": state == "confirmed_blacklisted",
                       "illegal_gateway": any(f["rule_code"] == "P08" for f in red),
                       "contact": bool(notice._suggested_addressees(conn, ind))},
        },
    }


# ------------------------------------------------------------------ one record

def _ai_label(conn, table: str, label: str, top: list | None, abstained: bool) -> str | None:
    if not top:
        return None
    row = conn.execute(f"SELECT {label} FROM gov.{table} WHERE code = %s", (top[0]["code"],)).fetchone()
    return None if row is None else row[0] + (" (AI could not decide)" if abstained else " (AI suggestion, not confirmed)")


def record(conn: psycopg.Connection, settings: Settings, rid: int, now: datetime | None = None, sites: dict | None = None) -> dict | None:
    """One record: {"fields": the 24, "extended": ..., "flags": ..., "parameters": ...}. `sites` keeps the website part for
    the next record of the same website in one export."""
    now = now or datetime.now(timezone.utc)
    rec = review.view(conn, rid)
    if rec is None:
        return None
    sites = {} if sites is None else sites
    ind = rec["website"]["id"]
    if ind not in sites:
        sites[ind] = website(conn, settings, ind, now)
    site = sites[ind]
    more, prop, decided = site["_"], rec["proposal"], rec["state"] in ("confirmed", "modified")
    fraud3 = conn.execute("SELECT fraud_type_top3 FROM app.classification_proposal WHERE id = %s", (prop["id"],)).fetchone()[0] \
        if prop else None
    open_ = rec["state"] in ("ai_proposed", "under_review", "needs_examination")
    if decided:
        kind = rec["website_type"]["label_ps"] if rec["website_type"] else UNKNOWN
        fraud = rec["fraud_type"]["label"] if rec["fraud_type"] else "Not stated"
    elif open_ and prop:
        kind = _ai_label(conn, "website_type", "label_ps", prop["website_type_top3"], prop["abstained"]) or UNKNOWN
        fraud = _ai_label(conn, "fraud_type", "label", fraud3, prop["abstained"]) or UNKNOWN
    elif rec["state"] == "benign_false_positive":
        kind, fraud = "Benign / false positive (officer's decision)", "None"
    else:
        kind, fraud = UNKNOWN, UNKNOWN
    action, rule, why = recommend({**more["action"], "state": rec["state"], "abstained": bool(prop and prop["abstained"])})
    bundle = conn.execute("SELECT EXISTS (SELECT 1 FROM app.evidence_bundle WHERE record_id = %s)", (rid,)).fetchone()[0]
    remarks = [d["remarks"] for d in rec["decisions"] if d["remarks"]]
    fields = {
        "Complaint ID": rec["complaint"]["ncrp_ack_no"], "URL": rec["website"]["value"], "Website Type": kind, "Fraud Type": fraud,
        "AI Confidence": f"{round(float(prop['confidence']) * 100)}%" if prop else "Not available",
        "Evidence Available": "Yes" if bundle or more["shot"] else "No",
        "Human Verification": HUMAN[rec["state"]], "Reviewer Remarks": remarks[-1] if remarks else "",
        "Action Recommended": action, **{k: v for k, v in site.items() if k != "_"}}
    run = more["run"]
    ext = dict(zip(EXTENDED, (
        str(rid), str(conn.execute("SELECT batch_id FROM app.record WHERE id = %s", (rid,)).fetchone()[0]), why, rec["state"].replace("_", " "),
        rec["approval"]["state"], more["action"]["status"].replace("_", " "),
        ", ".join(sorted(s.replace("_", " ") for s in more["action"]["statuses"] if s not in ("new", more["action"]["status"]))),
        f"{run['coverage_pct']}%" if run and run["coverage_pct"] is not None else UNKNOWN,
        str(run["red_flags"]) if run else UNKNOWN, f"{run['evaluated_criteria']} of {run['applicable_criteria']}" if run else UNKNOWN,
        f"{run['computed_at'].astimezone(timezone.utc):%Y-%m-%d %H:%M:%S}" if run else "", f"v{run['config']['version']}" if run else "",
        f"{more['cap_at'].astimezone(timezone.utc):%Y-%m-%d %H:%M:%S}" if more["cap_at"] else "",
        (more["outcome"] or "not visited").replace("_", " "), "Yes" if rec["complaint"]["synthetic"] else "No")))
    return {"record_id": rid, "fields": {k: fields[k] for k in FIELDS}, "extended": ext, "flags": more["red"],
            "parameters": more["parameters"], "action": {"value": action, "rule": rule, "reason": why, "reason_ta": reason_ta(why)}}


def records(conn: psycopg.Connection, settings: Settings, ids: list[int], now: datetime | None = None) -> list[dict]:
    now, sites = now or datetime.now(timezone.utc), {}
    return [r for r in (record(conn, settings, i, now, sites) for i in ids) if r is not None]


# ------------------------------------------------------------------ files

def to_csv(rows: list[dict]) -> bytes:
    """The 24 PS columns only."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(FIELDS)
    w.writerows([[safe_cell(r["fields"][k]) for k in FIELDS] for r in rows])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(rows: list[dict], about: list[tuple[str, str]]) -> bytes:
    """Five sheets. Every cell is text that went through safe_cell: page text can never become a formula."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook(write_only=True)

    def sheet(title: str, head, lines, width: int = 22) -> None:
        ws = book.create_sheet(title)
        ws.freeze_panes = "A2"
        for i in range(1, len(head) + 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        bold = []
        for h in head:
            c = WriteOnlyCell(ws, value=h)
            c.font = Font(bold=True)
            bold.append(c)
        ws.append(bold)
        for line in lines:
            ws.append([safe_cell(v) for v in line])

    both = ("Complaint ID", "URL")
    sheet("Output record", FIELDS, ([r["fields"][k] for k in FIELDS] for r in rows))
    sheet("Extended (PLACEHOLDER)", (*both, *EXTENDED), ([r["fields"][k] for k in both] + [r["extended"][k] for k in EXTENDED] for r in rows))
    sheet("Red flags", (*both, "Rule", "Red flag", "PS reference", "Weight", "Reason", "Human Verification"), (
        [*(r["fields"][k] for k in both), f["rule_code"], f["title_en"], f["ps_reference"] or "", str(f["weight"]), f["reason_en"],
         f["human"]["state"].title() if f.get("human") and f["human"]["current"] else "Pending"] for r in rows for f in r["flags"]))
    sheet("Payment risk", (*both, *payreport.PARAMETERS), (
        [*(r["fields"][k] for k in both), *(r["parameters"][k] for k in payreport.PARAMETERS)] for r in rows))
    sheet("About", ("What", "Value"), about, 60)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
