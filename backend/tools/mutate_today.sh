#!/bin/sh
# Mutation check for frontend Stage 7 (C59; dev tool): Today counts (B4), the global search (B8) and the Reference
# lists (B9). Each line breaks one rule; the named tests must then fail ("failed" in the result line = the mutation
# was caught).
#   docker compose --profile test --profile lab run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_today.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x "$5" -k "$6" 2>&1 | tail -1)
  echo "$1 -> $r"
}
D=app/dashboard_api.py
T=tests/test_dashboard.py
run "T1 a low-coverage low score counts as low" $D "count(*) FILTER (WHERE step = 'to_decide' AND level IS NULL) FROM q" "count(*) FILTER (WHERE step = 'to_decide' AND level = 'not_scored') FROM q" $T "queue_counts"
run "T2 returned counts every case to decide" $D "count(*) FILTER (WHERE returned)," "count(*) FILTER (WHERE step = 'to_decide')," $T "queue_counts"
run "T3 further examination is not counted" $D "count(*) FILTER (WHERE state = 'needs_examination')," "0," $T "decision_moves"
run "T4 approved alerts still counted" $D "FROM app.alert WHERE state = 'open' GROUP BY 1" "FROM app.alert GROUP BY 1" tests/test_monitor.py "today_counts"
run "T5 stopped sites counted as watched" $D "FROM app.monitor_target WHERE active\"" "FROM app.monitor_target\"" tests/test_monitor.py "today_counts"
run "T6 an approved notice still waits" $D "WHERE f.docx_sha256 IS NOT NULL AND NOT EXISTS" "WHERE f.docx_sha256 IS NOT NULL AND EXISTS" tests/test_notice.py "today_counts"
run "T7 visits outside the window counted" $D "FROM app.capture WHERE finished_at >= %s GROUP BY 1\"," "FROM app.capture WHERE finished_at >= %s - interval '1 day' GROUP BY 1\"," $T "visits_that_ended"
run "T8 the Admin sees file names" $D '    out["batches"] = {"by_state": dict(states),' '    out["recent"] = _batches(conn)
        out["batches"] = {"by_state": dict(states),' $T "admin_sees_system"
run "T9 search text used as a pattern" $D "    like = _like(q)" "    like = f'%{q.strip()}%' if q.strip() else None" $T "taken_as_written"
run "T10 total is the page size" $D 'return {"total": total, "hits"' 'return {"total": len(rows), "hits"' $T "five_per_group"
run "T11 websites counted with identifiers" $D "WHERE NOT type::text = ANY(%(sites)s) AND value_norm ILIKE %(like)s\"," "WHERE value_norm ILIKE %(like)s\"," $T "search_groups"
run "T12 the Admin may search" $D 'q: str = Query(min_length=2, max_length=200), user: CurrentUser = Depends(readers)' 'q: str = Query(min_length=2, max_length=200), user: CurrentUser = Depends(everyone)' $T "who_may_search"
run "T13 an Analyst may read the reference lists" $D 'reference_readers = require_role("reviewer", "auditor", "admin")' 'reference_readers = require_role("analyst", "reviewer", "auditor", "admin")' $T "who_may_read_the_reference"
run "T14 link types not strong first" $D '"ORDER BY strength, code"' '"ORDER BY code"' $T "reference_lists_are"
run "T15 status order upside down" $D "FROM cfg.status_precedence ORDER BY rank DESC" "FROM cfg.status_precedence ORDER BY rank" $T "reference_lists_are"
run "T16 counts may be cached" $D '    response.headers["Cache-Control"] = "no-store"
    now = ' '    now = ' $T "queue_counts"
