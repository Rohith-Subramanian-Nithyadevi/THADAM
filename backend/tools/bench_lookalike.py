"""Measure the F08 look-alike candidate search at a realistic size (DATABASE_DESIGN §4.3 trigram index).

Fills a throwaway database (never the real one, dropped at the end) with N SYNTHETIC domain indicators, then
times correlate.CANDIDATES plus the Python comparison for probe names, and prints the query plan so it shows
whether the trigram index is used.

Run:  docker compose --profile test run --rm tests python -m tools.bench_lookalike [N]
"""
from __future__ import annotations

import random
import statistics
import sys
import time
import uuid

from app import correlate
from tools import scratch_db

ALPHA = "abcdefghijklmnopqrstuvwxyz"
PROBES = 200


def word(rng: random.Random) -> str:
    return "".join(rng.choice(ALPHA) for _ in range(rng.randint(5, 16)))


def main() -> int:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50_000
    rng = random.Random(20261213)
    db = f"thadam_bench_{uuid.uuid4().hex[:8]}"
    scratch_db.create(db)
    try:
        scratch_db.upgrade(db)
        with scratch_db.connect("thadam_owner", db, autocommit=False) as c:
            labels = [word(rng) for _ in range(n)]
            sfx = ["test", "top", "xyz", "in", "online"]
            values = [f"{lab}.{rng.choice(sfx)}" for lab in labels]
            t0 = time.perf_counter()
            with c.cursor() as cur:
                cur.executemany("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) "
                                "VALUES ('domain', %s, %s, true) ON CONFLICT DO NOTHING", [(v, v) for v in values])
                ids = dict(c.execute("SELECT value_norm, id FROM app.indicator").fetchall())
                rows = []
                for v in values:
                    p = correlate.domain_parts(v)
                    rows.append((ids[v], p.registrable, p.label, p.suffix, p.unicode_form, p.skeleton, p.label_len,
                                 "bench"))
                cur.executemany("INSERT INTO app.domain VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                                rows)
            c.execute("ANALYZE app.domain")
            c.commit()
            print(f"filled {len(ids):,} SYNTHETIC domains in {time.perf_counter() - t0:.1f} s")
            # Probes: half are one-edit variants of stored names (should find them), half random.
            probes, bases = [], []
            for i in range(PROBES):
                base = rng.choice(labels) if i % 2 == 0 else word(rng)
                j = rng.randrange(1, len(base))
                probes.append(base[:j] + rng.choice([ch for ch in ALPHA if ch != base[j]]) + base[j + 1:] + ".shop")
                bases.append(base if i % 2 == 0 else None)
            q_ms, total_ms, found, variant_found, slow = [], [], 0, 0, []
            for v, base in zip(probes, bases):
                p = correlate.domain_parts(v)
                t0 = time.perf_counter()
                cands = correlate.candidates(c, 2**62, p, [])
                t1 = time.perf_counter()
                hits = [m for _, val, _ in cands for m in correlate.compare(p, correlate.domain_parts(val))]
                t2 = time.perf_counter()
                found += bool(hits)
                if base is not None and any(correlate.domain_parts(val).label == base for _, val, _ in cands):
                    variant_found += 1
                q_ms.append((t1 - t0) * 1000)
                total_ms.append((t2 - t0) * 1000)
                slow.append(((t1 - t0) * 1000, p.label, len(cands)))
            c.rollback()
            print("slowest probes (ms, label, candidates):",
                  ", ".join(f"{ms:.0f} {lab} {n}" for ms, lab, n in sorted(slow, reverse=True)[:8]))
            q_ms.sort()
            total_ms.sort()
            print(f"{PROBES} probes against {len(ids):,} domains (MEASURED):")
            print(f"  candidate query: median {statistics.median(q_ms):.2f} ms, p95 {q_ms[int(0.95 * PROBES) - 1]:.2f} ms")
            print(f"  query + compare: median {statistics.median(total_ms):.2f} ms, "
                  f"p95 {total_ms[int(0.95 * PROBES) - 1]:.2f} ms")
            print(f"  one-letter variants whose original came back as a candidate: {variant_found} of {PROBES // 2}")
            print(f"  probes with at least one look-alike after the rules: {found} of {PROBES}")
            p = correlate.domain_parts(probes[0])
            args = {"id": 2**62, "reg": p.registrable, "brand_sites": [], "label": p.label, "skel": p.skeleton}
            for setting in ("on", "off"):  # what the planner picks alone, then what candidates() runs
                c.execute(f"SET LOCAL enable_seqscan = {setting}")
                plan = c.execute("EXPLAIN (ANALYZE, TIMING OFF) " + correlate.CANDIDATES, args, prepare=False).fetchall()
                print(f"plan for one probe, enable_seqscan={setting}:")
                for (line,) in plan:
                    print("  " + line)
            c.rollback()
    finally:
        with scratch_db.connect("postgres", "postgres") as c:
            c.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
    return 0


if __name__ == "__main__":
    sys.exit(main())
