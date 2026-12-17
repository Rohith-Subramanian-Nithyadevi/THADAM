#!/bin/sh
# Mutation check for F27 (dev tool): reachable levels, refusal at activation with the reason, back-test changes nothing.
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_whatif.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_whatif.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
W=app/whatif.py
P=app/score.py
A=app/score_api.py
run "W1 not-built rules counted" $W '    built = [r for r in config["rules"] if r.get("detector") != "not_built"]' '    built = list(config["rules"])' "impossible or thresholds"
run "W2 hard rules ignored" $W '        if h["rule"] in codes and out:' '        if False:' "hard_rule"
run "W3 activation not checked" $P '    if reasons := whatif.unreachable_actions(json.loads(body)):' '    if reasons := []:' "impossible"
run "W4 refusal not audited" $A '        record_event(conn, action="rule_config.activation_refused"' '        (lambda *a, **k: None)(conn, action="rule_config.activation_refused"' "impossible"
run "W5 back-test scores with the active rules twice" $W '        now[ind], new[ind] = scoring.score(inputs, active), scoring.score(inputs, draft)' '        now[ind], new[ind] = scoring.score(inputs, active), scoring.score(inputs, active)' "ranks_follow"
run "W6 rank change sign flipped" $W '                      "rank_change": r_now[ind] - r_new[ind],' '                      "rank_change": r_new[ind] - r_now[ind],' "ranks_follow"
run "W7 Notice needs only critical" $W '"Notice": ("high", "critical"),' '"Notice": ("high",),' "one_rule"
run "W8 levels: lowest wins" $W '        out.add(max((lv for lv in levels if pct >= lv[1]), key=lambda lv: lv[1])[0])' '        out.add(min((lv for lv in levels if pct >= lv[1]), key=lambda lv: lv[1])[0])' "every_level or one_rule"
run "W9 back-test not audited" $W '    record_event(conn, action="rule_config.back_tested"' '    (lambda *a, **k: None)(conn, action="rule_config.back_tested"' "back_test"
