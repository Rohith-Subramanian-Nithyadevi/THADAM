#!/bin/sh
# Mutation check for F22 (dev tool): weak links never merge, analyst decisions win, the victim's own IDs are not used.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_campaign.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_campaign.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
C=app/campaign.py
A=app/campaign_api.py
run "C1 weak links merge" $C "WHERE e.active AND t.strength = 'strong'" "WHERE e.active" "weak_link or cdn"
run "C2 an unconfirmed role is strong" $C 'if got & {"payment_destination", "scam_contact"} else "named_together"' 'if True else "named_together"' "weak_link"
run "C3 keep apart is ignored" $C '        if any(x in union and y in union for x, y in apart):' '        if False:' "apart or split_keeps"
run "C4 a split is not remembered" $C '            _override(conn, website_id, other, "apart", actor, reason)' '            pass' "split_keeps"
run "C5 a merge is not remembered" $C '            _override(conn, x, y, "together", actor, reason)' '            pass' "merge_joins"
run "C6 every run makes new links" $C 'fresh += bool(row[0])' 'fresh += 1' "second_run"
run "C7 small pages compare alike" $C 'if len(shape.tags) < MIN_TEMPLATE_TAGS:' 'if False:' "small_pages"
run "C8 split is not audited" $C 'record_event(conn, action="campaign.split",' '(lambda *a, **k: None)(conn, action="campaign.split",' "split_keeps"
run "C9 Admin may read" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' "who_may"
run "C10 Auditor may change" $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")' "who_may"
# F24 re-emergence
run "C11 reopened campaigns give leads" app/campaign.py '    if status not in ("actioned", "closed"):' '    if False:' "reopened"
run "C12 weak links given as reasons" app/campaign.py "WHERE t.strength = 'strong' AND e.active" "WHERE e.active" "only_strong"
run "C13 lead not audited" app/campaign.py '        record_event(conn, action="campaign.reemerged"' '        (lambda *a, **k: None)(conn, action="campaign.reemerged"' "mirror"
