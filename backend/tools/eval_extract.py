"""Scores the tier-1 indicator rules (F06) on the frozen SYNTHETIC labelled set.

    python -m tools.eval_extract          # precision, recall, F1 per type and per language (MEASURED)
    python -m tools.eval_extract --misses # also list every missed and every extra value
    python -m tools.eval_extract --lab 2000  # also score narratives from the lab NCRP generator (F03)

The set and its labelling rules: tools/data/README_extract_eval.md. Scores are measured on an
author-written set (owner decision, 12 Dec), not on real complaints.
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from app import extract

SET_PATH = Path(__file__).parent / "data" / "SYNTHETIC_extract_eval_v1.jsonl"


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass
class Result:
    by_type: dict[str, Counts] = field(default_factory=lambda: defaultdict(Counts))
    by_lang: dict[str, Counts] = field(default_factory=lambda: defaultdict(Counts))
    total: Counts = field(default_factory=Counts)
    misses: list[tuple[str, str, str]] = field(default_factory=list)  # (id, type, value)
    extras: list[tuple[str, str, str]] = field(default_factory=list)
    seconds: float = 0.0


def load(path: Path = SET_PATH) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def score(rows: list[dict]) -> Result:
    res = Result()
    t0 = time.perf_counter()
    for r in rows:
        gold = {(t, v) for t, v in r["gold"]}
        got = {(f.type, f.value) for f in extract.extract_text(r["text"])}
        for kind, items, attr in (("tp", gold & got, None), ("fn", gold - got, res.misses),
                                  ("fp", got - gold, res.extras)):
            for t, v in items:
                for c in (res.by_type[t], res.by_lang[r["lang"]], res.total):
                    setattr(c, kind, getattr(c, kind) + 1)
                if attr is not None:
                    attr.append((r["id"], t, v))
    res.seconds = time.perf_counter() - t0
    return res


def lab_rows(n: int, seed: int = 7) -> list[dict]:
    """Narratives from the scam-lab NCRP generator (lab/labkit, written for F03 before any F06 rule), redacted
    the way intake redacts them, labelled from the generator's own values. Only four kinds appear in them:
    url, domain, upi_vpa and the suspect's phone."""
    import os
    import sys

    from app import pii

    repo = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
    sys.path.insert(0, str(repo / "lab"))
    from labkit import ncrp_gen  # noqa: PLC0415

    cols = {c: i for i, c in enumerate(ncrp_gen.LAYOUT)}
    out = []
    for r in ncrp_gen._rows(seed, n):
        text, _ = pii.redact(r[cols["Crime_Additional_Information"]], name=r[cols["Complainant_Name"]],
                             mobile=r[cols["Complainant_Mobile"]], email=r[cols["Complainant_Email"]])
        gold = set()
        url = r[cols["Suspect_Website_URL"]]
        if url and url in text:
            host = url.split("://", 1)[1].split("/", 1)[0]
            gold |= {("url", url), ("domain", host.removeprefix("www."))}
        if r[cols["Suspect_UPI_ID"]] and r[cols["Suspect_UPI_ID"]] in text:  # not every template mentions it
            gold.add(("upi_vpa", r[cols["Suspect_UPI_ID"]]))
        digits = [m for m in __import__("re").findall(r"\d{5} \d{5}", text)]
        gold |= {("phone", "+91" + d.replace(" ", "")) for d in digits}
        out.append({"id": r[0], "lang": "lab", "text": text, "gold": sorted(gold)})
    return out


def _line(name: str, c: Counts) -> str:
    return f"{name:<20}{c.tp + c.fn:>6}{c.tp:>6}{c.fp:>6}{c.fn:>6}{c.precision:>8.3f}{c.recall:>8.3f}{c.f1:>8.3f}"


def main() -> None:
    rows = load()
    res = score(rows)
    print(f"Rules {extract.RULES_VERSION} on {SET_PATH.name}: {len(rows)} narratives (MEASURED, author-written set)")
    head = f"{'':<20}{'gold':>6}{'tp':>6}{'fp':>6}{'fn':>6}{'P':>8}{'R':>8}{'F1':>8}"
    print(head)
    for t in sorted(res.by_type):
        print(_line(t, res.by_type[t]))
    print(_line("ALL (micro)", res.total))
    print()
    print(head.replace("    ", "lang", 1))
    for lang in ("en", "ta", "hi", "tanglish"):
        print(_line(lang, res.by_lang[lang]))
    print(f"\n{len(rows)} narratives in {res.seconds:.3f} s ({1000 * res.seconds / len(rows):.2f} ms each, MEASURED)")
    if "--lab" in sys.argv:
        n = int(sys.argv[sys.argv.index("--lab") + 1])
        lab = score(lab_rows(n))
        print(f"\nLab generator narratives (seed 7, {n} rows, redacted as at intake; MEASURED):")
        print(head)
        for t in sorted(lab.by_type):
            print(_line(t, lab.by_type[t]))
        print(_line("ALL (micro)", lab.total))
        for label, items in (("MISSED", lab.misses[:10]), ("EXTRA", lab.extras[:10])):
            for i, t, v in items:
                print(f"{label:<7}{i:<26}{t:<20}{v}")
    if "--misses" in sys.argv:
        for label, items in (("MISSED", res.misses), ("EXTRA", res.extras)):
            for i, t, v in items:
                print(f"{label:<7}{i:<14}{t:<20}{v}")


if __name__ == "__main__":
    main()
