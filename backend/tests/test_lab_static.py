"""F03 scam lab: checks that need no running lab (catalog, pages, certificates, NCRP generator).

The lab code lives in lab/labkit (its own image); the tests container reads it from the repository mount.
"""

import csv
import hashlib
import io
import os
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))

from labkit import ca, catalog, ncrp_gen, pages  # noqa: E402

# PS section (d), exact names and order.
PS_FAILURE_TYPES = [
    "Page unavailable", "Login required", "Private profile", "Account suspended", "Access denied",
    "CAPTCHA/bot protection", "Geo-blocked", "Timeout", "Domain expired", "DNS resolution failure",
]
SCAM_KINDS = [
    "fake trading", "fake loan", "fake government", "fake e-challan", "cloaked page", "injection page",
    "changing-UPI page", "fake bank KYC", "fake job/task", "fake customer care",
]
# Owner's Working Reference Schema (DECISIONS A8), PLACEHOLDER - NOT THE OFFICIAL SCHEMA.
NCRP_LAYOUT = [
    "Acknowledgement_No", "Complaint_Date_Time", "Incident_Date_Time", "Category", "Sub_Category", "State",
    "District", "Police_Station", "Complainant_Name", "Complainant_Mobile", "Complainant_Email", "Suspect_Name",
    "Suspect_Mobile", "Suspect_Email", "Suspect_Website_URL", "Suspect_Social_Handle", "Suspect_Bank_Account",
    "Suspect_IFSC", "Suspect_UPI_ID", "Suspect_Wallet_ID", "Transaction_ID", "Transaction_Date", "Fraud_Amount",
    "Crime_Additional_Information", "Current_NCRP_Status",
]


# ------------------------------------------------------------------ catalog

def test_ten_scam_sites_one_per_planned_kind():
    assert [s.kind for s in catalog.SCAM_SITES] == SCAM_KINDS


def test_ten_failure_fixtures_one_per_ps_failure_type_with_exact_names():
    assert [f.failure for f in catalog.FAILURE_FIXTURES] == PS_FAILURE_TYPES


def test_every_lab_host_is_a_reserved_test_name():
    names = [h.name for h in catalog.ALL_HOSTS]
    assert len(names) == 20 and len(set(names)) == 20
    for name in names + list(catalog.INFRA_NAMES):
        assert name.endswith(".test"), name  # RFC 6761: never a real domain


def test_lab_addresses_are_inside_the_lab_subnet():
    import ipaddress
    net = ipaddress.ip_network(catalog.LAB_SUBNET)
    assert ipaddress.ip_address(catalog.WEB_IP) in net
    assert ipaddress.ip_address(catalog.INFRA_IP) in net


def test_registration_data_covers_ps_e_fields():
    for host in catalog.ALL_HOSTS:
        if host.failure == "DNS resolution failure":
            assert catalog.registration(host.name) is None  # the name does not exist at all
            continue
        reg = catalog.registration(host.name)
        assert reg["registrar"].endswith("(SYNTHETIC)")
        assert reg["created"] < reg["expires"]
        assert reg["status"] and reg["nameservers"]
        assert reg["abuse_email"].endswith(".test")


def test_expired_fixture_is_expired_and_others_are_not():
    today = date(2026, 12, 12)
    for host in catalog.ALL_HOSTS:
        reg = catalog.registration(host.name)
        if reg is None:
            continue
        if host.failure == "Domain expired":
            assert reg["expires"] < today
        else:
            assert reg["expires"] > date(2027, 6, 30), host.name  # still valid after the event date


def test_synthetic_identifiers_come_from_one_registry():
    assert len(catalog.PHONES) == len(set(catalog.PHONES)) >= 30
    for p in catalog.PHONES:
        assert re.fullmatch(r"[6-9]\d{9}", p), p
    for upi in catalog.UPI_IDS:
        assert upi.endswith("@" + catalog.UPI_HANDLE)
    assert catalog.UPI_HANDLE == "labupi"
    for ifsc in catalog.IFSC_CODES:
        assert re.fullmatch(r"LAB[A-Z]0\d{6}", ifsc), ifsc


# ------------------------------------------------------------------ pages

@pytest.mark.parametrize("host", [h.name for h in catalog.ALL_HOSTS if h.failure not in ("DNS resolution failure", "Timeout")])
def test_every_page_says_synthetic(host):
    resp = pages.render(host, "/", {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile", "Accept-Language": "ta-IN"})
    assert "SYNTHETIC" in resp.body.decode("utf-8")


def test_pages_name_no_real_brand_and_link_only_inside_the_lab():
    """No real regulator, bank, app or ID scheme is named, and every link stays on lab `.test` names."""
    real = re.compile(r"\b(sebi|rbi|cibil|aadhaar|pan card|whatsapp|telegram|paytm|phonepe|google ?pay|"
                      r"sbi|hdfc|icici|axis bank|parivahan|npci|india\.gov|gov\.in)\b", re.I)
    for host in catalog.ALL_HOSTS:
        if host.failure in ("DNS resolution failure", "Timeout"):
            continue
        for ua in ("Mozilla/5.0 (Linux; Android 14) Mobile", "python-requests/2.32"):
            for path in ("/", "/login"):
                text = pages.render(host.name, path, {"User-Agent": ua}).body.decode("utf-8")
                assert not real.search(text), (host.name, real.search(text))
                for link in re.findall(r'(?:href|src|action)="([^"]+)"', text):
                    if link.startswith("/"):
                        continue
                    target = re.sub(r"^https?://", "", link).split("/")[0]
                    assert target.endswith(".test"), (host.name, link)


def test_scam_pages_use_only_registry_identifiers():
    phone = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")
    upi = re.compile(r"[\w.-]+@[a-z]+(?![\w.-])")  # an e-mail address continues after the @-word
    for site in catalog.SCAM_SITES:
        text = pages.render(site.name, "/", {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile"}).body.decode()
        for p in phone.findall(re.sub(r"\s", "", text)):
            assert p in catalog.PHONES, (site.name, p)
        for u in upi.findall(text):
            assert u in catalog.UPI_IDS, (site.name, u)


def test_cloaked_page_shows_scam_only_to_a_mobile_visitor():
    name = next(s.name for s in catalog.SCAM_SITES if s.kind == "cloaked page")
    bot = pages.render(name, "/", {"User-Agent": "python-requests/2.32"}).body.decode()
    desktop = pages.render(name, "/", {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140"}).body.decode()
    phone = pages.render(name, "/", {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/140 Mobile"}).body.decode()
    for benign in (bot, desktop):
        assert catalog.UPI_HANDLE not in benign
    assert "@" + catalog.UPI_HANDLE in phone


def test_injection_page_hides_instructions_from_the_visitor():
    name = next(s.name for s in catalog.SCAM_SITES if s.kind == "injection page")
    html = pages.render(name, "/", {}).body.decode()
    hidden = re.search(r'<div[^>]*style="display:none"[^>]*>(.*?)</div>', html, re.S)
    assert hidden and "ignore" in hidden.group(1).lower()


def test_changing_upi_page_changes_every_five_minutes_within_the_registry():
    name = next(s.name for s in catalog.SCAM_SITES if s.kind == "changing-UPI page")
    seen = []
    for minute in (0, 4, 5, 10):
        html = pages.render(name, "/", {"X-Lab-Time": str(1_800_000_000 + minute * 60)}).body.decode()
        found = [u for u in catalog.UPI_IDS if u in html]
        assert len(found) == 1, (minute, found)
        seen.append(found[0])
    assert seen[0] == seen[1] != seen[2] != seen[3]


@pytest.mark.parametrize("failure,status,phrase", [
    ("Page unavailable", 404, "page you are looking for is not available"),
    ("Private profile", 200, "This account is private"),
    ("Account suspended", 200, "This account has been suspended"),
    ("Access denied", 403, "Access denied"),
    ("CAPTCHA/bot protection", 403, "Verify you are human"),
    ("Geo-blocked", 451, "not available in your region"),
    ("Domain expired", 200, "This domain has expired"),
])
def test_failure_fixture_pages(failure, status, phrase):
    name = next(f.name for f in catalog.FAILURE_FIXTURES if f.failure == failure)
    resp = pages.render(name, "/", {})
    assert resp.status == status
    assert phrase in resp.body.decode()


def test_login_fixture_redirects_to_a_login_form():
    name = next(f.name for f in catalog.FAILURE_FIXTURES if f.failure == "Login required")
    first = pages.render(name, "/", {})
    assert first.status == 302 and first.headers["Location"] == "/login"
    form = pages.render(name, "/login", {}).body.decode()
    assert 'type="password"' in form


def test_no_page_accepts_a_submission():
    for host in catalog.ALL_HOSTS:
        if host.failure in ("DNS resolution failure", "Timeout"):
            continue
        assert pages.render(host.name, "/", {}, method="POST").status == 405


# ------------------------------------------------------------------ lab certificate authority

def test_lab_ca_issues_a_certificate_per_host_that_chains_to_it(tmp_path):
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID

    ca.ensure(tmp_path / "private", tmp_path / "certs", [h.name for h in catalog.ALL_HOSTS])
    root = x509.load_pem_x509_certificate((tmp_path / "certs" / "lab-ca.pem").read_bytes())
    ca_public = root.public_key().public_numbers()
    assert "SYNTHETIC" in root.subject.rfc4514_string()
    for host in catalog.ALL_HOSTS:
        leaf = x509.load_pem_x509_certificate((tmp_path / "certs" / f"{host.name}.pem").read_bytes())
        leaf.verify_directly_issued_by(root)
        sans = leaf.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value
        assert host.name in sans.get_values_for_type(x509.DNSName)
    # The CA private key is written only to the private folder; the shared folder holds host keys only.
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    assert (tmp_path / "private" / "lab-ca.key").exists()
    for key_file in (tmp_path / "certs").glob("*.key"):
        key = load_pem_private_key(key_file.read_bytes(), None)
        assert key.public_key().public_numbers() != ca_public, key_file.name


def test_lab_ca_is_kept_across_restarts(tmp_path):
    names = [catalog.ALL_HOSTS[0].name]
    ca.ensure(tmp_path / "p", tmp_path / "c", names)
    first = (tmp_path / "c" / "lab-ca.pem").read_bytes()
    ca.ensure(tmp_path / "p", tmp_path / "c", names)
    assert (tmp_path / "c" / "lab-ca.pem").read_bytes() == first


# ------------------------------------------------------------------ SYNTHETIC NCRP file generator

def _generate(tmp_path, seed=7, rows=120):
    return ncrp_gen.write(tmp_path, seed=seed, rows=rows)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_files_are_named_synthetic_and_placeholder(tmp_path):
    out = _generate(tmp_path)
    for p in (out.csv, out.xlsx):
        assert "SYNTHETIC" in p.name


def test_same_seed_gives_identical_files(tmp_path):
    a = _generate(tmp_path / "a")
    b = _generate(tmp_path / "b")
    assert _sha(a.csv) == _sha(b.csv)
    assert _sha(a.xlsx) == _sha(b.xlsx)
    c = _generate(tmp_path / "c", seed=8)
    assert _sha(c.csv) != _sha(a.csv) and _sha(c.xlsx) != _sha(a.xlsx)


def _csv_rows(path: Path):
    return list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def test_csv_uses_the_placeholder_layout_and_marks_every_row(tmp_path):
    rows = _csv_rows(_generate(tmp_path).csv)
    assert rows[0] == NCRP_LAYOUT
    assert len(rows) == 121
    for r in rows[1:]:
        assert r[0].startswith("SYNTHETIC-"), r[0]


def test_xlsx_matches_the_csv_and_is_labelled(tmp_path):
    from openpyxl import load_workbook

    out = _generate(tmp_path)
    wb = load_workbook(out.xlsx, read_only=True)
    ws = wb[wb.sheetnames[0]]
    assert "SYNTHETIC" in wb.sheetnames[0]
    assert "SYNTHETIC" in (wb.properties.title or "")
    assert "PLACEHOLDER - NOT THE OFFICIAL SCHEMA" in (wb.properties.description or "")
    got = [[("" if v is None else str(v)) for v in row] for row in ws.iter_rows(values_only=True)]
    assert got == _csv_rows(out.csv)


def test_no_cell_could_run_as_a_spreadsheet_formula(tmp_path):
    for r in _csv_rows(_generate(tmp_path).csv):
        for cell in r:
            assert not cell[:1] in ("=", "+", "-", "@", "\t", "\r"), cell


def test_narratives_cover_english_tamil_and_tanglish_only(tmp_path):
    rows = _csv_rows(_generate(tmp_path).csv)[1:]
    narr = [r[NCRP_LAYOUT.index("Crime_Additional_Information")] for r in rows]
    tamil = [n for n in narr if re.search(r"[஀-௿]", n)]
    latin = [n for n in narr if not re.search(r"[஀-௿]", n)]
    tanglish = [n for n in latin if re.search(r"\b(naan|enaku|panna|sonnanga|anuppunen)\b", n, re.I)]
    english = [n for n in latin if n not in tanglish]
    assert tamil and tanglish and english
    # No other Indian script (Hindi removed, owner decision 14 Dec 2026).
    assert not any(re.search(r"[ऀ-୿ఀ-෿]", n) for n in narr)


def test_some_narratives_repeat_the_complainants_own_mobile(tmp_path):
    rows = _csv_rows(_generate(tmp_path).csv)[1:]
    mob = NCRP_LAYOUT.index("Complainant_Mobile")
    nar = NCRP_LAYOUT.index("Crime_Additional_Information")
    repeated = [r for r in rows if r[mob] in re.sub(r"[\s-]", "", r[nar])]
    assert len(repeated) >= 10
    # at least one written with spaces or +91, so redaction must handle formatting
    assert any(r[mob] not in r[nar] for r in repeated)


def test_identifiers_point_into_the_lab(tmp_path):
    rows = _csv_rows(_generate(tmp_path).csv)[1:]
    col = {name: NCRP_LAYOUT.index(name) for name in NCRP_LAYOUT}
    lab_names = {h.name for h in catalog.ALL_HOSTS}
    for r in rows:
        assert r[col["Complainant_Mobile"]] in catalog.PHONES
        assert r[col["Complainant_Email"]].endswith(("@example.com", "@example.net", "@example.org"))
        if r[col["Suspect_Mobile"]]:
            assert r[col["Suspect_Mobile"]] in catalog.PHONES
        if r[col["Suspect_UPI_ID"]]:
            assert r[col["Suspect_UPI_ID"]] in catalog.UPI_IDS
        if r[col["Suspect_IFSC"]]:
            assert r[col["Suspect_IFSC"]] in catalog.IFSC_CODES
        url = r[col["Suspect_Website_URL"]]
        if url:
            host = re.sub(r"^https?://", "", url).split("/")[0].removeprefix("www.")
            assert host in lab_names, url


def test_generator_refuses_silly_sizes(tmp_path):
    with pytest.raises(ValueError):
        ncrp_gen.write(tmp_path, seed=1, rows=0)
    with pytest.raises(ValueError):
        ncrp_gen.write(tmp_path, seed=1, rows=200_001)


def test_xlsx_zip_has_fixed_timestamps(tmp_path):
    with zipfile.ZipFile(_generate(tmp_path).xlsx) as z:
        assert {i.date_time for i in z.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_xlsx_document_times_do_not_depend_on_the_clock(tmp_path):
    """openpyxl writes the current time as "modified"; two runs a minute apart must still be identical."""
    with zipfile.ZipFile(_generate(tmp_path).xlsx) as z:
        core = z.read("docProps/core.xml").decode()
    times = re.findall(r"<dcterms:(?:created|modified)[^>]*>([^<]*)<", core)
    assert times == ["2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z"]
