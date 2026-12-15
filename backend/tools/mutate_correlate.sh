#!/bin/sh
# Mutation check for F08 rules (dev tool). Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_correlate.sh
# Each line breaks one rule in a copy of /srv; every line must end in "1 failed".
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o)
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_correlate.py 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0007_correlation.py
run "C1 allow-list beats Previously Reported" $M "g.rank >= 30" "g.rank >= 40"
run "C2 same batch counts as earlier" app/correlate.py "(b.uploaded_at, b.id) < (SELECT" "(b.uploaded_at, b.id) <= (SELECT"
run "C3 ended facts still count" $M "WHERE s.indicator_id = p_indicator AND s.valid_to IS NULL
    )" "WHERE s.indicator_id = p_indicator
    )"
run "C4 short names need one signal" app/correlate.py "if short and (skel + ed + jw_ok) < 2:" "if False:"
run "C5 skeleton not lower-cased" app/correlate.py "return s.casefold()" "return s"
run "C6 PSL wildcard ignored" app/correlate.py 'if len(cand) >= 2 and ".".join(cand[1:]) in wild:' "if False:"
run "C7 PSL exception ignored" app/correlate.py "return len(cand) - 1" "pass"
run "C8 brand inside any word" app/correlate.py 'rf"(?:^|[-0-9]){re.escape(kw)}(?:$|[-0-9])"' "re.escape(kw)"
run "C9 no Winkler prefix boost" app/correlate.py "        prefix += 1" "        pass"
run "C10 match insert not idempotent" app/correlate.py 'ON CONFLICT (indicator_id, matched_domain, method) DO NOTHING")' '")'
run "C11 extraction does not queue correlation" app/extract.py "    correlate.dispatch(settings, batch_id)" "    pass"
run "C12 reaper skips correlation" app/intake.py '"llm_label", "correlate")' '"llm_label")'
run "C13 edit limit ignores short names" app/correlate.py "ed = 1 <= d <= (1 if short else max_edit)" "ed = 1 <= d <= max_edit"
run "C14 allow-list fact not written" app/correlate.py "VALUES (%s, 'whitelisted_benign', 'allow_list', %s)" "SELECT %s, 'whitelisted_benign', 'allow_list', %s WHERE false"
