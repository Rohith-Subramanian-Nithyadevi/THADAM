#!/bin/sh
# Mutation check for F17 (dev tool): passive payment analysis, "unknown" never turned into "no", one link visit, the
# shipped rule set. Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_payments.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_payments.py tests/test_payflow.py -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0017_payments.py
A=app/payments.py
R=app/payrules.py
F=app/payflow.py
run "P1 a warning counts as a payment request" $A "            if NEGATION.search(before):
                continue" "" "words_count"
run "P2 unsure OCR is reported" $A " or conf < OCR_MIN_CONFIDENCE" "" "ocr_below"
run "P3 OCR that did not run is hidden" $A '            scan.problems.append("OCR did not run")' "            pass" "cannot_run"
run "P4 any number of link visits" $A "len(scan.links) < MAX_LINKS" "True" "capped"
run "P5 known gateway visited" $A "            if g:
                gateway(url" "            if False:
                gateway(url" "known_gateway_link"
run "P6 huge pictures opened" $A 'simplefilter("error"' 'simplefilter("ignore"' "broken_or_huge"
run "P7 not analysed means no flag" $R "        if pay is None:
            return _unknown(" "        if pay is None:
            return _out(False, 'x', 'x') or _unknown(" "not_analysed_is_unknown"
run "P8 unlisted gateway is fine" $R 'return "requires_verification" if any(' 'return "no" if any(' "unlisted_gateway"
run "P9 watch list ignored" $R 'return "yes"
' 'return "no"
' "watch_list_gateway"
run "P10 QR without a name is fine" $R "    if blind:" "    if False:" "each_lab_pattern"
run "P11 crypto with other ways is crypto only" $R 'if modes and modes <= {"crypto", "gift_card"}:' 'if "crypto" in modes:' "each_lab_pattern or payment_rules"
run "P12 one visit is enough to see a change" $R "    if len(seen) < 2:" "    if False:" "change_and_reuse"
run "P13 link whose end is unknown is safe" $R 'return _out(None, "A payment link was found but' 'return _out(False, "A payment link was found but' "payment_link_rules"
run "P14 links on a landing page are followed" $F 'if job_reason != "payment_link" and scan.links:' "if scan.links:" "not_followed_further"
run "P15 a failed analysis is stored as fine" $F "VALUES (%s, 'failed', %s, %s, %s) ON CONFLICT" "VALUES (%s, 'ok', %s, %s, %s) ON CONFLICT" "failed_analysis"
run "P16 an unanalysed visit says no payment" $F "    if cap is None or conn.execute(" "    if False and conn.execute(" "bundle_items or no_bundle"
run "P17 failed visits are analysed" $F "AND c.outcome = ANY(%s::app.capture_outcome[]) " "AND %s::text[] IS NOT NULL " "failed_visits"
run "P18 OCR finding without a confidence (db)" $M "    CHECK (extractor <> 'ocr' OR confidence IS NOT NULL),
" "" "need_a_confidence"
run "P19 findings can be changed (db)" $M 'CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}' 'CREATE TRIGGER {t}_no_update_delete BEFORE DELETE ON app.{t}' "insert_only"
run "P20 the Wing's rule set is replaced (db)" $M "IF NOT (SELECT shipped FROM cfg.rule_config WHERE state = 'active') THEN" "IF false THEN" "never_replaced"
run "P21 the app may mark a rule set as shipped (db)" $M "REVOKE INSERT ON cfg.rule_config FROM thadam_app;" "" "cannot_pretend"
run "P22 own pages count as another website" $F 'if "://" in v else v) != own]' 'if "://" in v else v)]' "same_website"
