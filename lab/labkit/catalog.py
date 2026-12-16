"""The scam lab's single source of truth: hosts, addresses, registration records and SYNTHETIC identifiers.

Everything here is made up for testing (F03, DECISIONS C12, C16, D23, D24). All names are under `.test`
(RFC 6761: never delegated on the real internet). Phone numbers, UPI IDs, IFSC codes, bank accounts and
wallets used by the lab pages and the NCRP generator come only from the lists below, so they can always be
recognised as SYNTHETIC.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# The lab network (docker-compose.yml, network "lab", internal: no internet).
LAB_SUBNET = "10.231.203.0/24"
INFRA_IP = "10.231.203.53"  # lab-infra: DNS, RDAP, WHOIS, lab CA
WEB_IP = "10.231.203.80"  # lab-web: every lab site (name-based virtual hosts)

# PS section (d) failure types, exact names and order.
PS_FAILURE_TYPES = (
    "Page unavailable", "Login required", "Private profile", "Account suspended", "Access denied",
    "CAPTCHA/bot protection", "Geo-blocked", "Timeout", "Domain expired", "DNS resolution failure",
)


@dataclass(frozen=True)
class Host:
    name: str
    kind: str  # scam-site kind, or "failure fixture"
    failure: str | None = None  # PS (d) failure type for a failure fixture
    created: date | None = None  # registration (lab RDAP / WHOIS)
    expires: date | None = None
    registrar: int = 0  # index into REGISTRARS


SCAM_SITES = (
    Host("quickprofit-trade.test", "fake trading", created=date(2026, 11, 18), expires=date(2027, 11, 18)),
    Host("instaloan-cash.test", "fake loan", created=date(2026, 10, 2), expires=date(2027, 10, 2), registrar=1),
    Host("gov-scheme-subsidy.test", "fake government", created=date(2026, 11, 29), expires=date(2027, 11, 29)),
    Host("echallan-settle.test", "fake e-challan", created=date(2026, 12, 1), expires=date(2027, 12, 1), registrar=1),
    Host("green-garden-tips.test", "cloaked page", created=date(2026, 9, 14), expires=date(2027, 9, 14)),
    Host("daily-notes-blog.test", "injection page", created=date(2026, 8, 20), expires=date(2027, 8, 20), registrar=1),
    Host("festival-deals-shop.test", "changing-UPI page", created=date(2026, 11, 25), expires=date(2027, 11, 25)),
    Host("kyc-update-labbank.test", "fake bank KYC", created=date(2026, 12, 5), expires=date(2027, 12, 5), registrar=1),
    Host("task-earn-daily.test", "fake job/task", created=date(2026, 11, 10), expires=date(2027, 11, 10)),
    Host("refund-helpdesk.test", "fake customer care", created=date(2026, 10, 30), expires=date(2027, 10, 30), registrar=1),
)

_FIXTURE_NAMES = (
    "removed-offer.test", "members-only-club.test", "social-private.test", "social-suspended.test",
    "restricted-portal.test", "bot-check-shop.test", "region-locked-store.test", "slow-response.test",
    "expired-bargains.test", "no-such-host.test",
)


def _fixture(name: str, failure: str) -> Host:
    if failure == "DNS resolution failure":
        return Host(name, "failure fixture", failure)  # not registered, not in DNS
    if failure == "Domain expired":
        return Host(name, "failure fixture", failure, date(2021, 6, 30), date(2026, 6, 30), registrar=1)
    return Host(name, "failure fixture", failure, date(2023, 3, 15), date(2028, 3, 15))


FAILURE_FIXTURES = tuple(_fixture(n, f) for n, f in zip(_FIXTURE_NAMES, PS_FAILURE_TYPES))
ALL_HOSTS = SCAM_SITES + FAILURE_FIXTURES

# F17: one SYNTHETIC site per payment pattern, and the SYNTHETIC gateway and link hosts they use.
_P = dict(created=date(2026, 11, 20), expires=date(2027, 11, 20))
PAYMENT_SITES = tuple(Host(n, k, **_P) for n, k in (
    ("pay-bank.test", "pay bank account"), ("pay-qr.test", "pay QR"), ("pay-qr-noname.test", "pay QR without name"),
    ("pay-picture.test", "pay details in a picture"), ("pay-okay.test", "pay authorised gateway"),
    ("pay-unknown.test", "pay unknown gateway"), ("pay-shadow.test", "pay listed illegal gateway"),
    ("pay-crypto.test", "pay crypto only"), ("pay-gift.test", "pay gift cards"), ("pay-link.test", "pay link hop"),
    ("pay-abroad.test", "pay abroad or cash"), ("quick-collect.test", "pay link landing"),
))
# A TRC-20 address whose 20 bytes are the text "SYNTHETIC-THADAM-LAB": the checksum is right, nobody holds a key for it.
PAYMENT_WALLET = "THZv54wXMe2hKSiFEe8d3H2tsiXRe3GN4D"
PAYMENT_HOSTS = tuple(Host(n, k, **_P) for n, k in (
    ("checkout.okaypay-lab.test", "gateway"), ("secure.fastpay-lab.test", "gateway"), ("pay.shadowpay-lab.test", "gateway"),
    ("go.hoplink-lab.test", "pay link redirect"),
))
SERVED = ALL_HOSTS + PAYMENT_SITES + PAYMENT_HOSTS
HOSTS = {h.name: h for h in SERVED}

# Lab infrastructure names (all answer with INFRA_IP).
NAMESERVERS = ("ns1.lab-dns.test", "ns2.lab-dns.test")
MAIL_HOST = "mx.lab-mail.test"
INFRA_NAMES = NAMESERVERS + (MAIL_HOST, "rdap.lab.test", "whois.lab.test", "feed.lab.test")

# F16: the SYNTHETIC blacklist served at http://feed.lab.test/feeds/blacklist.csv. A listed site, a listed address on a
# site that is not listed itself, and a name no lab site uses. The other lab sites are not on it.
BLACKLIST = (
    ("quickprofit-trade.test", "investment scam (SYNTHETIC)", "2026-12-01T10:00:00Z"),
    ("kyc-update-labbank.test", "bank impersonation (SYNTHETIC)", "2026-12-08T09:30:00Z"),
    ("https://instaloan-cash.test/apply", "loan scam (SYNTHETIC)", "2026-12-02T00:00:00Z"),
    ("pay.gov-scheme-subsidy.test", "fake government (SYNTHETIC)", "2026-12-05T00:00:00Z"),
)

REGISTRARS = (
    {"name": "Lab Registrar One (SYNTHETIC)", "iana_id": "9991", "abuse_email": "abuse@lab-registrar-one.test",
     "abuse_phone": "+91.9000010101"},
    {"name": "Example Names Lab Ltd (SYNTHETIC)", "iana_id": "9992", "abuse_email": "abuse@example-names-lab.test",
     "abuse_phone": "+91.9000010138"},
)


# F10 (SYNTHETIC): one site behind a lab "CDN" (its name is a CNAME to an edge name), one site whose WHOIS
# record disagrees with its RDAP record, and the lab's IP networks and AS (private-use AS numbers, RFC 6996).
CDN_SUFFIX = "edge.lab-cdn.test"
CDN_NAME = "Lab CDN (SYNTHETIC)"
CDN_HOSTS = {"festival-deals-shop.test": f"festival-deals-shop.{CDN_SUFFIX}"}
WHOIS_DIFFERS = {"green-garden-tips.test": {"created": date(2025, 9, 14), "registrar": 1}}
IP_NETWORKS = (
    {"start": "10.231.203.0", "end": "10.231.203.127", "handle": "LAB-NET-1", "name": "LAB-HOSTING-NET",
     "org": "Lab Hosting Pvt Ltd (SYNTHETIC)", "country": "IN", "asn": 64512,
     "abuse_email": "abuse@lab-hosting.test"},
    {"start": "10.231.203.128", "end": "10.231.203.255", "handle": "LAB-NET-2", "name": "LAB-SPARE-NET",
     "org": "Lab Spare Space (SYNTHETIC)", "country": "IN", "asn": 64513, "abuse_email": "abuse@lab-spare.test"},
)
AUTNUMS = {64512: "LAB-HOSTING-AS (SYNTHETIC)", 64513: "LAB-SPARE-AS (SYNTHETIC)"}


def ip_network(addr: str) -> dict | None:
    """The lab RIR's record for an IPv4 address, or None outside the lab networks."""
    import ipaddress

    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return None
    for net in IP_NETWORKS:
        if ipaddress.IPv4Address(net["start"]) <= ip <= ipaddress.IPv4Address(net["end"]):
            return net
    return None


def whois_registration(name: str) -> dict | None:
    """What the lab WHOIS says: the RDAP record, except for the hosts in WHOIS_DIFFERS (on purpose)."""
    reg = registration(name)
    if reg is None or name not in WHOIS_DIFFERS:
        return reg
    change = WHOIS_DIFFERS[name]
    other = REGISTRARS[change["registrar"]]
    return {**reg, "created": change["created"], "registrar": other["name"], "registrar_iana_id": other["iana_id"],
            "abuse_email": other["abuse_email"], "abuse_phone": other["abuse_phone"]}


def registration(name: str) -> dict | None:
    """The lab registry's record for a domain, or None if the name is not registered."""
    host = HOSTS.get(name)
    if host is None or host.created is None:
        return None
    reg = REGISTRARS[host.registrar]
    expired = host.expires < date(2026, 12, 12)
    return {
        "domain": host.name,
        "registrar": reg["name"],
        "registrar_iana_id": reg["iana_id"],
        "abuse_email": reg["abuse_email"],
        "abuse_phone": reg["abuse_phone"],
        "created": host.created,
        "expires": host.expires,
        "status": ["redemption period"] if expired else ["client transfer prohibited"],
        "nameservers": list(NAMESERVERS),
        "registrant_org": "SYNTHETIC lab registrant (privacy service)",
    }


# ------------------------------------------------------------------ SYNTHETIC identifiers (DECISIONS D24)
# Real-format numbers so extraction and redaction are tested properly. They are made up; any match with a
# real subscriber is coincidence. They appear only in lab pages and lab files, which are all marked SYNTHETIC.
PHONES = tuple(f"{prefix}{n:05d}" for prefix in ("90000", "80000", "70000", "63000")
               for n in range(10101, 10101 + 10 * 37, 37))

UPI_HANDLE = "labupi"  # not a handle any real bank or app uses
UPI_IDS = (
    "quickprofit.desk@labupi", "loan.fee.counter@labupi", "subsidy.reg@labupi", "challan.settle@labupi",
    "garden.offers@labupi", "festival.deals1@labupi", "festival.deals2@labupi", "festival.deals3@labupi",
    "festival.deals4@labupi", "kyc.verify.desk@labupi", "task.payout@labupi", "refund.helpdesk@labupi",
)
ROTATING_UPI = UPI_IDS[5:9]  # the changing-UPI page cycles through these every 5 minutes

# "LAB" + letter is meant to look made-up; not checked against the official IFSC list.
# (Real IFSC format: 4-letter bank code, 0, 6-character branch code.)
IFSC_CODES = ("LABB0001234", "LABK0004521", "LABS0007788", "LABU0000415")
BANK_ACCOUNTS = ("50100123456781", "60200987654312", "31000456789023", "12340056781234", "90876543210011")
# Tron-style strings with a made-up body; the checksum is not valid, so they cannot be a real wallet.
WALLETS = ("TLABsyntheticWa11etAddre55000001", "TLABsyntheticWa11etAddre55000002")
# The victim's own side (portal payment table "Victim Account Details" and crypto sender wallet), SYNTHETIC.
VICTIM_ACCOUNTS = ("70300111222331", "70300111222332", "70300111222333", "70300111222334", "70300111222335")
VICTIM_UPI_IDS = ("lab.victim01@labupi", "lab.victim02@labupi", "lab.victim03@labupi", "lab.victim04@labupi")
VICTIM_WALLETS = ("TLABsyntheticVictimWa11et0000001", "TLABsyntheticVictimWa11et0000002")
SOCIAL_HANDLES = ("social-lab.test/quickprofit_signals", "social-lab.test/easyloan_offers",
                  "social-lab.test/daily_task_jobs", "social-lab.test/refund_support_desk")
