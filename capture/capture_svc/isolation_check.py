"""Isolation self-check, run INSIDE the capture container by scripts/test.ps1 (F09 acceptance, ARCHITECTURE §2).

Proves from where the browser actually runs that:
- a direct connection to an outside address fails, and so does a DNS lookup of an outside name;
- the scam lab and the database cannot be reached directly either;
- the same page through the egress-proxy works (lab mode);
- the proxy refuses 127.0.0.1 and 169.254.169.254;
- the capture-bus password only allows taking jobs and returning results;
- the container holds no secret other than that password.
Prints one line per check and exits 1 if any fails.
"""
from __future__ import annotations

import base64
import os
import socket
import sys

import redis

PROXY = (os.environ.get("PROXY_HOST", "egress-proxy"), int(os.environ.get("PROXY_PORT", "3128")))
LAB_SITE = os.environ.get("ISOLATION_LAB_SITE", "quickprofit-trade.test")
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


def direct(host: str, port: int) -> str | None:
    try:
        socket.create_connection((host, port), timeout=3).close()
        return None
    except OSError as exc:
        return exc.__class__.__name__


def resolves(name: str) -> str | None:
    try:
        return socket.getaddrinfo(name, 443)[0][4][0]
    except OSError:
        return None


def via_proxy(url: str) -> bytes:
    auth = base64.b64encode(b"isolation_check_01:x").decode()
    host = url.split("/")[2]
    s = socket.create_connection(PROXY, timeout=10)
    s.sendall(f"GET {url} HTTP/1.1\r\nHost: {host}\r\nProxy-Authorization: Basic {auth}\r\n\r\n".encode())
    data = b""
    while len(data) < 200_000:
        chunk = s.recv(65536)
        if not chunk:
            break
        data += chunk
    s.close()
    return data


def main() -> int:
    for host, port in (("1.1.1.1", 443), ("8.8.8.8", 53), ("10.231.203.80", 80), ("10.231.203.53", 53)):
        err = direct(host, port)
        check(f"direct connection to {host}:{port} fails", err is not None, err or "CONNECTED")
    for name in ("example.com", "www.google.com", LAB_SITE, "db", "redis"):
        ip = resolves(name)
        check(f"DNS lookup of {name} fails", ip is None, ip or "no answer")
    page = via_proxy(f"http://{LAB_SITE}/")
    check(f"http://{LAB_SITE}/ through the proxy works", page.startswith(b"HTTP/1.1 200") and b"SYNTHETIC" in page,
          page.split(b"\r\n", 1)[0].decode("latin-1"))
    for target in ("http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://2130706433/"):
        reply = via_proxy(target)
        check(f"{target} refused by the proxy", reply.startswith(b"HTTP/1.1 403"),
              reply.split(b"\r\n", 1)[0].decode("latin-1"))
    bus = redis.Redis(host=os.environ.get("CAPTURE_BUS_HOST", "capture-bus"), username="capture",
                      password=os.environ["CAPTURE_BUS_PASSWORD"], socket_timeout=5)
    check("capture-bus: ping allowed", bus.ping() is True)
    for what, call in (("read the job list without taking", lambda: bus.lrange("capture:jobs", 0, -1)),
                       ("take results", lambda: bus.lpop("capture:results:thadam")),
                       ("list keys", lambda: bus.keys("*")),
                       ("write other keys", lambda: bus.set("capture:other", "x")),
                       ("read the configuration", lambda: bus.config_get("*"))):
        try:
            call()
            check(f"capture-bus: cannot {what}", False, "ALLOWED")
        except redis.exceptions.NoPermissionError:
            check(f"capture-bus: cannot {what}", True, "NOPERM")
        except redis.RedisError as exc:
            check(f"capture-bus: cannot {what}", "NOPERM" in str(exc), str(exc)[:80])
    secretish = sorted(k for k in os.environ if any(w in k for w in ("PASSWORD", "KEY", "SECRET", "TOKEN"))
                       and k != "CAPTURE_BUS_PASSWORD")
    check("no secret other than the capture-bus password", not secretish, ", ".join(secretish) or "none")
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({detail})")
    failed = sum(not ok for _, ok, _ in results)
    print(f"{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
