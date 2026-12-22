#!/bin/sh
# Mutation check for frontend Stage 8 (C60; dev tool): gzip copies of the UI's script and style files. Each line breaks
# one rule; the named tests must then fail ("failed" in the result line = the mutation was caught).
#   docker compose --profile test --profile lab run --rm -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_gzip.sh
run() {
  rm -rf /tmp/m && cp -r /srv /tmp/m && cd /tmp/m
  python - "$2" "$3" "$4" <<'PY'
import sys
p, o, n = sys.argv[1:4]
s = open(p, encoding="utf-8").read()
assert s.count(o) == 1, (p, o, s.count(o))
open(p, "w", encoding="utf-8").write(s.replace(o, n))
PY
  r=$(python -m pytest -q --no-header -p no:warnings -x "$5" -k "$6" 2>&1 | tail -1)
  echo "$1 -> $r"
}
M=app/main.py
T=tests/test_static_and_headers.py
run "G1 gzip sent whatever the browser asks" $M 'if accepts_gzip(request.headers.get("accept-encoding")) and packed.is_file():' 'if packed.is_file():' $T "does_not_take_gzip"
run "G2 q=0 ignored" $M '            named = q > 0' '            named = True' $T "accepts_gzip or does_not_take_gzip"
run "G3 a wildcard beats a named refusal" $M '    return named if named is not None else bool(wildcard)' '    return bool(named or wildcard)' $T "accepts_gzip"
run "G4 no Vary header" $M 'headers = {"Cache-Control": "public, max-age=31536000, immutable", "Vary": "Accept-Encoding"}' 'headers = {"Cache-Control": "public, max-age=31536000, immutable"}' $T "compressed_when or does_not_take_gzip"
# G5 (drop media_type on the copy) was removed: an equivalent mutant. Starlette guesses the type from "x.js.gz" as
# text/javascript too, so the answer is the same; the explicit type stays in main.py so it does not rest on that guess.
run "G6 copies used outside assets/" $M '                if candidate.parent.name != "assets":
                    return FileResponse(candidate, headers={"Cache-Control": "no-cache"})' '                if candidate.parent.name != "assets" and not candidate.with_name(candidate.name + ".gz").is_file():
                    return FileResponse(candidate, headers={"Cache-Control": "no-cache"})' $T "only_assets"
run "G7 a missing copy breaks the file" $M 'and packed.is_file():' ':' $T "without_a_copy"
run "G8 assets no longer cached for good" $M 'headers = {"Cache-Control": "public, max-age=31536000, immutable", "Vary"' 'headers = {"Cache-Control": "no-cache", "Vary"' $T "hashed_asset or compressed_when"
