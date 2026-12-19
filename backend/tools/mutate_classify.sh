#!/bin/sh
# Mutation check for F20 (dev tool): abstention, checked reasons, orders to the AI, the human decision, storage.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_classify.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_classify.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
C=app/classify.py
F=app/classifyflow.py
W=tests/test_classify_flow.py
run "A1 an unsure answer is shown as sure" $C '    elif top < MIN_TOP:' '    elif False:' "not_sure or limits"
run "A2 two close types are shown as sure" $C '    elif gap < MIN_GAP:' '    elif False:' "not_sure or limits"
run "A3 the limit itself is refused" $C '    elif top < MIN_TOP:' '    elif top <= MIN_TOP:' "limits"
run "A4 an answer without a true reason counts" $C '    elif not reasons:' '    elif False:' "not_sure or really_there"
run "A5 invented words are accepted as a reason" $C '            if span:' '            if True:' "really_there"
run "A6 a page talks itself into being harmless" $C '    elif web[0]["code"] == BENIGN and (m.red & set(NEVER_BENIGN) or m.orders_removed):' '    elif False:' "benign_is_refused"
run "A7 orders to the AI are forgotten" $C ' or m.orders_removed):' '):' "benign_is_refused"
run "A8 orders to the AI stay in the page" $C '        if content.SIGN_RE["ai_orders"].search(part):' '        if False:' "orders_to_the_ai"
run "A9 percents over 100 stay" $C '    scale = 100 / total if total > 100 else 1' '    scale = 1' "over_100"
run "A10 an unknown code is accepted" $C '    if any(p.code not in TYPES for p in a.website_type) or any(p.code not in FRAUD_TYPES for p in a.fraud_type):' '    if False:' "unusable_answers_are_refused"
run "A11 the marker can be guessed" $C '    marker = marker or f"M{uuid.uuid4().hex[:12]}"' '    marker = marker or "M1"' "fresh_markers"
run "A12 a marker inside the page is kept" $C '    while marker in m.story or marker in m.page:' '    while False:' "fresh_markers"
run "A13 the page is not cut to its limit" $C "m.page[:MAX_PAGE])}" "m.page)}" "fresh_markers"
run "A14 never asked a second time" $C '    for n in (1, 2):' '    for n in (1,):' "asked_once_more"
run "A15 the model is asked about nothing" $C '    if not m.page.strip():  # nothing seen of the website itself: no guess (C51)
        return check' '    if False:
        return check' "nothing_to_read"
run "A16 the fraud type never abstains" $C 'fraud[0]["percent"] < MIN_TOP' 'False' "fraud_type_abstains"
run "A17 a missing signal is not explained" $C '        missing["blacklist"] = "not checked, or a list was not current"' '        pass' "missing_signals or trace"
run "A18 a signal drops out of the trace" $C '    for code, name in SIGNALS:
        given' '    for code, name in SIGNALS[:-1]:
        given' "all_12"
run "A19 a decided record is asked again" $F '   OR (app.record_state(r.id)::text = ANY(%s)' '   OR (%s::text[] IS NOT NULL' "decided_record" $W
run "A20 asked before the score exists" $F '       AND EXISTS (SELECT 1 FROM app.score_run sr WHERE sr.indicator_id = r.indicator_id)' '' "score_failed" $W
run "A21 a new visit is ignored" $F 'OR seen.capture_id > coalesce(last.capture_id, 0))' ')' "new_visit" $W
run "A22 the model is off and the record is lost" $F '                except llm.LlmUnavailable:' '                except ZeroDivisionError:' "model_is_off" $W
run "A23 the prompt is stored readable" $F 'pii.encrypt_narrative(settings, a.prompt),' 'a.prompt.encode(),' "encrypted" $W
run "A24 the reasons are stored readable" $F '         pii.encrypt_narrative(settings, json.dumps(got.reasons, ensure_ascii=False)))).fetchone()[0]' '         json.dumps(got.reasons, ensure_ascii=False).encode())).fetchone()[0]' "encrypted" $W
run "A25 asking twice makes two questions" $F '    if open_:' '    if False:' "unless_a_person_asks or screen_gets" $W
run "A26 a suggestion is not audited" $F '    record_event(conn, action="record.suggested", entity_type="record"' '    (lambda *a, **k: None)(conn, action="record.suggested", entity_type="record"' "before_the_score or screen_gets or encrypted" $W
