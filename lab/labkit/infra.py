"""lab-infra: DNS (port 53, UDP and TCP), RDAP over HTTP (port 80), WHOIS (port 43) and the lab CA.

All answers come from labkit.catalog and are SYNTHETIC. The DNS answers only for `.test` names in the
catalog and refuses everything else: it never forwards a query, so nothing leaves the lab.
"""

from __future__ import annotations

import json
import logging
import os
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dnslib import AAAA, MX, NS, QTYPE, RCODE, RR, SOA, A
from dnslib.server import BaseResolver, DNSLogger, DNSServer

from . import ca, catalog

log = logging.getLogger("lab-infra")
TTL = 300
SOA_RECORD = SOA(catalog.NAMESERVERS[0], "hostmaster.lab-dns.test", (2026121201, 3600, 600, 86400, 300))


def _zone() -> dict[str, str]:
    """Every name the lab DNS knows, with its address."""
    names = {}
    for host in catalog.ALL_HOSTS:
        if host.failure == "DNS resolution failure":
            continue
        names[host.name] = names[f"www.{host.name}"] = catalog.WEB_IP
    for name in catalog.INFRA_NAMES:
        names[name] = catalog.INFRA_IP
    return names


class LabResolver(BaseResolver):
    def __init__(self):
        self.zone = _zone()

    def resolve(self, request, handler):
        reply = request.reply()
        qname = request.q.qname
        name = str(qname).rstrip(".").lower()
        qtype = QTYPE[request.q.qtype]
        if not name.endswith(".test") and name != "test":
            reply.header.rcode = RCODE.REFUSED  # not ours, and we never forward
            return reply
        if name not in self.zone:
            reply.header.rcode = RCODE.NXDOMAIN
            reply.add_auth(RR("test", QTYPE.SOA, rdata=SOA_RECORD, ttl=TTL))
            return reply
        if qtype in ("A", "ANY"):
            reply.add_answer(RR(qname, QTYPE.A, rdata=A(self.zone[name]), ttl=TTL))
        if qtype in ("NS", "ANY"):
            for ns in catalog.NAMESERVERS:
                reply.add_answer(RR(qname, QTYPE.NS, rdata=NS(ns), ttl=TTL))
        if qtype in ("MX", "ANY") and name not in catalog.INFRA_NAMES:
            reply.add_answer(RR(qname, QTYPE.MX, rdata=MX(catalog.MAIL_HOST, 10), ttl=TTL))
        if qtype == "SOA":
            reply.add_answer(RR(qname, QTYPE.SOA, rdata=SOA_RECORD, ttl=TTL))
        if qtype == "AAAA":
            _ = AAAA  # no IPv6 in the lab: empty NOERROR answer
        return reply


# ------------------------------------------------------------------ RDAP (RFC 9083 shapes)

def rdap_domain(name: str) -> dict | None:
    reg = catalog.registration(name)
    if reg is None:
        return None
    vcard = lambda fn, email, tel: ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", fn],  # noqa: E731
                                              ["email", {}, "text", email], ["tel", {}, "uri", f"tel:{tel}"]]]
    return {
        "rdapConformance": ["rdap_level_0"],
        "objectClassName": "domain",
        "handle": f"LAB-{name.split('.')[0].upper()}",
        "ldhName": name,
        "status": reg["status"],
        "events": [
            {"eventAction": "registration", "eventDate": f"{reg['created'].isoformat()}T00:00:00Z"},
            {"eventAction": "expiration", "eventDate": f"{reg['expires'].isoformat()}T00:00:00Z"},
            {"eventAction": "last update of RDAP database", "eventDate": "2026-12-12T00:00:00Z"},
        ],
        "entities": [
            {"objectClassName": "entity", "roles": ["registrar"],
             "publicIds": [{"type": "IANA Registrar ID", "identifier": reg["registrar_iana_id"]}],
             "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", reg["registrar"]]]],
             "entities": [{"objectClassName": "entity", "roles": ["abuse"],
                           "vcardArray": vcard("Abuse desk (SYNTHETIC)", reg["abuse_email"], reg["abuse_phone"])}]},
            {"objectClassName": "entity", "roles": ["registrant"],
             "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", ""],
                                      ["org", {}, "text", reg["registrant_org"]]]]},
        ],
        "nameservers": [{"objectClassName": "nameserver", "ldhName": ns} for ns in reg["nameservers"]],
        "secureDNS": {"delegationSigned": False},
        "remarks": [{"title": "SYNTHETIC", "description": ["SYNTHETIC record served by the THADAM scam lab. "
                                                           "Not a real registry."]}],
    }


def whois_text(name: str) -> str:
    reg = catalog.registration(name.strip().lower())
    if reg is None:
        return f'No match for "{name.strip().upper()}".\r\n>>> SYNTHETIC lab WHOIS <<<\r\n'
    lines = [
        f"Domain Name: {reg['domain'].upper()}",
        f"Registrar: {reg['registrar']}",
        f"Registrar IANA ID: {reg['registrar_iana_id']}",
        f"Registrar Abuse Contact Email: {reg['abuse_email']}",
        f"Registrar Abuse Contact Phone: {reg['abuse_phone']}",
        f"Creation Date: {reg['created'].isoformat()}T00:00:00Z",
        f"Registry Expiry Date: {reg['expires'].isoformat()}T00:00:00Z",
        *[f"Domain Status: {s.replace(' ', '')}" for s in reg["status"]],
        *[f"Name Server: {ns.upper()}" for ns in reg["nameservers"]],
        f"Registrant Organization: {reg['registrant_org']}",
        ">>> SYNTHETIC record served by the THADAM scam lab. Not a real registry. <<<",
    ]
    return "\r\n".join(lines) + "\r\n"


class RdapHandler(BaseHTTPRequestHandler):
    server_version = "lab-rdap (SYNTHETIC)"
    sys_version = ""
    ca_pem: bytes = b""

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/health":
            return self._send(200, b"ok", "text/plain")
        if path == "/ca.pem":
            return self._send(200, self.ca_pem, "application/x-pem-file")
        if path.startswith("/domain/"):
            doc = rdap_domain(path.removeprefix("/domain/").lower())
            if doc:
                return self._send(200, json.dumps(doc, indent=1).encode(), "application/rdap+json")
        self._send(404, json.dumps({"errorCode": 404, "title": "Not found (SYNTHETIC lab RDAP)"}).encode(),
                   "application/rdap+json")

    do_HEAD = do_GET

    def log_message(self, fmt, *args):
        log.info("rdap %s", fmt % args)


class WhoisHandler(socketserver.StreamRequestHandler):
    timeout = 10

    def handle(self):
        query = self.rfile.readline(256).decode("ascii", "replace")
        log.info("whois %s", query.strip())
        self.wfile.write(whois_text(query).encode())


class _ThreadingTCP(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    private_dir = Path(os.environ.get("LAB_CA_PRIVATE", "/ca"))
    tls_dir = Path(os.environ.get("LAB_TLS_DIR", "/tls"))
    serving = [h.name for h in catalog.ALL_HOSTS if h.failure != "DNS resolution failure"]
    ca.ensure(private_dir, tls_dir, serving)
    RdapHandler.ca_pem = (tls_dir / "lab-ca.pem").read_bytes()

    quiet = DNSLogger(log="-request,-reply,-truncated,-error,-recv,-send,-data", prefix=False)
    for tcp in (False, True):
        DNSServer(LabResolver(), port=53, address="0.0.0.0", tcp=tcp, logger=quiet).start_thread()
    whois = _ThreadingTCP(("0.0.0.0", 43), WhoisHandler)
    threading.Thread(target=whois.serve_forever, daemon=True).start()
    log.info("lab-infra ready: DNS :53, RDAP :80, WHOIS :43 (SYNTHETIC)")
    ThreadingHTTPServer(("0.0.0.0", 80), RdapHandler).serve_forever()


if __name__ == "__main__":
    main()
