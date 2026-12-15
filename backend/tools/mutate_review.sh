#!/bin/sh
# Mutation check for F12 (dev tool): the maker-checker trigger, review actions, evidence, flags, roles.
# detectors, config checks, the stored run + replay, maker-checker, insert-only rows, re-score hooks, API roles.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_review.sh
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
M=migrations/versions/0011_review.py
V=app/review.py
A=app/review_api.py
T=tests/test_review_flow.py
run "T1 caller chooses the maker" $T $M '        NEW.maker_id := d.decided_by;
' ''
run "T2 checker need not be the transaction user" $T $M "IF uid IS NULL OR NEW.checker_id IS DISTINCT FROM uid THEN" "IF false THEN"
run "T3 inactive checker allowed" $T $M "WHERE u.id = NEW.checker_id AND u.is_active) THEN" "WHERE u.id = NEW.checker_id) THEN"
run "T4 analyst checker allowed" $T $M "u.role = 'reviewer') THEN" "u.role IN ('reviewer', 'analyst')) THEN"
run "T5 only the latest decider excluded" $T $M "AND r.decided_by = NEW.checker_id) THEN" "AND r.id = d.id AND r.decided_by = NEW.checker_id) THEN"
run "T6 an open question can be approved" $T $M "d.resulting_state NOT IN ('confirmed', 'modified', 'rejected', 'benign_false_positive')" "false"
run "T7 approved twice" $T $M "IF NEW.decision = 'approved' AND last_ok = d.id THEN" "IF false THEN"
run "T8 decision in another person's name" $T $M "IF uid IS NULL OR who IS DISTINCT FROM uid THEN" "IF false THEN"
run "T9 approvals changeable" $T $M "BEFORE UPDATE OR DELETE ON app.approval" "BEFORE DELETE ON app.approval"
run "T10 config author approves own config" $T $M "IF NEW.checker_id = c.authored_by THEN" "IF false THEN"
run "V1 accept without an AI classification" $T $V '        if prop is None:
            raise Refused(409, "no_ai_classification")
        proposal_id, top3 = prop' '        proposal_id, top3 = prop or (None, [])'
run "V2 modify to the AI's own choice" $T $V "elif not website_type or website_type == ai_choice:" "elif not website_type:"
run "V3 unknown outcome confirmable" $T $V '    if row[0] is None:
        raise Refused(422' '    if False:
        raise Refused(422'
run "V4 records not created" $T app/correlate.py "new_records = review.create_records(conn, batch_id)" "new_records = 0"
run "V5 activation skips maker-checker" $T app/score.py "    review.approve_rule_config(conn, config_id, user_id)
" ""
run "V6 flag state not shown" $T app/score.py '| {"human": human.get(f[0])}' '| {"human": None}'
run "V7 return without a reason" $T $V '    if decision == "returned" and not remark:
        raise Refused(422, "remark_required")
' ''
run "A1 auditor decides" $T $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")'
run "A2 any file as evidence" $T $A 'EVIDENCE_TYPES = ("image/png", "image/jpeg", "application/pdf")' 'EVIDENCE_TYPES = ("image/png", "image/jpeg", "application/pdf", "text/html")'
run "A3 admin reads records" $T $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")'
F=migrations/versions/0012_fraud_type.py
run "F1 benign decision with a fraud type (CHECK)" $T $F "    fraud_type_code IS NULL OR action IN ('accept', 'modify', 'select_other_category'));" "    true);"
run "F2 accept ignores the AI fraud type" $T $V "website_type, fraud_type = ai_choice, _top(fraud_top3)" "website_type = ai_choice"
run "F3 fraud type not checked against the list" $T $V '        raise Refused(422, "unknown_fraud_type")' '        pass'
run "F4 placeholder note dropped" $T $A 'FRAUD_NOTE = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA. ' 'FRAUD_NOTE = "'
