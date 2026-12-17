#!/bin/sh
# Mutation check for F23 (dev tool): Unknown is never a change, only new related domains count, alerts are audited
# and limited to the right roles, export cells are safe.
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_monitor.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_monitor.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=app/monitor.py
A=app/monitor_api.py
run "M1 Unknown counts as a change" $M '        if t not in before or t not in after:
            continue' '        if False:
            continue' "unknown_on_either"
run "M2 a leaving domain is new" $M '            added = sorted(set(a) - set(b))' '            added = sorted(set(a) ^ set(b))' "leaving"
run "M3 no lookup = no address" $M '    if dns and dns[0] in ("ok", "no_record"):' '    if True:' "baseline"
run "M4 the first run raises alerts" $M '    if prev is not None:' '    if True:' "baseline or swaps"
run "M5 jitter of 50 %" $M 'JITTER = 0.1 ' 'JITTER = 0.5 ' "schedule"
run "M6 export cells not neutralised" $M '    w.writerows([[safe_cell(v) for v in _line(a)] for a in rows])' '    w.writerows([_line(a) for a in rows])' "export"
run "M7 export not audited" $A '    record_event(conn, action="alerts.exported"' '    (lambda *a, **k: None)(conn, action="alerts.exported"' "export"
run "M8 stop keeps the status" $M '    if was and not active:' '    if False:' "stop_ends"
run "M9 Auditor may act" $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")' "who_may"
run "M10 Admin may read" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' "who_may"
run "M11 two runs at once" $M '        raise Refused("run_in_progress")' '        pass' "swaps"
run "M12 payment level ignored" $M '                "INSERT INTO app.alert (change_event_id, severity) SELECT %s, severity FROM cfg.change_type "' '                "INSERT INTO app.alert (change_event_id, severity) SELECT %s, '"'low'"' FROM cfg.change_type "' "swaps"
