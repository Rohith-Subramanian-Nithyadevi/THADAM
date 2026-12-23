#!/bin/sh
# Mutation check for F11 (dev tool): the three-valued score, rounding and levels, hard rules, payment applicability,
# detectors, config checks, the stored run + replay, maker-checker, insert-only rows, re-score hooks, API roles.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_score.sh
# Each line breaks one rule in a copy; every line must end in "N failed" (or "N error").
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$3" "$4" "$5" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o)
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x $2 2>&1 | tail -1)
  echo "$1 -> $r"
}
S=app/scoring.py
D=app/score.py
A=app/score_api.py
E=app/enrich.py
C=app/capture.py
M=migrations/versions/0010_scoring.py
R=tests/test_scoring_rules.py
F=tests/test_score_flow.py
run "S1 unknown counted as false" $R $S '    e = [f for f in a if f["result"] is not None]' '    e = a'
run "S2 nothing evaluated gives 0%" $R $S 'exact = Fraction(tw, ew) if ew else None' 'exact = Fraction(tw, ew) if ew else Fraction(0)'
run "S3 rounding half-even" $R $S 'rounding=ROUND_HALF_UP)' 'rounding="ROUND_HALF_EVEN")'
run "S4 level from the rounded value" $R $S 'if exact * 100 >= _min_pct(lv["min_pct"]):' 'if Fraction(_round(exact * 100, 2)) >= _min_pct(lv["min_pct"]):'
run "S5 hard rule can lower the level" $R $S '(level is None or LEVELS.index(h["min_level"]) > LEVELS.index(level))' 'True'
run "S6 hard rule fires on unknown" $R $S 'results.get(h["rule"]) is True and' 'results.get(h["rule"]) is not False and'
run "S7 no payment mode still applies" $R $S 'isinstance(pay.get("modes"), list) and not pay["modes"]:' 'False:'
run "S8 coverage by count, not weight" $R $S 'Fraction(ew, aw) * 100' 'Fraction(len(e), len(a)) * 100'
run "S9 floats accepted" $R $S '    if isinstance(obj, float):' '    if False:'
run "S10 true accepted as weight" $R $S 'if type(w) is not int or not 1 <= w <= 10:' 'if not isinstance(w, int) or not 1 <= w <= 10:'
run "S11 recent registration boundary" $R $S '    if days < limit:' '    if days <= limit:'
run "S12 failed registry read as hidden" $R $S '    if "ok" not in (reg.get("rdap_status"), reg.get("whois_status")):' '    if False:'
run "S13 CDN neighbours counted" $R $S '    if inputs.get("cdn") == "yes":' '    if False:'
run "S13b watching counts as a report" $R $S 'if s["status"] == "previously_reported"  #' 'if s["status"] in ("previously_reported", "under_monitoring")  #'
run "S13c watched neighbour is suspicious" $R $S '"previously_reported", "previously_actioned")' '"previously_reported", "previously_actioned", "under_monitoring")'
run "S14 not blacklisted claimed" $R $S 'return _unknown("No blacklist source' 'return Outcome(False, "No blacklist source'
run "S15 unchecked certificate judged" $R $S '    if tls.get("checked") is not True:' '    if False:'
run "S16 failed DNS lookups compared" $R $S 'isinstance(d, dict) and d.get("status") == "ok" and' 'isinstance(d, dict) and'
run "S17 change window ignored" $R $S 'as_of - window <= at <= as_of' 'at <= as_of'
run "S18 own subdomain counted as off-site" $R $S '_str(h.get("registrable")) or _str(h.get("host"))' '_str(h.get("host"))'
run "S19 own complaints counted as internal report" $R $S '
            and not str(s.get("source", "")).startswith("internal_complaints")]' ']'
run "S20 odd input crashes the score" $R $S '            except Exception as exc:  # odd input' '            except ZeroDivisionError as exc:  # odd input'
run "S21 rule without detector counted false" $R $S '            out = _not_built(rule["needs"])' '            out = Outcome(False, "x", "x")'
run "S22 unknown config key accepted" $R $S '    for k in set(c) - CONFIG_KEYS:' '    for k in []:'
run "S23 hash not canonical" $R $S 'sort_keys=True, ensure_ascii=False' 'sort_keys=False, ensure_ascii=False'
run "S24 levels may go down" $R $S 'any(a >= b for a, b in zip(mins, mins[1:]))' 'False'
run "D1 run without its config hash" $F $M 'WHERE c.id = NEW.config_id AND c.sha256 = NEW.config_sha256) THEN' 'WHERE c.id = NEW.config_id) THEN'
run "D2 maker may check in SQL" $F $M '    CONSTRAINT rule_config_maker_is_not_checker CHECK (activated_by IS NULL OR activated_by <> authored_by),' ''
run "D3 score runs changeable" $F $M 'BEFORE UPDATE OR DELETE ON app.score_run' 'BEFORE DELETE ON app.score_run'
run "D4 config text changeable" $F $M 'OR NEW.body <> OLD.body ' ''
run "D5 author activates in code" $F $D '    if author is not None and str(author) == str(user_id):' '    if False:'
run "D6 replay does not compare" $F $D '            if again[k] != stored[k]:' '            if False:'
run "D7 input file not re-hashed" $F $D 'raw = b"".join(store.read_verified(inputs_sha))' 'raw = open(store.path(inputs_sha), "rb").read()'
run "D8 retried for ever" $F $D '(settings.score_max_attempts, ind_id, job_id)' '(32767, ind_id, job_id)'
run "D9 new config does not rescore" $F $D '    queued = queue_websites(conn, ids, "config_changed")' '    queued = 0'
run "D10 payment modes claimed checked" $F $D '        "payment": None,' '        "payment": {"modes": []},'
run "H1 lookup does not rescore" $F $E 'summary["scores_queued"] = score.queue_for_domain(conn, domain_id)' 'summary["scores_queued"] = 0'
run "H2 domain lookup skips its URLs" $F $D '"SELECT indicator_id FROM app.url WHERE domain_id = %s",' '"SELECT indicator_id FROM app.url WHERE false AND domain_id = %s",'
run "H3 capture does not rescore" tests/test_capture_flow.py $C '    score.queue_for_website(conn, ind)' '    pass'
run "A1 admin reads scores" $F $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")'
run "A2 auditor asks for scores" $F $A 'requesters = require_role("analyst", "reviewer")' 'requesters = require_role("analyst", "reviewer", "auditor")'
run "A3 reviewer drafts configs" $F $A 'authors = require_role("admin")' 'authors = require_role("admin", "reviewer")'
