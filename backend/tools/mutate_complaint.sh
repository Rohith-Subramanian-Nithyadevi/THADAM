#!/bin/sh
# Mutation check for frontend Stage 4 (C56, C62; dev tool): complaint facts, file progress, officer marks, AI reading.
# Each line breaks one rule; the named tests must then fail ("failed" in the result line = the mutation was caught).
#   docker compose --profile test --profile lab run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_complaint.sh
# Optional argument: only the mutations whose name starts with it (M or R), so both halves can run at the same time.
ONLY="$1"
run() {
  case "$1" in "$ONLY"*) ;; *) return ;; esac
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x "tests/$5" -k "$6" 2>&1 | tail -1)
  echo "$1 -> $r"
}
C=app/complaint.py
A=app/complaint_api.py
R=app/reading.py
TC=test_complaint_api.py
TR=test_reading.py
run "M1 reject without a reason" $C 'if action == "reject" and reason is None:' 'if False:' $TC "marks_are_new"
run "M2 any role word accepted" $C 'if action == "role" and role not in ROLES:' 'if action == "role" and role is None:' $TC "marks_are_new"
run "M3 oldest mark shown" $C 'WHERE r.sighting_id = s.id ORDER BY r.id DESC LIMIT 1) sr' 'WHERE r.sighting_id = s.id ORDER BY r.id LIMIT 1) sr' $TC "marks_are_new"
run "M4 value not checked by its reader" $C '    if norm is None:
        raise Refused(422, "value_not_recognised")' '    if norm is None:
        norm = (value, value)' $TC "added_values"
run "M5 added while the batch still runs" $C 'if stage is None or stage[0] not in ("done", "failed", "dead"):' 'if stage is None:' $TC "added_values"
run "M6 the same identifier added twice" $C '        raise Refused(409, "already_in_complaint")' '        pass' $TC "added_values"
run "M7 correlation not queued again" $C "SET state = 'queued', attempts = 0" "SET state = state, attempts = 0" $TC "added_identifier"
run "M8 the replaced value stays accepted" $C '    if replaces is not None:
        conn.execute(' '    if False:
        conn.execute(' $TC "corrected_value"
run "M9 text position not checked" $C 'if span is not None and not _span_holds(' 'if False and not _span_holds(' $TC "span"
run "M10 unread complaints counted as nothing found" $C '"nothing_found": "x.extracted AND x.total = 0",' '"nothing_found": "x.total > 0",' $TC "batch_complaints"
run "M11 a decided case waits for the AI for ever" $C '"waiting": recs[0] - recs[1] - recs[3]}' '"waiting": recs[0] - recs[1]}' $TC "decided_before"
run "M12 Auditor may mark" $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")' $TC "only_officers"
run "R1 invented quote kept" $R '        if span:' '        if True:
            span = span or (0, 1)' $TR "keeps_real_quotes"
run "R2 summary may add an identifier" $R '    summary = None if new else a.summary.strip()' '    summary = a.summary.strip()' $TR "adds_an_identifier"
run "R3 amounts in the summary not checked" $R 'out += ["number" for n in' 'out += ["number" for n in [] and' $TR "adds_an_identifier"
run "R4 a type named at low confidence" $R 'fraud[0]["percent"] < MIN_TOP or ' '' $TR "low_confidence"
run "R5 a type named without any point" $R ' or fraud[0]["code"] == FRAUD_ABSTAIN or not points:' ' or fraud[0]["code"] == FRAUD_ABSTAIN:' $TR "low_confidence"
run "R6 orders to the AI left in" $R '    story, orders = classify.cut_orders(story)' '    orders = 1' $TR "orders_to_an_ai"
run "R7 no second try" $R 'for n in (1, 2):' 'for n in (1,):' $TR "one_retry"
run "R8 reading stored in clear" $R 'pii.encrypt_narrative(settings, got.summary) if got.summary else None,' 'got.summary.encode() if got.summary else None,' $TR "request_then_tick"
run "R9 runtime down counted as an answer" $R '                except llm.LlmUnavailable:
                    conn.rollback()
                    return {**out, "runtime_unavailable": 1}' '                except llm.LlmUnavailable:
                    conn.rollback()
                    out["done"] += 1' $TR "runtime_that_is_down"
