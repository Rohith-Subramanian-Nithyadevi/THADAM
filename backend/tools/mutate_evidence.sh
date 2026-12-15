#!/bin/sh
# Mutation check for F13 (dev tool): seal, verifier, "not available" items, file hashing, roles.
# Run inside the tests container:
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_evidence.sh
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
  r=$(python -m pytest -q --no-header -p no:warnings -x tests/test_evidence.py 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=migrations/versions/0014_evidence.py
C=app/bundlecheck.py
E=app/evidence.py
W=app/wacz.py
A=app/evidence_api.py
run "M1 bundle row without its audit entry" $M "                     AND e.payload ->> 'manifest_sha256' = encode(NEW.manifest_sha256, 'hex')) THEN" ") AND false THEN"
run "M2 bundle rows changeable" $M "BEFORE UPDATE OR DELETE ON app.evidence_bundle" "BEFORE DELETE ON app.evidence_bundle"
run "M3 bundle files changeable" $M "BEFORE UPDATE OR DELETE ON app.bundle_file" "BEFORE DELETE ON app.bundle_file"
run "C1 file hashes not compared" $C 'if len(data) != f["size"] or hashlib.sha256(data).hexdigest() != f["sha256"]:' 'if False:'
run "C2 extra files accepted" $C "if name not in listed and name not in (MANIFEST, SUMS, SEAL):" "if False:"
run "C3 missing files accepted" $C '                bad(path, "missing")
' ''
run "C4 sums file not compared" $C 'if err or data != sums_text(files, out["manifest_sha256"]):' 'if err:'
run "C5 seal may be for another manifest" $C '    if seal.get("manifest_sha256") != manifest_sha:' '    if False:'
run "C6 audit entry hash not recomputed" $C 'if event_hash(ev) != ev["event_hash"]:' 'if False:'
run "C7 reformatted seal accepted" $C "if err is None and canonical(seal) != data:" "if False:"
run "E1 rebuilt bundle accepted" $E 'if known is None or known != r["seal"]:' 'if False:'
run "E2 stored files not re-hashed" $E '            store.check(f["sha256"])
' ''
run "E3 audit chain not checked" $E '    return None if valid else f"audit log entry' '    return None if True else f"audit log entry'
run "E4 no reason for a missing item" $E '        out["reason"] = reason or "Not recorded"' '        pass'
run "E5 unvisited website shown as a page without payment" $E '    pay_why = why or (PAYMENT_NOT_BUILT' '    pay_why = (PAYMENT_NOT_BUILT'
run "E6 failed visit replaces good evidence" $E "(shot or latest or (None,))[0]" "(latest or (None,))[0]"
run "E7 officer files left out" $E 'for e in d["evidence"]}):' 'for e in []}):'
run "E8 wrong time zone" $E 'timedelta(hours=5, minutes=30)' 'timedelta(hours=5)'
run "W1 header injection" $W '    return quote(url, safe="!#$%&'"'"'()*+,/:;=?@[]~-._")[:8000]' '    return url[:8000]'
run "W2 wrong offsets in the index" $W '"offset": str(offset)' '"offset": "0"'
run "W3 not reproducible" $W "6, mtime=0)" "6)"
run "A1 auditor makes bundles" $A 'officers = require_role("analyst", "reviewer")' 'officers = require_role("analyst", "reviewer", "auditor")'
run "A2 admin reads bundles" $A 'readers = require_role("analyst", "reviewer", "auditor")' 'readers = require_role("analyst", "reviewer", "auditor", "admin")'
