"""Score the F08 look-alike rules on the frozen SYNTHETIC set (MEASURED on SYNTHETIC pairs only).

    python -m tools.eval_lookalike [--max-edit 2] [--min-jw 0.90] [--short 5] [--misses]

A pair counts as flagged when any similarity fires (compare) or, for the brand-lure check, when the known
name is used as the brand keyword. Prints recall per trick, false positives per negative kind, precision,
recall, F1 and how often each method fired. The set is made by tools/make_lookalike_eval.py and its SHA-256
is checked so a changed file cannot pass as the frozen one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from app import correlate

SET = Path(__file__).parent / "data" / "SYNTHETIC_lookalike_eval_v1.jsonl"
SET_SHA256 = "b63dceb923f09add6b2fbef4926c1994373b710ab252f682f518e7927d98df11"


def ascii_host(host: str) -> str:
    """The form F06 stores: punycode for non-ASCII labels (same rule as extract.norm_host)."""
    return ".".join(lab if lab.isascii() else lab.encode("idna").decode("ascii") for lab in host.lower().split("."))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-edit", type=int, default=2)
    ap.add_argument("--min-jw", type=float, default=0.90)
    ap.add_argument("--short", type=int, default=5)
    ap.add_argument("--misses", action="store_true", help="list every wrong pair")
    a = ap.parse_args(argv)
    raw = SET.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != SET_SHA256:
        print(f"set SHA-256 {sha} does not match the frozen value {SET_SHA256}", file=sys.stderr)
        return 2
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    per_kind: dict[str, Counter] = defaultdict(Counter)
    fired: Counter = Counter()
    tp = fp = fn = tn = 0
    wrong = []
    t0 = time.perf_counter()
    for r in rows:
        new, known = correlate.domain_parts(ascii_host(r["new"])), correlate.domain_parts(ascii_host(r["known"]))
        got = {m.method for m in correlate.compare(new, known, max_edit=a.max_edit, min_jw=a.min_jw,
                                                    short_label=a.short)}
        if correlate.brand_lure(new, [known.ulabel]) is not None:
            got.add("brand_lure")
        fired.update(got)
        flagged = bool(got)
        per_kind[r["kind"]]["n"] += 1
        per_kind[r["kind"]]["flagged"] += flagged
        if flagged and r["lookalike"]:
            tp += 1
        elif flagged:
            fp += 1
            wrong.append((r, sorted(got)))
        elif r["lookalike"]:
            fn += 1
            wrong.append((r, []))
        else:
            tn += 1
    secs = time.perf_counter() - t0
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    print(f"SYNTHETIC look-alike set v1: {len(rows)} pairs, sha256 {sha[:16]}...")
    print(f"thresholds: max_edit={a.max_edit} min_jw={a.min_jw} short_label={a.short}")
    print(f"PSL {correlate.psl_version()}  confusables {correlate.confusables_version()}")
    print("\nkind                     pairs  flagged  (positives: recall; negatives: false-positive rate)")
    for kind in sorted(per_kind, key=lambda k: (k in ("unrelated", "different_short_code"), k)):
        c = per_kind[kind]
        print(f"{kind:24} {c['n']:5}  {c['flagged']:7}  {c['flagged'] / c['n']:.3f}")
    print(f"\nTP {tp}  FP {fp}  FN {fn}  TN {tn}")
    print(f"precision {precision:.3f}  recall {recall:.3f}  F1 {f1:.3f}  (MEASURED, SYNTHETIC pairs)")
    print("methods fired: " + ", ".join(f"{m} {n}" for m, n in fired.most_common()))
    print(f"time {secs * 1000:.1f} ms for {len(rows)} pairs = {len(rows) / secs:,.0f} pairs/s (MEASURED, one core)")
    if a.misses:
        print("\nwrong pairs:")
        for r, got in wrong:
            print(f"  {r['id']} {r['kind']:20} new={r['new']} known={r['known']} fired={got or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
