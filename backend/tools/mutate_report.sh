#!/bin/sh
# Mutation check for F30 and F30b (dev tool): who may see what, nothing hidden or invented, one key per report, honest failures, the page itself.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_report.sh
# In parts: PART=0/4 ... PART=3/4 runs every fourth line. ONLY="R7 R9" runs just those.
# The last two words of each line pick the test file and the tests that guard that rule.
# A text that stands twice in the file is picked with 1: or 2: in front.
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
which = int(o[0]) if o[:2] in ("1:", "2:") else 0
o = o[2:] if which else o
assert s.count(o) == (2 if which else 1), (p, o, s.count(o))
parts = s.split(o)
open(p, "w", encoding="utf-8").write(parts[0] + n + parts[1] if not which else parts[0] + (n + parts[1] + o if which == 1 else o + parts[1] + n) + parts[2])
PY
  r=$(python -m pytest -q --no-header -p no:warnings -p no:cacheprovider -x "tests/test_report_$5.py" -k "$6" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0030_complaint_report.py
N=migrations/versions/0031_report_batch.py
W=app/worklist.py
R=app/report.py
A=app/report_api.py
D=app/reportdoc.py
C=app/reportmodel.py
run "R1 admin makes reports (db)" $N "1:who NOT IN ('analyst', 'reviewer', 'auditor')" "who NOT IN ('analyst', 'reviewer', 'auditor', 'admin')" api "sql_who"
run "R2 report in another person's name (db)" $N "1:IF NEW.created_by IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid THEN" "IF false THEN" api "sql_who"
run "R3 auditor with the complaint text (db)" $N "1:IF who = 'auditor' AND coalesce(" "IF false AND coalesce(" api "sql_who"
run "R4 officers-only mark taken from the caller (db)" $N "1:NEW.officers_only := who <> 'auditor';" "" api "sql_"
run "R5 finished report changeable (db)" $N "IF OLD.state IN ('ready', 'failed', 'cancelled') THEN" "IF false THEN" api "sql_a_finished"
run "R6 report deletable (db)" $M "CREATE TRIGGER report_no_delete BEFORE DELETE ON app.report FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();" "" api "sql_a_finished"
run "R7 lab reports shown in every mode (db)" $M "USING ({SHOWN} OR revision_id NOT IN (SELECT revision_id FROM app.lab_revision))" "USING (true)" api "lab_complaints"
run "R8 admin asks through the api" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")' api "who_may_ask"
run "R9 auditor gets the text option" $R 'if options["include_narrative"] and user.role not in ("analyst", "reviewer"):' 'if False:' api "cannot_get_the_complaint_text"
run "R10 auditor opens an officer's report" $R 'return role in ("analyst", "reviewer") or not officers_only' 'return True' api "cannot_open_an_officers"
run "R11 opening the text not recorded" $R '        _text_opened(conn, revision_id, user.id, ref, cleared=cleared, empty=empty)' '        pass' api "same_event"
run "R12 second reader of the text not recorded" $R 'if text and not v["mine"]:' 'if False:' api "somebody_else"
run "R13 download not recorded" $R 'record_event(conn, action="report.downloaded"' '(lambda *a, **k: None)(conn, action="report.downloaded"' api "from_button_to_pdf"
run "R14 refusal not recorded" $A 'if exc.status == 403:' 'if False:' api "auditor"
run "R15 stored PDF not encrypted" $R 'store.put(conn, box.encrypt(pdf), component="report")' 'store.put(conn, pdf, component="report")' api "stored_encrypted or from_button"
run "R16 same key for every report" $R 'key = Fernet.generate_key()' 'key = b"A" * 43 + b"="' api "own_key"
run "R17 key in the worker log" $R 'argsrepr=f"(report {report_id}, key hidden)", ' '' api "kept_out_of_the_worker_log"
run "R18 wrong SHA-256 on record" $R 'sha, pages = hashlib.sha256(pdf).hexdigest()' 'sha, pages = hashlib.sha256(pdf + b" ").hexdigest()' api "from_button_to_pdf"
run "R19 double click makes two" $R '1:    if same:
        return same[0], False' '' api "double_click or identical"
run "R20 two running reports per person" $R 'raise Refused(409, "report_running")' 'pass' api "one_running"
run "R21 anybody cancels" $R '1:if row[0] != user_id:' 'if False:' api "only_the_person"
run "R22 cancelled report still recorded as made" $R '            if done is None:' '            if False:' api "cancel_while"
run "R23 tried for ever" $R 'if last:' 'if False:' api "lost_worker"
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
# F30b: a report from every row, and all of them as one batch (DECISIONS C69)
run "B1 admin makes a batch (db)" $N "2:who NOT IN ('analyst', 'reviewer', 'auditor')" "who NOT IN ('analyst', 'reviewer', 'auditor', 'admin')" batch "sql_who"
run "B2 batch in another person's name (db)" $N "2:IF NEW.created_by IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid THEN" "IF false THEN" batch "sql_who"
run "B3 auditor's batch with the complaint text (db)" $N "2:IF who = 'auditor' AND coalesce(" "IF false AND coalesce(" batch "sql_who"
run "B4 report slipped into another batch (db)" $N "IF NEW.report_batch_id IS NOT NULL AND NOT EXISTS" "IF false AND NOT EXISTS" batch "sql_a_report"
run "B5 finished batch changeable (db)" $N "IF OLD.state <> 'running' THEN" "IF false THEN" batch "sql_a_finished"
run "B6 batch deletable (db)" $N "CREATE TRIGGER report_batch_no_delete BEFORE DELETE ON app.report_batch FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();" "" batch "sql_a_finished"
run "B7 lab batches shown in every mode (db)" $N "USING ({SHOWN} OR EXISTS (SELECT 1 FROM app.report r WHERE r.report_batch_id = report_batch.id))" "USING (true)" batch "lab_complaints"
run "B8 one running report per person again (db)" $N "ON app.report (created_by, complaint_id) WHERE" "ON app.report (created_by) WHERE" batch "second_row"
run "B9 no limit" $R 'if len(revisions) > MAX_BATCH:' 'if False:' batch "over_the_limit"
run "B10 a changed list is opened anyway" $R 'if len(revisions) != expected:' 'if False:' batch "list_that_changed"
run "B11 double click makes two batches" $R '2:    if same:
        return same[0], False' '' batch "same_request_twice"
run "B12 anybody cancels a batch" $R '2:if row[0] != user_id:' 'if False:' batch "only_the_person"
run "B13 a single report waits behind the batch" $R 'ORDER BY r.report_batch_id IS NOT NULL, r.id LIMIT 1' 'ORDER BY r.id LIMIT 1' batch "single_report_goes"
run "B14 no limit on reports being made" $R ' if busy < settings.report_processes else None' '' batch "never_more"
run "B15 LibreOffice started without a place" $R '"SELECT pg_advisory_lock(hashtext('"'report:office'"'), %s)"' '"SELECT %s::int"' batch "never_more"
run "B16 batch closed too early" $R 'if n.pop("open"):' 'if n.pop("open") and False:' batch "cancel_keeps"
run "B17 opening the texts not recorded" $R '        _text_opened(conn, revision_id, user.id, ref, cleared=cleared, empty=empty)' '        pass' batch "text_on"
run "B18 formula in the index" $R 'return [safe_cell(x) for x in (' 'return [x for x in (' batch "formula"
run "B19 one file name twice" $R 'while n.lower() in used:' 'while False:' batch "file_names"
run "B20 damaged report kept quiet" $R 'r = {**r, "state": "damaged", "pdf_sha256": None}' 'pass' batch "damaged_stored"
run "B21 auditor opens an officer's ZIP" $R 'if not may_open(b["officers_only"], user.role):' 'if False:' batch "roles_are"
run "B22 tried for ever" $R 'if last:' 'if False:' batch "stops_the_worker_twice"
run "B23 lost report never waits again" $R '_out_of_line(conn, rid, "queued")' 'pass' batch "killed_worker"
run "B24 the batch is not in the log" $R 'record_event(conn, action="report_batch.requested"' '(lambda *a, **k: None)(conn, action="report_batch.requested"' batch "log_of_a_batch"
run "B25 row offers a colleague's report" $W 'r.created_by = %(me)s' 'true' batch "colleagues_report"
run "B26 row offers a cancelled report" $W "r.state <> 'cancelled'" 'true' batch "cancelled_report"
run "B27 row offers a report of an older version" $W 'AND r.revision_id = coalesce(lr.id, o.rev)' '' batch "older_version"
