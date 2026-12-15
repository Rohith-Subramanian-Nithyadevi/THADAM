#!/bin/sh
# Mutation check for F10 (dev tool): the network gate, the RDAP/WHOIS merge, the 18-field profile, the job flow,
# insert-only snapshots and the egress-proxy WHOIS rule.
# Run inside the tests container (the repository is mounted at /repo):
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_enrich.sh
# Each line breaks one rule in a copy; every line must end in "N failed" (or "N error").
run() {
  rm -rf /tmp/m /tmp/r && cp -r /srv /tmp/m && mkdir -p /tmp/r && cp -r /repo/capture /repo/lab /tmp/r/ && cd /tmp/m
  python - "$3" "$4" "$5" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o)
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(THADAM_REPO=/tmp/r python -m pytest -q --no-header -p no:warnings -x "tests/$2" 2>&1 | tail -1)
  echo "$1 -> $r"
}
E=app/enrich.py
A=app/enrich_api.py
M=migrations/versions/0009_domain_intel.py
P=/tmp/r/capture/egress_proxy/proxy.py
run "G1 offline mode looks up" test_enrich_flow.py $E 'if settings.network_mode == "offline":' "if False:"
run "G2 switches ignored" test_enrich_flow.py $E "    if not getattr(settings, attr):" "    if False:"
run "G3 lab mode looks up any name" test_enrich_flow.py $E 'return None if name.endswith(".test") else' "return None if True else"
run "G4 private addresses looked up online" test_enrich_flow.py $E "        if not ip.is_global:" "        if False:"
run "G5 online registry lookups pretend to be built" test_enrich_flow.py $E '    if kind != "dns":' "    if False:"
run "R1 WHOIS before RDAP" test_enrich_rules.py $E "        if rv:" "        if False:"
run "R2 disagreement not flagged" test_enrich_rules.py $E "if rv and wv and _cmp(rv, key) != _cmp(wv, key):" "if False:"
run "R3 no record counted as no answer" test_enrich_rules.py $E 'ANSWERED = ("ok", "no_record")' 'ANSWERED = ("ok",)'
run "R4 failed registry shown as none" test_enrich_rules.py $E '    return "unknown", f"RDAP: {rd}; WHOIS: {wd}"' '    return "none", f"RDAP: {rd}; WHOIS: {wd}"'
run "R5 unchecked certificate shown" test_enrich_rules.py $E '    elif not t.get("checked"):' "    elif False:"
run "R6 CDN suffix matches part of a label" test_enrich_rules.py $E '(c == value or c.endswith("." + value))' "c.endswith(value)"
run "R7 privacy service not seen" test_enrich_rules.py $E "return any(w in low for w in PRIVACY_WORDS)" "return False"
run "R8 values not cut to size" test_enrich_rules.py $E "    return value[:limit] or None" "    return value or None"
run "R9 status spelling is a disagreement" test_enrich_rules.py $E '        if key == "statuses":' "        if False:"
run "F1 raw answers not kept" test_enrich_flow.py $E "_put(conn, store, rdap_f.raw), _put(conn, store, whois_f.raw)))" "None, None))"
run "F2 retried for ever" test_enrich_flow.py $E "(settings.enrich_max_attempts, err, job_id)" "(32767, err, job_id)"
run "F3 shared address looked up again" test_enrich_flow.py $E "        if recent:" "        if False:"
run "F4 registry asked for the host, not the registrable name" test_enrich_flow.py $E "lambda: lookups.rdap_domain(registrable)" "lambda: lookups.rdap_domain(name)"
run "F5 auditor may ask for lookups" test_enrich_flow.py $A 'requesters = require_role("analyst", "reviewer")' 'requesters = require_role("analyst", "reviewer", "auditor")'
run "M1 DNS snapshots changeable" test_enrich_flow.py $M "BEFORE UPDATE OR DELETE ON app.dns_snapshot" "BEFORE DELETE ON app.dns_snapshot"
run "X1 port 43 open to any tag" test_egress_proxy.py $P "and port == self.whois_port and tag.startswith(WHOIS_TAG_PREFIX)" "and port == self.whois_port"
