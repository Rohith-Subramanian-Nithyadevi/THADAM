#!/bin/sh
# Mutation check for F30 (dev tool): who may see what, nothing hidden or invented, one key per report, honest failures, the page itself.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_report.sh
# In parts: PART=0/4 ... PART=3/4 runs every fourth line. ONLY="R7 R9" runs just those.
# The last two words of each line pick the test file and the tests that guard that rule.
# Each line breaks one rule in a copy; every line must end in "N failed" (or "N error").
i=0; PART=${PART:-0/1}
run() {
  i=$((i + 1))
  [ $((i % ${PART#*/})) -eq "${PART%/*}" ] || return 0
  if [ -n "$ONLY" ]; then case " $ONLY " in *" ${1%% *} "*) ;; *) return 0 ;; esac; fi
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY' || { echo "$1 -> NOT APPLIED"; return 0; }
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -p no:cacheprovider -x "tests/test_report_$5.py" -k "$6" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0030_complaint_report.py
R=app/report.py
A=app/report_api.py
D=app/reportdoc.py
C=app/reportmodel.py
run "R1 admin makes reports (db)" $M "who NOT IN ('analyst', 'reviewer', 'auditor')" "who NOT IN ('analyst', 'reviewer', 'auditor', 'admin')" api "sql_who"
run "R2 report in another person's name (db)" $M "IF NEW.created_by IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid THEN" "IF false THEN" api "sql_who"
run "R3 auditor with the complaint text (db)" $M "IF who = 'auditor' AND coalesce(" "IF false AND coalesce(" api "sql_who"
run "R4 officers-only mark taken from the caller (db)" $M "NEW.officers_only := who <> 'auditor';" "" api "sql_"
run "R5 finished report changeable (db)" $M "IF OLD.state IN ('ready', 'failed', 'cancelled') THEN" "IF false THEN" api "sql_a_finished"
run "R6 report deletable (db)" $M "CREATE TRIGGER report_no_delete BEFORE DELETE ON app.report FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();" "" api "sql_a_finished"
run "R7 lab reports shown in every mode (db)" $M "USING ({SHOWN} OR revision_id NOT IN (SELECT revision_id FROM app.lab_revision))" "USING (true)" api "lab_complaints"
run "R8 admin asks through the api" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' api "who_may_ask"
run "R9 auditor gets the text option" $R 'if options["include_narrative"] and not officer:' 'if False:' api "cannot_get_the_complaint_text"
run "R10 auditor opens an officer's report" $R 'return role in ("analyst", "reviewer") or not officers_only' 'return True' api "cannot_open_an_officers"
run "R11 opening the text not recorded" $R '        _text_opened(conn, revision_id, user.id, ref, cleared=rev[1], empty=rev[0])' '        pass' api "same_event"
run "R12 second reader of the text not recorded" $R 'if text and not v["mine"]:' 'if False:' api "somebody_else"
run "R13 download not recorded" $R 'record_event(conn, action="report.downloaded"' '(lambda *a, **k: None)(conn, action="report.downloaded"' api "from_button_to_pdf"
run "R14 refusal not recorded" $A 'if exc.status == 403:' 'if False:' api "auditor"
run "R15 stored PDF not encrypted" $R 'store.put(conn, box.encrypt(pdf), component="report")' 'store.put(conn, pdf, component="report")' api "stored_encrypted or from_button"
run "R16 same key for every report" $R 'key = Fernet.generate_key()' 'key = b"A" * 43 + b"="' api "own_key"
run "R17 key in the worker log" $R 'argsrepr=f"(report {report_id}, key hidden)", ' '' api "kept_out_of_the_worker_log"
run "R18 wrong SHA-256 on record" $R 'sha, pages = hashlib.sha256(pdf).hexdigest()' 'sha, pages = hashlib.sha256(pdf + b" ").hexdigest()' api "from_button_to_pdf"
run "R19 double click makes two" $R '    if same:
        return same[0], False' '' api "double_click or identical"
run "R20 two running reports per person" $R 'raise Refused(409, "report_running")' 'pass' api "one_running"
run "R21 anybody cancels" $R 'if row[0] != user_id:' 'if False:' api "only_the_person"
run "R22 cancelled report still recorded as made" $R '            if done is None:' '            if False:' api "cancel_while"
run "R23 tried for ever" $R 'if attempts >= MAX_TRIES:' 'if False:' api "lost_worker"
run "R24 time limit named wrongly" $R '"convert_timeout" if isinstance(exc, documents.ConvertTimeout) else "convert_failed"' '"convert_failed"' api "time_limit_gives"
run "R25 failed file check kept quiet" $R '["integrity_failed"] if failed else []' '[]' api "failed_check"
run "R26 missing logo kept quiet" $R '([] if logo else ["logo_missing"])' '[]' api "from_button or logo"
run "R27 evidence files not hashed again" $C '                self.store.check(sha)' '                pass' model "changed_evidence_file"
run "R28 no integrity banner" $C '"front": ([para(T("banner.integrity", n=str(len(failed))), "bad")] if failed else [])' '"front": []' model "changed_evidence_file"
run "R29 suspects in an auditor's report" $C '    if not c.officer:' '    if False:' model "auditors_report"
run "R30 text printed when not asked for" $C 'self.text_ok = officer and bool(options.get("include_narrative"))' 'self.text_ok = officer' model "without_the_text"
run "R31 pictures although switched off" $C '        if not self.pictures:' '        if False:' model "without_pictures"
run "R32 links always in full" $C 'bool(options.get("full_links"))' 'True' model "defanged"
run "R33 no watermark on a synthetic case" $D 'wm2 = documents.watermark(WATERMARK, 560, 62, "#e6e6e9", 2) if meta["synthetic"] else None' 'wm2 = None' pdf "watermark_is_on"
run "R34 notes leave their table" $D ' or small and then in ("table", "kv")' '' pdf "note_stays"
run "R35 three websites under the red banner" $C 'front(c, MAX_FRONT_SITES - 1 if failed else MAX_FRONT_SITES)' 'front(c)' pdf "worst_first_page"
run "R36 another font on paper" app/documents.py 'LATIN, TAMIL = "Noto Sans"' 'LATIN, TAMIL = "DejaVu Sans"' pdf "noto_fonts"
