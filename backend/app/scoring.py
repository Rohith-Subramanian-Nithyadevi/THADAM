"""Rule scorer (F11, PS (j), DATABASE_DESIGN §7, DECISIONS C14, C26).

A pure function: score(inputs, config) -> numbers and one outcome per rule. No database, no network, no clock, no
model: the same input snapshot + the same config text + this file give the same result, so every stored score can be
recomputed exactly. SCORER_VERSION carries a hash of this file, of the payment rules (payrules.py, F17)
and of the content rules (contentrules.py, F19).

Three-valued rules: each applicable rule is TRUE, FALSE or UNKNOWN (None).
  A = applicable rules, E = A without UNKNOWN, T = TRUE rules in E.
  weighted score = sum weight(T) / sum weight(E); red-flag % = 100 x weighted score; coverage % = 100 x E / A.
  UNKNOWN never moves the percentage; it lowers coverage. E empty -> "Not enough data", never 0%.
Arithmetic is exact (fractions); shown values are rounded half-up (score 5 places, percentages 2). The level is
decided on the exact value. A hard rule can raise the level to a minimum; it never lowers it.

The config is JSON (owner decision 13 Dec), hashed in canonical form (sorted keys, no spaces, UTF-8). The seed
weights, thresholds and hard rules are PLACEHOLDER starting values for the Cyber Crime Wing to change.
All inputs are untrusted: anything odd gives UNKNOWN for that rule, never a crash.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Callable

CONFIG_SCHEMA = "rule-config-1"
INPUTS_SCHEMA = "score-inputs-1"
FAMILIES = ("domain_infrastructure", "website_content", "payment", "intelligence_correlation")
LEVELS = ("low", "medium", "high", "critical")
MIN_COVERAGE = 50  # percent of the weight that must be checked before "Low" is shown (C51); PLACEHOLDER, for the Wing to set


def shown_level(level: str | None, coverage_pct) -> str | None:
    """The level a person sees. "Low" with little checked would read as safe, so it becomes None (not enough checked).
    Medium and above come from red flags that were found, so they always stand. The stored level never changes."""
    return None if level == "low" and (coverage_pct is None or coverage_pct < MIN_COVERAGE) else level
NOT_ENOUGH_DATA = "Not enough data"
# "under_monitoring" is not here: an officer watching a site is our own action, not a sign against it (DECISIONS C65).
SUSPICIOUS = ("blacklisted", "previously_reported", "previously_actioned")
CONFIG_KEYS = {"schema", "note", "levels", "params", "rules", "hard_rules"}
RULE_KEYS = {"code", "family", "ps_reference", "title_en", "title_ta", "weight", "detector", "applies_to", "needs"}
PCT_RE = re.compile(r"^\d{1,3}(\.\d{1,4})?$")

_HERE = Path(__file__).parent
SCORER_VERSION = "scorer-1+" + hashlib.sha256(
    b"".join((_HERE / n).read_bytes() for n in ("scoring.py", "payrules.py", "contentrules.py"))).hexdigest()[:12]


@dataclass
class Outcome:
    result: bool | None
    reason_en: str
    reason_ta: str
    evidence: list = field(default_factory=list)


# ------------------------------------------------------------------ helpers (all tolerant of odd input)

def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def config_hash(config: dict) -> str:
    return hashlib.sha256(canonical(config).encode("utf-8")).hexdigest()


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _str(v) -> str | None:
    return v if isinstance(v, str) and v else None


def _day(v) -> date | None:
    try:
        return date.fromisoformat(v[:10]) if isinstance(v, str) else None
    except ValueError:
        return None


def _when(v) -> datetime | None:
    try:
        return datetime.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


def _int(v, default: int) -> int:
    return v if type(v) is int else default


def _round(fr: Fraction, places: int) -> Decimal:
    q = Decimal(1).scaleb(-places)
    return (Decimal(fr.numerator) / Decimal(fr.denominator)).quantize(q, rounding=ROUND_HALF_UP)


def pct_label(pct: Decimal | None) -> str:
    return NOT_ENOUGH_DATA if pct is None else f"{pct}%"


def _unknown(en: str, ta: str) -> Outcome:
    return Outcome(None, en, ta)


# ------------------------------------------------------------------ detectors (built on F08, F09, F10 facts)

def _registration(inputs) -> tuple[dict | None, Outcome | None]:
    reg = inputs.get("registration")
    if reg is None:
        return None, _unknown("No registration lookup made yet.", "பதிவு விவரம் இன்னும் தேடப்படவில்லை.")
    if not isinstance(reg, dict):
        return None, _unknown("Registration record could not be read.", "பதிவு விவரத்தைப் படிக்க முடியவில்லை.")
    if "ok" not in (reg.get("rdap_status"), reg.get("whois_status")):
        why = f"RDAP: {reg.get('rdap_status')}; WHOIS: {reg.get('whois_status')}"
        return None, _unknown(f"No registry answer ({why}).", f"பதிவகத்திடமிருந்து பதில் இல்லை ({why}).")
    return reg, None


def recent_registration(inputs, params) -> Outcome:
    reg, out = _registration(inputs)
    if out:
        return out
    created, as_of = _day(reg.get("created_on")), _when(inputs.get("as_of"))
    if created is None or as_of is None:
        return _unknown("The registry did not give a creation date.", "பதிவகம் உருவாக்கத் தேதியைத் தரவில்லை.")
    days, limit = (as_of.date() - created).days, _int(params.get("recent_registration_days"), 90)
    if days < limit:
        return Outcome(True, f"Registered on {created.isoformat()}, {days} days before the check (under {limit}).",
                       f"{created.isoformat()} அன்று பதிவு; சோதனைக்கு {days} நாள் முன்பு ({limit} நாளுக்குள்).")
    return Outcome(False, f"Registered on {created.isoformat()}, {days} days before the check.",
                   f"{created.isoformat()} அன்று பதிவு; சோதனைக்கு {days} நாள் முன்பு.")


def registration_hidden(inputs, params) -> Outcome:
    reg, out = _registration(inputs)
    if out:
        return out
    if reg.get("privacy_protected") is True:
        return Outcome(True, "The registrant is a privacy or proxy service.",
                       "பதிவுதாரர் ஒரு தனியுரிமை / பதிலி சேவை.")
    if not _str(reg.get("registrant")):
        return Outcome(True, "The registry published no registrant (registration information unavailable).",
                       "பதிவகம் பதிவுதாரர் விவரத்தை வெளியிடவில்லை.")
    return Outcome(False, "The registrant is published and is not a privacy service.",
                   "பதிவுதாரர் விவரம் வெளியிடப்பட்டுள்ளது; தனியுரிமை சேவை அல்ல.")


def _answered_in_window(inputs, params) -> list[dict]:
    as_of = _when(inputs.get("as_of"))
    window = timedelta(days=_int(params.get("change_window_days"), 30))
    out = []
    for d in _list(inputs.get("dns")):
        if isinstance(d, dict) and d.get("status") == "ok" and (at := _when(d.get("at"))) and as_of \
                and as_of - window <= at <= as_of:
            out.append(d)
    return out


def _changes(inputs, params, key: Callable[[dict], tuple], what_en: str, what_ta: str) -> Outcome:
    seen = _answered_in_window(inputs, params)
    days = _int(params.get("change_window_days"), 30)
    if len(seen) < 2:
        return _unknown(f"Needs two answered DNS lookups within {days} days to see a change; have {len(seen)}.",
                        f"மாற்றத்தைக் காண {days} நாளுக்குள் இரண்டு DNS பதில்கள் தேவை; உள்ளவை {len(seen)}.")
    sets = []
    for d in seen:
        k = key(d)
        if k not in sets:
            sets.append(k)
    if len(sets) >= 2:
        return Outcome(True, f"{what_en} changed {len(sets) - 1} time(s) in {len(seen)} lookups within {days} days.",
                       f"{days} நாளில் {len(seen)} தேடல்களில் {what_ta} {len(sets) - 1} முறை மாறியது.",
                       [{"kind": "dns_sets", "sets": [list(s) for s in sets]}])
    return Outcome(False, f"{what_en} did not change in {len(seen)} lookups within {days} days.",
                   f"{days} நாளில் {len(seen)} தேடல்களில் {what_ta} மாறவில்லை.")


def ip_change(inputs, params) -> Outcome:
    return _changes(inputs, params, lambda d: tuple(sorted(str(x) for x in _list(d.get("a")) + _list(d.get("aaaa")))),
                    "The address", "முகவரி")


def infrastructure_change(inputs, params) -> Outcome:
    return _changes(inputs, params, lambda d: tuple(sorted(str(x) for x in _list(d.get("ns")))),
                    "The name servers", "பெயர் சேவையகங்கள்")


def _neighbours(inputs) -> tuple[list | None, Outcome | None]:
    nb = inputs.get("neighbours")
    if not isinstance(nb, list):
        return None, _unknown("No answered DNS lookup: shared addresses unknown.",
                              "DNS பதில் இல்லை: பகிரப்பட்ட முகவரிகள் தெரியவில்லை.")
    if inputs.get("cdn") == "yes":
        return None, _unknown("The site is behind a CDN: sharing its address with other sites says nothing.",
                              "தளம் CDN வழியாக உள்ளது: முகவரி பகிர்வு எதையும் காட்டாது.")
    return [n for n in nb if isinstance(n, dict) and isinstance(n.get("domain"), str)], None


def shared_with_suspicious(inputs, params) -> Outcome:
    nb, out = _neighbours(inputs)
    if out:
        return out
    bad = [n["domain"] for n in nb if any(s in SUSPICIOUS for s in _list(n.get("statuses")))]
    need = _int(params.get("min_suspicious_neighbours"), 1)
    if len(bad) >= need:
        return Outcome(True, f"Shares its address with {len(bad)} suspicious domain(s): {', '.join(bad[:5])}.",
                       f"{len(bad)} சந்தேக டொமைன்களுடன் முகவரியைப் பகிர்கிறது: {', '.join(bad[:5])}.",
                       [{"kind": "domain", "value": d} for d in bad[:20]])
    return Outcome(False, f"Shares its address with {len(nb)} other domain(s) in THADAM's records, none suspicious.",
                   f"THADAM பதிவுகளில் {len(nb)} பிற டொமைன்களுடன் முகவரி பகிர்வு; எதுவும் சந்தேகமானது அல்ல.")


def blacklisted_neighbour(inputs, params) -> Outcome:
    nb, out = _neighbours(inputs)
    if out:
        return out
    bad = [n["domain"] for n in nb if "blacklisted" in _list(n.get("statuses"))]
    if bad:
        return Outcome(True, f"Shares its address with blacklisted domain(s): {', '.join(bad[:5])}.",
                       f"கருப்புப் பட்டியல் டொமைன்களுடன் முகவரி பகிர்வு: {', '.join(bad[:5])}.",
                       [{"kind": "domain", "value": d} for d in bad[:20]])
    return Outcome(False, "No domain sharing its address is blacklisted in THADAM's records.",
                   "THADAM பதிவுகளில் இதன் முகவரியைப் பகிரும் எந்த டொமைனும் கருப்புப் பட்டியலில் இல்லை.")


def lookalike(inputs, params) -> Outcome:
    m = [x for x in _list(inputs.get("lookalikes")) if isinstance(x, dict) and _str(x.get("matched_domain"))]
    if not isinstance(inputs.get("lookalikes"), list):
        return _unknown("Look-alike check result could not be read.", "ஒத்த டொமைன் சோதனையைப் படிக்க முடியவில்லை.")
    if m:
        names = ", ".join(f"{x['matched_domain']} ({x.get('method')})" for x in m[:5])
        return Outcome(True, f"Looks like {names}.", f"இதைப் போல் தோன்றுகிறது: {names}.",
                       [{"kind": "lookalike", **{k: x.get(k) for k in ("matched_domain", "method", "score", "brand")}}
                        for x in m[:20]])
    return Outcome(False, "No look-alike of a known domain or brand found.",
                   "அறியப்பட்ட டொமைன் அல்லது பிராண்டைப் போன்றது எதுவும் இல்லை.")


def _statuses(inputs) -> list[dict]:
    return [s for s in _list(inputs.get("statuses")) if isinstance(s, dict) and isinstance(s.get("status"), str)]


def blacklist_listed(inputs, params) -> Outcome:
    hits = [s for s in _statuses(inputs) if s["status"] == "blacklisted"]
    if hits:
        return Outcome(True, f"Listed as blacklisted (source: {hits[0].get('source')}).",
                       f"கருப்புப் பட்டியலில் உள்ளது (மூலம்: {hits[0].get('source')}).",
                       [{"kind": "status", "source": h.get("source")} for h in hits[:10]])
    check = inputs.get("intel")
    src = [s for s in _list(_dict(check).get("sources")) if isinstance(s, dict)]
    if src and all(s.get("current") is True and s.get("listed") is False for s in src):
        names = ", ".join(str(s.get("source")) for s in src[:5])
        return Outcome(False, f"Not listed in {len(src)} current blacklist source(s): {names}.",
                       f"தற்போதைய {len(src)} கருப்புப் பட்டியல் மூலங்களில் இல்லை: {names}.")
    if not isinstance(check, dict):
        return _unknown("Not checked against any blacklist yet.", "எந்தக் கருப்புப் பட்டியலிலும் இன்னும் சரிபார்க்கப்படவில்லை.")
    return _unknown("No blacklist source is switched on, or a local copy is out of date.",
                    "கருப்புப் பட்டியல் மூலம் இயக்கப்படவில்லை அல்லது உள்ளூர் நகல் காலாவதியானது.")


def _capture(inputs) -> tuple[dict | None, Outcome | None]:
    cap = inputs.get("capture")
    if not isinstance(cap, dict):
        return None, _unknown("The website has not been captured yet.", "இணையதளம் இன்னும் பதிவு செய்யப்படவில்லை.")
    return cap, None


def certificate(inputs, params) -> Outcome:
    cap, out = _capture(inputs)
    if out:
        return out
    tls = cap.get("tls")
    if not isinstance(tls, dict):
        return _unknown("No certificate check in the latest capture (not visited over HTTPS).",
                        "கடைசிப் பதிவில் சான்றிதழ் சோதனை இல்லை (HTTPS வழியாகப் பார்க்கப்படவில்லை).")
    if tls.get("checked") is not True:
        why = _str(tls.get("reason")) or "no reason given"
        return _unknown(f"Certificate check failed: {why[:150]}.", f"சான்றிதழ் சோதனை தோல்வி: {why[:150]}.")
    if tls.get("valid") is False:
        err = _str(tls.get("error")) or "not trusted"
        return Outcome(True, f"Certificate not valid: {err[:150]}.", f"சான்றிதழ் செல்லாது: {err[:150]}.",
                       [{"kind": "capture", "id": cap.get("id"), "field": "tls"}])
    if tls.get("valid") is True:
        return Outcome(False, "Certificate valid and trusted at capture time.",
                       "பதிவின்போது சான்றிதழ் செல்லுபடியானது.")
    return _unknown("Certificate result could not be read.", "சான்றிதழ் முடிவைப் படிக்க முடியவில்லை.")


def redirect_offsite(inputs, params) -> Outcome:
    cap, out = _capture(inputs)
    if out:
        return out
    hops = [h for h in _list(cap.get("hops")) if isinstance(h, dict)]
    if not hops:
        return _unknown("The latest capture did not reach the site (no redirect steps recorded).",
                        "கடைசிப் பதிவு தளத்தை அடையவில்லை.")
    own = _str(_dict(inputs.get("website")).get("registrable"))
    if own is None:
        return _unknown("The website's own domain is not known.", "இணையதளத்தின் டொமைன் தெரியவில்லை.")
    away = []
    for h in hops:
        r = _str(h.get("registrable")) or _str(h.get("host"))
        if r and r != own and r not in away:
            away.append(r)
    if away:
        return Outcome(True, f"Redirected away from {own} to {', '.join(away[:5])}.",
                       f"{own} இலிருந்து {', '.join(away[:5])} க்குத் திருப்பி விடப்பட்டது.",
                       [{"kind": "capture", "id": cap.get("id"), "field": "hops"}])
    return Outcome(False, f"All {len(hops)} step(s) stayed on {own}.", f"{len(hops)} படிகளும் {own} இலேயே இருந்தன.")


def prior_complaints(inputs, params) -> Outcome:
    n = inputs.get("complaints")
    if type(n) is not int:
        return _unknown("Complaint count could not be read.", "புகார் எண்ணிக்கையைப் படிக்க முடியவில்லை.")
    need = _int(params.get("min_complaints"), 2)
    if n >= need:
        return Outcome(True, f"Named in {n} complaint(s) in THADAM (threshold {need}).",
                       f"THADAM இல் {n} புகார்களில் குறிப்பிடப்பட்டுள்ளது (வரம்பு {need}).")
    return Outcome(False, f"Named in {n} complaint(s) in THADAM (threshold {need}).",
                   f"THADAM இல் {n} புகார்களில் குறிப்பிடப்பட்டுள்ளது (வரம்பு {need}).")


def internal_reports(inputs, params) -> Outcome:
    hits = [s for s in _statuses(inputs) if s["status"] == "previously_reported"  # watching is not a report (C65)
            and not str(s.get("source", "")).startswith("internal_complaints")]
    if hits:
        return Outcome(True, f"Reported internally ({hits[0]['status']}, source {hits[0].get('source')}).",
                       f"உள்நாட்டில் புகாரளிக்கப்பட்டது ({hits[0]['status']}).",
                       [{"kind": "status", "status": h["status"], "source": h.get("source")} for h in hits[:10]])
    return Outcome(False, "No internal report recorded in THADAM.", "THADAM இல் உள் அறிக்கை எதுவும் பதிவாகவில்லை.")


def prior_action(inputs, params) -> Outcome:
    hits = [s for s in _statuses(inputs) if s["status"] == "previously_actioned"]
    if hits:
        return Outcome(True, f"A previous blocking or takedown is recorded (source {hits[0].get('source')}).",
                       "முன்பு முடக்கம் / நீக்கம் நடவடிக்கை பதிவாகியுள்ளது.",
                       [{"kind": "status", "source": h.get("source")} for h in hits[:10]])
    return Outcome(False, "No previous blocking or takedown recorded in THADAM.",
                   "THADAM இல் முந்தைய முடக்கம் / நீக்கம் எதுவும் பதிவாகவில்லை.")


DETECTORS: dict[str, Callable[[dict, dict], Outcome]] = {
    "recent_registration": recent_registration, "registration_hidden": registration_hidden,
    "infrastructure_change": infrastructure_change, "shared_with_suspicious": shared_with_suspicious,
    "lookalike": lookalike, "blacklist_listed": blacklist_listed, "certificate": certificate,
    "ip_change": ip_change, "redirect_offsite": redirect_offsite, "prior_complaints": prior_complaints,
    "internal_reports": internal_reports, "prior_action": prior_action,
    "blacklisted_neighbour": blacklisted_neighbour,
}


def _not_built(needs: str) -> Outcome:
    return _unknown(f"Detector not built yet ({needs}): counted as unknown.",
                    f"கண்டறியும் முறை இன்னும் உருவாக்கப்படவில்லை ({needs}): தெரியாதது எனக் கணக்கிடப்படுகிறது.")


# ------------------------------------------------------------------ config check

def _min_pct(v) -> Fraction | None:
    if type(v) is int and 0 <= v <= 100:
        return Fraction(v)
    if isinstance(v, str) and PCT_RE.match(v) and Decimal(v) <= 100:
        return Fraction(Decimal(v))
    return None


def _floats(obj, path="config") -> list[str]:
    if isinstance(obj, float):
        return [f"{path}: float values are not allowed (use whole numbers or text like \"24.5\")"]
    if isinstance(obj, dict):
        return [e for k, v in obj.items() for e in _floats(v, f"{path}.{k}")]
    if isinstance(obj, list):
        return [e for i, v in enumerate(obj) for e in _floats(v, f"{path}[{i}]")]
    return []


def validate_config(c) -> list[str]:
    """Every problem in plain words; empty list = valid."""
    if not isinstance(c, dict):
        return ["config must be a JSON object"]
    errors = _floats(c)
    for k in set(c) - CONFIG_KEYS:
        errors.append(f"unknown key: {k}")
    if c.get("schema") != CONFIG_SCHEMA:
        errors.append(f"schema must be {CONFIG_SCHEMA}")
    if not isinstance(c.get("note", ""), str):
        errors.append("note must be text")
    levels = c.get("levels")
    if not (isinstance(levels, list) and [x.get("level") if isinstance(x, dict) else None for x in levels]
            == list(LEVELS)):
        errors.append(f"levels must list {', '.join(LEVELS)} in that order")
    else:
        mins = [_min_pct(x.get("min_pct")) for x in levels]
        if None in mins or mins[0] != 0 or any(a >= b for a, b in zip(mins, mins[1:])):
            errors.append("levels: min_pct must start at 0 and rise strictly (whole number or text like \"24.5\")")
    params = c.get("params")
    if not isinstance(params, dict) or any(type(v) is not int or v < 0 for v in params.values()):
        errors.append("params must be whole numbers of 0 or more")
    rules = c.get("rules")
    if not isinstance(rules, list) or not rules:
        errors.append("rules must be a non-empty list")
        rules = []
    codes = set()
    for i, r in enumerate(rules):
        where = f"rule {i + 1}"
        if not isinstance(r, dict):
            errors.append(f"{where}: must be an object")
            continue
        code = r.get("code")
        where = f"rule {code!r}"
        if not (isinstance(code, str) and re.match(r"^[A-Z][A-Z0-9]{1,9}$", code)):
            errors.append(f"{where}: code must be like D01")
        elif code in codes:
            errors.append(f"{where}: duplicate code")
        codes.add(code)
        for k in set(r) - RULE_KEYS:
            errors.append(f"{where}: unknown key {k}")
        if r.get("family") not in FAMILIES:
            errors.append(f"{where}: family must be one of {', '.join(FAMILIES)}")
        w = r.get("weight")
        if type(w) is not int or not 1 <= w <= 10:
            errors.append(f"{where}: weight must be a whole number from 1 to 10")
        for k in ("title_en", "title_ta", "ps_reference"):
            if not (isinstance(r.get(k), str) and 0 < len(r[k]) <= 300):
                errors.append(f"{where}: {k} must be text of 1 to 300 characters" if k != "ps_reference"
                              else f"{where}: ps_reference must be text")
        if r.get("applies_to") not in ("all", "payment_mode"):
            errors.append(f"{where}: applies_to must be all or payment_mode")
        det = r.get("detector")
        if det == "not_built":
            if not (isinstance(r.get("needs"), str) and re.match(r"^F\d{2}$", r["needs"])):
                errors.append(f"{where}: a not_built rule needs the feature that builds it (needs: F17)")
        elif det not in DETECTORS:
            errors.append(f"{where}: unknown detector {det!r}")
    hard = c.get("hard_rules")
    if not isinstance(hard, list):
        errors.append("hard_rules must be a list")
        hard = []
    for h in hard:
        if not (isinstance(h, dict) and isinstance(h.get("code"), str) and h.get("rule") in codes
                and h.get("min_level") in LEVELS and isinstance(h.get("description"), str)
                and set(h) <= {"code", "rule", "min_level", "description"}):
            errors.append(f"hard rule {h.get('code') if isinstance(h, dict) else h!r}: needs code, an existing rule, "
                          f"min_level ({', '.join(LEVELS)}) and description")
    return errors


# ------------------------------------------------------------------ the score

def _applicable(rule: dict, inputs: dict) -> bool:
    if rule.get("applies_to") == "payment_mode":
        pay = inputs.get("payment")
        # payments not analysed yet -> the rule counts (as unknown); checked and none -> not applicable
        if isinstance(pay, dict) and isinstance(pay.get("modes"), list) and not pay["modes"]:
            return False
    return True


def score(inputs: dict, config: dict) -> dict:
    if not isinstance(inputs, dict) or inputs.get("schema") != INPUTS_SCHEMA:
        raise ValueError(f"inputs must have schema {INPUTS_SCHEMA}")
    params = _dict(config.get("params"))
    flags = []
    for rule in config["rules"]:
        applicable = _applicable(rule, inputs)
        if not applicable:
            out = Outcome(None, "Not applicable: no payment mode was found on the website.",
                          "பொருந்தாது: இணையதளத்தில் கட்டண முறை எதுவும் இல்லை.")
        elif rule["detector"] == "not_built":
            out = _not_built(rule["needs"])
        else:
            try:
                out = DETECTORS[rule["detector"]](inputs, params)
            except Exception as exc:  # odd input: unknown, with the reason; never a crash
                out = _unknown(f"Inputs could not be read ({exc.__class__.__name__}).",
                               f"உள்ளீட்டைப் படிக்க முடியவில்லை ({exc.__class__.__name__}).")
        flags.append({"rule_code": rule["code"], "family": rule["family"], "weight": rule["weight"],
                      "payment": rule["family"] == "payment", "applicable": applicable,
                      "result": out.result if applicable else None, "reason_en": out.reason_en,
                      "reason_ta": out.reason_ta, "evidence": out.evidence})

    def sums(fs):
        a = [f for f in fs if f["applicable"]]
        e = [f for f in a if f["result"] is not None]
        t = [f for f in e if f["result"] is True]
        return a, e, t

    a, e, t = sums(flags)
    aw, ew, tw = (sum(f["weight"] for f in x) for x in (a, e, t))
    exact = Fraction(tw, ew) if ew else None
    _, pe, pt = sums([f for f in flags if f["payment"]])
    pew, ptw = sum(f["weight"] for f in pe), sum(f["weight"] for f in pt)

    level = None
    if exact is not None:
        for lv in config["levels"]:
            if exact * 100 >= _min_pct(lv["min_pct"]):
                level = lv["level"]
    hard_code = None
    results = {f["rule_code"]: f["result"] for f in flags}
    for h in config.get("hard_rules", []):
        if results.get(h["rule"]) is True and (level is None or LEVELS.index(h["min_level"]) > LEVELS.index(level)):
            level, hard_code = h["min_level"], h["code"]
    return {
        "flags": flags,
        "applicable_count": len(a), "evaluated_count": len(e), "triggered_count": len(t),
        "applicable_weight": aw, "evaluated_weight": ew, "triggered_weight": tw,
        "payment_flag_count": sum(1 for f in t if f["payment"]),
        "website_flag_count": sum(1 for f in t if not f["payment"]),
        "weighted_score": _round(exact, 5) if exact is not None else None,
        "red_flag_pct": _round(exact * 100, 2) if exact is not None else None,
        "payment_risk_pct": _round(Fraction(ptw, pew) * 100, 2) if pew else None,
        "coverage_pct": _round(Fraction(ew, aw) * 100, 2) if aw else None,
        "level": level, "hard_rule_code": hard_code,
    }


def example_inputs(as_of: str) -> dict:
    """An input snapshot with nothing looked up yet (for tests and documentation)."""
    return {"schema": INPUTS_SCHEMA, "as_of": as_of,
            "website": {"id": 0, "type": "domain", "value": "example.test", "registrable": "example.test"},
            "registration": None, "dns": [], "cdn": "unknown", "neighbours": None, "lookalikes": [],
            "statuses": [], "complaints": 1, "capture": None, "payment": None, "content": None, "leads_to": None}


# ------------------------------------------------------------------ the seed config (PLACEHOLDER values)

def _r(code, family, ps, en, ta, weight, detector, needs=None, applies="all"):
    out = {"code": code, "family": family, "ps_reference": ps, "title_en": en, "title_ta": ta, "weight": weight,
           "detector": detector, "applies_to": applies}
    if needs:
        out["needs"] = needs
    return out


_D, _C, _P, _I = FAMILIES[0], FAMILIES[1], FAMILIES[2], FAMILIES[3]
_NB = "not_built"

SEED_V1 = {  # frozen: app/data/rule_config_v1.json
    "schema": CONFIG_SCHEMA,
    "note": ("PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Seed v1: weights, thresholds and hard rules are starting values "
             "chosen by the developers for the Cyber Crime Wing to change. Rule list from the PS lists (DECISIONS A16)."),
    "levels": [{"level": "low", "min_pct": 0}, {"level": "medium", "min_pct": 25},
               {"level": "high", "min_pct": 50}, {"level": "critical", "min_pct": 75}],
    "params": {"recent_registration_days": 90, "change_window_days": 30, "min_complaints": 2,
               "min_suspicious_neighbours": 1},
    "rules": [
        _r("D01", _D, "Domain recently registered", "Domain recently registered", "சமீபத்தில் பதிவான டொமைன்", 7,
           "recent_registration"),
        _r("D02", _D, "Domain registration information unavailable/privacy protected",
           "Registration details hidden or unavailable", "பதிவு விவரம் மறைக்கப்பட்டது / கிடைக்கவில்லை", 3,
           "registration_hidden"),
        _r("D03", _D, "Suspicious or frequently changing infrastructure", "Name servers changing",
           "பெயர் சேவையகங்கள் மாறுகின்றன", 4, "infrastructure_change"),
        _r("D04", _D, "Hosting/IP associated with known malicious infrastructure",
           "Hosting linked to known malicious infrastructure", "அறியப்பட்ட தீங்கு உள்கட்டமைப்புடன் தொடர்புடைய ஹோஸ்டிங்",
           7, _NB, "F16"),
        _r("D05", _D, "Multiple suspicious domains on common infrastructure",
           "Suspicious domains on the same address", "அதே முகவரியில் சந்தேக டொமைன்கள்", 6, "shared_with_suspicious"),
        _r("D06", _D, "Look-alike/typosquatting characteristics", "Look-alike of a known domain or brand",
           "அறியப்பட்ட டொமைன் / பிராண்டைப் போன்றது", 8, "lookalike"),
        _r("D07", _D, "Blacklist/threat-intelligence match", "On a blacklist", "கருப்புப் பட்டியலில் உள்ளது", 10,
           "blacklist_listed"),
        _r("D08", _D, "Suspicious SSL/certificate characteristics", "Certificate not valid", "சான்றிதழ் செல்லாது", 5,
           "certificate"),
        _r("D09", _D, "Frequent DNS/IP changes", "Address changing", "முகவரி மாறுகிறது", 4, "ip_change"),
        _r("C01", _C, "False or misleading claims", "False or misleading claims", "தவறான / தவறாக வழிநடத்தும் கூற்றுகள்",
           6, _NB, "F19"),
        _r("C02", _C, "Fake government/financial/institutional identity", "Fake official identity",
           "போலி அரசு / நிதி / நிறுவன அடையாளம்", 9, _NB, "F19"),
        _r("C03", _C, "Unrealistic offers or returns", "Unrealistic offers or returns",
           "நம்ப முடியாத சலுகைகள் / வருமானம்", 7, _NB, "F19"),
        _r("C04", _C, "Urgent payment demands", "Urgent payment demands", "அவசரக் கட்டணக் கோரிக்கைகள்", 6, _NB, "F19"),
        _r("C05", _C, "Requests for sensitive information", "Asks for sensitive information",
           "முக்கியத் தகவல்களைக் கேட்கிறது", 8, _NB, "F19"),
        _r("C06", _C, "Fake customer-support/contact information", "Fake support or contact details",
           "போலி வாடிக்கையாளர் உதவி / தொடர்பு விவரம்", 6, _NB, "F19"),
        _r("C07", _C, "Fake login or credential collection pages", "Fake login page", "போலி உள்நுழைவுப் பக்கம்", 9,
           _NB, "F19"),
        _r("C08", _C, "Inconsistent branding/domain identity", "Branding does not match the domain",
           "பிராண்டும் டொமைனும் பொருந்தவில்லை", 7, _NB, "F19"),
        _r("C09", _C, "Suspicious redirects", "Redirects to another site", "வேறு தளத்திற்குத் திருப்புகிறது", 5,
           "redirect_offsite"),
        _r("C10", _C, "Newly created website with high-risk content", "New website with high-risk content",
           "அதிக ஆபத்து உள்ளடக்கம் கொண்ட புதிய தளம்", 6, _NB, "F19"),
        _r("C11", _C, "Content matching previously reported fraudulent websites",
           "Content matches a reported fraud site", "புகாரளிக்கப்பட்ட மோசடித் தளத்தின் உள்ளடக்கம் போன்றது", 8,
           _NB, "F19"),
        _r("X01", _C, "Not in the PS: hidden instructions to an AI in page content (master prompt: pages are "
                      "untrusted)", "Hidden instructions to an AI in the page",
           "பக்கத்தில் AI க்கான மறைந்த அறிவுறுத்தல்கள்", 6, _NB, "F19"),
        _r("P01", _P, "Anonymous fund transfer mechanisms", "Anonymous fund transfer", "அடையாளமற்ற பணப் பரிமாற்றம்", 8,
           _NB, "F17", "payment_mode"),
        _r("P02", _P, "Payment instructions directing users to personal/individual bank accounts",
           "Payment to a personal bank account", "தனிநபர் வங்கிக் கணக்கிற்குப் பணம்", 7, _NB, "F17", "payment_mode"),
        _r("P03", _P, "Payment to unrelated third-party accounts", "Payment to an unrelated third party",
           "தொடர்பில்லாத மூன்றாம் நபர் கணக்கிற்குப் பணம்", 7, _NB, "F17", "payment_mode"),
        _r("P04", _P, "UPI IDs inconsistent with the claimed business/entity", "UPI ID does not match the business",
           "UPI ID நிறுவனத்துடன் பொருந்தவில்லை", 7, _NB, "F17", "payment_mode"),
        _r("P05", _P, "Multiple unrelated UPI IDs/accounts", "Several unrelated UPI IDs or accounts",
           "பல தொடர்பில்லாத UPI ID / கணக்குகள்", 6, _NB, "F17", "payment_mode"),
        _r("P06", _P, "Payment links redirecting to unknown or suspicious domains",
           "Payment link goes to an unknown domain", "கட்டண இணைப்பு அறியாத டொமைனுக்குச் செல்கிறது", 7, _NB, "F17",
           "payment_mode"),
        _r("P07", _P, "Suspicious or unidentified payment gateways", "Unidentified payment gateway",
           "அடையாளம் தெரியாத கட்டண நுழைவாயில்", 7, _NB, "F17", "payment_mode"),
        _r("P08", _P, "Illegal or unauthorised payment gateway integration", "Unauthorised payment gateway",
           "அனுமதியற்ற கட்டண நுழைவாயில்", 10, _NB, "F17", "payment_mode"),
        _r("P09", _P, "Payment gateway/domain mismatch", "Gateway does not match the domain",
           "நுழைவாயிலும் டொமைனும் பொருந்தவில்லை", 7, _NB, "F17", "payment_mode"),
        _r("P10", _P, "Payment pages hosted on a different suspicious domain", "Payment page on another suspicious domain",
           "வேறு சந்தேக டொமைனில் கட்டணப் பக்கம்", 7, _NB, "F17", "payment_mode"),
        _r("P11", _P, "Cryptocurrency-only or difficult-to-trace payment requests", "Crypto-only or untraceable payment",
           "கிரிப்டோ மட்டும் / கண்டறிய இயலாத கட்டணம்", 8, _NB, "F17", "payment_mode"),
        _r("P12", _P, "Requests for payment through gift cards/vouchers", "Payment by gift card or voucher",
           "பரிசு அட்டை / வவுச்சர் மூலம் கட்டணம்", 8, _NB, "F17", "payment_mode"),
        _r("P13", _P, "QR codes with unidentified beneficiary information", "QR code with unknown beneficiary",
           "பெறுநர் தெரியாத QR குறியீடு", 6, _NB, "F17", "payment_mode"),
        _r("P14", _P, "Payment methods inconsistent with the claimed nature of business",
           "Payment method does not fit the business", "வணிகத்திற்குப் பொருந்தாத கட்டண முறை", 6, _NB, "F17",
           "payment_mode"),
        _r("P15", _P, "Repeated changes in payment identifiers", "Payment identifiers keep changing",
           "கட்டண அடையாளங்கள் அடிக்கடி மாறுகின்றன", 5, _NB, "F17", "payment_mode"),
        _r("P16", _P, "Payment details embedded in images/text rather than through a recognised payment interface",
           "Payment details in images or text", "படம் / உரையில் கட்டண விவரங்கள்", 6, _NB, "F17", "payment_mode"),
        _r("I01", _I, "Previous NCRP complaints", "Named in earlier complaints", "முந்தைய புகார்களில் இடம்பெற்றது", 8,
           "prior_complaints"),
        _r("I02", _I, "Previous internal reports", "Reported internally before", "முன்பு உள்நாட்டில் புகாரளிக்கப்பட்டது",
           7, "internal_reports"),
        _r("I03", _I, "Previous blocking/takedown action", "Blocked or taken down before",
           "முன்பு முடக்கப்பட்டது / நீக்கப்பட்டது", 9, "prior_action"),
        _r("I04", _I, "Association with blacklisted domains", "Shares an address with blacklisted domains",
           "கருப்புப் பட்டியல் டொமைன்களுடன் முகவரி பகிர்வு", 8, "blacklisted_neighbour"),
        _r("I05", _I, "Association with known malicious infrastructure", "Linked to known malicious infrastructure",
           "அறியப்பட்ட தீங்கு உள்கட்டமைப்புடன் தொடர்பு", 8, _NB, "F16"),
        _r("I06", _I, "Similarity to known fraudulent websites", "Similar to known fraud websites",
           "அறியப்பட்ட மோசடித் தளங்களைப் போன்றது", 8, _NB, "F19"),
        _r("I07", _I, "Repeated use of the same payment identifiers", "Same payment identifiers used again",
           "அதே கட்டண அடையாளங்கள் மீண்டும் பயன்பாடு", 7, _NB, "F17"),
    ],
    "hard_rules": [
        {"code": "H1", "rule": "D07", "min_level": "high",
         "description": "A confirmed blacklist listing makes the level at least High (PLACEHOLDER)."},
        {"code": "H2", "rule": "P08", "min_level": "high",
         "description": "An unauthorised payment gateway makes the level at least High (PLACEHOLDER)."},
    ],
}

# v2 (F17): the same rules, weights, levels and hard rules; the payment detectors and I07 are switched on.
from app import payrules  # noqa: E402  (needs Outcome and _unknown from above)

DETECTORS.update(payrules.DETECTORS)


def _switch_on(config: dict, built: dict[str, str], note: str) -> dict:
    rules = [{k: v for k, v in {**r, "detector": built.get(r["code"], r["detector"])}.items()
              if k != "needs" or r["code"] not in built} for r in config["rules"]]
    return {**config, "note": note, "rules": rules}


SEED_V2 = _switch_on(SEED_V1, payrules.BUILT, (
    "PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Shipped v2 (F17): payment rules P01 to P16 and I07 are now checked. Weights, "
    "thresholds and hard rules are still the starting values of v1, for the Cyber Crime Wing to change."))

# v3 (F19): the same weights, levels and hard rules; the website content rules, D04 and I05 are switched on.
from app import contentrules  # noqa: E402

DETECTORS.update(contentrules.CHECKS)
SEED_V3 = {**_switch_on(SEED_V2, contentrules.BUILT, (
    "PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Shipped v3 (F19): the website content rules C01 to C08, C10, C11 and X01, and "
    "D04, I05, I06 are now checked, so every rule is. Weights, thresholds and hard rules are still starting values, for the "
    "Cyber Crime Wing to change.")),
    "params": {**SEED_V2["params"], "same_content_pct": 80, "similar_content_pct": 50, "min_malicious_on_address": 2}}
SEED_CONFIG = SEED_V3  # the rule set this version of THADAM ships
