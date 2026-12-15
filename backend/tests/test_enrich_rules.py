"""F10 rules (app/enrich.py) without network or database: parsing, merging, CDN and the 18 PS (e) fields."""

import json
from datetime import datetime, timezone

import pytest

from app import enrich as E

AT = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)

PS_E = ("Domain registrar", "Registration details", "Domain creation date", "Domain expiry date", "Domain status",
        "Abuse contact email", "Legal/contact email, where available", "DNS information", "Nameservers",
        "MX records", "Resolved IP address", "Hosting provider/organisation", "ASN",
        "CDN/proxy information, where available", "SSL/TLS certificate information", "Certificate issuer",
        "Certificate validity", "Historical DNS/IP information, where authorised sources are available")

RDAP = {
    "objectClassName": "domain", "ldhName": "shop.test", "status": ["client transfer prohibited"],
    "events": [{"eventAction": "registration", "eventDate": "2026-11-18T00:00:00Z"},
               {"eventAction": "expiration", "eventDate": "2027-11-18T00:00:00Z"}],
    "entities": [
        {"roles": ["registrar"], "publicIds": [{"type": "IANA Registrar ID", "identifier": "9991"}],
         "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Lab Registrar One (SYNTHETIC)"]]],
         "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["fn", {}, "text", "Abuse"],
                                                                   ["email", {}, "text", "abuse@reg-one.test"]]]}]},
        {"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", ""],
                                                           ["org", {}, "text", "Privacy service (SYNTHETIC)"]]]},
    ],
    "nameservers": [{"ldhName": "NS1.LAB-DNS.TEST"}, {"ldhName": "ns2.lab-dns.test."}],
}
WHOIS = ("Domain Name: SHOP.TEST\r\nRegistrar: Lab Registrar One (SYNTHETIC)\r\nRegistrar IANA ID: 9991\r\n"
         "Registrar Abuse Contact Email: abuse@reg-one.test\r\nCreation Date: 2026-11-18T00:00:00Z\r\n"
         "Registry Expiry Date: 2027-11-18T00:00:00Z\r\nDomain Status: clientTransferProhibited\r\n"
         "Name Server: NS1.LAB-DNS.TEST\r\nName Server: NS2.LAB-DNS.TEST\r\n"
         "Registrant Organization: Privacy service (SYNTHETIC)\r\n>>> SYNTHETIC <<<\r\n")


def test_the_field_list_is_the_ps_list_in_order():
    assert E.PS_E_FIELDS == PS_E and len(E.PS_E_FIELDS) == 18


# ------------------------------------------------------------------ parsing

def test_rdap_domain_parsed():
    got = E.parse_rdap_domain(RDAP)
    assert got["registrar"] == "Lab Registrar One (SYNTHETIC)" and got["registrar_iana_id"] == "9991"
    assert got["created"] == "2026-11-18" and got["expires"] == "2027-11-18"
    assert got["statuses"] == ["client transfer prohibited"]
    assert got["abuse_email"] == "abuse@reg-one.test" and got["contact_email"] is None
    assert got["registrant"] == "Privacy service (SYNTHETIC)"
    assert got["nameservers"] == ["ns1.lab-dns.test", "ns2.lab-dns.test"]


def test_rdap_contact_email_from_registrant_or_admin():
    doc = json.loads(json.dumps(RDAP))
    doc["entities"].append({"roles": ["administrative"], "vcardArray": ["vcard", [["email", {}, "text",
                                                                                  "legal@shop.test"]]]})
    assert E.parse_rdap_domain(doc)["contact_email"] == "legal@shop.test"


def test_whois_parsed_like_rdap():
    got = E.parse_whois(WHOIS)
    assert got == {**E.parse_rdap_domain(RDAP), "statuses": ["client transfer prohibited"]}


def test_whois_no_match_is_none():
    assert E.parse_whois('No match for "X.TEST".\r\n') is None


def test_status_names_are_compared_in_one_form():
    assert E.norm_status("clientTransferProhibited") == E.norm_status("client transfer prohibited")


def test_hostile_rdap_does_not_crash():
    for doc in ({}, {"entities": "x"}, {"events": [{"eventDate": 5}]}, {"entities": [{"vcardArray": ["vcard", 3]}]},
                {"nameservers": [None, {"ldhName": 7}]}, []):
        got = E.parse_rdap_domain(doc)
        assert got["registrar"] is None and got["created"] is None


def test_long_values_are_cut():
    doc = json.loads(json.dumps(RDAP))
    doc["entities"][0]["vcardArray"][1][1][3] = "R" * 5000
    assert len(E.parse_rdap_domain(doc)["registrar"]) <= 300


# ------------------------------------------------------------------ merge

def test_merge_prefers_rdap_and_says_where_each_field_came_from():
    rdap, whois = E.parse_rdap_domain(RDAP), E.parse_whois(WHOIS)
    rdap["abuse_email"] = None
    values, sources, disagree = E.merge_registration(rdap, AT, whois, AT)
    assert values["registrar"] == "Lab Registrar One (SYNTHETIC)" and sources["registrar"]["source"] == "rdap"
    assert values["abuse_email"] == "abuse@reg-one.test" and sources["abuse_email"]["source"] == "whois"
    assert disagree == {}


def test_merge_flags_a_disagreement_and_keeps_both_values():
    whois = E.parse_whois(WHOIS.replace("2026-11-18", "2025-09-14").replace("Registrar: Lab Registrar One",
                                                                            "Registrar: Other Names"))
    values, sources, disagree = E.merge_registration(E.parse_rdap_domain(RDAP), AT, whois, AT)
    assert set(disagree) == {"registrar", "created"}
    assert disagree["created"] == {"rdap": "2026-11-18", "whois": "2025-09-14"}
    assert values["created"] == "2026-11-18" and sources["created"]["source"] == "rdap"


def test_merge_ignores_case_and_trailing_dots_in_nameservers():
    whois = E.parse_whois(WHOIS.replace("NS1.LAB-DNS.TEST", "ns1.lab-dns.test."))
    assert E.merge_registration(E.parse_rdap_domain(RDAP), AT, whois, AT)[2] == {}


def test_merge_ignores_how_a_status_is_spaced_or_cased():
    """Some WHOIS servers run the EPP status word together in lower case; that is not a disagreement."""
    whois = E.parse_whois(WHOIS.replace("clientTransferProhibited", "clienttransferprohibited"))
    rdap = E.parse_rdap_domain(RDAP)
    assert "clienttransferprohibited" in "".join(whois["statuses"]).replace(" ", "")
    assert E.merge_registration(rdap, AT, whois, AT)[2] == {}
    other = E.parse_whois(WHOIS.replace("clientTransferProhibited", "serverHold"))
    assert "statuses" in E.merge_registration(rdap, AT, other, AT)[2]


def test_merge_with_one_side_missing():
    values, sources, disagree = E.merge_registration(None, None, E.parse_whois(WHOIS), AT)
    assert values["registrar"] and sources["registrar"]["source"] == "whois" and disagree == {}
    values, sources, _ = E.merge_registration(None, None, None, None)
    assert all(v in (None, []) for v in values.values()) and sources == {}


@pytest.mark.parametrize("registrant, expected", [
    ("Privacy service (SYNTHETIC)", True), ("REDACTED FOR PRIVACY", True), ("Domains By Proxy, LLC", True),
    ("Shop Traders Pvt Ltd", False), (None, None),
])
def test_privacy_protected(registrant, expected):
    assert E.privacy_protected(registrant) is expected


# ------------------------------------------------------------------ IP and CDN

IP_DOC = {"objectClassName": "ip network", "handle": "LAB-NET-1", "name": "LAB-HOSTING-NET",
          "startAddress": "10.231.203.0", "endAddress": "10.231.203.127", "country": "IN",
          "arin_originas0_originautnums": [64512],
          "entities": [{"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Lab Hosting (SYNTHETIC)"]]],
                        "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text",
                                                                                     "abuse@lab-hosting.test"]]]}]}]}


def test_ip_rdap_parsed():
    got = E.parse_rdap_ip(IP_DOC)
    assert got == {"network": "LAB-HOSTING-NET", "handle": "LAB-NET-1", "range": "10.231.203.0 - 10.231.203.127",
                   "org": "Lab Hosting (SYNTHETIC)", "country": "IN", "asn": 64512,
                   "abuse_email": "abuse@lab-hosting.test"}


def test_ip_rdap_without_origin_as_gives_no_asn():
    doc = {k: v for k, v in IP_DOC.items() if k != "arin_originas0_originautnums"}
    assert E.parse_rdap_ip(doc)["asn"] is None


def test_ip_rdap_ignores_an_origin_as_that_is_not_a_number():
    for bad in ([True, 64512], ["64512", 64512], [-1, 64512], [2 ** 32, 64512]):
        assert E.parse_rdap_ip({**IP_DOC, "arin_originas0_originautnums": bad})["asn"] == 64512, bad


MARKERS = [("cname_suffix", "edge.lab-cdn.test", "Lab CDN (SYNTHETIC)"), ("org_keyword", "cloudflare", "Cloudflare")]


def test_cdn_by_cname():
    assert E.detect_cdn(["shop.edge.lab-cdn.test"], [], MARKERS) == ("yes", "Lab CDN (SYNTHETIC)",
                                                                     "name points to shop.edge.lab-cdn.test")


def test_cdn_by_network_owner():
    state, name, why = E.detect_cdn([], ["Cloudflare, Inc."], MARKERS)
    assert (state, name) == ("yes", "Cloudflare") and "Cloudflare, Inc." in why


def test_cdn_suffix_must_match_a_whole_label():
    assert E.detect_cdn(["shop.notedge.lab-cdn.test.evil.test"], [], MARKERS)[0] == "none"
    assert E.detect_cdn(["xedge.lab-cdn.test"], [], MARKERS)[0] == "none"


def test_no_cdn_is_said_carefully():
    state, name, why = E.detect_cdn([], ["Lab Hosting (SYNTHETIC)"], MARKERS)
    assert state == "none" and name is None and "PLACEHOLDER" in why


# ------------------------------------------------------------------ the 18 fields

def dns_ok(**kw):
    return {"status": "ok", "detail": None, "queried_at": AT, "resolver": "lab DNS 10.231.203.53",
            "a": ["10.231.203.80"], "aaaa": [], "cname": [], "ns": ["ns1.lab-dns.test", "ns2.lab-dns.test"],
            "mx": [{"preference": 10, "host": "mx.lab-mail.test"}], "txt": [], "soa": None, **kw}


def reg_ok(**kw):
    values, sources, disagree = E.merge_registration(E.parse_rdap_domain(RDAP), AT, E.parse_whois(WHOIS), AT)
    return {"rdap_status": "ok", "rdap_detail": None, "whois_status": "ok", "whois_detail": None, "queried_at": AT,
            "values": values, "sources": sources, "disagreements": disagree, **kw}


IP_OK = {"ip": "10.231.203.80", "status": "ok", "detail": None, "queried_at": AT, **E.parse_rdap_ip(IP_DOC),
         "as_name": "LAB-HOSTING-AS (SYNTHETIC)"}
TLS = {"capture_id": 7, "observed_at": AT, "tls": {"checked": True, "valid": True, "trust": "lab CA (SYNTHETIC)",
       "protocol": "TLSv1.3", "subject": {"commonName": "shop.test"}, "issuer": {"commonName": "THADAM Lab CA (SYNTHETIC)"},
       "not_before": "Dec 12 00:00:00 2026 GMT", "not_after": "Dec 12 00:00:00 2027 GMT", "san": ["shop.test"]}}


def profile(**kw):
    args = dict(dns=dns_ok(), reg=reg_ok(), ips=[IP_OK], tls=TLS, history=[dns_ok()], markers=MARKERS)
    args.update(kw)
    return {f["field"]: f for f in E.build_profile(**args)}


def test_profile_has_every_field_in_ps_order():
    fields = E.build_profile(dns=dns_ok(), reg=reg_ok(), ips=[IP_OK], tls=TLS, history=[dns_ok()], markers=MARKERS)
    assert [f["field"] for f in fields] == list(PS_E)
    for f in fields:
        assert f["state"] in ("available", "none", "unknown")
        assert set(f) >= {"field", "state", "value", "source", "at", "reason"}
        if f["state"] != "available":
            assert f["reason"], f


def test_full_profile_values():
    p = profile()
    assert p["Domain registrar"]["value"] == "Lab Registrar One (SYNTHETIC)"
    assert p["Domain registrar"]["source"] == "rdap"
    assert p["Domain creation date"]["value"] == "2026-11-18"
    assert p["Domain status"]["value"] == ["client transfer prohibited"]
    assert p["Registration details"]["value"]["privacy_protected"] is True
    assert p["Legal/contact email, where available"]["state"] == "none"
    assert p["Nameservers"]["value"] == ["ns1.lab-dns.test", "ns2.lab-dns.test"]
    assert p["MX records"]["value"] == ["10 mx.lab-mail.test"]
    assert p["Resolved IP address"]["value"] == ["10.231.203.80"]
    assert p["Hosting provider/organisation"]["value"] == ["10.231.203.80: Lab Hosting (SYNTHETIC)"]
    assert p["ASN"]["value"] == ["AS64512 LAB-HOSTING-AS (SYNTHETIC)"]
    assert p["CDN/proxy information, where available"]["state"] == "none"
    assert p["Certificate issuer"]["value"] == "THADAM Lab CA (SYNTHETIC)"
    assert p["Certificate validity"]["value"]["valid"] is True
    assert p["SSL/TLS certificate information"]["source"] == "capture 7"


def test_offline_gives_unknown_with_the_reason_never_not_found():
    off = {"status": "offline", "detail": "network mode is offline", "queried_at": AT}
    reg = {"rdap_status": "offline", "rdap_detail": "network mode is offline", "whois_status": "offline",
           "whois_detail": "network mode is offline", "queried_at": AT, "values": E.merge_registration(None, None, None,
                                                                                                    None)[0],
           "sources": {}, "disagreements": {}}
    fields = E.build_profile(dns={**off, **{k: [] for k in ("a", "aaaa", "cname", "ns", "txt")}, "mx": [], "soa": None},
                             reg=reg, ips=[], tls=None, history=[], markers=MARKERS)
    for f in fields:
        assert f["state"] == "unknown", f
        assert "offline" in f["reason"] or "no certificate" in f["reason"] or "no lookup" in f["reason"], f
    text = json.dumps(fields).lower()
    assert "not found" not in text


def test_nothing_looked_up_yet_is_unknown():
    for f in E.build_profile(dns=None, reg=None, ips=[], tls=None, history=[], markers=MARKERS):
        assert f["state"] == "unknown" and f["reason"]


def test_nxdomain_is_an_answer_not_unknown():
    p = profile(dns=dns_ok(status="no_record", detail="the name does not exist (NXDOMAIN)", a=[], ns=[], mx=[]),
                ips=[])
    assert p["DNS information"]["state"] == "none" and "NXDOMAIN" in p["DNS information"]["reason"]
    assert p["Resolved IP address"]["state"] == "none"


def test_no_mx_is_none():
    assert profile(dns=dns_ok(mx=[]))["MX records"]["state"] == "none"


def test_dns_timeout_is_unknown():
    p = profile(dns=dns_ok(status="timeout", detail="no answer in 5 s", a=[], ns=[], mx=[]), ips=[])
    for name in ("DNS information", "Nameservers", "MX records", "Resolved IP address"):
        assert p[name]["state"] == "unknown" and "5 s" in p[name]["reason"]


def test_registry_has_no_record():
    reg = reg_ok(rdap_status="no_record", rdap_detail="RDAP: no such domain (404)", whois_status="no_record",
                 whois_detail="WHOIS: no match", values=E.merge_registration(None, None, None, None)[0], sources={})
    p = profile(reg=reg)
    assert p["Domain registrar"]["state"] == "none" and "404" in p["Domain registrar"]["reason"]


def test_disagreement_is_shown_on_the_field():
    whois = E.parse_whois(WHOIS.replace("2026-11-18", "2025-09-14"))
    values, sources, disagree = E.merge_registration(E.parse_rdap_domain(RDAP), AT, whois, AT)
    p = profile(reg=reg_ok(values=values, sources=sources, disagreements=disagree))
    f = p["Domain creation date"]
    assert f["disagreement"] == {"rdap": "2026-11-18", "whois": "2025-09-14"}
    assert "disagreement" not in p["Domain registrar"] or not p["Domain registrar"]["disagreement"]


def test_ip_lookup_failure_is_unknown_for_hosting_and_asn():
    bad = {"ip": "10.231.203.80", "status": "timeout", "detail": "no answer in 5 s", "queried_at": AT}
    p = profile(ips=[bad])
    assert p["Hosting provider/organisation"]["state"] == "unknown"
    assert p["ASN"]["state"] == "unknown" and "5 s" in p["ASN"]["reason"]


def test_no_origin_as_is_unknown_not_none():
    p = profile(ips=[{**IP_OK, "asn": None, "as_name": None}])
    assert p["ASN"]["state"] == "unknown"


def test_certificate_check_failed_or_missing():
    p = profile(tls={"capture_id": 3, "observed_at": AT, "tls": {"checked": False, "reason": "no connection"}})
    assert p["Certificate issuer"]["state"] == "unknown" and "no connection" in p["Certificate issuer"]["reason"]
    bad = {"capture_id": 4, "observed_at": AT, "tls": {"checked": True, "valid": False, "trust": "system",
                                                       "error": "certificate has expired"}}
    p = profile(tls=bad)
    assert p["Certificate validity"]["state"] == "available"
    assert p["Certificate validity"]["value"]["valid"] is False and "expired" in p["Certificate validity"]["value"]["error"]


def test_history_counts_our_own_lookups_and_ip_changes():
    old = dns_ok(a=["10.231.203.90"], queried_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    p = profile(history=[old, dns_ok()])
    h = p["Historical DNS/IP information, where authorised sources are available"]
    assert h["state"] == "available" and h["source"].startswith("THADAM")
    assert h["value"]["lookups"] == 2
    assert [c["a"] for c in h["value"]["address_sets"]] == [["10.231.203.90"], ["10.231.203.80"]]


def test_cdn_unknown_when_dns_unknown():
    p = profile(dns=dns_ok(status="timeout", detail="no answer", a=[], ns=[], mx=[]), ips=[])
    assert p["CDN/proxy information, where available"]["state"] == "unknown"
