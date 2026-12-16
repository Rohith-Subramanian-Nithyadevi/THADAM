"""The PS (h) payment risk table for one website (F18, DECISIONS C36): the 11 parameters with the exact PS words.

Built on read from the latest payment analysis (F17) and the latest rule score (F11). No model is involved: the "AI
Explanation" is the reason each rule gives, with its evidence. The percentage comes from the rule scorer only.
Anything that was not analysed is "Unknown", never "No" (master prompt §4), although the PS lists only Yes / No.
"""

from __future__ import annotations

import csv
import io

import psycopg

from app import payflow, payments, score
from app.payrules import _gateways, gateway_verdict
from app.scoring import pct_label
from app.sheets import safe_cell

PARAMETERS = (  # PS (h), exact words and order
    "Payment Mode", "Payment Gateway", "Gateway Domain", "Beneficiary Information", "Anonymous Payment Indicator",
    "Suspicious Payment Indicator", "Illegal/Unauthorised Gateway Indicator", "Number of Payment Red Flags",
    "Payment Risk Percentage", "AI Explanation", "Human Verification")
CODES = ("payment_mode", "payment_gateway", "gateway_domain", "beneficiary", "anonymous", "suspicious", "illegal_gateway",
         "red_flags", "risk_pct", "explanation", "human")
UNKNOWN = "Unknown"
NONE_FOUND = "None found"
MODE_ORDER = ("UPI", "Card", "Bank Transfer", "Gateway", "Crypto", "Other")  # the PS (h) values
MODE_OF = {"upi": "UPI", "upi_qr": "UPI", "card": "Card", "bank_transfer": "Bank Transfer", "imps_neft_rtgs": "Bank Transfer",
           "gateway": "Gateway", "crypto": "Crypto", "net_banking": "Other", "wallet": "Other", "gift_card": "Other",
           "payment_link": "Other", "qr": "Other", "international": "Other", "other": "Other"}
VERDICT = {"yes": "Yes", "no": "No", "requires_verification": "Requires Verification"}


def ps_modes(modes: list[str]) -> list[str]:
    """The PS (h) mode words for the 14 PS (g) modes. A QR code adds nothing when what it pays into is known."""
    found = {m for m in modes if m != "qr"} or set(modes)
    out = {MODE_OF[m] for m in found if m in MODE_OF}
    return [m for m in MODE_ORDER if m in out]


def _yes_no(result: bool | None) -> str:
    return UNKNOWN if result is None else "Yes" if result else "No"


def _any_flag(flags: list[dict]) -> bool | None:
    """Yes if any payment rule found something; No only when every one that applies was checked."""
    results = [f["result"] for f in flags if f["applicable"]]
    if True in results:
        return True
    return None if None in results else False


def human_state(flags: list[dict]) -> str:
    """Pending until a person has marked every red flag of the current score; Rejected only when all were rejected."""
    red = [f for f in flags if f["applicable"] and f["result"] is True]
    marks = [f["human"]["state"] if f.get("human") and f["human"]["current"] else None for f in red]
    if not marks or None in marks:
        return "Pending"
    return "Confirmed" if "confirmed" in marks else "Rejected"


def report(pay: dict | None, run: dict | None) -> dict:
    """The 11 parameters. `pay` = payflow.facts, `run` = score.latest; either may be missing."""
    flags = [f for f in (run or {}).get("flags", []) if f["family"] == "payment"]
    red = [f for f in flags if f["applicable"] and f["result"] is True]
    if pay is None:
        mode = gateway = domain = who = illegal = UNKNOWN
        anonymous = suspicious = None
        detail = {}
    else:
        g = _gateways(pay)
        named = sorted({x["name"] for x in g if x["name"]})
        receivers = sorted({f["beneficiary"] for f in pay["findings"] if f.get("beneficiary")})
        mode = " / ".join(ps_modes(pay["modes"])) or NONE_FOUND
        gateway = "Identified" if named else "Not Identified"
        domain = ", ".join(x["domain"] for x in g) or "Not available"
        who = "Visible" if receivers else "Not Visible"
        illegal = VERDICT[gateway_verdict(pay)]
        anonymous = next((f["result"] for f in flags if f["rule_code"] == "P01" and f["applicable"]),
                         None if pay["modes"] else False)
        suspicious = _any_flag(flags) if run else None
        labels = dict((m[0], m[1]) for m in payments.MODES)
        detail = {"payment_mode": [labels[m] for m in pay["modes"]], "payment_gateway": named, "beneficiary": receivers}
    pct = (run or {}).get("payment_risk_pct")
    values = dict(zip(CODES, (
        mode, gateway, domain, who, _yes_no(anonymous), _yes_no(suspicious), illegal,
        str(len(red)) if run and pay is not None else UNKNOWN,
        UNKNOWN if pay is None or not run else pct_label(pct) if pay["modes"] else "Not applicable",
        "; ".join(f"{f['rule_code']}: {f['reason_en']}" for f in red) or
        ("No payment red flag was found." if suspicious is False else "No payment red flag was found among the rules that could be checked."
         if run and pay is not None else "The website was not analysed for payments yet."),
        human_state(flags))))
    return {
        "analysed": pay is not None,
        "parameters": [{"code": c, "name": n, "value": values[c], "detail": detail.get(c, [])}
                       for c, n in zip(CODES, PARAMETERS)],
        "flags": flags,
    }


def view(conn: psycopg.Connection, ind_id: int) -> dict:
    pay, run = payflow.facts(conn, ind_id), score.latest(conn, ind_id)
    out = report(pay, run)
    keep = ("mode", "extractor", "value_type", "value", "beneficiary", "gateway_domain", "gateway_name", "gateway_status",
            "qr_fields", "evidence_sha256", "quote", "confidence")
    labels = {m[0]: {"en": m[1], "ta": m[2]} for m in payments.MODES}
    out["findings"] = [{**{k: f[k] for k in keep}, "mode_label": labels[f["mode"]],
                        "is_picture": f["extractor"] in ("qr", "ocr")} for f in (pay or {}).get("findings", [])]
    out["links"] = [{k: x[k] for k in ("url", "outcome", "landed_host", "gateway", "landed_suspicious")}
                    for x in (pay or {}).get("links", [])]
    out["capture_id"], out["at"] = (pay or {}).get("capture_id"), (pay or {}).get("at")
    out["ocr_ran"], out["problems"] = (pay or {}).get("ocr_ran"), (pay or {}).get("problems")
    out["run_id"] = run["run_id"] if run else None
    return out


def row(conn: psycopg.Connection, ind_id: int) -> list[str]:
    return [p["value"] for p in report(payflow.facts(conn, ind_id), score.latest(conn, ind_id))["parameters"]]


def to_csv(website: str, values: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(("URL", *PARAMETERS))
    w.writerow([safe_cell(v) for v in (website, *values)])
    return buf.getvalue().encode("utf-8-sig")
