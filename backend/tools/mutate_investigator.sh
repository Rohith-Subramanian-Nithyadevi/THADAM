#!/bin/sh
# Mutation check for F28 (dev tool): step budget, allow-list, read-only connection, markers, trace kept.
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_investigator.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_investigator.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
I=app/investigator.py
A=app/investigator_api.py
run "V1 budget 13" $I 'MAX_STEPS = 12' 'MAX_STEPS = 13' "twelve"
run "V2 no last-step warning" $I '    if len(steps) == MAX_STEPS - 1:' '    if False:' "twelve"
run "V3 any tool name runs" $I '            elif d["tool"] not in TOOLS:' '            elif False:' "not_on_the_list"
run "V4 tool connection can write" $I '        ro.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")' '        ro.execute("SELECT 1")' "cannot_write"
run "V5 no markers around results" $I 'lines.append(f"<<<{marker} RESULT>>>' 'lines.append(f"<<<' "markers"
run "V6 step not stored" $I '            conn.commit()
            steps.append(step)' '            conn.rollback()
            steps.append(step)' "every_step"
run "V7 finish ignored" $I '            if status == "done":
                break' '            if False:
                break' "every_step"
run "V8 auditor may ask" $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")' "roles"
run "V9 two at once" $I '    if conn.execute("SELECT 1 FROM app.investigation WHERE website_id = %s AND status IN ('"'"'queued'"'"', '"'"'running'"'"')",
                    (dom,)).fetchone():' '    if False:' "roles"
run "V10 unavailable model hidden" $I '                status, why = "failed", "the local model is not available"' '                status, why = "stopped_budget", "the local model is not available"' "not_running"
run "V11 this website counted among the others" $I '"AND m.removed_at IS NULL AND m.indicator_id <> %s ORDER BY 1", (c[0], s[0])' '"AND m.removed_at IS NULL AND m.indicator_id <> -%s ORDER BY 1", (c[0], s[0])' "campaign_tool"
