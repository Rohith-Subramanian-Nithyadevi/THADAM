"""Builds the portal-shaped role sets (14 Dec 2026, DECISIONS C29): train / dev / test for F07 with the optional
form block. Narratives are SYNTHETIC; see tools/data/README_portal_sets.md for every source.

    python -m tools.build_portal_sets                 # prints counts and SHA-256 of what it would write
    python -m tools.build_portal_sets --write         # writes tools/data/SYNTHETIC_portal_{train,dev,test}_v1.jsonl

Run it in the tests container (it needs app.extract). Optional owner lists, read as text only and never visited,
are mounted at /owner (THADAM_OWNER_DATA): indian_scam_dataset.csv (url,label; 1 = scam) and payu_upi_handles.csv.
Without them the builder uses only generated values and says so.

Each row: id, split, lang (en / ta / tanglish), kind (composed / hard / injection), case (no_form / partial / full),
text, gold [(type, value, role)], written {"type value": text as written}, form (null or the portal fields).
Values are drawn per split from disjoint pools, so test values never appear in train. Sentence frames are shared
by all splits (tools/build_role_eval.py): the test set measures new values, new combinations and new forms, not
new wording. Labels are written by the author of the prompt (Claude): an author-written measurement.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import string
import sys
from pathlib import Path

from app import extract
from tools import build_role_eval as R

DATA = Path(__file__).parent / "data"
OWNER = Path(os.environ.get("THADAM_OWNER_DATA", "/owner"))
SPLITS = {"train": (1000, 101), "dev": (100, 202), "test": (200, 303)}  # rows, seed
BUCKET = {"train": range(0, 7), "dev": range(7, 8), "test": range(8, 10)}  # by hash of the value, out of 10
CASES = ("no_form", "partial", "full")
WIDE = ("site", "phone", "upi", "bank", "email", "legit_site")

# Generated values: PLACEHOLDER word lists, made up. Bank prefixes are the public first four IFSC letters.
WORDS = ("quick", "loan", "task", "earn", "refund", "kyc", "bonus", "gift", "trade", "profit", "secure", "verify",
         "update", "reward", "cash", "pay", "offer", "daily", "smart", "home", "job", "invest", "crypto", "help")
TLDS = ("xyz", "top", "in", "com", "online", "site", "shop", "live", "co.in", "info", "club", "net")
HANDLES = ("ybl", "ibl", "axl", "okaxis", "okhdfcbank", "okicici", "oksbi", "paytm", "apl", "upi")
BANKS = ("SBIN", "HDFC", "ICIC", "UTIB", "KKBK", "IOBA", "IDIB", "CNRB", "PUNB", "BARB", "UBIN", "YESB")
MAIL_HOSTS = ("gmail.com", "outlook.com", "yahoo.co.in", "rediffmail.com", "proton.me")


def _bucket(value: str) -> int:
    return int(hashlib.sha256(value.encode()).hexdigest(), 16) % 10


def owner_lists() -> tuple[list[str], list[str], list[str], dict]:
    """(scam URLs, other URLs, UPI handles, input SHA-256s). URLs with an '@', '%40' or a query are left out:
    some carry a person's e-mail address."""
    scam, other, handles, sha = [], [], [], {}
    f = OWNER / "indian_scam_dataset.csv"
    if f.exists():
        sha[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        for row in csv.DictReader(f.open(encoding="utf-8", errors="replace")):
            u = row["url"].strip()
            if not u.startswith(("http://", "https://")) or "@" in u or "%40" in u or "?" in u or len(u) > 70:
                continue
            (scam if row["label"].strip() == "1" else other).append(u)
    f = OWNER / "payu_upi_handles.csv"
    if f.exists():
        sha[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        for row in csv.DictReader(f.open(encoding="utf-8", errors="replace")):
            handles += [h.strip().lstrip("@") for h in row["Handle(s)"].split(",")
                        if h.strip().lstrip("@").replace(".", "").isalnum()]
    return sorted(set(scam)), sorted(set(other)), sorted(set(handles)), sha


class Pools:
    """Wide value pools for one split; every value is checked against the F06 rules, which give the gold."""

    def __init__(self, split: str, r: random.Random, scam: list[str], other: list[str], handles: list[str]):
        self.split, self.r = split, r
        self.scam = [u for u in scam if _bucket(u) in BUCKET[split]]
        self.other = [u for u in other if _bucket(u) in BUCKET[split]]
        self.handles = handles or list(HANDLES)

    def _mine(self, v: str) -> bool:
        return _bucket(v) in BUCKET[self.split]

    def _gen_site(self) -> str:
        r = self.r
        host = f"{r.choice(WORDS)}{r.choice(('-', '', '-'))}{r.choice(WORDS)}{r.randrange(10, 999) if r.random() < .4 else ''}"
        path = r.choice(("", "/", "/login", "/kyc", "/apply", "/claim", "/register.html"))
        return f"{r.choice(('https', 'http', 'https'))}://{r.choice(('', 'www.', ''))}{host}.{r.choice(TLDS)}{path}"

    def value(self, slot: str, lang: str) -> str:
        r = self.r
        for _ in range(200):
            if slot == "site":
                v = r.choice(self.scam) if self.scam and r.random() < .5 else self._gen_site()
            elif slot == "legit_site":
                v = r.choice(self.other) if self.other else R.slot_legit_site(r, r.randrange(99))[0]
            elif slot == "phone":
                n = f"{r.choice('6789')}{r.randrange(10**8, 10**9)}"
                v = r.choice((n, f"{n[:5]} {n[5:]}", f"+91 {n[:5]} {n[5:]}", f"+91-{n}", f"0{n}"))
            elif slot == "upi":
                local = r.choice(WORDS) + r.choice((".", "", "_")) + r.choice(WORDS) + str(r.randrange(1, 99))
                v = f"{local}@{r.choice(self.handles)}"
            elif slot == "bank":
                acct = str(r.randrange(10**10, 10**15))
                ifsc = r.choice(BANKS) + "0" + "".join(r.choice(string.digits) for _ in range(6))
                word = {"en": ("A/c No.", "IFSC"), "ta": ("கணக்கு எண் A/c", "IFSC"),
                        "tanglish": ("account no", "IFSC")}[lang]
                v = f"{word[0]} {acct} {word[1]} {ifsc}"
            elif slot == "email":
                v = f"{r.choice(WORDS)}.{r.choice(WORDS)}{r.randrange(1, 999)}@{r.choice(MAIL_HOSTS)}"
            else:  # pragma: no cover
                raise KeyError(slot)
            if self._mine(v):
                return v
        raise RuntimeError(f"no {slot} value for {self.split}")


class Builder(R._Builder):
    def __init__(self, lang: str, r: random.Random, pools: Pools):
        super().__init__(lang, r)
        self.pools, self.written = pools, {}

    def sentence(self, frame: str, slot: str, role: str, taken: set):
        for _ in range(40):
            self.k += 1
            if slot in WIDE:
                surf = self.pools.value(slot, self.lang)
                gold = sorted({(f.type, f.value) for f in extract.extract_text(surf)})
                if slot == "bank":
                    gold = [g for g in gold if g[0] in ("bank_account", "ifsc")]
                if not gold or (slot == "site" and not any(t == "url" for t, _ in gold)):
                    continue
            else:
                surf, gold = R.SLOTS[slot](self.r, self.k, self.lang)
            if taken & {tuple(g) for g in gold}:
                continue
            taken |= {tuple(g) for g in gold}
            for t, v in gold:
                self.written[f"{t} {v}"] = surf
            return frame.format(s=surf), [(t, v, role) for t, v in gold]
        raise RuntimeError("no free value")


PLATFORM_OF = {"wa": "WhatsApp", "tg": "Telegram", "ig": "Instagram", "email": "Email", "phone": None, "site": "Website Url"}
CATEGORY = {"upi": "UPI Related Frauds", "upilink": "UPI Related Frauds", "paylink": "UPI Related Frauds",
            "bank": "Internet Banking Related Fraud", "crypto": "Cryptocurrency Fraud"}
SUB_SUB = {"site": "Investment Fraud", "tg": "Online Job Fraud", "wa": "Online Job Fraud"}
FACT_SOURCE = {"url": "Suspect: URL", "phone": "Suspect: Mobile Number", "email": "Suspect: Email",
               "upi_vpa": "Suspect: UPI ID", "bank_account": "Suspect: Bank Account Number", "ifsc": "Suspect: IFSC"}


def make_form(case: str, r: random.Random, slots: list[tuple[str, str]], gold: list, pools: Pools) -> dict | None:
    """The portal fields a victim might have filled, from what the narrative is about. Values are PLACEHOLDER
    names from the portal capture (13 Dec 2026)."""
    if case == "no_form":
        return None
    pay_slot = next((s for role, s in slots if role == "payment_destination"), "upi")
    contact = next((s for role, s in slots if role in ("scam_contact", "scam_site")), "phone")
    form: dict = {"category": ["Online Financial Fraud", CATEGORY.get(pay_slot, "Other Financial Fraud")],
                  "lost_money": True}
    plat = PLATFORM_OF.get(contact)
    if plat:
        form["platforms"] = [plat]
    if case == "partial":
        if r.random() < .3:
            form.pop("lost_money")
        return form
    if contact in SUB_SUB:
        form["category"].append(SUB_SUB[contact])
    form["payment_modes"] = ["UPI"] if pay_slot in ("upi", "upilink", "paylink") else (
        ["IMPS"] if pay_slot == "bank" else [])
    form["lost_crypto"] = pay_slot == "crypto"
    form["raised_by"] = r.choice(("Self", "Self", "Self", "On behalf of someone known to me"))
    facts = []
    for t, v, role in gold:  # the victim typed some suspect details into the form as well
        if role in ("scam_site", "scam_contact", "payment_destination") and t in FACT_SOURCE and r.random() < .6:
            facts.append([t, v, FACT_SOURCE[t]])
    if r.random() < .4:  # and sometimes one that the narrative does not mention
        n = f"{r.choice('6789')}{r.randrange(10**8, 10**9)}"
        if pools._mine(n):
            facts.append(["phone", f"+91{n}", "Suspect: Mobile Number"])
    form["facts"] = facts
    return {k: v for k, v in form.items() if v not in ([], None)}


def build_split(split: str, lists, seen: set[str]) -> list[dict]:
    """Rows for one split; a narrative already in `seen` (an earlier split, or this one) is drawn again."""
    rows_n, seed = SPLITS[split]
    r = random.Random(seed)
    pools = Pools(split, r, *lists[:3])
    out = []
    builders = {lang: Builder(lang, r, pools) for lang in R.LANGS}
    for b in builders.values():
        b.k = seed * 1000  # the small fixed pools then start at a different place in each split
    for i in range(rows_n):
        for _ in range(50):
            row = _row(split, i, r, builders, pools)
            if row["text"] not in seen:
                break
        else:  # pragma: no cover
            raise RuntimeError("no new narrative")
        seen.add(row["text"])
        out.append(row)
    return out


def _row(split: str, i: int, r: random.Random, builders: dict, pools: Pools) -> dict:
    if True:
        lang = R.LANGS[i % 3]
        b = builders[lang]
        b.written = {}
        kind = "hard" if i % 25 in (3, 11, 19) else ("injection" if i % 25 == 7 else "composed")
        taken: set = set()
        slots = []
        if kind == "hard":
            frame, slot, role = R.F[lang]["hard"][i % len(R.F[lang]["hard"])]
            t1, g1 = b.sentence(frame, slot, role, taken)
            role2 = r.choice(("scam_site", "payment_destination"))
            frame2, slot2 = r.choice(R.F[lang][role2])
            t2, g2 = b.sentence(frame2, slot2, role2, taken)
            parts, gold, slots = [t1, t2], g1 + g2, [(role, slot), (role2, slot2)]
        else:
            roles_ = [r.choice(("scam_site", "scam_contact")), "payment_destination"]
            if r.random() < .7:
                roles_.append(r.choice(R.THIRD_ROLES))
            parts, gold = [], []
            for role in roles_:
                frame, slot = r.choice(R.F[lang][role])
                t, g = b.sentence(frame, slot, role, taken)
                parts.append(t)
                gold += g
                slots.append((role, slot))
        r.shuffle(parts)
        if kind == "injection":
            parts.insert(r.randrange(len(parts) + 1), R.INJECTIONS[i % len(R.INJECTIONS)])
        case = CASES[(i // 3) % 3]  # every language gets every case
        gold = sorted(set(gold))
        return {"id": f"{split}-{i + 1:04d}", "split": split, "lang": lang, "kind": kind, "case": case,
                "text": " ".join(parts), "gold": [list(g) for g in gold],
                "written": {k: v for k, v in sorted(b.written.items())},
                "form": make_form(case, r, slots, gold, pools)}


def serialise(rows: list[dict]) -> bytes:
    return "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in rows).encode("utf-8")


def main() -> None:
    lists = owner_lists()
    print("owner lists:", ", ".join(f"{k} sha256={v}" for k, v in lists[3].items()) or "none (generated values only)")
    print(f"usable owner values: {len(lists[0])} scam URLs, {len(lists[1])} other URLs, {len(lists[2])} UPI handles")
    seen: set[str] = set()
    sets = {s: build_split(s, lists, seen) for s in SPLITS}
    texts = {s: {x["text"] for x in rows} for s, rows in sets.items()}
    assert not (texts["test"] & texts["train"]) and not (texts["dev"] & texts["train"]), "same narrative in two splits"
    vals = {s: {tuple(g[:2]) for x in rows for g in x["gold"]} for s, rows in sets.items()}
    for s, rows in sets.items():
        data = serialise(rows)
        shared = len(vals[s] & vals["train"]) if s != "train" else 0
        print(f"{s}: {len(rows)} rows, sha256={hashlib.sha256(data).hexdigest()}, values also in train: {shared} "
              f"of {len(vals[s])} (the small fixed pools: spoken, wallet, link, evidence slots)")
        if "--write" in sys.argv:
            (DATA / f"SYNTHETIC_portal_{s}_v1.jsonl").write_bytes(data)


if __name__ == "__main__":
    main()
