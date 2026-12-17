#!/bin/sh
# Mutation check for F29 audit API (dev tool).
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_audit_api.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
A=app/audit_api.py
run "U1 analyst reads the log" $A 'readers = require_role("auditor", "admin")' 'readers = require_role("auditor", "admin", "analyst")' "who_may"
run "U2 chain check not logged" $A '    record_event(conn, action="audit.chain_verified"' '    (lambda *a, **k: None)(conn, action="audit.chain_verified"' "itself_logged"
run "U3 export not safe" $A 'w.writerow([safe_cell(' 'w.writerow([(' "spreadsheet_safe"
run "U4 oldest first" $A 'ORDER BY e.seq DESC LIMIT' 'ORDER BY e.seq ASC LIMIT' "paging"
run "U5 filter ignored" $A "(%(a)s::text IS NULL OR e.action LIKE %(a)s || '%%')" "(%(a)s::text IS NULL OR TRUE)" "paging"
run "U6 export not logged" $A '    record_event(conn, action="audit.exported"' '    (lambda *a, **k: None)(conn, action="audit.exported"' "spreadsheet_safe"
