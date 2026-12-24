#!/bin/sh
# Mutation check for F14 (dev tool): two human decisions first, officer fields, template by human category, approval.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_notice.sh
# The last word of each line picks the tests that guard that rule (the whole file takes minutes per line).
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
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_notice.py -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0015_notice.py
N=app/notice.py
D=app/noticedoc.py
A=app/notice_api.py
run "M1 approval of the record not needed (db)" $M "ORDER BY a.id DESC LIMIT 1) = 'approved'" "ORDER BY a.id DESC LIMIT 1) IS DISTINCT FROM 'x'" "newer_decision_blocks or no_notice_without"
run "M2 any decision counts (db)" $M "AND d.resulting_state IN ('confirmed', 'modified')" "" "newer_decision_blocks or benign"
run "M3 item without an approved decision (db)" $M "IF NEW.decision_id IS NULL THEN" "IF false THEN" "sql_items"
run "M4 template of another category (db)" $M "AND d.website_type_code = ANY (t.website_types)) THEN" ") THEN" "sql_items"
run "M5 author approves own notice (db)" $M "IF NEW.checker_id = c.created_by THEN" "IF false THEN" "decided_or_wrote"
run "M6 checker who decided on a record (db)" $M "AND r.decided_by = NEW.checker_id)" "AND false)" "decided_or_wrote"
run "M7 checker who approved a record (db)" $M "AND a.checker_id = NEW.checker_id) THEN" "AND false) THEN" "uninvolved or sql_notice_checker"
run "M8 supplied maker kept (db)" $M "NEW.maker_id := c.created_by;" "" "sql_notice_checker"
run "M9 approval with newer decisions (db)" $M "IS DISTINCT FROM i.decision_id) THEN" "IS NULL) THEN" "replaced_decision"
run "M10 approval before the files (db)" $M "OR NOT EXISTS (SELECT 1 FROM app.notice_file f WHERE f.notice_id = c.id) THEN" "THEN" "newer_decision_or_before"
run "M11 blank rank (db)" $M "CHECK (btrim(officer_rank) <> '' AND" "CHECK (" "sql_blank"
run "M12 notice rows changeable" $M "BEFORE UPDATE OR DELETE ON app.notice
" "BEFORE DELETE ON app.notice
" "insert_only"
run "M13 blockers ignored" $N "if (why := _blocker(r)) is not None:" "if False:" "no_notice_without"
run "M14 blank officer fields accepted" $N '    if not value:
        raise Refused(422, f"{code}_required")' '    if False:
        raise Refused(422, f"{code}_required")' "blank_field"
run "M15 provisions guessed" $N 'raise Refused(422, "provisions_required")' 'text = "guess"' "never_guessed"
run "M16 different templates mixed" $N "if len(templates) != 1:" "if False:" "several_records"
run "M17 future order date" $N "if authorisation_order_date > today:" "if False:" "dates_emails"
run "M18 unconfirmed flags are findings" $N 'if h and h["state"] == "confirmed" and h["current"] and f["result"] is True:' 'if f["result"] is True:' "only_flags or need_a_confirmation"
run "M19 direction characters kept" $N '("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")' '("Cc",)' "hide_or_reorder"
run "M20 no second try" $N 'state = "queued" if attempts < 2 else "failed"' 'state = "failed"' "failing_converter"
run "M21 no watermark" $D "head._p.append(parse_xml(WATERMARK))" "pass" "watermark"
run "M22 no Tamil font" app/documents.py '("cs", TAMIL)' '("cs", "DejaVu Sans")' "same_text"
run "M23 hashes left out of the files" $D '[[f["path"], f["sha256"]] for f in e["files"]]' '[]' "same_text"
run "M24 admin reads notices" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' "test_roles"
run "M25 download not audited" $A 'record_event(conn, action="notice.download"' '(lambda *a, **k: None)(conn, action="notice.download"' "audited"
run "M26 draft banner missing" $N 'BANNER = "DRAFT - NOT ISSUED' 'BANNER = "NOTICE' "content_holds or same_text"
