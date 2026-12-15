"""Hand-written natural test set for F07 (14 Dec 2026, owner: "do all the fixes", step 7).

The generated sets come from sentence frames, so a model trained on them can look better than it is. This set is
written by people (team members, not Claude), in their own words, in English, Tamil or Tanglish, and is never used
for training. It shows how much the score drops on natural wording.

SYNTHETIC ONLY: every identifier must come from the lab catalogue (phones +91 90000/80000/70000/63000..., hosts
ending in .test, lab UPI IDs and accounts) or be an official bank / government site used as a legitimate reference.
The converter refuses anything that looks real. Never write a real complainant's story or a real person's details.

Input: a CSV (UTF-8, Excel is fine) with the columns of docs/review/F07_natural_test_template.csv:
    id, language (en / ta / tanglish), writer, complaint_text, items, notes
`items` holds one identifier per line: type | value | role [| as written], for example
    phone | +919000010101 | scam_contact
    domain | quickprofit-trade.test | scam_site | quickprofit hyphen trade dot test
"as written" is needed only when the rules do not find the value in the text (spelled out, unusual form).
Rows whose id starts with EXAMPLE are skipped.

    python -m tools.natural_set --check FILE.csv
    python -m tools.natural_set --write FILE.csv      # writes tools/data/SYNTHETIC_natural_test_v1.jsonl
    python -m tools.eval_roles --set tools/data/SYNTHETIC_natural_test_v1.jsonl --model ...
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from pathlib import Path

from app import extract, roles
from tools import build_extract_eval as base
from tools import build_portal_sets_v2 as V2

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "SYNTHETIC_natural_test_v1.jsonl"
TYPES = {"phone", "whatsapp", "email", "upi_vpa", "domain", "url", "bank_account", "ifsc", "crypto_wallet",
         "payment_link", "telegram_handle", "instagram_handle", "facebook_profile", "social_profile_url", "ip"}
ROLES = {"scam_site", "scam_contact", "payment_destination", "victim_own", "legitimate_reference", "evidence_link",
         "unknown"}
LAB_PHONE_PREFIXES = ("+9190000", "+9180000", "+9170000", "+9163000")
SAFE_HOST_ENDINGS = (".test", ".example", ".invalid", "example.com", "example.net", "example.org")


def _host(value: str) -> str:
    return value.split("://")[-1].split("/")[0].split("@")[-1].removeprefix("www.").lower()


def synthetic_ok(t: str, v: str, role: str) -> bool:
    """True only for lab-catalogue values (or an official site named as a legitimate reference)."""
    if t in ("phone", "whatsapp"):
        return v.startswith(LAB_PHONE_PREFIXES) or v.startswith("chat.whatsapp.com/lab")
    if t in ("domain", "url", "email", "social_profile_url", "payment_link"):
        h = _host(v)
        if h.endswith(SAFE_HOST_ENDINGS):
            return True
        if role == "legitimate_reference" and t in ("domain", "url"):
            return h in V2.OFFICIAL_HOSTS or roles.host_kind("domain", h) == "bank_or_government"
        return t in ("payment_link", "social_profile_url") and "lab" in v.lower()
    if t == "upi_vpa":
        return v in base.UPI_IDS or v.endswith("@labupi") or v.split("@")[0].startswith("lab")
    if t == "bank_account":
        return v in base.ACCOUNTS
    if t == "ifsc":
        return v.upper().startswith("LABK")
    if t in ("telegram_handle", "instagram_handle", "facebook_profile"):
        return v.lower().lstrip("@+").startswith("lab")
    if t == "crypto_wallet":
        return v in {w for _, w in base.WALLETS}
    if t == "ip":
        return v.startswith(("192.0.2.", "198.51.100.", "203.0.113."))  # RFC 5737 documentation ranges
    return False


def read_csv(data: bytes) -> list[dict]:
    text = data.decode("utf-8-sig")
    return [r for r in csv.DictReader(io.StringIO(text)) if (r.get("id") or "").strip()
            and not r["id"].strip().upper().startswith("EXAMPLE")]


def convert(rows: list[dict]) -> tuple[list[dict], list[str]]:
    out, errors, seen = [], [], set()
    for r in rows:
        rid, lang, text = r["id"].strip(), (r.get("language") or "").strip().lower(), (r.get("complaint_text") or "")
        where = f"row {rid}"
        if rid in seen:
            errors.append(f"{where}: id used twice")
        seen.add(rid)
        if lang not in ("en", "ta", "tanglish"):
            errors.append(f"{where}: language must be en, ta or tanglish")
        if len(text.strip()) < 40:
            errors.append(f"{where}: complaint text is missing or too short")
        finds = extract.extract_text(text)
        written_by_rules = {}
        for f in finds:
            if f.start is not None:
                written_by_rules.setdefault((f.type, f.value), text[f.start:f.end])
        gold, written, hard = [], {}, False
        for line in (r.get("items") or "").splitlines():
            if not line.strip():
                continue
            parts = [p.strip() for p in line.split("|")]
            if len(parts) not in (3, 4):
                errors.append(f"{where}: item '{line}' needs type | value | role [| as written]")
                continue
            t, v, role = parts[:3]
            if t not in TYPES:
                errors.append(f"{where}: unknown type '{t}'")
                continue
            if role not in ROLES:
                errors.append(f"{where}: unknown role '{role}'")
                continue
            if not synthetic_ok(t, v, role):
                errors.append(f"{where}: '{v}' is not a SYNTHETIC lab value (real-looking identifiers are refused)")
                continue
            as_written = parts[3] if len(parts) == 4 and parts[3] else written_by_rules.get((t, v))
            if as_written is None:
                errors.append(f"{where}: the rules do not find {t} '{v}' in the text: add how it is written")
                continue
            if as_written not in text:
                errors.append(f"{where}: '{as_written}' is not in the complaint text")
                continue
            hard = hard or (t, v) not in written_by_rules
            gold.append([t, v, role])
            written[f"{t} {v}"] = as_written
        if not gold:
            errors.append(f"{where}: no items")
        out.append({"case": "no_form", "form": None, "gold": sorted(gold), "id": f"natural-{rid}",
                    "kind": "hard" if hard else "composed", "lang": lang, "split": "natural", "text": text,
                    "written": dict(sorted(written.items())), "writer": (r.get("writer") or "").strip()})
    return out, errors


def main() -> None:
    mode = "--write" if "--write" in sys.argv else "--check"
    path = Path(sys.argv[sys.argv.index(mode) + 1])
    rows, errors = convert(read_csv(path.read_bytes()))
    for e in errors:
        print("ERROR", e)
    if errors:
        sys.exit(1)
    data = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in rows).encode("utf-8")
    print(f"{len(rows)} rows ok; by language {dict(sorted({l: sum(x['lang'] == l for x in rows) for l in {x['lang'] for x in rows}}.items()))}")
    if mode == "--write":
        OUT.write_bytes(data)
        print(f"wrote {OUT.name} sha256={hashlib.sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()
