#!/bin/sh
# Mutation check for F19 (dev tool): the content signs, "Unknown" never turned into "not found", copied pages, the 37 PS (i) parameters.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_content.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_content.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
C=app/content.py
R=app/contentrules.py
F=app/contentflow.py
P=app/riskprofile.py
W=tests/test_content_flow.py
run "N1 too little text means not found" $R '    if c.get("status") == "too_little_text":' '    if False:' "too_little"
run "N2 an uncovered language means not found" $R '    if c.get("status") == "language_not_supported":' '    if False:' "uncovered_language"
run "N3 a warning counts as a demand" $C 'if sign not in NO_NEGATION and NEGATION.search(sentence + " "):' 'if False:' "words_that_count"
run "N4 a disclaimer counts as a claim" $C 'if sign in ("government", "bank", "support") and DISCLAIMER.search(sentence):' 'if False:' "disclaimer"
run "N5 hidden text is not read" $C '    hidden = _clean("\n".join(page["hidden"]))' '    hidden = ""' "hidden_order"
run "N6 any official-looking ending is official" $C 'return any(h == s or h.endswith("." + s) for s in OFFICIAL_SUFFIXES)' 'return any(h.endswith(s) for s in OFFICIAL_SUFFIXES)' "official_name"
run "N7 a genuine site is accused" $C 'genuine = any(host == d or host.endswith("." + d) for d in b["legit_domains"])' 'genuine = False' "brand_on_its_own"
run "N8 every password box is a fake login" $R '    return _unknown("There is a sign-in or code form; nothing on the page shows whether it is genuine.",
                    ' '    return Outcome(True, "There is a sign-in form.",
                    ' "fake_login"
run "N9 a form to another site is missed" $R '    away = [f for f in forms if f.get("offsite")]' '    away = []' "fake_login"
run "N10 a PIN code is a secret PIN" $C 'pin\b(?!.?code)"' 'pin\b"' "pin_code"
run "N11 changed numbers hide a copy" $C 're.sub(r"\d+", "0", text.lower())' 'text.lower()' "copied_page"
run "N12 hurry without payment counts" $R '    if pay["modes"]:
        return Outcome(True, f' '    if True:
        return Outcome(True, f' "urgent_needs"
run "N13 not analysed for payments means no" $R '    if not isinstance(pay, dict) or not isinstance(pay.get("modes"), list):
        return _unknown(' '    if not isinstance(pay, dict) or not isinstance(pay.get("modes"), list):
        return Outcome(False, ' "urgent_needs"
run "N14 an unknown age counts as old" $R '    if new.result is None:' '    if False:' "new_and_risky"
run "N15 any copied page counts as known fraud" $R '            and s["percent"] >= need and known & set(s.get("why") or [])], need' '            and s["percent"] >= need], need' "same_and_similar"
run "N16 a CDN address is blamed" $R '    if inputs.get("cdn") == "yes":' '    if False:' "known_bad_only"
run "N17 one bad neighbour is enough" $R '    if len(bad) >= need:' '    if bad:' "known_bad_only"
run "N18 any target counts as bad" $R 'bad = [x for x in leads if isinstance(x, dict) and KNOWN_BAD & set(x.get("statuses") or [])]' 'bad = leads' "leading_to_a_bad"
run "N19 an unchecked parameter is not found" $P '    if not flags or (live and any(f["result"] is None for f in live) and not any(f["result"] is True for f in live)):' '    if not flags:' "profile_states"
run "N20 a parameter loses its rule" $P '"பொய்யான / தவறாக வழிநடத்தும் கூற்றுகள்", ("C01",))' '"பொய்யான / தவறாக வழிநடத்தும் கூற்றுகள்", ())' "every_parameter or exact_ps"
run "N21 a page of the same website is another website" $F 'if site != mine and percent >= MIN_PERCENT' 'if percent >= MIN_PERCENT' "same_page_on_another or own_other_page" $W
run "N22 a failed analysis is tried again for ever" $F '                    conn.execute("INSERT INTO app.content_scan (capture_id, status, analyser_version) VALUES (%s, '"'failed'"', %s) "
                                 "ON CONFLICT DO NOTHING", (cap, content.ANALYSER_VERSION))' '                    pass' "failed_analysis" $W
run "N23 a failed analysis is shown as a result" $F "WHERE s.status <> 'failed' AND \"" "WHERE true AND \"" "failed_analysis" $W
run "N24 an approval is not needed to call it fraud" $F "a ON a.decision = 'approved' WHERE" "a ON true WHERE" "approved_fraud_decision" $W
run "N25 scans can be changed" migrations/versions/0018_content.py 'BEFORE UPDATE OR DELETE ON app.content_scan' 'BEFORE UPDATE OF status ON app.content_scan' "insert_only" $W
