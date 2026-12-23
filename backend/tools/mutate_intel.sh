#!/bin/sh
# Mutation check for F16 (dev tool): five PS states, stale copies, broken lists, label kept in step, database guards.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_intel.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_intel.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0016_intel.py
I=app/intel.py
run "I1 stale copy counts as current" $I "now - good <= timedelta(hours=r[5])" "True" "out_of_date"
run "I1b watching counts as reported" $I "status IN ('previously_reported', 'previously_actioned')" "status IN ('previously_reported', 'under_monitoring', 'previously_actioned')" "watching"
run "I2 stale means Not Found" $I "    elif stale:" "    elif False:" "out_of_date or never_refreshed"
run "I3 no source means Not Found" $I "    elif not srcs:" "    elif False:" "outside_the_lab"
run "I4 lab feed used outside the lab" $I 'if r[6] and settings.network_mode != "lab":' "if False:" "outside_the_lab"
run "I5 empty list accepted" $I '    if not found:
        raise ValueError("list has no usable entry")' "" "broken_download"
run "I6 mostly broken list accepted" $I "if bad > len(found):" "if False:" "broken_download"
run "I7 parent listing ignored" $I "    out, name = [host], host" "    return [host]
    out, name = [host], host" "listed_parent"
run "I8 listing from an old copy confirms" $I 'confirmed = [h for h in hits if h["current"]]' "confirmed = hits" "out_of_date"
run "I9 delisted domain keeps the label" $I "        elif code in current:" "        elif False:" "delisted"
run "I10 old copy clears the label" $I "        elif code in current:" "        else:" "out_of_date"
run "I11 shared CDN address is a link" $I '!= "yes":' '!= "x":' "shared_cdn"
run "I12 no re-score on a changed answer" $I "        score.queue_for_domain(conn, domain_id)" "        pass" "changed_answer"
run "I13 no rest after a failure" $I "< timedelta(minutes=10)" "< timedelta(0)" "rests_ten"
run "I14 entries that left the list stay" $I "AND removed_at IS NULL AND last_refresh_id <> %s" "AND removed_at IS NULL AND last_refresh_id = -%s" "delisted"
run "I15 Suspected shown as No" $I '"not_found": "No"}' '"not_found": "No", "suspected": "No"}' "listed_parent"
run "I16 Not Found with a stale source (db)" $M "(s->>'current') IS DISTINCT FROM 'true' OR " "" "sql_not_found"
run "I17 Confirmed without a listing (db)" $M "WHERE s->>'current' = 'true' AND s->>'listed' = 'true') THEN" ") THEN" "sql_not_found"
run "I18 any fact can be ended (db)" $M "AND OLD.source LIKE 'intel:%'" "" "only_a_list_fact"
run "I19 not listed although a copy is old (rule)" app/scoring.py 's.get("current") is True and s.get("listed") is False' 's.get("listed") is False' "three_valued"
run "I20 analyst loads a list" app/intel_api.py 'admins = require_role("admin")' 'admins = require_role("admin", "analyst")' "who_may"
run "I21 www link without its domain" app/correlate.py '[host, host.removeprefix("www.")]' '[host]' "www_link" tests/test_correlate.py
run "I22 link on a blacklisted domain shown as New" $M 'UPGRADE = """' 'OWN_OR_DOMAIN = OWN
UPGRADE = """' "link_on_a_blacklisted"
