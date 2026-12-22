"""Domain intelligence (F10, PS section (e), DECISIONS C25).

For each domain found in complaints: DNS (dnspython), RDAP and WHOIS for the registrable name (merged field by field,
RDAP first, every disagreement kept), IP RDAP for each resolved address (owner, network, AS), CDN/proxy signs, the
certificate from the F09 capture, and our own lookup history. The result is shown as the 18 PS (e) fields, in the PS
order, each one "available", "none" (a source answered: there is none) or "unknown" (no answer; the reason is kept).
"Not Found" is never used here.

Network: RDAP, WHOIS and IP RDAP go through the egress-proxy (private addresses refused there, every connection logged
against the job's tag). DNS goes only to the configured resolver (the lab DNS in lab mode). Each internet source has
its own switch, all off by default; in offline mode nothing is looked up. Online RDAP/WHOIS need the IANA bootstrap
files, which are not installed yet: those lookups are recorded as "not built" (Unknown), never guessed.

All answers are untrusted text from the internet: values are cut to size and stored as text only.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import re
import socket
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Callable, Iterable

import psycopg

from app import netmode
from app.audit import record_event
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.enrich")

PS_E_FIELDS = (
    "Domain registrar", "Registration details", "Domain creation date", "Domain expiry date", "Domain status",
    "Abuse contact email", "Legal/contact email, where available", "DNS information", "Nameservers", "MX records",
    "Resolved IP address", "Hosting provider/organisation", "ASN", "CDN/proxy information, where available",
    "SSL/TLS certificate information", "Certificate issuer", "Certificate validity",
    "Historical DNS/IP information, where authorised sources are available",
)
# Same rows, same order as the migration 0009 seed (a test keeps them equal). PLACEHOLDER: owner to review.
DEFAULT_CDN_MARKERS = (
    ("cname_suffix", "edge.lab-cdn.test", "Lab CDN (SYNTHETIC)"),
    ("cname_suffix", "cloudflare.net", "Cloudflare"),
    ("org_keyword", "cloudflare", "Cloudflare"),
    ("cname_suffix", "akamaiedge.net", "Akamai"),
    ("cname_suffix", "edgekey.net", "Akamai"),
    ("org_keyword", "akamai", "Akamai"),
    ("cname_suffix", "cloudfront.net", "Amazon CloudFront"),
    ("cname_suffix", "fastly.net", "Fastly"),
    ("org_keyword", "fastly", "Fastly"),
    ("cname_suffix", "azureedge.net", "Microsoft Azure CDN"),
)
# Words that show a registrant name is a privacy service or redacted. PLACEHOLDER from general knowledge.
PRIVACY_WORDS = ("privacy", "redacted", "proxy", "protect", "withheld", "not disclosed", "whoisguard", "gdpr masked")
ANSWERED = ("ok", "no_record")
LAB_NET = ipaddress.ip_network("10.231.203.0/24")
TICK_LOCK = 0x7468_6164_0010
MAX_TEXT = 300
MAX_RAW = 1024 * 1024  # 1 MB per RDAP/WHOIS answer
REG_KEYS = ("registrar", "registrar_iana_id", "created", "expires", "statuses", "abuse_email", "contact_email",
            "registrant", "nameservers")
LIST_KEYS = ("statuses", "nameservers")
NO_CDN = "no known CDN or proxy found (the CDN list is PLACEHOLDER and may be incomplete)"


@dataclass
class Fetch:
    """One RDAP/WHOIS answer: status (app.lookup_status), plain reason, raw bytes as received, parsed JSON."""
    status: str
    detail: str | None
    raw: bytes | None
    doc: dict | None


def _s(value, limit: int = MAX_TEXT) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value[:limit] or None


def _iso(at) -> str | None:
    return at.isoformat() if isinstance(at, (datetime, date)) else (at if isinstance(at, str) else None)


def _day(value) -> str | None:
    """A date as YYYY-MM-DD from the formats registries use; None when it cannot be read."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            return None
    for fmt in ("%d-%b-%Y", "%d.%m.%Y", "%Y.%m.%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(value.split()[0], fmt).date().isoformat()
        except (ValueError, IndexError):
            continue
    return None


def norm_status(value: str) -> str:
    """'clientTransferProhibited https://icann.org/epp#...' and 'client transfer prohibited' -> one form."""
    parts = value.split()
    if len(parts) > 1 and parts[1].startswith("http"):
        value = parts[0]
    value = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value)
    return " ".join(value.lower().split())[:80]


# ------------------------------------------------------------------ RDAP (RFC 9083) and WHOIS parsing

def _vcard(entity: dict) -> dict:
    out: dict[str, str] = {}
    arr = entity.get("vcardArray") if isinstance(entity, dict) else None
    if not (isinstance(arr, list) and len(arr) == 2 and isinstance(arr[1], list)):
        return out
    for item in arr[1]:
        if isinstance(item, list) and len(item) >= 4 and isinstance(item[0], str):
            key, val = item[0].lower(), item[3]
            if isinstance(val, list):
                val = " ".join(v for v in val if isinstance(v, str))
            if key in ("fn", "org", "email") and key not in out and (v := _s(val)):
                out[key] = v
    return out


def _walk(entities, parent_roles=(), depth: int = 0):
    if depth > 3 or not isinstance(entities, list):
        return
    for ent in entities:
        if not isinstance(ent, dict):
            continue
        roles = tuple(r.lower() for r in ent.get("roles", []) if isinstance(r, str)) \
            if isinstance(ent.get("roles"), list) else ()
        yield roles, parent_roles, ent
        yield from _walk(ent.get("entities"), roles, depth + 1)


def _empty_registration() -> dict:
    return {k: ([] if k in LIST_KEYS else None) for k in REG_KEYS}


def parse_rdap_domain(doc) -> dict:
    out = _empty_registration()
    if not isinstance(doc, dict):
        return out
    for ev in doc.get("events", []) if isinstance(doc.get("events"), list) else []:
        if isinstance(ev, dict):
            action, when = ev.get("eventAction"), _day(ev.get("eventDate"))
            if action == "registration" and out["created"] is None:
                out["created"] = when
            elif action == "expiration" and out["expires"] is None:
                out["expires"] = when
    if isinstance(doc.get("status"), list):
        out["statuses"] = [norm_status(s) for s in doc["status"] if isinstance(s, str)][:20]
    contacts: dict[str, str] = {}
    for roles, parents, ent in _walk(doc.get("entities")):
        card = _vcard(ent)
        if "registrar" in roles:
            out["registrar"] = out["registrar"] or card.get("fn") or card.get("org")
            for pid in ent.get("publicIds", []) if isinstance(ent.get("publicIds"), list) else []:
                if isinstance(pid, dict) and "iana" in str(pid.get("type", "")).lower():
                    out["registrar_iana_id"] = out["registrar_iana_id"] or _s(str(pid.get("identifier", "")), 20)
        if "abuse" in roles and card.get("email"):
            out["abuse_email"] = out["abuse_email"] or card["email"]
        if "registrant" in roles:
            out["registrant"] = out["registrant"] or card.get("org") or card.get("fn")
        for role in ("registrant", "administrative", "technical"):
            if role in roles and card.get("email"):
                contacts.setdefault(role, card["email"])
    out["contact_email"] = next((contacts[r] for r in ("registrant", "administrative", "technical") if r in contacts),
                                None)
    ns = doc.get("nameservers")
    if isinstance(ns, list):
        out["nameservers"] = [n["ldhName"].lower().rstrip(".") for n in ns
                              if isinstance(n, dict) and isinstance(n.get("ldhName"), str)][:20]
    return out


WHOIS_KEYS = {
    "registrar": "registrar", "registrar name": "registrar", "sponsoring registrar": "registrar",
    "registrar iana id": "registrar_iana_id",
    "registrar abuse contact email": "abuse_email", "abuse contact email": "abuse_email",
    "creation date": "created", "created": "created", "created on": "created", "registration date": "created",
    "registration time": "created",
    "registry expiry date": "expires", "registrar registration expiration date": "expires", "expiry date": "expires",
    "expiration date": "expires", "expiration time": "expires", "paid-till": "expires",
    "domain status": "statuses", "status": "statuses",
    "name server": "nameservers", "nserver": "nameservers",
    "registrant organization": "registrant", "registrant organisation": "registrant", "registrant": "registrant",
    "registrant name": "registrant_name",
    "registrant email": "contact_email", "admin email": "admin_email", "tech email": "tech_email",
}


def parse_whois(text: str) -> dict | None:
    """The common 'Key: Value' WHOIS layout. None when the answer says there is no such domain."""
    if not isinstance(text, str):
        return None
    out = _empty_registration()
    extra: dict[str, str] = {}
    for line in text.splitlines()[:2000]:
        key, sep, val = line.partition(":")
        if not sep:
            continue
        field = WHOIS_KEYS.get(key.strip().lower())
        val = val.strip()
        if field is None or not val:
            continue
        if field == "statuses":
            out["statuses"].append(norm_status(val))
        elif field == "nameservers":
            out["nameservers"].append(val.split()[0].lower().rstrip("."))
        elif field in ("created", "expires"):
            out[field] = out[field] or _day(val)
        elif field in ("registrant_name", "admin_email", "tech_email"):
            extra.setdefault(field, _s(val))
        elif out.get(field) is None:
            out[field] = _s(val, 20 if field == "registrar_iana_id" else MAX_TEXT)
    out["registrant"] = out["registrant"] or extra.get("registrant_name")
    out["contact_email"] = out["contact_email"] or extra.get("admin_email") or extra.get("tech_email")
    out["statuses"], out["nameservers"] = out["statuses"][:20], out["nameservers"][:20]
    if not (out["registrar"] or out["created"] or out["nameservers"]):
        return None
    return out


def _cmp(value, key: str | None = None):
    if isinstance(value, list):
        if key == "statuses":  # EPP words: "clientTransferProhibited", "client transfer prohibited", run together
            return sorted({"".join(str(v).split()).casefold() for v in value})
        return sorted({str(v).casefold().rstrip(".") for v in value})
    return str(value).casefold().strip().rstrip(".")


def merge_registration(rdap: dict | None, rdap_at, whois: dict | None, whois_at) -> tuple[dict, dict, dict]:
    """Field by field: RDAP first, WHOIS when RDAP has nothing. Returns (values, sources, disagreements)."""
    values, sources, disagree = _empty_registration(), {}, {}
    for key in REG_KEYS:
        rv = (rdap or {}).get(key) or None
        wv = (whois or {}).get(key) or None
        if rv:
            values[key], sources[key] = rv, {"source": "rdap", "at": _iso(rdap_at)}
        elif wv:
            values[key], sources[key] = wv, {"source": "whois", "at": _iso(whois_at)}
        if rv and wv and _cmp(rv, key) != _cmp(wv, key):
            disagree[key] = {"rdap": rv, "whois": wv}
    return values, sources, disagree


def privacy_protected(registrant: str | None) -> bool | None:
    if registrant is None:
        return None
    low = registrant.lower()
    return any(w in low for w in PRIVACY_WORDS)


def parse_rdap_ip(doc) -> dict:
    out = {"network": None, "handle": None, "range": None, "org": None, "country": None, "asn": None,
           "abuse_email": None}
    if not isinstance(doc, dict):
        return out
    out["network"], out["handle"] = _s(doc.get("name")), _s(doc.get("handle"), 100)
    if isinstance(doc.get("startAddress"), str) and isinstance(doc.get("endAddress"), str):
        out["range"] = _s(f"{doc['startAddress']} - {doc['endAddress']}", 100)
    out["country"] = _s(doc.get("country"), 10)
    origin = doc.get("arin_originas0_originautnums")
    if isinstance(origin, list):
        out["asn"] = next((a for a in origin if type(a) is int and 0 <= a <= 4294967295), None)
    for roles, _parents, ent in _walk(doc.get("entities")):
        card = _vcard(ent)
        if "registrant" in roles and out["org"] is None:
            out["org"] = card.get("org") or card.get("fn")
        if "abuse" in roles and card.get("email") and out["abuse_email"] is None:
            out["abuse_email"] = card["email"]
    return out


def detect_cdn(cnames: Iterable[str], orgs: Iterable[str], markers) -> tuple[str, str | None, str]:
    """('yes', name, why) or ('none', None, why). A CNAME suffix must match whole labels."""
    for c in cnames:
        c = c.lower().rstrip(".")
        for kind, value, name in markers:
            if kind == "cname_suffix" and (c == value or c.endswith("." + value)):
                return "yes", name, f"name points to {c}"
    for org in orgs:
        for kind, value, name in markers:
            if kind == "org_keyword" and re.search(rf"\b{re.escape(value)}\b", org, re.I):
                return "yes", name, f"network owner is {org}"
    return "none", None, NO_CDN


# ------------------------------------------------------------------ the 18 PS (e) fields

def _field(name, state, value=None, source=None, at=None, reason=None, disagreement=None) -> dict:
    out = {"field": name, "state": state, "value": value, "source": source, "at": _iso(at), "reason": reason}
    if disagreement:
        out["disagreement"] = disagreement
    return out


def _dns_reason(dns) -> str:
    if dns is None:
        return "no DNS lookup made yet"
    return f"DNS: {dns.get('detail') or dns.get('status')}"


def _reg_reason(reg) -> tuple[str, str]:
    """(state, reason) for a registration field that has no value."""
    if reg is None:
        return "unknown", "no registration lookup made yet"
    rs, ws = reg["rdap_status"], reg["whois_status"]
    rd, wd = reg.get("rdap_detail") or rs, reg.get("whois_detail") or ws
    if rs == "ok" or ws == "ok":
        which = "RDAP and WHOIS" if rs == ws == "ok" else ("RDAP" if rs == "ok" else "WHOIS")
        return "none", f"{which} answered but did not publish it"
    if rs in ANSWERED and ws in ANSWERED:
        return "none", f"no registration record: RDAP: {rd}; WHOIS: {wd}"
    return "unknown", f"RDAP: {rd}; WHOIS: {wd}"


def _reg_field(name, reg, key) -> dict:
    if reg is not None and reg["values"].get(key):
        src = reg["sources"].get(key, {})
        return _field(name, "available", reg["values"][key], src.get("source"), src.get("at"),
                      disagreement=reg.get("disagreements", {}).get(key))
    state, reason = _reg_reason(reg)
    return _field(name, state, reason=reason)


def _dns_field(name, dns, value, empty_reason) -> dict:
    if dns is None or dns.get("status") not in ANSWERED:
        return _field(name, "unknown", reason=_dns_reason(dns))
    src = f"DNS ({dns.get('resolver') or 'resolver'})"
    if dns["status"] == "no_record":
        return _field(name, "none", source=src, at=dns.get("queried_at"), reason=_dns_reason(dns))
    if value:
        return _field(name, "available", value, src, dns.get("queried_at"))
    return _field(name, "none", source=src, at=dns.get("queried_at"), reason=empty_reason)


def _issuer(issuer: dict | None) -> str | None:
    if not isinstance(issuer, dict):
        return None
    cn, org = issuer.get("commonName"), issuer.get("organizationName")
    if cn and org and org != cn:
        return f"{cn} ({org})"
    return cn or org


def build_profile(*, dns: dict | None, reg: dict | None, ips: list[dict], tls: dict | None, history: list[dict],
                  markers) -> list[dict]:
    f: list[dict] = []
    f.append(_reg_field(PS_E_FIELDS[0], reg, "registrar"))
    # Registration details: registrant as published, privacy service or not, registrar IANA id.
    if reg is not None and (reg["values"].get("registrant") or reg["values"].get("registrar_iana_id")):
        key = "registrant" if reg["values"].get("registrant") else "registrar_iana_id"
        src = reg["sources"].get(key, {})
        f.append(_field(PS_E_FIELDS[1], "available",
                        {"registrant": reg["values"].get("registrant"),
                         "privacy_protected": privacy_protected(reg["values"].get("registrant")),
                         "registrar_iana_id": reg["values"].get("registrar_iana_id")},
                        src.get("source"), src.get("at"),
                        disagreement=reg.get("disagreements", {}).get("registrant")))
    else:
        state, reason = _reg_reason(reg)
        f.append(_field(PS_E_FIELDS[1], state, reason=reason))
    f.append(_reg_field(PS_E_FIELDS[2], reg, "created"))
    f.append(_reg_field(PS_E_FIELDS[3], reg, "expires"))
    f.append(_reg_field(PS_E_FIELDS[4], reg, "statuses"))
    f.append(_reg_field(PS_E_FIELDS[5], reg, "abuse_email"))
    f.append(_reg_field(PS_E_FIELDS[6], reg, "contact_email"))

    answered = dns is not None and dns.get("status") == "ok"
    info = None
    if answered:
        info = {k: dns.get(k) for k in ("a", "aaaa", "cname", "txt", "soa") if dns.get(k)}
    f.append(_dns_field(PS_E_FIELDS[7], dns, info or None, "the DNS answered with no records"))
    f.append(_dns_field(PS_E_FIELDS[8], dns, dns.get("ns") if dns else None, "no nameserver records"))
    mx = [f"{m.get('preference')} {m.get('host')}" for m in (dns or {}).get("mx") or [] if isinstance(m, dict)]
    f.append(_dns_field(PS_E_FIELDS[9], dns, mx, "no MX records (the domain receives no mail)"))
    addrs = list((dns or {}).get("a") or []) + list((dns or {}).get("aaaa") or [])
    f.append(_dns_field(PS_E_FIELDS[10], dns, addrs, "the DNS answered with no address"))

    # Hosting and ASN: from IP RDAP of the resolved addresses.
    if not answered or not addrs:
        base = _dns_field("x", dns, None, "no address to look up")
        f.append({**base, "field": PS_E_FIELDS[11]})
        f.append({**base, "field": PS_E_FIELDS[12]})
    else:
        ok = [i for i in ips if i.get("status") == "ok"]
        failed = "; ".join(f"{i['ip']}: {i.get('detail') or i.get('status')}" for i in ips if i.get("status") != "ok")
        hosts = [f"{i['ip']}: {i['org']}" for i in ok if i.get("org")]
        at = max((i["queried_at"] for i in ok), default=None)
        if hosts:
            f.append(_field(PS_E_FIELDS[11], "available", hosts, "IP RDAP", at))
        else:
            f.append(_field(PS_E_FIELDS[11], "unknown", reason=failed or ("no IP lookup made yet" if not ips else
                                                                           "the address registry gave no owner")))
        asns = []
        for i in ok:
            if i.get("asn") is not None and (label := f"AS{i['asn']} {i.get('as_name') or ''}".strip()) not in asns:
                asns.append(label)
        if asns:
            f.append(_field(PS_E_FIELDS[12], "available", asns, "IP RDAP", at))
        else:
            f.append(_field(PS_E_FIELDS[12], "unknown", reason=failed or (
                "no IP lookup made yet" if not ips else "the address registry did not give the origin AS")))

    # CDN / proxy
    if dns is None or dns.get("status") not in ANSWERED:
        f.append(_field(PS_E_FIELDS[13], "unknown", reason=_dns_reason(dns)))
    elif dns["status"] == "no_record":
        f.append(_field(PS_E_FIELDS[13], "none", reason=_dns_reason(dns)))
    else:
        state, name, why = detect_cdn(dns.get("cname") or [], [i["org"] for i in ips if i.get("org")], markers)
        if state == "yes":
            f.append(_field(PS_E_FIELDS[13], "available", {"cdn": name, "why": why}, "DNS and IP RDAP",
                            dns.get("queried_at")))
        else:
            f.append(_field(PS_E_FIELDS[13], "none", source="DNS and IP RDAP", at=dns.get("queried_at"), reason=why))

    # Certificate: from the latest F09 capture's own certificate check.
    t = (tls or {}).get("tls") if tls else None
    src = f"capture {tls['capture_id']}" if tls else None
    at = tls.get("observed_at") if tls else None
    if not isinstance(t, dict):
        why = "no certificate check recorded yet (the site has not been captured over HTTPS)"
        for name in PS_E_FIELDS[14:17]:
            f.append(_field(name, "unknown", reason=why))
    elif not t.get("checked"):
        why = f"certificate check failed: {t.get('reason') or 'no reason given'}"
        for name in PS_E_FIELDS[14:17]:
            f.append(_field(name, "unknown", reason=why))
    else:
        info = {k: t.get(k) for k in ("subject", "san", "protocol", "trust", "error") if t.get(k)}
        f.append(_field(PS_E_FIELDS[14], "available", info, src, at))
        issuer = _issuer(t.get("issuer"))
        if issuer:
            f.append(_field(PS_E_FIELDS[15], "available", issuer, src, at))
        else:
            f.append(_field(PS_E_FIELDS[15], "unknown",
                            reason=f"the certificate could not be verified: {t.get('error') or 'no issuer read'}"))
        f.append(_field(PS_E_FIELDS[16], "available",
                        {"valid": bool(t.get("valid")), "not_before": t.get("not_before"),
                         "not_after": t.get("not_after"), "error": t.get("error")}, src, at))

    # History: our own answered DNS lookups (the authorised source here is this system itself).
    done = [h for h in history if h.get("status") in ANSWERED]
    if not done:
        f.append(_field(PS_E_FIELDS[17], "unknown",
                        reason="no lookup has answered yet; the history starts with the first answered DNS lookup"))
    else:
        sets: list[dict] = []
        for h in sorted(done, key=lambda h: h["queried_at"]):
            a = sorted(h.get("a") or []) + sorted(h.get("aaaa") or [])
            if sets and sets[-1]["a"] == a:
                sets[-1]["last_seen"] = _iso(h["queried_at"])
            else:
                sets.append({"a": a, "first_seen": _iso(h["queried_at"]), "last_seen": _iso(h["queried_at"])})
        f.append(_field(PS_E_FIELDS[17], "available",
                        {"lookups": len(done), "address_sets": sets, "since": sets[0]["first_seen"]},
                        "THADAM's own lookups (no outside history service is used)", done[-1]["queried_at"]))
    return f


# ------------------------------------------------------------------ network gate

def gate(settings: Settings, kind: str, target: str) -> tuple[str, str] | None:
    """(status, reason) when this lookup must not be made, else None. kind: dns, rdap, whois, ip."""
    if settings.network_mode == "offline":
        return "offline", "network mode is offline: no lookup made"
    if kind == "ip":
        ip = ipaddress.ip_address(target)
        if settings.network_mode == "lab":
            return None if ip in LAB_NET else ("skipped", "lab mode: only lab addresses are looked up")
        if not ip.is_global:
            return "skipped", f"{target} is not a public address: not looked up"
    elif settings.network_mode == "lab":
        name = target.lower().rstrip(".")
        return None if name.endswith(".test") else ("skipped", "lab mode: only .test names are looked up")
    switch = {"dns": ("dns_online", "DNS", "DNS_ONLINE"), "rdap": ("rdap_online", "RDAP", "RDAP_ONLINE"),
              "whois": ("whois_online", "WHOIS", "WHOIS_ONLINE"), "ip": ("rdap_online", "IP RDAP", "RDAP_ONLINE")}
    attr, label, env = switch[kind]
    if not getattr(settings, attr):
        return "switched_off", f"{label} lookups are switched off ({env})"
    if kind != "dns":
        return "not_built", (f"online {label} lookups are not built yet: they need the IANA bootstrap files "
                             "(owner approval needed)")
    return None


def proxy_tag(kind: str, job_id: int) -> str:
    """The egress-proxy logs each connection under this tag. WHOIS (port 43) needs the "whois-" prefix."""
    return f"{kind}-job{job_id:08d}"


# ------------------------------------------------------------------ real lookups

class Lookups:
    """Real network lookups for one job. Only called after gate() allowed them."""

    def __init__(self, settings: Settings, job_id: int):
        self.s, self.job_id = settings, job_id

    # DNS ----------------------------------------------------------------
    def dns(self, name: str) -> dict:
        import dns.exception
        import dns.resolver

        out = {"status": "ok", "detail": None, "a": [], "aaaa": [], "cname": [], "ns": [], "mx": [], "txt": [],
               "soa": None}
        if self.s.network_mode == "lab":
            r = dns.resolver.Resolver(configure=False)
            r.nameservers = [self.s.lab_dns]
            out["resolver"] = f"lab DNS {self.s.lab_dns}"
        else:
            r = dns.resolver.Resolver()
            out["resolver"] = "system resolver"
        r.lifetime = r.timeout = self.s.lookup_timeout
        for rtype in ("A", "AAAA", "NS", "MX", "TXT", "SOA"):
            try:
                ans = r.resolve(name, rtype, raise_on_no_answer=False)
            except dns.resolver.NXDOMAIN:
                return {**out, "status": "no_record", "detail": "the name does not exist (NXDOMAIN)",
                        "a": [], "aaaa": [], "cname": [], "ns": [], "mx": [], "txt": [], "soa": None}
            except dns.exception.Timeout:
                if rtype == "A":
                    return {**out, "status": "timeout", "detail": f"no answer in {self.s.lookup_timeout:g} s"}
                continue
            except dns.resolver.NoNameservers:
                if rtype == "A":
                    return {**out, "status": "error", "detail": "no DNS server answered (SERVFAIL or refused)"}
                continue
            except dns.exception.DNSException as exc:
                if rtype == "A":
                    return {**out, "status": "error", "detail": f"DNS error: {exc.__class__.__name__}"}
                continue
            for rrset in ans.response.answer:
                rt = dns.rdatatype.to_text(rrset.rdtype)
                for rd in list(rrset)[:20]:
                    if rt == "CNAME" and rtype == "A":
                        out["cname"].append(rd.target.to_text().rstrip(".").lower()[:253])
                    elif rt == rtype == "A":
                        out["a"].append(rd.address)
                    elif rt == rtype == "AAAA":
                        out["aaaa"].append(rd.address)
                    elif rt == rtype == "NS":
                        out["ns"].append(rd.target.to_text().rstrip(".").lower()[:253])
                    elif rt == rtype == "MX":
                        out["mx"].append({"preference": rd.preference,
                                          "host": rd.exchange.to_text().rstrip(".").lower()[:253]})
                    elif rt == rtype == "TXT":
                        out["txt"].append(b"".join(rd.strings).decode("utf-8", "replace")[:MAX_TEXT])
                    elif rt == rtype == "SOA":
                        out["soa"] = {"mname": rd.mname.to_text().rstrip("."), "rname": rd.rname.to_text().rstrip("."),
                                      "serial": rd.serial}
        return out

    # RDAP over HTTP, through the egress-proxy ------------------------------
    def _http(self, path: str) -> Fetch:
        import httpx

        tag = proxy_tag("lookup", self.job_id)
        proxy = f"http://{tag}:x@{self.s.lookup_proxy_host}:{self.s.lookup_proxy_port}"
        url = f"{self.s.lab_rdap_base}{path}"
        try:
            with httpx.Client(proxy=proxy, timeout=self.s.lookup_timeout, follow_redirects=False) as c, \
                    c.stream("GET", url, headers={"Accept": "application/rdap+json"}) as resp:
                raw = b""
                for chunk in resp.iter_bytes():
                    raw += chunk
                    if len(raw) > MAX_RAW:
                        return Fetch("error", "answer larger than 1 MB", None, None)
                refused = resp.headers.get("x-thadam-refused")
        except httpx.TimeoutException:
            return Fetch("timeout", f"no answer in {self.s.lookup_timeout:g} s", None, None)
        except httpx.HTTPError as exc:
            return Fetch("error", f"connection failed ({exc.__class__.__name__})", None, None)
        if refused:  # the egress-proxy answered itself: 403 refused, 504 no answer, 502 connection failed
            kind = {403: "refused", 504: "timeout"}.get(resp.status_code, "error")
            return Fetch(kind, f"egress-proxy: {refused}"[:MAX_TEXT], None, None)
        if resp.status_code == 404:
            return Fetch("no_record", "no record (404)", None, None)
        if resp.status_code != 200:
            return Fetch("error", f"HTTP {resp.status_code}", None, None)
        try:
            doc = json.loads(raw)
        except ValueError:
            return Fetch("error", "answer is not JSON", raw, None)
        return Fetch("ok", None, raw, doc if isinstance(doc, dict) else None)

    def rdap_domain(self, name: str) -> Fetch:
        got = self._http(f"/domain/{name}")
        return Fetch(got.status, f"RDAP: {got.detail}" if got.detail else None, got.raw, got.doc)

    def rdap_ip(self, ip: str) -> Fetch:
        got = self._http(f"/ip/{ip}")
        return Fetch(got.status, f"IP RDAP: {got.detail}" if got.detail else None, got.raw, got.doc)

    def rdap_autnum(self, asn: int) -> Fetch:
        return self._http(f"/autnum/{int(asn)}")

    # WHOIS (port 43) through an egress-proxy tunnel -------------------------
    def whois(self, name: str) -> Fetch:
        tag = proxy_tag("whois", self.job_id)
        auth = base64.b64encode(f"{tag}:x".encode()).decode()
        host = self.s.lab_whois_host
        deadline = time.monotonic() + 4 * self.s.lookup_timeout  # whole exchange; the proxy also caps a tunnel
        try:
            with socket.create_connection((self.s.lookup_proxy_host, self.s.lookup_proxy_port),
                                          timeout=self.s.lookup_timeout) as sock:
                sock.sendall(f"CONNECT {host}:43 HTTP/1.1\r\nHost: {host}:43\r\nProxy-Authorization: Basic {auth}\r\n"
                             f"\r\n".encode())
                head = b""
                while b"\r\n\r\n" not in head and len(head) < 8192:
                    chunk = sock.recv(1024)
                    if not chunk:
                        break
                    head += chunk
                status_line = head.split(b"\r\n", 1)[0].decode("latin-1")
                if " 200 " not in status_line + " ":
                    reason = next((ln.split(":", 1)[1].strip() for ln in head.decode("latin-1").split("\r\n")
                                   if ln.lower().startswith("x-thadam-refused:")), status_line)
                    return Fetch("refused" if " 403 " in status_line else "error",
                                 f"WHOIS: egress-proxy: {reason}"[:MAX_TEXT], None, None)
                sock.sendall(name.encode("idna") + b"\r\n")
                raw = head.split(b"\r\n\r\n", 1)[1]
                while len(raw) <= MAX_RAW:
                    if time.monotonic() > deadline:
                        return Fetch("timeout", f"WHOIS: answer not complete in {4 * self.s.lookup_timeout:g} s",
                                     None, None)
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    raw += chunk
        except socket.timeout:
            return Fetch("timeout", f"WHOIS: no answer in {self.s.lookup_timeout:g} s", None, None)
        except (OSError, UnicodeError) as exc:
            return Fetch("error", f"WHOIS: connection failed ({exc.__class__.__name__})", None, None)
        if len(raw) > MAX_RAW:
            return Fetch("error", "WHOIS: answer larger than 1 MB", None, None)
        return Fetch("ok", None, raw, None)


# ------------------------------------------------------------------ queue

BATCH_DOMAINS = (
    "SELECT DISTINCT d.indicator_id FROM app.sighting s "
    "JOIN app.batch_row br ON br.complaint_revision_id = s.complaint_revision_id "
    "LEFT JOIN app.url u ON u.indicator_id = s.indicator_id "
    "JOIN app.domain d ON d.indicator_id = coalesce(u.domain_id, s.indicator_id) "
    "WHERE br.batch_id = %s ORDER BY 1")


def create_job(conn: psycopg.Connection, indicator_id: int, reason: str, key: str, user_id=None) -> tuple[int, bool]:
    row = conn.execute("INSERT INTO app.enrich_job (indicator_id, reason, requested_by, idempotency_key) "
                       "VALUES (%s, %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
                       (indicator_id, reason, user_id, key)).fetchone()
    if row is not None:
        return row[0], True
    return conn.execute("SELECT id FROM app.enrich_job WHERE idempotency_key = %s", (key,)).fetchone()[0], False


def queue_batch(conn: psycopg.Connection, settings: Settings, batch_id: int) -> int:
    """One first-seen lookup per domain of a batch (a URL counts for its host's domain). Safe to run again."""
    new = sum(create_job(conn, d, "first_seen", f"{d}:first_seen")[1]
              for (d,) in conn.execute(BATCH_DOMAINS, (batch_id,)).fetchall())
    if new:
        record_event(conn, action="enrich.queued", entity_type="batch", entity_id=batch_id,
                     payload={"queued": new, "network_mode": netmode.effective(conn, settings).network_mode})
    return new


def request_lookup(conn: psycopg.Connection, settings: Settings, domain_id: int, user_id) -> tuple[int, bool]:
    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    key = f"{domain_id}:analyst_request:{hour}{netmode.request_key(conn, settings)}"
    job_id, created = create_job(conn, domain_id, "analyst_request", key, user_id)
    if created:
        record_event(conn, action="enrich.requested", entity_type="enrich_job", entity_id=job_id, actor_id=user_id,
                     payload={"domain_id": domain_id, "network_mode": netmode.effective(conn, settings).network_mode})
    return job_id, created


def dispatch(settings: Settings) -> None:
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.enrich_tick", args=[settings.postgres_db])
    except Exception as exc:  # pragma: no cover - Redis down; the scheduled tick still runs
        log.warning("could not queue an enrich tick now (%s)", exc.__class__.__name__)


# ------------------------------------------------------------------ one job

def _put(conn, store, raw: bytes | None) -> bytes | None:
    if not raw:
        return None
    return bytes.fromhex(store.put(conn, raw, component="enrich").sha256)


def _gated(settings, kind, target, call: Callable[[], Fetch]) -> Fetch:
    g = gate(settings, kind, target)
    return Fetch(g[0], g[1], None, None) if g else call()


def enrich_one(conn: psycopg.Connection, settings: Settings, store, job_id: int, lookups) -> dict:
    settings = netmode.effective(conn, settings)
    if isinstance(lookups, Lookups):
        lookups.s = settings  # lab DNS or system resolver, as the switch says now
    name, registrable, domain_id = conn.execute(
        "SELECT i.value_norm, d.registrable, d.indicator_id FROM app.enrich_job j "
        "JOIN app.domain d ON d.indicator_id = j.indicator_id JOIN app.indicator i ON i.id = d.indicator_id "
        "WHERE j.id = %s", (job_id,)).fetchone()
    name = name.rstrip(".")
    # DNS
    g = gate(settings, "dns", name)
    dns = {"status": g[0], "detail": g[1], "resolver": None} if g else lookups.dns(name)
    conn.execute(
        "INSERT INTO app.dns_snapshot (domain_id, job_id, resolver, status, detail, a, aaaa, cname, ns, mx, txt, soa) "
        "VALUES (%s, %s, %s, %s, %s, %s::inet[], %s::inet[], %s, %s, %s, %s, %s)",
        (domain_id, job_id, dns.get("resolver"), dns["status"], _s(dns.get("detail")), dns.get("a") or [],
         dns.get("aaaa") or [], dns.get("cname") or [], dns.get("ns") or [], json.dumps(dns.get("mx") or []),
         dns.get("txt") or [], json.dumps(dns["soa"]) if dns.get("soa") else None))
    # Registration: RDAP and WHOIS for the registrable name
    rdap_f = _gated(settings, "rdap", registrable, lambda: lookups.rdap_domain(registrable))
    rdap_at = datetime.now(timezone.utc)
    whois_f = _gated(settings, "whois", registrable, lambda: lookups.whois(registrable))
    whois_at = datetime.now(timezone.utc)
    rdap = parse_rdap_domain(rdap_f.doc) if rdap_f.status == "ok" and rdap_f.doc else None
    if rdap_f.status == "ok" and rdap is None:
        rdap_f = Fetch("error", "RDAP: answer could not be read", rdap_f.raw, None)
    whois = None
    if whois_f.status == "ok":
        whois = parse_whois((whois_f.raw or b"").decode("utf-8", "replace"))
        if whois is None:
            whois_f = Fetch("no_record", "WHOIS: no match for this name", whois_f.raw, None)
    values, sources, disagree = merge_registration(rdap, rdap_at, whois, whois_at)
    conn.execute(
        "INSERT INTO app.registration_snapshot (domain_id, job_id, registrable, rdap_status, rdap_detail, whois_status, "
        "whois_detail, registrar, registrar_iana_id, created_on, expires_on, statuses, abuse_email, contact_email, "
        "registrant, nameservers, privacy_protected, field_sources, disagreements, raw_rdap_sha256, raw_whois_sha256) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (domain_id, job_id, registrable, rdap_f.status, _s(rdap_f.detail), whois_f.status, _s(whois_f.detail),
         values["registrar"], values["registrar_iana_id"], values["created"], values["expires"], values["statuses"],
         values["abuse_email"], values["contact_email"], values["registrant"], values["nameservers"],
         privacy_protected(values["registrant"]), json.dumps(sources), json.dumps(disagree),
         _put(conn, store, rdap_f.raw), _put(conn, store, whois_f.raw)))
    # IP RDAP for each resolved address (at most 4), reusing a recent answer for the same address
    ips_done = 0
    for ip in ((dns.get("a") or []) + (dns.get("aaaa") or []))[:4] if dns["status"] == "ok" else []:
        recent = conn.execute(
            "SELECT 1 FROM app.ip_snapshot WHERE ip = %s AND status = 'ok' AND queried_at > now() - "
            "make_interval(hours => %s) LIMIT 1", (ip, settings.enrich_reuse_ip_hours)).fetchone()
        if recent:
            continue
        f = _gated(settings, "ip", ip, lambda: lookups.rdap_ip(ip))
        parsed = parse_rdap_ip(f.doc) if f.status == "ok" else parse_rdap_ip(None)
        as_name, auto_raw = None, None
        if parsed["asn"] is not None:
            a = lookups.rdap_autnum(parsed["asn"])
            if a.status == "ok" and a.doc:
                as_name, auto_raw = _s(a.doc.get("name")), a.raw
        conn.execute(
            "INSERT INTO app.ip_snapshot (ip, job_id, status, detail, network, handle, ip_range, org, country, asn, "
            "as_name, abuse_email, raw_sha256, raw_autnum_sha256) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (ip, job_id, f.status, _s(f.detail), parsed["network"], parsed["handle"], parsed["range"], parsed["org"],
             parsed["country"], parsed["asn"], as_name, parsed["abuse_email"], _put(conn, store, f.raw),
             _put(conn, store, auto_raw)))
        ips_done += 1
    summary = {"domain": name, "registrable": registrable, "dns": dns["status"], "rdap": rdap_f.status,
               "whois": whois_f.status, "ips": ips_done, "disagreements": sorted(disagree),
               "network_mode": settings.network_mode}
    from app import score  # F11: the domain's facts changed -> score it and its URLs again

    summary["scores_queued"] = score.queue_for_domain(conn, domain_id)
    record_event(conn, action="enrich.done", entity_type="enrich_job", entity_id=job_id, payload=summary)
    return summary


def tick(settings: Settings, store, lookups_for: Callable[[int], object]) -> dict:
    """Expire stuck jobs, then look up queued ones. One tick at a time (advisory lock)."""
    counts = {"done": 0, "retried": 0, "failed": 0}
    with connect(settings, "thadam-enrich") as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(%s)", (TICK_LOCK,)).fetchone()[0]:
            conn.rollback()
            return {**counts, "busy": 1}
        conn.commit()
        try:
            conn.execute("UPDATE app.enrich_job SET state = CASE WHEN attempts < %s THEN 'queued' ELSE 'failed' END::"
                         "app.work_state, last_error = coalesce(last_error, 'lease expired') "
                         "WHERE state = 'leased' AND lease_until < now()", (settings.enrich_max_attempts,))
            conn.commit()
            ids = [r[0] for r in conn.execute(
                "UPDATE app.enrich_job SET state = 'leased', attempts = attempts + 1, "
                "lease_until = now() + make_interval(secs => %s) WHERE id IN (SELECT id FROM app.enrich_job "
                "WHERE state = 'queued' ORDER BY id LIMIT %s FOR UPDATE SKIP LOCKED) RETURNING id",
                (settings.lease_seconds, settings.enrich_batch_size)).fetchall()]
            conn.commit()
            for job_id in sorted(ids):
                try:
                    enrich_one(conn, settings, store, job_id, lookups_for(job_id))
                    conn.execute("UPDATE app.enrich_job SET state = 'done', completed_at = now(), lease_until = NULL, "
                                 "last_error = NULL WHERE id = %s", (job_id,))
                    conn.commit()
                    counts["done"] += 1
                except Exception as exc:
                    conn.rollback()
                    err = f"{exc.__class__.__name__}: {str(exc)[:200]}"[:300]
                    state = conn.execute(
                        "UPDATE app.enrich_job SET state = CASE WHEN attempts < %s THEN 'queued' ELSE 'failed' END::"
                        "app.work_state, lease_until = NULL, last_error = %s WHERE id = %s RETURNING state::text",
                        (settings.enrich_max_attempts, err, job_id)).fetchone()[0]
                    conn.commit()
                    counts["retried" if state == "queued" else "failed"] += 1
                    log.warning("enrich job %s: %s", job_id, exc.__class__.__name__)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (TICK_LOCK,))
            conn.commit()
    return counts


# ------------------------------------------------------------------ reading

def _dns_row(r) -> dict:
    return {"status": r[0], "detail": r[1], "queried_at": r[2], "resolver": r[3], "a": [str(x) for x in r[4] or []],
            "aaaa": [str(x) for x in r[5] or []], "cname": list(r[6] or []), "ns": list(r[7] or []), "mx": r[8] or [],
            "txt": list(r[9] or []), "soa": r[10]}


DNS_COLS = ("status::text, detail, queried_at, resolver, ARRAY(SELECT host(x) FROM unnest(a) x), "
            "ARRAY(SELECT host(x) FROM unnest(aaaa) x), cname, ns, mx, txt, soa")


def profile_for(conn: psycopg.Connection, domain_id: int) -> dict:
    name, registrable = conn.execute("SELECT i.value_norm, d.registrable FROM app.domain d JOIN app.indicator i "
                                     "ON i.id = d.indicator_id WHERE d.indicator_id = %s", (domain_id,)).fetchone()
    history = [_dns_row(r) for r in conn.execute(
        f"SELECT {DNS_COLS} FROM app.dns_snapshot WHERE domain_id = %s ORDER BY queried_at, id", (domain_id,))]
    dns = history[-1] if history else None
    r = conn.execute(
        "SELECT rdap_status::text, rdap_detail, whois_status::text, whois_detail, queried_at, registrar, "
        "registrar_iana_id, created_on, expires_on, statuses, abuse_email, contact_email, registrant, nameservers, "
        "field_sources, disagreements FROM app.registration_snapshot WHERE domain_id = %s ORDER BY id DESC LIMIT 1",
        (domain_id,)).fetchone()
    reg = None
    if r is not None:
        values = dict(zip(REG_KEYS, (r[5], r[6], r[7].isoformat() if r[7] else None,
                                     r[8].isoformat() if r[8] else None, list(r[9] or []), r[10], r[11], r[12],
                                     list(r[13] or []))))
        reg = {"rdap_status": r[0], "rdap_detail": r[1], "whois_status": r[2], "whois_detail": r[3],
               "queried_at": r[4], "values": values, "sources": r[14] or {}, "disagreements": r[15] or {}}
    ips = []
    if dns is not None:
        for ip in (dns["a"] + dns["aaaa"])[:4]:
            row = conn.execute(
                "SELECT host(ip), status::text, detail, queried_at, network, handle, ip_range, org, country, asn, "
                "as_name, abuse_email FROM app.ip_snapshot WHERE ip = %s ORDER BY (status = 'ok') DESC, id DESC "
                "LIMIT 1", (ip,)).fetchone()
            if row:
                ips.append(dict(zip(("ip", "status", "detail", "queried_at", "network", "handle", "range", "org",
                                     "country", "asn", "as_name", "abuse_email"), row)))
    t = conn.execute(
        "SELECT c.id, c.finished_at, c.tls FROM app.capture c JOIN app.capture_job j ON j.id = c.job_id "
        "WHERE (j.indicator_id = %s OR j.indicator_id IN (SELECT indicator_id FROM app.url WHERE domain_id = %s)) "
        "AND c.tls IS NOT NULL ORDER BY c.id DESC LIMIT 1", (domain_id, domain_id)).fetchone()
    tls = {"capture_id": t[0], "observed_at": t[1], "tls": t[2]} if t else None
    markers = [tuple(m) for m in conn.execute(
        "SELECT kind, value, cdn_name FROM cfg.cdn_marker WHERE active ORDER BY id").fetchall()]
    fields = build_profile(dns=dns, reg=reg, ips=ips, tls=tls, history=history, markers=markers)
    return {
        "domain": name, "registrable": registrable, "fields": fields,
        "disagreements": (reg or {}).get("disagreements", {}),
        "lookups": {
            "dns": {"status": dns["status"], "detail": dns["detail"], "at": _iso(dns["queried_at"])} if dns else None,
            "rdap": {"status": reg["rdap_status"], "detail": reg["rdap_detail"], "at": _iso(reg["queried_at"])}
            if reg else None,
            "whois": {"status": reg["whois_status"], "detail": reg["whois_detail"], "at": _iso(reg["queried_at"])}
            if reg else None,
            "ips": [{"ip": i["ip"], "status": i["status"], "detail": i["detail"], "at": _iso(i["queried_at"])}
                    for i in ips],
            "history_count": len(history),
        },
        "cdn_list": "PLACEHOLDER - NOT THE OFFICIAL SCHEMA",
    }
