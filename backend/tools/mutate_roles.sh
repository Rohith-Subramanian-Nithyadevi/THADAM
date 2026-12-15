#!/bin/sh
# Mutation check for F07 safeguards (dev tool). Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_roles.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_roles.py 2>&1 | tail -1)
  echo "$1 -> $r"
}
run "M1 evidence not checked" app/roles.py "else None if _shows(text, by_id[lb.id], lb.evidence) else \"evidence_not_in_text\")" "else None)"
run "M7 any quote passes as the listed value" app/roles.py "bool(_squash(c.type, quote)) and _squash(c.type, quote) == _squash(c.type, c.value)" "True"
run "M2 recovery not verified" app/roles.py "if f.type == m.type and _squash(m.type, f.value) == want and want), None)" "if f.type == m.type), None)"
run "M3 no retry" app/roles.py "    for n in (1, 2):" "    for n in (1,):"
run "M4 runtime-down burns attempts" app/roles.py "attempts = greatest(attempts - 1, 0), last_error = 'model runtime not reachable'" "last_error = 'model runtime not reachable'"
run "M5 fixed marker" app/roles.py "        marker = uuid.uuid4().hex" "        marker = 'f' * 32"
run "M6 answer stored in plain" app/roles.py "pii.encrypt_narrative(settings, a.reply.text) if a.reply else None" "a.reply.text.encode() if a.reply else None"
run "M8 IFSC rule off" app/roles.py "    _ifsc_follows_account(text, candidates, res)" "    pass"
run "M9 IFSC crosses sentences" app/roles.py " and not SENTENCE_END.search(gap)" ""
run "M10 look-alike host gets a kind" app/roles.py "host == h or host.endswith(\".\" + h)" "h in host"
run "M11 form roles not applied" app/roles.py "                res.roles[cid] = role" "                pass"
run "M12 fixed candidates still sent" app/roles.py "    asked = [c for c in candidates if c.id not in fixed]" "    asked = list(candidates)"
run "M13 any value shown in the form" app/roles.py "        if v not in allowed:" "        if False:"
run "M14 any category text shown" app/roles.py "if all(CATEGORY_TEXT.fullmatch(c) and not (marker and marker in c) for c in cat):" "if True:"
run "M15 unconfirmed field gets a role" app/roles.py "    return FIELD_ROLES.get(source)" "    return FIELD_ROLES.get(source, \"victim_own\")"
run "M16 form roles lost when the model fails" app/roles.py "        for cid, (role, _) in result.fixed.items():" "        for cid, (role, _) in {}.items():"
run "M17 form role credited to the model call" app/roles.py "(role, None if cid in ap.from_form else call_id, rev_id" "(role, call_id, rev_id"
run "M18 no form block from the database" app/roles.py "    return None if form == Form() else form" "    return None"
