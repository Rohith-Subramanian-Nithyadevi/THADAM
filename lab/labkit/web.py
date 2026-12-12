"""lab-web: serves every lab host on HTTP (80) and HTTPS (443, one lab-CA certificate per host via SNI).

The timeout fixture accepts the connection and then answers nothing for 10 minutes.
"""

from __future__ import annotations

import logging
import os
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import catalog, pages

log = logging.getLogger("lab-web")
TIMEOUT_HOSTS = {h.name for h in catalog.FAILURE_FIXTURES if h.failure == "Timeout"}
HOLD_SECONDS = 600


class LabHandler(BaseHTTPRequestHandler):
    server_version = "lab-web (SYNTHETIC)"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30  # an idle or half-open client is dropped after 30 s

    def _serve(self) -> None:
        host = (self.headers.get("Host") or "").split(":")[0].lower().removeprefix("www.")
        if host in TIMEOUT_HOSTS:
            log.info("%s %s%s -> held (timeout fixture)", self.command, host, self.path)
            time.sleep(HOLD_SECONDS)
            self.close_connection = True
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(min(length, 65536))  # read and discard: the lab never keeps submitted data
        resp = pages.render(host, self.path.split("?")[0], dict(self.headers), self.command)
        self.send_response(resp.status)
        for k, v in resp.headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(resp.body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(resp.body)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = _serve

    def log_message(self, fmt, *args):
        log.info("%s %s", self.headers.get("Host", "-") if hasattr(self, "headers") else "-", fmt % args)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    tls: ssl.SSLContext | None = None

    def get_request(self):
        sock, addr = self.socket.accept()
        if self.tls is not None:
            # The TLS handshake then runs in the request's own thread, so a slow client blocks nobody.
            sock = self.tls.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, addr


def tls_context(tls_dir: Path) -> ssl.SSLContext:
    contexts = {}
    for host in catalog.ALL_HOSTS:
        cert, key = tls_dir / f"{host.name}.pem", tls_dir / f"{host.name}.key"
        if cert.exists():
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            contexts[host.name] = ctx
    default = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    first = catalog.SCAM_SITES[0].name
    default.load_cert_chain(tls_dir / f"{first}.pem", tls_dir / f"{first}.key")

    def pick(sock, server_name, _ctx):
        if server_name:
            chosen = contexts.get(server_name.lower().removeprefix("www."))
            if chosen:
                sock.context = chosen

    default.sni_callback = pick
    return default


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    tls_dir = Path(os.environ.get("LAB_TLS_DIR", "/tls"))
    plain = Server(("0.0.0.0", 80), LabHandler)
    secure = Server(("0.0.0.0", 443), LabHandler)
    secure.tls = tls_context(tls_dir)
    threading.Thread(target=secure.serve_forever, daemon=True).start()
    log.info("lab-web ready: %d hosts on :80 and :443 (SYNTHETIC)", len(catalog.ALL_HOSTS) - 2)
    plain.serve_forever()


if __name__ == "__main__":
    main()
