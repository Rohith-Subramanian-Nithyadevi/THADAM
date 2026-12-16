#!/bin/sh
# Mutation check for F18 (dev tool): the 11 PS (h) parameters, "Unknown" never turned into "No", human verification, safe export.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_payreport.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_payreport.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
R=app/payreport.py
run "R1 not analysed means No" $R "    return UNKNOWN if result is None else" "    return \"No\" if result is None else" "unknown"
run "R2 an open question counts as No" $R "    return None if None in results else False" "    return False" "open_question"
run "R3 one mark is enough" $R "if not marks or None in marks:" "if not any(marks):" "human_verification"
run "R4 a mark on an older score counts" $R 'if f.get("human") and f["human"]["current"] else None' 'if f.get("human") else None' "human_verification"
run "R5 all rejected still Confirmed" $R 'return "Confirmed" if "confirmed" in marks else "Rejected"' 'return "Confirmed"' "human_verification"
run "R6 rules that do not apply are counted" $R 'red = [f for f in flags if f["applicable"] and f["result"] is True]
    if pay is None:' 'red = [f for f in flags]
    if pay is None:' "number_and_explanation"
run "R7 number shown without an analysis" $R 'str(len(red)) if run and pay is not None else UNKNOWN' 'str(len(red))' "unknown"
run "R8 percentage without an analysis" $R 'UNKNOWN if pay is None or not run else pct_label(pct)' 'pct_label(pct)' "unknown or no_payment"
run "R9 a visible receiver is hidden" $R '"Visible" if receivers else' '"Not Visible" if receivers else' "lab_pattern"
run "R10 export not neutralised" $R 'safe_cell(v) for v in' 'v for v in' "hostile_name"
run "R11 full-width formula signs allowed" app/sheets.py ', "\uff1d", "\uff0b", "\uff0d", "\uff20")' ')' "neutralised"
run "R12 blanks before a formula allowed" app/sheets.py ' or text.lstrip().startswith(RISKY)' '' "neutralised"
run "R13 Admin may read it" app/payreport_api.py 'require_role("analyst", "reviewer", "auditor")' 'require_role("analyst", "reviewer", "auditor", "admin")' "who_may"
run "R14 export not audited" app/payreport_api.py '    record_event(conn, action="payment.exported"' '    (lambda *a, **k: None)(conn, action="payment.exported"' "same_11"
