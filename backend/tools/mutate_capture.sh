#!/bin/sh
# Mutation check for F09 (dev tool): the egress-proxy, the outcome rules and the worker's collection.
# Run inside the tests container (the repository is mounted at /repo):
#   docker compose --profile test run --rm --no-deps -v "<repo>/backend/tools:/scratch:ro" tests sh /scratch/mutate_capture.sh
# Each line breaks one rule in a copy; every line must end in "1 failed" (or "1 error").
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
P=/tmp/r/capture/egress_proxy/proxy.py
C=app/capture.py
M=migrations/versions/0008_capture.py
run "P1 loopback allowed" test_egress_proxy.py $P "    if ip.is_loopback:" "    if False:"
run "P2 address inside IPv6 not checked" test_egress_proxy.py $P "        inner = _embedded_v4(ip)" "        inner = None"
run "P3 only the first DNS answer checked" test_egress_proxy.py $P "        for ip in ips:" "        for ip in ips[:1]:"
run "P4 connects by name (rebinding)" test_egress_proxy.py $P "asyncio.open_connection(str(ip), port)" "asyncio.open_connection(host, port)"
run "P5 POST allowed over plain HTTP" test_egress_proxy.py $P 'if method != "CONNECT" and method not in SAFE_METHODS:' "if False:"
run "P6 numeric host forms not addresses" test_egress_proxy.py $P "            return host, ipaddress.IPv4Address(socket.inet_aton(host))" "            pass"
run "P7 local names allowed" test_egress_proxy.py $P "if literal is None and name_refused(host):" "if False:"
run "P8 any port allowed" test_egress_proxy.py $P "if port not in self.allowed_ports:" "if False:"
run "P9 no size cap" test_egress_proxy.py $P 'if entry["bytes_down"] > self.max_bytes:' "if False:"
run "P10 offline mode visits" test_egress_proxy.py $P 'if self.mode == "offline":' "if False:"
run "P11 no job tag needed" test_egress_proxy.py $P "        if tag is None:" "        if False:"
run "R1 geo-blocked confirmed" test_capture_rules.py $C 'return Verdict("geo_blocked", "suspected",' 'return Verdict("geo_blocked", "confirmed",'
run "R2 platform patterns on every site" test_capture_rules.py $C "if p.hosts and not any(" "if False and not any("
run "R3 third-party refusal blocks the page" test_capture_rules.py $C 'mine = [e for e in s.proxy_log if (e.get("host") or "").lower() in main]' "mine = list(s.proxy_log)"
run "R4 password page = login wall" test_capture_rules.py $C "sent_to_login = (s.has_password_field and LOGIN_PATH" "sent_to_login = (s.has_password_field or LOGIN_PATH"
run "R5 access denied hides captcha" test_capture_rules.py $C 'if _matches(s, patterns, "captcha_bot_protection"):' 'if status != 403 and _matches(s, patterns, "captcha_bot_protection"):'
run "R6 unknown browser error = success" test_capture_rules.py $C 'return Verdict("error_other", "confirmed", f"The browser could not open' 'return Verdict("success", "confirmed", f"The browser could not open'
run "F1 hash mismatch accepted" test_capture_flow.py $C 'if sha != claim.get("sha256"):' "if False:"
run "F2 links followed" test_capture_flow.py $C "    if not stat.S_ISREG(st.st_mode):" "    if False:"
run "F3 allow-list ignored" test_capture_flow.py $C "    if allow_listed:" "    if False:"
run "F4 network gate ignored" test_capture_flow.py $C "elif (why := gate(settings, url)) is not None:" "elif False:"
run "F5 no per-site gap" test_capture_flow.py $C "if busy.get(host, set()) - {job_id}:" "if False:"
run "F6 retried for ever" test_capture_flow.py $C "if attempts < settings.capture_max_attempts:" "if True:"
run "M1 geo-blocked may be confirmed" test_capture_flow.py $M "CHECK (outcome <> 'geo_blocked' OR outcome_confidence = 'suspected')" "CHECK (true)"
run "M2 capture rows changeable by the app" test_capture_flow.py $M "GRANT SELECT, INSERT ON app.capture, app.capture_hop" "GRANT SELECT, INSERT, UPDATE, DELETE ON app.capture, app.capture_hop"
