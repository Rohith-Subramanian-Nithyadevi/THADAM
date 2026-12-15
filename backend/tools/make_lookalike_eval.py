"""Write the frozen SYNTHETIC look-alike evaluation set (F08). Dev tool; run once, then the file is frozen.

    python -m tools.make_lookalike_eval > tools/data/SYNTHETIC_lookalike_eval_v1.jsonl

Every name is invented (no real brand, bank or site). Each line is one pair: a "known" domain and a "new" one,
the trick used to make the new one (`kind`) and whether it should be flagged (`lookalike`). Positives are the
tricks listed in the dossier (other ending, homoglyph, digit for letter, rn for m, one or two typing changes,
hyphen, brand name plus a lure word). Negatives are unrelated invented names and different short names one
letter apart (the dossier F3 pitfall: short bank codes differ by one letter and are not look-alikes).
Same seed -> same file, byte for byte.
"""
from __future__ import annotations

import json
import random
import sys

SEED = 20261213
# Invented names, 4-16 letters. Any match with a real name is accidental.
BASES = [
    "labbank", "quickprofit", "kaveriloans", "tnpay", "marinafin", "vaigaitrust", "nilgiricoop", "chennaiwallet",
    "porurshop", "adyarcredit", "kovaibazaar", "thenimart", "salemcourier", "maduraiexpress", "trichylink",
    "velloreloan", "erodecash", "karurgold", "hosurparcel", "ootykart", "pondyrupee", "tutiport", "nagaitravels",
    "sivakasipay", "dindigulmart", "kumbakonamfin", "tanjoresafe", "rameshbazar", "kanchisilks", "palanitrust",
    "yercaudcredit", "vellorebank", "neyveligrid", "arakkonamrail", "gingeefin", "maduraitrade", "cuddalorecash",
    "karaikudilend", "tirupurknits", "namakkalegg",
]
SUFFIXES = ["test", "top", "xyz", "in", "co.in", "online", "shop", "site"]
SHORT = ["tnb", "kvb", "lbk", "tmb", "cub", "iob", "ktb", "ncb", "dbk", "sib"]  # invented 3-letter codes
HOMO = {"a": "а", "e": "е", "o": "о", "p": "р", "c": "с", "s": "ѕ", "i": "і",
        "y": "у", "x": "х"}
DIGIT = {"o": "0", "l": "1", "i": "1", "s": "5", "e": "3", "a": "4"}
LURES = ["kyc", "update", "verify", "refund", "login", "secure", "support", "reward"]
ALPHA = "abcdefghijklmnopqrstuvwxyz"


def swap_one(rng, name, table):
    spots = [i for i, ch in enumerate(name) if ch in table]
    if not spots:
        return None
    i = rng.choice(spots)
    return name[:i] + table[name[i]] + name[i + 1:]


def substitute(rng, name):
    i = rng.randrange(1, len(name))
    return name[:i] + rng.choice([c for c in ALPHA if c != name[i]]) + name[i + 1:]


def delete(rng, name):
    i = rng.randrange(1, len(name))
    return name[:i] + name[i + 1:]


def insert(rng, name):
    i = rng.randrange(1, len(name) + 1)
    return name[:i] + rng.choice(ALPHA) + name[i:]


def transpose(rng, name):
    spots = [i for i in range(1, len(name) - 1) if name[i] != name[i + 1]]
    i = rng.choice(spots)
    return name[:i] + name[i + 1] + name[i] + name[i + 2:]


def two_edits(rng, name):
    return substitute(rng, delete(rng, name))


def hyphen(rng, name):
    i = rng.randrange(2, len(name) - 1)
    return name[:i] + "-" + name[i:]


def rn_for_m(rng, name):
    return name.replace("m", "rn", 1) if "m" in name else None


def lure(rng, name):
    word = rng.choice(LURES)
    return f"{name}-{word}" if rng.random() < 0.5 else f"{word}-{name}"


TRICKS = {
    "homoglyph": lambda r, n: swap_one(r, n, HOMO),
    "digit_for_letter": lambda r, n: swap_one(r, n, DIGIT),
    "rn_for_m": rn_for_m,
    "substitute_one": substitute,
    "delete_one": delete,
    "insert_one": insert,
    "transpose": transpose,
    "two_edits": two_edits,
    "hyphen": hyphen,
    "brand_lure": lure,
}


def pairs():
    rng = random.Random(SEED)
    out = []
    for base in BASES:
        known_sfx = rng.choice(SUFFIXES)
        known = f"{base}.{known_sfx}"
        out.append(dict(kind="tld_variant", known=known,
                        new=f"{base}.{rng.choice([s for s in SUFFIXES if s != known_sfx])}", lookalike=True))
        for kind, trick in TRICKS.items():
            label = trick(rng, base)
            if label is None or label == base:
                continue
            out.append(dict(kind=kind, known=known, new=f"{label}.{rng.choice(SUFFIXES)}", lookalike=True))
    for _ in range(200):
        a, b = rng.sample(BASES, 2)
        out.append(dict(kind="unrelated", known=f"{a}.{rng.choice(SUFFIXES)}", new=f"{b}.{rng.choice(SUFFIXES)}",
                        lookalike=False))
    for a in SHORT:
        for b in SHORT:
            if a < b:
                out.append(dict(kind="different_short_code", known=f"{a}.test", new=f"{b}.test", lookalike=False))
    for i, p in enumerate(out, 1):
        p["id"] = f"SYNTHETIC-LA-{i:04d}"
    return out


def main() -> None:
    for p in pairs():
        sys.stdout.write(json.dumps({k: p[k] for k in ("id", "kind", "known", "new", "lookalike")},
                                    ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
