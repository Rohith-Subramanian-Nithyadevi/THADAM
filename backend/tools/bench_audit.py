"""Measure audit-log insert throughput with 1, 4 and 8 concurrent writers (FEATURES F01, DATABASE_DESIGN §8.7).

Runs against a throwaway database (never the real one), which is dropped at the end.
Each event is its own transaction (the realistic case: one officer action = one commit).

Run:  docker compose --profile test run --rm tests python -m tools.bench_audit
"""

import statistics
import sys
import threading
import time
import uuid

from tools import scratch_db

INSERT = ("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
          "VALUES ('system', 'bench.event', 'bench', %s, %s::jsonb)")
WRITERS = (1, 4, 8)
EVENTS_PER_RUN = 2000
REPEATS = 3


def run(db: str, writers: int, total: int) -> float:
    per_writer = total // writers
    conns = [scratch_db.connect("thadam_app", db) for _ in range(writers)]
    start_gate = threading.Barrier(writers + 1)
    errors: list[BaseException] = []

    def work(conn, k: int) -> None:
        try:
            start_gate.wait()
            for i in range(per_writer):
                conn.execute(INSERT, (f"{k}-{i}", '{"n": 1}'))
        except BaseException as exc:  # reported below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(c, k)) for k, c in enumerate(conns)]
    for t in threads:
        t.start()
    start_gate.wait()
    t0 = time.perf_counter()
    for t in threads:
        t.join()
    elapsed = time.perf_counter() - t0
    for c in conns:
        c.close()
    if errors:
        raise errors[0]
    return per_writer * writers / elapsed


def main() -> int:
    db = f"thadam_bench_{uuid.uuid4().hex[:8]}"
    scratch_db.create(db)
    try:
        scratch_db.upgrade(db)
        run(db, 1, 200)  # warm-up, not counted
        print(f"Audit insert throughput, {EVENTS_PER_RUN} events per run, one transaction per event, "
              f"median of {REPEATS} runs (MEASURED)")
        print(f"{'writers':>7} | {'events/s (median)':>17} | {'runs':<28}")
        for w in WRITERS:
            rates = [run(db, w, EVENTS_PER_RUN) for _ in range(REPEATS)]
            print(f"{w:>7} | {statistics.median(rates):>17.0f} | {', '.join(f'{r:.0f}' for r in rates):<28}")
        with scratch_db.connect("thadam_app", db) as c:
            n = c.execute("SELECT count(*) FROM audit.event").fetchone()[0]
            valid, checked, broken, problem = c.execute("SELECT * FROM audit.verify_chain()").fetchone()
            t0 = time.perf_counter()
            c.execute("SELECT * FROM audit.verify_chain()").fetchone()
            vt = time.perf_counter() - t0
        print(f"Chain after the runs: {n} events, verify_chain valid={valid} checked={checked} "
              f"first_broken={broken} ({problem}); full verify took {vt:.2f} s")
        return 0 if valid else 1
    finally:
        scratch_db.drop(db)


if __name__ == "__main__":
    sys.exit(main())
