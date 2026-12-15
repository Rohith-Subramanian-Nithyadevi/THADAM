"""SYNTHETIC NCRP file generator (F03).

Writes one CSV and one XLSX in the owner's Working Reference Schema (DECISIONS A8), and with --portal also a
five-sheet XLSX in portal layout A (owner, 14 Dec 2026; docs/NCRP_PORTAL_FIELDS.md): a Complaints sheet with four
more columns and the Payments, Crypto, Incident_Platforms and Suspects sheets. A third of the complaints have no
portal fields, a third some, a third all. Layouts are
PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Every file name, the XLSX sheet and properties, and every
Acknowledgement_No say SYNTHETIC. All identifiers come from labkit.catalog. The same seed and row count
always give byte-identical files (fixed dates, fixed ZIP timestamps).

    python -m labkit.ncrp_gen --seed 1 --rows 200 --out /out
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import random
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import catalog
from .narratives import SELF, TEMPLATES

PLACEHOLDER = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA"
LAYOUT = (
    "Acknowledgement_No", "Complaint_Date_Time", "Incident_Date_Time", "Category", "Sub_Category", "State",
    "District", "Police_Station", "Complainant_Name", "Complainant_Mobile", "Complainant_Email", "Suspect_Name",
    "Suspect_Mobile", "Suspect_Email", "Suspect_Website_URL", "Suspect_Social_Handle", "Suspect_Bank_Account",
    "Suspect_IFSC", "Suspect_UPI_ID", "Suspect_Wallet_ID", "Transaction_ID", "Transaction_Date", "Fraud_Amount",
    "Crime_Additional_Information", "Current_NCRP_Status",
)
PORTAL_LAYOUT = LAYOUT[:5] + ("Sub_Sub_Category",) + LAYOUT[5:] + ("Lost_Money_INR", "Lost_Crypto", "Reported_By")
PORTAL_SHEETS = {  # copied from backend/app/portal.py (the lab image has no app code)
    "Payments": ("Acknowledgement_No", "Mode_of_Payment", "Bank", "Wallet", "Account_No", "Wallet_ID",
                 "Transaction_ID_UTR", "Amount", "Transaction_Date", "VPA_UPI_ID", "Reference_No", "Card_First_Six",
                 "Card_Last_Four", "Card_Length", "Card_Holder_Mobile", "Card_Holder_Email"),
    "Crypto": ("Acknowledgement_No", "Asset", "Asset_Quantity", "Current_Value_INR", "Blockchain_Network",
               "Victim_Wallet_Type", "Victim_Wallet_Name", "Mode_of_Transfer", "Victim_Exchange", "Suspect_Exchange",
               "Sender_Wallet_Address", "Receiver_Wallet_Address", "Transaction_Hash", "Transfer_Amount_INR",
               "Date_of_Transfer"),
    "Incident_Platforms": ("Acknowledgement_No", "Platform", "Platform_Identifier", "Platform_Date",
                           "Evidence_File_Name"),
    "Suspects": ("Acknowledgement_No", "Suspect_Name", "Document_Type", "Country_Code", "ID_Number"),
}
# Backend category names as seen in the portal capture (13 Dec) for 8 of 99 paths; PLACEHOLDER.
SUB_SUB = {"fake trading": "Investment Fraud", "fake loan": "Loan App Fraud", "fake bank KYC": "KYC Fraud"}
MAX_ROWS = 200_000
FIXED_TIME = dt.datetime(2026, 12, 1, 0, 0, 0)

# PLACEHOLDER value sets (not NCRP's official lists).
SUB_CATEGORY = {
    "fake trading": "Investment Scam/Trading Scam", "fake loan": "Loan App Fraud",
    "fake government": "Impersonation of Government Scheme", "fake e-challan": "Fake Traffic Challan",
    "cloaked page": "Online Shopping/E-commerce Fraud", "injection page": "Online Job Fraud",
    "changing-UPI page": "UPI Related Frauds", "fake bank KYC": "KYC Update Fraud",
    "fake job/task": "Online Job Fraud", "fake customer care": "Customer Care Fraud",
    "failure fixture": "Other",
}
STATUS = ("Registered", "Under Process", "Transferred to Police Station", "Closed")
DISTRICTS = ("Chennai", "Coimbatore", "Madurai", "Tiruchirappalli", "Salem", "Tirunelveli", "Vellore", "Erode",
             "Thanjavur", "Kanyakumari")
FIRST = ("Kavitha", "Arun", "Priya", "Senthil", "Lakshmi", "Karthik", "Meena", "Rajesh", "Divya", "Murugan",
         "Anitha", "Vignesh", "Saranya", "Prakash", "Deepa", "Suresh")
LAST = ("Ramesh", "Kumar", "Subramanian", "Natarajan", "Selvam", "Krishnan", "Pandian", "Raman")
SUSPECT = ("Unknown", "Agent Priya", "Mr. Kumar (support)", "HR Desk", "Loan Officer", "Not known")
AMOUNTS = (1499, 2000, 4999, 10000, 25000, 49999, 150000, 320000)
LANGS = ("en", "ta", "tanglish")


@dataclass(frozen=True)
class Output:
    csv: Path
    xlsx: Path


def _fmt_mobile(rng: random.Random, mobile: str) -> str:
    return rng.choice((mobile, f"+91 {mobile[:5]} {mobile[5:]}", f"{mobile[:5]}-{mobile[5:]}"))


def _rows(seed: int, rows: int) -> list[list[str]]:
    rng = random.Random(seed)
    complainant_phones = catalog.PHONES[10:]  # the first ten are used by the lab pages (suspects)
    out = []
    for i in range(rows):
        host = rng.choice(catalog.SCAM_SITES) if rng.random() < 0.8 else rng.choice(catalog.FAILURE_FIXTURES)
        reported = rng.random() < 0.9
        url = ""
        if reported:
            scheme = rng.choice(("http", "https", "https"))
            www = "www." if rng.random() < 0.25 else ""
            path = rng.choice(("/", "/", "/offer?ref=wa", "/index.html"))
            url = f"{scheme}://{www}{host.name}{path}"
        complained = dt.datetime(2026, 11, 1) + dt.timedelta(days=rng.randrange(45), seconds=rng.randrange(86400))
        incident = complained - dt.timedelta(days=rng.randrange(6), seconds=rng.randrange(3600))
        first, last = rng.choice(FIRST), rng.choice(LAST)
        mobile = rng.choice(complainant_phones)
        suspect_mobile = rng.choice(catalog.PHONES[:10])
        upi = rng.choice(catalog.UPI_IDS) if rng.random() < 0.8 else ""
        bank = rng.random() < 0.35
        amount = rng.choice(AMOUNTS)
        lang = LANGS[(i + rng.randrange(2)) % len(LANGS)]
        self_sentence = ""
        if rng.random() < 0.35:
            self_sentence = SELF[lang].format(mobile=_fmt_mobile(rng, mobile))
        narrative = rng.choice(TEMPLATES[lang]).format(
            url=url or "a website", upi=upi or "a UPI ID", amount=f"{amount:,}",
            suspect_mobile=f"{suspect_mobile[:5]} {suspect_mobile[5:]}", self=self_sentence)  # no leading "+": a cell must never start like a formula
        out.append([
            f"SYNTHETIC-{complained:%Y%m%d}{i + 1:05d}",
            f"{complained:%d-%m-%Y %H:%M:%S}",
            f"{incident:%d-%m-%Y %H:%M:%S}",
            "Online Financial Fraud",
            SUB_CATEGORY[host.kind],
            "Tamil Nadu",
            (district := rng.choice(DISTRICTS)),
            f"Cyber Crime Police Station, {district}",
            f"{first} {last}",
            mobile,
            f"{first.lower()}.{last.lower()}{rng.randrange(10, 99)}@{rng.choice(('example.com', 'example.net', 'example.org'))}",
            rng.choice(SUSPECT),
            suspect_mobile if rng.random() < 0.7 else "",
            f"desk@{host.name}" if rng.random() < 0.3 else "",
            url,
            rng.choice(catalog.SOCIAL_HANDLES) if rng.random() < 0.25 else "",
            rng.choice(catalog.BANK_ACCOUNTS) if bank else "",
            rng.choice(catalog.IFSC_CODES) if bank else "",
            upi,
            rng.choice(catalog.WALLETS) if host.kind == "fake trading" and rng.random() < 0.6 else "",
            f"SYNTXN{rng.randrange(10**11, 10**12)}",
            f"{incident:%d-%m-%Y}",
            f"{amount}.00",
            narrative,
            rng.choice(STATUS),
        ])
    return out


def _portal(seed: int, rows: list[list[str]]) -> tuple[list[list[str]], dict[str, list[list[str]]]]:
    """Portal columns and child rows for the rows of _rows(). Own random stream, so the old files do not change."""
    rng = random.Random(seed * 7919 + 14)
    col = {c: i for i, c in enumerate(LAYOUT)}
    main, sheets = [], {k: [] for k in PORTAL_SHEETS}
    for i, r in enumerate(rows):
        ack, url, amount = r[col["Acknowledgement_No"]], r[col["Suspect_Website_URL"]], r[col["Fraud_Amount"]]
        when = r[col["Incident_Date_Time"]][:10]
        sub = r[col["Sub_Category"]]
        kind = next((k for k, v in SUB_CATEGORY.items() if v == sub), "")
        case = i % 3  # 0 = no portal fields, 1 = some, 2 = all
        narrative = r[col["Crime_Additional_Information"]]
        new = {"Sub_Sub_Category": "", "Lost_Money_INR": "", "Lost_Crypto": "", "Reported_By": ""}
        if case:
            new["Lost_Money_INR"] = "Yes"
            mode = rng.choice(("UPI", "UPI", "IMPS", "NEFT", "Debit Card"))
            pay = dict.fromkeys(PORTAL_SHEETS["Payments"], "")
            pay.update(Acknowledgement_No=ack, Mode_of_Payment=mode, Amount=amount, Transaction_Date=when)
            plat = {"Acknowledgement_No": ack, "Platform": "Website Url" if url else "WhatsApp",
                    "Platform_Identifier": url or f"{r[col['Suspect_Mobile']] or catalog.PHONES[0]}",
                    "Platform_Date": "", "Evidence_File_Name": ""}
            if case == 2:
                new.update(Sub_Sub_Category=SUB_SUB.get(kind, ""), Lost_Crypto="No",
                           Reported_By=rng.choice(("Self", "Self", "On behalf of someone known to me")))
                acct, vpa = rng.choice(catalog.VICTIM_ACCOUNTS), rng.choice(catalog.VICTIM_UPI_IDS)
                pay.update(Bank="SYNTHETIC Lab Bank", Account_No=acct, Transaction_ID_UTR=f"{rng.randrange(10**11, 10**12)}",
                           VPA_UPI_ID=vpa if mode == "UPI" else "",
                           Card_First_Six="400000" if mode == "Debit Card" else "",
                           Card_Last_Four=acct[-4:] if mode == "Debit Card" else "")
                if mode == "UPI" and rng.random() < 0.5 and not re.search("[\u0b80-\u0bff]", narrative):
                    narrative += f" The money went from my UPI {vpa}."  # tests redaction of the victim's own ID
                sm = r[col["Suspect_Mobile"]]
                if sm:
                    sheets["Suspects"].append([ack, r[col["Suspect_Name"]], "Mobile Number", "India (+91)", sm])
                if url:
                    sheets["Suspects"].append([ack, "", "URL", "", url])
                if r[col["Suspect_Bank_Account"]]:
                    sheets["Suspects"].append([ack, "", "Bank Account Number", "", r[col["Suspect_Bank_Account"]]])
                if sm and url:
                    sheets["Incident_Platforms"].append([ack, "WhatsApp", f"{sm[:5]} {sm[5:]}", "", ""])
                if kind == "fake trading" and rng.random() < 0.5:
                    new["Lost_Crypto"] = "Yes"
                    sheets["Crypto"].append([ack, "Tether (USDT)", "100", amount, "Tron", "Mobile App", "",
                                             "Transfer to Wallet Address", "", "", rng.choice(catalog.VICTIM_WALLETS),
                                             rng.choice(catalog.WALLETS), "", amount, when])
            sheets["Payments"].append([pay[c] for c in PORTAL_SHEETS["Payments"]])
            sheets["Incident_Platforms"].append([plat[c] for c in PORTAL_SHEETS["Incident_Platforms"]])
        values = dict(zip(LAYOUT, r)) | new | {"Crime_Additional_Information": narrative}
        main.append([values[c] for c in PORTAL_LAYOUT])
    return main, sheets


def _write_portal_xlsx(path: Path, main: list[list[str]], sheets: dict[str, list[list[str]]], seed: int) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Complaints"
    ws.append(list(PORTAL_LAYOUT))
    for r in main:
        ws.append(r)
    for name, header in PORTAL_SHEETS.items():
        s = wb.create_sheet(name)
        s.append(list(header))
        for r in sheets[name]:
            s.append(r)
    p = wb.properties
    p.title = f"SYNTHETIC NCRP portal-layout file (THADAM scam lab, seed {seed})"
    p.description = f"{PLACEHOLDER}. Portal fields from the owner's capture (13 Dec 2026). Every row is SYNTHETIC."
    p.creator = p.lastModifiedBy = "THADAM scam lab"
    p.created = p.modified = FIXED_TIME
    buf = io.BytesIO()
    wb.save(buf)
    path.write_bytes(_normalise_zip(buf.getvalue()))


def write_portal(out_dir, *, seed: int, rows: int) -> Path:
    """The five-sheet portal-layout XLSX (layout A) for the same complaints as write()."""
    if not 1 <= rows <= MAX_ROWS:
        raise ValueError(f"rows must be between 1 and {MAX_ROWS}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    main, sheets = _portal(seed, _rows(seed, rows))
    path = out_dir / f"SYNTHETIC_NCRP_PORTAL_PLACEHOLDER_seed{seed}_rows{rows}.xlsx"
    _write_portal_xlsx(path, main, sheets, seed)
    return path


def _write_csv(path: Path, rows: list[list[str]]) -> None:
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(LAYOUT)
    w.writerows(rows)
    path.write_bytes(("﻿" + buf.getvalue()).encode("utf-8"))  # BOM: Excel then shows Tamil correctly


def _normalise_zip(data: bytes) -> bytes:
    """Same content -> same bytes: fixed timestamps and attributes for every ZIP member."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                body = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*", rb"\g<1>2026-12-01T00:00:00Z", body)
            fixed = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = 0o600 << 16
            fixed.create_system = 0
            dst.writestr(fixed, body)
    return out.getvalue()


def _write_xlsx(path: Path, rows: list[list[str]], seed: int) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "SYNTHETIC NCRP PLACEHOLDER"
    ws.append(list(LAYOUT))
    for r in rows:
        ws.append(r)
    p = wb.properties
    p.title = f"SYNTHETIC NCRP file (THADAM scam lab, seed {seed})"
    p.description = f"{PLACEHOLDER}. Owner's Working Reference Schema. Every row is SYNTHETIC test data."
    p.creator = p.lastModifiedBy = "THADAM scam lab"
    p.created = p.modified = FIXED_TIME
    buf = io.BytesIO()
    wb.save(buf)
    path.write_bytes(_normalise_zip(buf.getvalue()))


def write(out_dir, *, seed: int, rows: int) -> Output:
    if not 1 <= rows <= MAX_ROWS:
        raise ValueError(f"rows must be between 1 and {MAX_ROWS}")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    data = _rows(seed, rows)
    stem = f"SYNTHETIC_NCRP_PLACEHOLDER_seed{seed}_rows{rows}"
    result = Output(out_dir / f"{stem}.csv", out_dir / f"{stem}.xlsx")
    _write_csv(result.csv, data)
    _write_xlsx(result.xlsx, data, seed)
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Write a SYNTHETIC NCRP file (CSV + XLSX) for the scam lab.")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--rows", type=int, default=200)
    ap.add_argument("--out", default="/out")
    ap.add_argument("--portal", action="store_true", help="also write the five-sheet portal-layout XLSX")
    a = ap.parse_args()
    res = write(a.out, seed=a.seed, rows=a.rows)
    import hashlib

    paths = [res.csv, res.xlsx] + ([write_portal(a.out, seed=a.seed, rows=a.rows)] if a.portal else [])
    for p in paths:
        print(f"{p.name}  sha256={hashlib.sha256(p.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
