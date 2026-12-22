#!/bin/sh
# Mutation check for frontend Stage 6 (C58; dev tool): the queue's Returned and Further examination lists (B14) and the
# list of every evidence bundle (B13). Each line breaks one rule; the named tests must then fail ("failed" in the
# result line = the mutation was caught).
#   docker compose --profile test --profile lab run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_review_lists.sh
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
T=app/triage_api.py
O=app/output_api.py
E=app/evidence_api.py
run "R1 returned list holds every case to decide" $T "OR (%(step)s = 'returned' AND returned) " "OR (%(step)s = 'returned' AND step = 'to_decide') " tests/test_triage.py "returned_and_further"
run "R2 further list holds the wrong state" $T "OR (%(step)s = 'further' AND state = 'needs_examination'))" "OR (%(step)s = 'further' AND state = 'under_review'))" tests/test_triage.py "returned_and_further"
run "R3 returned count counts every case to decide" $T "count(*) FILTER (WHERE returned) AS returned" "count(*) FILTER (WHERE step = 'to_decide') AS returned" tests/test_triage.py "returned_and_further"
run "R4 export ignores the new lists" $O 'f" SELECT id FROM q WHERE {STEP_WHERE} "' 'f" SELECT id FROM q WHERE (%(step)s = '"'"'all'"'"' OR step = %(step)s) "' tests/test_triage.py "returned_and_further"
run "R5 bundles oldest first" $E "{where} ORDER BY b.id DESC LIMIT" "{where} ORDER BY b.id LIMIT" tests/test_evidence.py "every_bundle"
run "R6 search ignored" $E 'where = ("WHERE %(find)s::text IS NULL OR' 'where = ("WHERE true OR %(find)s::text IS NULL OR' tests/test_evidence.py "every_bundle"
run "R7 total is the page size" $E 'return {"total": total, "offset": offset' 'return {"total": len(rows), "offset": offset' tests/test_evidence.py "every_bundle"
run "R8 Admin may read the list" $E '                user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    """Frontend Stage 6' '                user: CurrentUser = Depends(require_role("analyst", "reviewer", "auditor", "admin")), conn: psycopg.Connection = Depends(get_db)) -> dict:
    """Frontend Stage 6' tests/test_evidence.py "roles"
run "R9 the list may be cached" $E '    response.headers["Cache-Control"] = "no-store"
    return {"total": total' '    return {"total": total' tests/test_evidence.py "every_bundle"
run "R10 the notice is not named" $E '"notice": None if r[9] is None else {"id": r[9], "ref_no": r[10]}' '"notice": None' tests/test_notice.py "bundle_list"
