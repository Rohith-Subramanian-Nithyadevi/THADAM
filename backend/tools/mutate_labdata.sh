#!/bin/sh
# Mutation check for the Lab / Offline / Online switch and the hidden lab data (C64; dev tool). Each line breaks one rule;
# the tests must then fail ("failed" in the result line = the mutation was caught).
#   docker compose --profile test run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_labdata.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -p no:cacheprovider -x tests/test_labdata.py tests/test_netmode.py 2>&1 | tail -1)
  echo "$1 -> $r"
}
A=migrations/versions/0028_lab_switch.py
B=migrations/versions/0029_lab_rows_hidden.py
run "L1 complaint parts of a lab file shown" $B '"id NOT IN (SELECT revision_id FROM app.lab_revision)"' '"true"'
run "L2 a hidden lab file named in the list" app/worklist.py "JOIN app.batch bf ON" "LEFT JOIN app.batch bf ON"
run "L3 visits of lab websites shown" $B '"capture_job": "indicator_id NOT IN (SELECT indicator_id FROM app.lab_indicator)"' '"capture_job": "true"'
run "L4 AI looks of lab websites shown" $B '"website_id NOT IN (SELECT indicator_id FROM app.lab_indicator)"' '"true"'
run "L5 lab files listed" $A '"batch": "NOT is_lab"' '"batch": "true"'
run "L6 lab websites listed" $A '"indicator": NOT_LAB_INDICATOR.format("id")' '"indicator": "true"'
run "L7 real data can be marked as lab" $A "AND b.file_name !~ '^SYNTHETIC'" "AND false"
run "L8 lab data shown in Offline and Online" app/db.py "= 'lab' THEN 'off' ELSE 'on'" "= 'lab' THEN 'off' ELSE 'off'"
run "L9 complaint page names the hidden file only" app/complaint.py "br.complaint_revision_id = cr.id ORDER BY" "br.id = cr.batch_row_id ORDER BY"
run "L10 the switch is not kept" app/netmode.py "if mode != before:" "if False:"
