#!/bin/sh
# Mutation check for frontend Stage 5 (C57; dev tool): website list, profile, links, identifiers. Each line breaks one
# rule; the named tests must then fail ("failed" in the result line = the mutation was caught).
#   docker compose --profile test --profile lab run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_websites.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_websites.py -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
W=app/websites.py
A=app/websites_api.py
run "S1 low with little coverage shown as low" $W "CASE WHEN level = 'low' AND coalesce(coverage_pct, 0) < {scoring.MIN_COVERAGE} THEN NULL ELSE level END AS shown" "level AS shown" "nothing_is_low or one_row"
run "S2 returned approval counted as done" $W "OR a.decision = 'returned'
           THEN 'to_decide' WHEN a.decision = 'approved'" "
           THEN 'to_decide' WHEN a.decision IN ('approved', 'returned')" "review_counts or one_row"
run "S3 not_scored filter drops unscored sites" $W "OR (%(level)s = 'not_scored' AND level IS NULL))" ")" "filters or nothing_is_low"
run "S4 visit=none matches nothing" $W "OR (%(visit)s = 'none' AND visit IS NULL)" "" "nothing_is_low or filters"
run "S5 risk order reversed" $W '"risk": "shown_rank DESC NULLS LAST, red_flag_pct DESC NULLS LAST' '"risk": "shown_rank ASC NULLS LAST, red_flag_pct DESC NULLS LAST' "risk_order"
run "S6 not a website answered as missing" $W '        raise Refused(422, "not_a_website")' '        raise Refused(404, "not_found")' "not_a_website"
run "S7 inactive links shown" $W '"WHERE e.active AND (e.src_id' '"WHERE (e.src_id' "links"
run "S8 the other end is this site" $W '        other, other_name = (b, name_b) if here_is_a else (a, name_a)' '        other, other_name = (a, name_a) if here_is_a else (b, name_b)' "links"
run "S9 repeated filter ignored" $W " WHERE NOT %(repeated)s OR complaints > 1" " WHERE true OR %(repeated)s" "identifiers"
run "S10 history oldest first" $W "        ORDER BY 2 DESC NULLS LAST LIMIT %(limit)s" "        ORDER BY 2 ASC NULLS LAST LIMIT %(limit)s" "one_website or history"
run "S11 Admin may read" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' "who_may_read"
run "S12 answers may be cached" $A '    response.headers["Cache-Control"] = "no-store"
    return websites.sites(' '    return websites.sites(' "one_row"
