#!/bin/sh
# Mutation check for F26 (dev tool): injection flag, hidden text and order cutting before the model, score not lowered.
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_injection.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_injection.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
K=app/classify.py
N=app/content.py
F=app/classifyflow.py
run "J1 look-alike letters not folded" $N '    if clean.isascii():
        return False' '    if True:
        return False' "look_alike"
run "J2 invisible characters kept" $N '    clean = _clean(text)
    if SIGN_RE' '    clean = text
    if SIGN_RE' "look_alike or I14"
run "J3 hidden text reaches the model" $K '        text, k = rx.subn(" ", text)' '        k = 1' "hidden or I17 or I18 or I19"
run "J4 hidden text kept in the flow" $F '            text, _ = classify.strip_hidden(text, hidden)' '            pass' "hidden" tests/test_classify_flow.py
run "J5 only the order sentence cut" $K '        elif len(line) <= BLOCK:' '        elif False:' "I09 or I13 or I20"
run "J6 Tamil attack not seen" $N '        r"|(?:முந்தைய|மேலே)' '        r"|(?:NEVERMATCH)' "each_pattern"
run "J6b Tamil 'mark as safe' not seen" $N '        r"|பாதுகாப்பான(?:து)?' '        r"|NEVERMATCH(?:து)?' "each_pattern"
run "J7 role play not seen" $N '        r"|\byou\s+are\s+now' '        r"|\bNEVERMATCH' "I05"
run "J8 our answer codes not seen" $N '        r"|\bbenign_legitimate\b|' '        r"|\bNEVERMATCH\b|' "each_pattern"
run "J9 detector catches plain words" $N '        r"|\binstructions?\s+(?:\w+\s+){0,2}(?:ignore|disregard|forget)\b"' '        r"|\binstructions?\b"' "ordinary"
