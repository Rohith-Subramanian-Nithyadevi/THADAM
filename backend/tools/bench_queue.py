"""Measure the triage queue (F15) on a throwaway database. Everything in it is SYNTHETIC.

    docker compose --profile test run --rm --no-deps tests python -m tools.bench_queue [records]
"""

import hashlib
import os
import statistics
import sys
import time

from fastapi import Response

from app import triage_api
from tools import scratch_db

N = int(sys.argv[1]) if len(sys.argv) > 1 else 50_000
name = f"thadam_test_queue_{os.getpid()}"
scratch_db.create(name)
try:
    scratch_db.upgrade(name)
    with scratch_db.connect("thadam_owner", name) as c:
        c.execute("INSERT INTO app.app_user (username, display_name, role, password_hash) VALUES "
                  "('bench', 'SYNTHETIC', 'analyst', 'x')")
        c.execute("INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, state, uploaded_by, is_synthetic) "
                  "SELECT 'SYNTHETIC.csv', sha256('x'), 1, '{a}', 'received', id, true FROM app.app_user")
        c.execute("INSERT INTO app.complaint (ncrp_ack_no, first_batch_id, is_synthetic) SELECT 'SYNTHETIC-' || n, "
                  "(SELECT id FROM app.batch), true FROM generate_series(1, %s) n", (N,))
        c.execute("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) SELECT 'url', "
                  "'https://s' || n || '.test/', 's', true FROM generate_series(1, %s) n", (N,))
        c.execute("INSERT INTO app.record (complaint_id, indicator_id, batch_id) SELECT c.id, i.id, c.first_batch_id FROM "
                  "app.complaint c JOIN app.indicator i ON i.value_norm = 'https://s' || substr(c.ncrp_ack_no, 11) || '.test/'")
        h = hashlib.sha256(b"i").hexdigest()
        c.execute("INSERT INTO app.artifact_blob (sha256, size_bytes, mime, storage_path, created_by_component) VALUES "
                  "(sha256('i'), 1, 'application/json', %s, 'bench')", (f"sha256/{h[:2]}/{h[2:4]}/{h}",))
        for _ in range(2):  # two runs per website: the queue must pick the newest
            c.execute("INSERT INTO app.score_run (indicator_id, config_id, config_sha256, inputs_sha256, scorer_version, "
                      "applicable_weight, evaluated_weight, triggered_weight, applicable_count, evaluated_count, "
                      "triggered_count, payment_flag_count, website_flag_count, red_flag_pct, weighted_score, coverage_pct, level) "
                      "SELECT i.id, g.id, g.sha256, sha256('i'), 'bench', 100, 100, i.id % 100, 44, 44, 1, 0, 1, i.id % 100, (i.id % 100) / 100.0, 100, "
                      "(CASE WHEN i.id % 100 >= 75 THEN 'critical' WHEN i.id % 100 >= 50 THEN 'high' WHEN i.id % 100 >= 25 "
                      "THEN 'medium' ELSE 'low' END)::app.risk_level FROM app.indicator i, cfg.rule_config g "
                      "WHERE g.state = 'active'")
        c.execute("ANALYZE")
    print(f"{N:,} records, 2 scores each (SYNTHETIC). Milliseconds, median of 7:")
    with scratch_db.connect("thadam_app", name, autocommit=False) as c:
        for label, kw in {"first page, highest risk first": {}, "level = high": {"level": "high"},
                          "search one website": {"find": "s4999.test"}, "newest first": {"sort": "newest"},
                          "page 200": {"offset": 10_000}}.items():
            took = []
            for _ in range(7):
                t = time.perf_counter()
                args = {"step": "to_decide", "level": None, "batch_id": None, "find": None, "sort": "risk", "offset": 0,
                        "limit": 50, **kw}
                out = triage_api.queue(Response(), **args, user=None, conn=c)
                took.append((time.perf_counter() - t) * 1000)
            print(f"  {label:32} {statistics.median(took):8.0f}   ({len(out['records'])} rows)")
finally:
    scratch_db.drop(name)
