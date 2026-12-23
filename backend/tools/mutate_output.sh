#!/bin/sh
# Mutation check for F21 (dev tool): the 24 PS section C fields, Action Recommended, Unknown kept, text-only cells.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_output.sh
# Each line breaks one rule in a copy; every line must end in "N failed" (or "N error").
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_output.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
O=app/output.py
A=app/output_api.py
run "O1 a field is renamed" $O '"Suspicious Payment Indicator",
    "Payment Red Flags"' '"Suspicious Payment",
    "Payment Red Flags"' "exact_ps_names"
run "O2 Block on high risk alone" $O 'if high and (f["listed"] or f["illegal_gateway"]):' 'if high:' "first_rule"
run "O3 Notice without a person" $O 'if high and f["state"] in ("confirmed", "modified") and f["contact"]:' 'if high and f["contact"]:' "first_rule"
run "O4 Notice without an address" $O 'and f["state"] in ("confirmed", "modified") and f["contact"]:' 'and f["state"] in ("confirmed", "modified"):' "first_rule"
run "O5 a CAPTCHA page is judged" $O '    if f["wall"]:' '    if False:' "first_rule"
run "O6 low coverage is judged" $O 'if f["coverage"] is None or f["coverage"] < MIN_COVERAGE:' 'if f["coverage"] is None:' "first_rule"
run "O7 the allow list is forgotten" $O 'if f["status"] == "whitelisted_benign":' 'if False:' "first_rule"
run "O8 a rejected record is still acted on" $O 'if f["state"] in ("rejected", "benign_false_positive"):' 'if False:' "first_rule"
run "O9 not scored means 0 flags" $O 'if f["family"] != "payment"]) if run else UNKNOWN,' 'if f["family"] != "payment"]),' "unknown_never_no"
run "O10 not analysed means 0 payment flags" $O 'if f["family"] == "payment"]) if run and pay is not None else UNKNOWN,' 'if f["family"] == "payment"]),' "unknown_never_no"
run "O11 an AI suggestion looks final" $O '" (AI suggestion, not confirmed)")' '"")' "named_as_a_suggestion"
run "O12 benign counts as confirmed" $O '"benign_false_positive": "Rejected"}' '"benign_false_positive": "Confirmed"}' "named_as_a_suggestion"
run "O13 CSV cells not neutralised" $O 'w.writerows([[safe_cell(r["fields"][k]) for k in FIELDS] for r in rows])' 'w.writerows([[r["fields"][k] for k in FIELDS] for r in rows])' "exactly_the_24"
run "O14 XLSX cells not neutralised" $O '            ws.append([safe_cell(v) for v in line])' '            ws.append(list(line))' "text_only"
run "O15 a long list is cut silently" $A '    if len(ids) > output.MAX_RECORDS:' '    if False:' "refused_not_cut"
run "O16 the export is not audited" $A '    record_event(conn, action="output.exported"' '    (lambda *a, **k: None)(conn, action="output.exported"' "exactly_the_24"
run "O17 Admin may export" $A 'require_role("analyst", "reviewer", "auditor")' 'require_role("analyst", "reviewer", "auditor", "admin")' "who_may"
run "O18 the queue filter is ignored" $A 'WHERE {STEP_WHERE} "' 'WHERE true "' "queue_filters"
run "O19 the risk level filter is ignored" $A '"level": level, "step": step, "rid"' '"level": None, "step": step, "rid"' "queue_filters"
run "O20 the file filter is ignored" $A '{"batch": batch_id,' '{"batch": None,' "queue_filters"
run "O21 a reason has no Tamil text" $O '"Not scored yet.": "' '"Not scored.": "' "tamil"
