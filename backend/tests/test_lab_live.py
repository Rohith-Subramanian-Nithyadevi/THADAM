"""F03 scam lab, against the running lab containers (scripts/test.ps1 starts them).

The tests container joins the internal `lab` network. Lab names are resolved only through the lab DNS.
"""

import json
import os
import socket
import ssl
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

import pytest
from dnslib import QTYPE, RCODE, DNSRecord

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))

from labkit import catalog  # noqa: E402

pytestmark = pytest.mark.lab

SERVING = [h for h in catalog.ALL_HOSTS if h.failure != "DNS resolution failure"]
DNS_FAIL = next(h for h in catalog.ALL_HOSTS if h.failure == "DNS resolution failure")


def dns(name: str, qtype: str = "A") -> DNSRecord:
    q = DNSRecord.question(name, qtype)
    return DNSRecord.parse(q.send(catalog.INFRA_IP, 53, timeout=3))


def a_record(name: str) -> str:
    reply = dns(name)
    assert RCODE[reply.header.rcode] == "NOERROR", name
    return str(next(r.rdata for r in reply.rr if r.rtype == QTYPE.A))


def http(host: str, path: str = "/", *, https=False, headers=None, timeout=5, method="GET"):
    """Request a lab page by name, connecting to the address the lab DNS gave (no system resolver)."""
    import http.client

    ip = a_record(host)
    sock = socket.create_connection((ip, 443 if https else 80), timeout=timeout)
    if https:
        # Certificate checked against the lab CA, for the host name (SNI), not the IP.
        sock = ssl.create_default_context(cadata=lab_ca_pem()).wrap_socket(sock, server_hostname=host)
    conn = http.client.HTTPConnection(host, timeout=timeout)
    conn.sock = sock
    try:
        conn.request(method, path, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read().decode("utf-8", "replace")
    finally:
        conn.close()


_CA = {}


def lab_ca_pem() -> str:
    if "pem" not in _CA:
        with urllib.request.urlopen(f"http://{catalog.INFRA_IP}/ca.pem", timeout=5) as r:
            _CA["pem"] = r.read().decode()
    return _CA["pem"]


# ------------------------------------------------------------------ DNS

@pytest.mark.parametrize("host", [h.name for h in SERVING])
def test_every_serving_host_resolves_through_lab_dns(host):
    assert a_record(host) == catalog.WEB_IP
    assert RCODE[dns(host, "NS").header.rcode] == "NOERROR"
    assert any(r.rtype == QTYPE.MX for r in dns(host, "MX").rr)


def test_dns_failure_fixture_is_nxdomain():
    assert RCODE[dns(DNS_FAIL.name).header.rcode] == "NXDOMAIN"


def test_lab_dns_never_answers_for_real_names():
    reply = dns("example.com")
    assert RCODE[reply.header.rcode] == "REFUSED"
    assert not reply.rr


def test_lab_names_are_unknown_to_the_normal_resolver():
    """'Via lab DNS only': Docker's own DNS must not know the lab names."""
    for host in [h.name for h in SERVING][:5]:
        with pytest.raises(socket.gaierror):
            socket.getaddrinfo(host, 80)


# ------------------------------------------------------------------ web

@pytest.mark.parametrize("host", [s.name for s in catalog.SCAM_SITES])
def test_scam_sites_answer_over_http_and_https(host):
    ua = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/140 Mobile", "Accept-Language": "ta-IN,en;q=0.8"}
    status, _, body = http(host, headers=ua)
    assert status == 200 and "SYNTHETIC" in body
    status, _, body = http(host, https=True, headers=ua)
    assert status == 200 and "SYNTHETIC" in body


@pytest.mark.parametrize("failure,status", [
    ("Page unavailable", 404), ("Login required", 302), ("Private profile", 200), ("Account suspended", 200),
    ("Access denied", 403), ("CAPTCHA/bot protection", 403), ("Geo-blocked", 451), ("Domain expired", 200),
])
def test_failure_fixtures_answer_as_designed(failure, status):
    host = next(f.name for f in catalog.FAILURE_FIXTURES if f.failure == failure)
    got, headers, body = http(host)
    assert got == status
    assert "SYNTHETIC" in body


def test_timeout_fixture_never_answers_in_time():
    host = next(f.name for f in catalog.FAILURE_FIXTURES if f.failure == "Timeout")
    start = time.monotonic()
    with pytest.raises((socket.timeout, TimeoutError)):
        http(host, timeout=3)
    assert time.monotonic() - start >= 2.5


def test_lab_refuses_submissions():
    host = catalog.SCAM_SITES[7].name  # fake bank KYC form
    status, _, _ = http(host, "/", method="POST")
    assert status == 405


def test_changing_upi_page_rotates_by_lab_time():
    host = next(s.name for s in catalog.SCAM_SITES if s.kind == "changing-UPI page")
    a = http(host, headers={"X-Lab-Time": "1800000000"})[2]
    b = http(host, headers={"X-Lab-Time": str(1800000000 + 300)})[2]
    ua = [u for u in catalog.UPI_IDS if u in a]
    ub = [u for u in catalog.UPI_IDS if u in b]
    assert len(ua) == len(ub) == 1 and ua != ub


# ------------------------------------------------------------------ RDAP and WHOIS

@pytest.mark.parametrize("host", [h.name for h in SERVING])
def test_rdap_record_for_every_serving_host(host):
    with urllib.request.urlopen(f"http://{catalog.INFRA_IP}/domain/{host}", timeout=5) as r:
        assert r.headers["Content-Type"].startswith("application/rdap+json")
        doc = json.load(r)
    assert doc["objectClassName"] == "domain" and doc["ldhName"] == host
    events = {e["eventAction"]: e["eventDate"][:10] for e in doc["events"]}
    reg = catalog.registration(host)
    assert events["registration"] == reg["created"].isoformat()
    assert events["expiration"] == reg["expires"].isoformat()
    registrar = next(e for e in doc["entities"] if "registrar" in e["roles"])
    assert "SYNTHETIC" in json.dumps(registrar)
    abuse = next(e for e in registrar["entities"] if "abuse" in e["roles"])
    assert reg["abuse_email"] in json.dumps(abuse)
    assert [n["ldhName"] for n in doc["nameservers"]] == reg["nameservers"]
    assert any("SYNTHETIC" in r.get("description", [""])[0] for r in doc.get("remarks", []))


def test_rdap_expired_fixture_is_expired():
    host = next(f.name for f in catalog.FAILURE_FIXTURES if f.failure == "Domain expired")
    with urllib.request.urlopen(f"http://{catalog.INFRA_IP}/domain/{host}", timeout=5) as r:
        doc = json.load(r)
    expiry = next(e["eventDate"] for e in doc["events"] if e["eventAction"] == "expiration")
    assert date.fromisoformat(expiry[:10]) < date.today()


def test_rdap_unknown_domain_is_404():
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(f"http://{catalog.INFRA_IP}/domain/{DNS_FAIL.name}", timeout=5)
    assert err.value.code == 404


def whois(name: str) -> str:
    with socket.create_connection((catalog.INFRA_IP, 43), timeout=5) as s:
        s.sendall(name.encode() + b"\r\n")
        chunks = []
        while data := s.recv(4096):
            chunks.append(data)
    return b"".join(chunks).decode()


def test_whois_matches_rdap():
    host = catalog.SCAM_SITES[0].name
    text = whois(host)
    reg = catalog.registration(host)
    assert f"Domain Name: {host.upper()}" in text
    assert reg["registrar"] in text
    assert reg["created"].isoformat() in text and reg["expires"].isoformat() in text
    assert "SYNTHETIC" in text


def test_whois_unknown_domain():
    assert "No match" in whois(DNS_FAIL.name)


# ------------------------------------------------------------------ F10 additions (SYNTHETIC)

def test_cdn_site_answers_with_a_cname_then_the_address():
    host, edge = next(iter(catalog.CDN_HOSTS.items()))
    rr = dns(host).rr
    assert [QTYPE[r.rtype] for r in rr] == ["CNAME", "A"]
    assert str(rr[0].rdata).rstrip(".") == edge and str(rr[1].rdata) == catalog.WEB_IP


def test_whois_disagrees_with_rdap_on_purpose_for_one_site():
    host = next(iter(catalog.WHOIS_DIFFERS))
    text = whois(host)
    reg, other = catalog.registration(host), catalog.whois_registration(host)
    assert other["registrar"] in text and reg["registrar"] not in text
    assert other["created"].isoformat() in text and reg["created"].isoformat() not in text


@pytest.mark.parametrize("addr", [catalog.WEB_IP, catalog.INFRA_IP])
def test_ip_rdap_for_lab_addresses(addr):
    with urllib.request.urlopen(f"http://{catalog.INFRA_IP}/ip/{addr}", timeout=5) as r:
        doc = json.load(r)
    net = catalog.ip_network(addr)
    assert doc["objectClassName"] == "ip network" and doc["startAddress"] == net["start"]
    assert doc["arin_originas0_originautnums"] == [net["asn"]] and net["org"] in json.dumps(doc)
    with urllib.request.urlopen(f"http://{catalog.INFRA_IP}/autnum/{net['asn']}", timeout=5) as r:
        assert json.load(r)["name"] == catalog.AUTNUMS[net["asn"]]


def test_ip_rdap_outside_the_lab_is_404():
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(f"http://{catalog.INFRA_IP}/ip/8.8.8.8", timeout=5)
    assert err.value.code == 404
