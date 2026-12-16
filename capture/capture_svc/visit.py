"""One controlled, read-only visit (F09, PS (d)). Collects only: the worker decides the outcome.

Read-only policy in the browser (DECISIONS C10): every request that is not GET, HEAD or OPTIONS is aborted and
listed; downloads are refused; service workers are blocked; each visit gets a fresh browser context (no cookies or
storage from earlier visits). All traffic goes through the egress-proxy, tagged with the job's token.

Certificates: the browser opens pages even with certificate errors (a scam site with a bad certificate is still
evidence), and the certificate is checked separately here with Python's ssl module through the proxy: against the
system's trusted authorities, or against the lab CA in lab mode (DECISIONS C24). The result says which.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import time
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

RESULT_SCHEMA = "thadam.capture.v1"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
NAV_MS = int(os.environ.get("CAPTURE_NAV_MS", "20000"))
SETTLE_MS = int(os.environ.get("CAPTURE_SETTLE_MS", "4000"))
MAX_TEXT = 2_000_000
MAX_SHOT_HEIGHT = 12_000
PROXY_HOST = os.environ.get("PROXY_HOST", "egress-proxy")
PROXY_PORT = int(os.environ.get("PROXY_PORT", "3128"))
CONTROL_PORT = int(os.environ.get("CONTROL_PORT", "3130"))
LAB_CA_URL = os.environ.get("LAB_CA_URL", "http://10.231.203.53/ca.pem")

# Counts and names only, never values: which kinds of fields and parts the page shows.
ELEMENTS_JS = r"""
() => {
  const q = s => Array.from(document.querySelectorAll(s));
  const inputs = q('input, select, textarea');
  const words = el => [el.name, el.id, el.placeholder, el.autocomplete, el.getAttribute('aria-label'),
                       (el.labels && el.labels[0] && el.labels[0].innerText) || ''].join(' ').toLowerCase();
  const has = (re) => inputs.filter(el => re.test(words(el))).length;
  const text = (document.body && document.body.innerText || '').toLowerCase().slice(0, 200000);
  const links = q('a[href]').map(a => a.href);
  return {
    forms: q('form').length,
    inputs: inputs.length,
    password: inputs.filter(el => el.type === 'password').length,
    otp: has(/\botp\b|one.?time|one-time-code|verification code/),
    card: has(/card.?(number|no)|cc-number|\bcvv\b|\bcvc\b|expiry|cc-exp/),
    aadhaar: has(/aadh?aar/),
    pan: has(/\bpan\b|pan.?(number|card|no)/),
    upi: has(/\bupi\b|\bvpa\b/),
    bank_account: has(/account.?(number|no)|\bifsc\b/),
    mobile: inputs.filter(el => el.type === 'tel').length + has(/mobile|phone/),
    login_words: /\b(log ?in|sign ?in)\b/.test(text),
    payment_words: /\b(pay now|payment|upi|scan (the )?qr|deposit|recharge)\b/.test(text),
    contact_words: /\b(whatsapp|telegram|call us|customer care|helpline)\b/.test(text),
    iframes: q('iframe').length,
    scripts: q('script[src]').length,
    links: links.length,
    qr_like_images: q('img').filter(i => /qr/i.test((i.alt || '') + ' ' + (i.src || ''))).length,
  };
}
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _host(url: str | None) -> str | None:
    try:
        return (urlsplit(url).hostname or "").lower() or None
    except ValueError:
        return None


def _write(out: str, name: str, data: bytes) -> dict:
    path = os.path.join(out, name)
    with open(path, "xb") as f:
        f.write(data)
    os.chmod(path, 0o660)
    return {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def proxy_log(token: str) -> list:
    """The egress-proxy's connection log for this job (read once). Direct connection: not through the proxy."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{PROXY_HOST}:{CONTROL_PORT}/log/{token}", timeout=5) as r:
            data = json.loads(r.read(2_000_000))
            return data if isinstance(data, list) else []
    except Exception:
        return []


def _tunnel(host: str, port: int, tag: str, timeout: float = 10.0) -> socket.socket:
    sock = socket.create_connection((PROXY_HOST, PROXY_PORT), timeout=timeout)
    auth = base64.b64encode(f"{tag}:x".encode()).decode()
    sock.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\nProxy-Authorization: Basic {auth}\r\n\r\n"
                 .encode())
    head = b""
    while b"\r\n\r\n" not in head and len(head) < 8192:
        chunk = sock.recv(1024)
        if not chunk:
            break
        head += chunk
    if not head.startswith(b"HTTP/1.1 200"):
        sock.close()
        raise OSError(head.split(b"\r\n", 1)[0].decode("latin-1", "replace") or "proxy closed")
    return sock


_LAB_CA: dict = {}


def lab_ca() -> str | None:
    """The lab CA certificate (public), fetched through the proxy once."""
    if "pem" not in _LAB_CA:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": f"http://cap_lab_ca_fetch:x@{PROXY_HOST}:{PROXY_PORT}"}))
        try:
            with opener.open(LAB_CA_URL, timeout=5) as r:
                _LAB_CA["pem"] = r.read(65536).decode("ascii")
        except Exception:
            return None
    return _LAB_CA["pem"]


def check_tls(host: str, port: int, token: str, lab: bool) -> dict:
    """Validate the certificate chain and name, separately from the browser."""
    if lab:
        pem = lab_ca()
        if pem is None:
            return {"checked": False, "reason": "lab CA not available"}
        ctx = ssl.create_default_context(cadata=pem)
        trust = "lab CA (SYNTHETIC)"
    else:
        ctx = ssl.create_default_context()
        trust = "system trusted authorities"
    try:
        raw = _tunnel(host, port, token)
    except OSError as exc:
        return {"checked": False, "reason": f"no connection: {str(exc)[:200]}"}
    try:
        with ctx.wrap_socket(raw, server_hostname=host) as s:
            cert = s.getpeercert()
            return {"checked": True, "valid": True, "trust": trust, "protocol": s.version(),
                    "subject": dict(x[0] for x in cert.get("subject", ())),
                    "issuer": dict(x[0] for x in cert.get("issuer", ())),
                    "serial": cert.get("serialNumber"), "not_before": cert.get("notBefore"), "not_after": cert.get("notAfter"),
                    "san": [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"][:50]}
    except ssl.SSLCertVerificationError as exc:
        return {"checked": True, "valid": False, "trust": trust, "error": exc.verify_message or str(exc)[:200]}
    except (ssl.SSLError, OSError) as exc:
        return {"checked": False, "reason": f"TLS handshake failed: {str(exc)[:200]}"}
    finally:
        try:
            raw.close()
        except OSError:
            pass


def visit(pw, browser, job: dict, outbox: str) -> dict:
    """Visit job['url'] once; write files into outbox/<token>/; return the result (also written as result.json)."""
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import TimeoutError as PwTimeout

    token, url, persona = job["token"], job["url"], job["persona"]
    out = os.path.join(outbox, token)
    os.mkdir(out, 0o770)
    started = _now()
    device = dict(pw.devices.get(persona.get("device"), pw.devices["Desktop Chrome"]))
    device.pop("default_browser_type", None)
    blocked: list[dict] = []
    hosts: set[str] = set()
    navs: list[dict] = []
    ctx = browser.new_context(
        **device, locale=persona.get("locale", "en-IN"), timezone_id=persona.get("timezone", "Asia/Kolkata"),
        proxy={"server": f"http://{PROXY_HOST}:{PROXY_PORT}", "username": token, "password": "x"},
        accept_downloads=False, service_workers="block", ignore_https_errors=True,
        record_har_path=os.path.join(out, "har.json"), record_har_content="omit")
    ctx.set_default_timeout(10_000)

    def route(r):
        req = r.request
        if req.method.upper() not in SAFE_METHODS:
            blocked.append({"method": req.method.upper()[:16], "url": req.url[:4000],
                            "reason": f"{req.method.upper()} blocked by the read-only policy"})
            r.abort("blockedbyclient")
        else:
            r.continue_()

    ctx.route("**/*", route)
    ctx.on("request", lambda req: hosts.add(_host(req.url) or ""))
    page = ctx.new_page()

    def on_response(resp):
        try:
            if resp.request.is_navigation_request() and resp.frame == page.main_frame:
                navs.append({"url": resp.url[:4000], "status": resp.status,
                             "location": (resp.headers.get("location") or None)})
        except Exception:
            pass

    page.on("response", on_response)
    nav_error = None
    resp = None
    try:
        resp = page.goto(url, wait_until="load", timeout=NAV_MS)
    except PwTimeout:
        nav_error = f"Timeout {NAV_MS}ms exceeded."
    except PwError as exc:
        nav_error = str(exc).splitlines()[0][:500]
    if nav_error is None:
        try:
            page.wait_for_load_state("networkidle", timeout=SETTLE_MS)
        except PwError:
            pass
        page.wait_for_timeout(800)  # let scripts that act right after load show themselves (and be blocked)

    files: dict = {}
    title = final_url = None
    elements = tls_info = None
    final_url = page.url if page.url and page.url != "about:blank" else None
    if final_url:
        try:
            title = page.title()[:500]
        except PwError:
            pass
        try:
            height = page.evaluate("() => document.documentElement.scrollHeight") or 0
            shot = page.screenshot(full_page=height <= MAX_SHOT_HEIGHT, timeout=15_000, animations="disabled")
            files["screenshot"] = _write(out, "screenshot.png", shot)
        except PwError:
            pass
        try:
            files["dom_html"] = _write(out, "dom.html", page.content().encode("utf-8"))
        except PwError:
            pass
        try:
            files["visible_text"] = _write(out, "text.txt", page.inner_text("body")[:MAX_TEXT].encode("utf-8"))
        except PwError:
            pass
        try:
            elements = page.evaluate(ELEMENTS_JS)
        except PwError:
            pass
    status = navs[-1]["status"] if navs else (resp.status if resp else None)
    ua = page.evaluate("() => navigator.userAgent") if final_url else device.get("user_agent")
    ctx.close()  # writes the HAR file
    har_path = os.path.join(out, "har.json")
    if os.path.exists(har_path):
        with open(har_path, "rb") as f:
            data = f.read()
        os.chmod(har_path, 0o660)
        files["har"] = {"name": "har.json", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
    main_host = _host(final_url or url)
    if (final_url or url).startswith("https://") and status is not None and main_host:
        tls_info = check_tls(main_host, urlsplit(final_url or url).port or 443, token, bool(job.get("lab")))
    finished = _now()
    time.sleep(0.2)  # the proxy writes its last log line when a connection closes
    plog = proxy_log(token)
    main = {main_host, _host(url)} | {_host(n["url"]) for n in navs}
    result = {
        "schema": RESULT_SCHEMA, "token": token, "db": job["db"], "input_url": url, "final_url": final_url,
        "started_at": started, "finished_at": finished, "nav_error": nav_error, "http_status": status,
        "title": title, "hops": navs[:30], "blocked": blocked[:500],
        "third_party_hosts": sorted(h for h in hosts if h and h not in main)[:500],
        "elements": elements, "tls": tls_info, "proxy_log": plog[:2000], "files": files,
        "persona": persona.get("name"), "user_agent": (ua or "")[:300],
        "tool_versions": {"playwright": pw_version(), "chromium": browser.version, "capture": "f09-2026.12.13"},
    }
    _write(out, "result.json", json.dumps(result).encode("utf-8"))
    return result


def pw_version() -> str:
    try:
        from importlib.metadata import version

        return version("playwright")
    except Exception:
        return "unknown"
