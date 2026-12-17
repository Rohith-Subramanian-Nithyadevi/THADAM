#!/bin/sh
# Mutation check for F25 (dev tool): every file in Part A, Part B blank, DRAFT on every page, every draft audited.
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_certificate.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x ${6:-tests/test_certificate.py} -k "$5" 2>&1 | tail -1)
  echo "$1 -> $r"
}
C=app/certificate.py
A=app/evidence_api.py
run "R1 a file left out of Part A" $C '    for path, size, sha in c["files"]:' '    for path, size, sha in c["files"][1:]:' "every_file"
run "R2 hash of the manifest left out" $C '            ("SHA-256 of manifest.json", seal["manifest_sha256"] if seal else "not sealed"),' '' "every_file"
run "R3 Part B filled in" $C '        doc.add_paragraph(BLANK + BLANK[:20])' '        doc.add_paragraph("The record is genuine.")' "part_b"
run "R4 DRAFT only in the header" $C '    for part in (sec.header, sec.footer):' '    for part in (sec.header,):' "part_b"
run "R5 draft not audited" $A '    record_event(conn, action="certificate.drafted"' '    (lambda *a, **k: None)(conn, action="certificate.drafted"' "audited"
run "R6 SYNTHETIC not said" $C '    if m.get("label"):' '    if False:' "every_file"
run "R7 damaged store still drafts" $A '    except (BlobMissing, BlobCorrupt):
        raise HTTPException(status_code=409, detail="stored_file_damaged") from None
    sha = cert' '    except ValueError:
        pass
    sha = cert' "damaged"
