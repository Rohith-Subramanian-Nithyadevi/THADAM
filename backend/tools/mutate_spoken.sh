#!/bin/sh
# Mutation check for the F06 spoken-identifier scanner (14 Dec 2026). Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_spoken.sh
# Each line breaks one safeguard in a copy of /srv; every line must end in "1 failed".
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o)
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_spoken.py 2>&1 | tail -1)
  echo "$1 -> $r"
}
run "S1 any digit count is a phone" app/extract.py '    phone = _phone_e164(raw) if raw else None' '    phone = _phone_e164(raw) if raw else ("+91" + digits if len(digits) >= 3 else None)'
run "S2 ambiguous words count as strong" app/extract.py '            strong += w not in sp["ambiguous"]' '            strong += 1'
run "S3 a run of only ambiguous words" app/extract.py 'if strong >= 1 and claims.free(cs, ce)' 'if strong >= 0 and claims.free(cs, ce)'
run "S4 UPI without the UPI word" app/extract.py '(UPI_WORD.search(context)' '(True'
run "S5 e-mail without a mail word" app/extract.py '(plain_ok or MAIL_CONTEXT.search(context))' '(True)'
run "S6 account without the account word" app/extract.py '    if ACCOUNT_NEAR.search(before) and 9 <= n <= 18 and not plus:' '    if 9 <= n <= 18 and not plus and n != 10:'
run "S7 repeat words ignored" app/extract.py '            out += sp["digit"][words[rep[1]]] * rep[0]' '            out += sp["digit"][words[rep[1]]]'
run "S8 shortest chain kept" app/extract.py '        for s, j in reversed(_spoken_chains(words, i)):' '        for s, j in _spoken_chains(words, i):'
run "S9 WhatsApp word ignored" app/extract.py '            if got[0] == "phone" and WHATSAPP_WORD.search(line[-40:])' '            if False'
