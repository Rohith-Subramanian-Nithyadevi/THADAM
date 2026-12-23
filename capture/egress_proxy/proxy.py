"""egress-proxy (F09, DECISIONS C10): the only way out for the capture browser (and, from F10, the worker's lookups).

For every connection the browser asks for it:
1. needs a job tag (Proxy-Authorization user name), so each connection is logged against the capture that made it;
2. refuses anything but GET, HEAD and OPTIONS for plain-HTTP requests, and any request body (read-only policy; for
   HTTPS the method is inside the encrypted tunnel, so the browser layer enforces it there - the honest limit in C10);
3. allows only web ports (80, 443, 8080, 8443); F10 adds port 43 (WHOIS) as a tunnel for "whois-" lookup tags only;
4. resolves the name ITSELF, refuses loopback, private, link-local, cloud-metadata, carrier-grade NAT, multicast,
   documentation and other non-public addresses (also hidden inside IPv6 forms such as ::ffff:127.0.0.1, 64:ff9b::/96
   and 6to4) and names such as "localhost"; if ANY answer is refused the whole name is refused;
5. connects to the exact address it checked (a DNS answer that changes later cannot redirect it: "rebinding");
6. caps size, idle time and total time.
A redirect is a new request from the browser, so it goes through all of the above again.

Network modes: offline = refuse everything; lab = resolve through the lab DNS and allow only the lab network
(DECISIONS C11); online = system resolver, public addresses only. Since C64 the mode is read, per connection, from the
file NETWORK_MODE_FILE that the backend writes when the in-app switch moves (read-only here); a missing or unreadable
file counts as offline. Without NETWORK_MODE_FILE the NETWORK_MODE variable is used, as before.

The capture service reads the connection log of its job from the control port (GET /log/<tag>), once.
Standard library only. Nothing here keeps page content.
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import logging
import os
import random
import re
import socket
import struct
import time
from collections import OrderedDict, deque
from urllib.parse import urlsplit

log = logging.getLogger("egress-proxy")

HEAD_LIMIT = 16 * 1024                     # request line + headers
ALLOWED_PORTS = frozenset({80, 443, 8080, 8443})
# F10: WHOIS (port 43) only as a tunnel, and only for lookup tags starting "whois-" (never for a page visit).
WHOIS_PORT = 43
WHOIS_TAG_PREFIX = "whois-"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
TAG_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
NAME_RE = re.compile(r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")
NUMERIC_RE = re.compile(r"^[0-9a-fx.]+$")
LOCAL_NAMES = ("localhost", "localhost.localdomain", "metadata.google.internal", "metadata", "instance-data")
LOCAL_SUFFIXES = (".localhost", ".internal", ".local", ".home.arpa")
METADATA = {ipaddress.ip_address("169.254.169.254"), ipaddress.ip_address("fd00:ec2::254"),
            ipaddress.ip_address("100.100.100.200")}
NAT64 = ipaddress.ip_network("64:ff9b::/96")
SIX_TO_FOUR = ipaddress.ip_network("2002::/16")
HOP_HEADERS = {"proxy-authorization", "proxy-connection", "connection", "keep-alive", "te", "trailer", "upgrade"}


# ------------------------------------------------------------------ address and name policy

def _embedded_v4(ip: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    if ip in NAT64:
        return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    if ip in SIX_TO_FOUR:
        return ip.sixtofour
    if ip.teredo is not None:
        return ip.teredo[1]
    return None


def _general_reason(ip) -> str | None:
    if ip.version == 6:
        inner = _embedded_v4(ip)
        if inner is not None:
            reason = _general_reason(inner)
            return f"{reason} (inside {ip})" if reason else None
    if ip in METADATA:
        return f"cloud metadata address {ip}"
    if ip.is_loopback:
        return f"loopback address {ip}"
    if ip.is_link_local:
        return f"link-local address {ip}"
    if _private_range(ip):
        return f"private address {ip}"
    if not ip.is_global or ip.is_multicast:
        return f"not a public address {ip}"
    return None


_PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]


def _private_range(ip) -> bool:
    return any(ip.version == n.version and ip in n for n in _PRIVATE)


def refuse_reason(ip, lab_net=None) -> str | None:
    """None when the address may be visited; otherwise a plain reason. In lab mode only the lab network is allowed."""
    reason = _general_reason(ip)
    if lab_net is not None:
        if ip.version == lab_net.version and ip in lab_net:
            return None
        return reason or f"public address {ip}: lab mode allows only the lab network"
    return reason


def normalise_host(raw: str) -> tuple[str, ipaddress.IPv4Address | ipaddress.IPv6Address | None]:
    """(host as we log it, address if the host is an address literal). Raises ValueError for a bad name.
    Old numeric forms that browsers and C libraries accept (2130706433, 0x7f.1, 0177.0.0.1) count as addresses."""
    host = (raw or "").strip().lower()
    if host.endswith(".") and not host.endswith(".."):
        host = host[:-1]
    if host.startswith("[") and host.endswith("]"):
        return host, ipaddress.IPv6Address(host[1:-1])
    try:
        return host, ipaddress.ip_address(host)
    except ValueError:
        pass
    if NUMERIC_RE.match(host) and re.search(r"\d", host):
        try:
            return host, ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            pass
    if not host.isascii():
        try:
            host = ".".join(lab.encode("idna").decode("ascii") for lab in host.split("."))
        except UnicodeError as exc:
            raise ValueError(f"bad host name {raw!r}") from exc
    if not NAME_RE.match(host):
        raise ValueError(f"bad host name {raw!r}")
    return host, None


def name_refused(host: str) -> bool:
    return host in LOCAL_NAMES or host.endswith(LOCAL_SUFFIXES)


# ------------------------------------------------------------------ DNS (lab mode: one UDP query to the lab DNS)

class DnsError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail or kind)
        self.kind = kind  # nxdomain, nodata, timeout, servfail, bad_answer


def build_query(qid: int, name: str) -> bytes:
    q = b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.split(".")) + b"\x00"
    return struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0) + q + struct.pack("!HH", 1, 1)


def _skip_name(msg: bytes, pos: int) -> int:
    for _ in range(128):
        n = msg[pos]
        if n & 0xC0 == 0xC0:
            return pos + 2
        if n == 0:
            return pos + 1
        pos += 1 + n
    raise DnsError("bad_answer", "name too long")


def parse_answer(msg: bytes, qid: int) -> list[str]:
    try:
        rid, flags, qd, an, _, _ = struct.unpack("!HHHHHH", msg[:12])
        if rid != qid or not flags & 0x8000:
            raise DnsError("bad_answer", "answer does not match the question")
        rcode = flags & 0x000F
        if rcode == 3:
            raise DnsError("nxdomain", "name does not exist")
        if rcode != 0:
            raise DnsError("servfail", f"DNS error code {rcode}")
        pos = 12
        for _ in range(qd):
            pos = _skip_name(msg, pos) + 4
        ips = []
        for _ in range(an):
            pos = _skip_name(msg, pos)
            rtype, rclass, _ttl, rdlen = struct.unpack("!HHIH", msg[pos:pos + 10])
            pos += 10
            if rtype == 1 and rclass == 1 and rdlen == 4:
                ips.append(socket.inet_ntoa(msg[pos:pos + 4]))
            pos += rdlen
    except (struct.error, IndexError) as exc:
        raise DnsError("bad_answer", "malformed DNS answer") from exc
    if not ips:
        raise DnsError("nodata", "name has no address")
    return ips


class LabResolver:
    def __init__(self, server: str, timeout: float = 3.0):
        self.server, self.timeout = server, timeout

    def _ask(self, host: str) -> list[str]:
        qid = random.SystemRandom().randrange(1, 65536)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(self.timeout)
            s.connect((self.server, 53))
            s.send(build_query(qid, host))
            try:
                return parse_answer(s.recv(4096), qid)
            except socket.timeout as exc:
                raise DnsError("timeout", "lab DNS did not answer") from exc

    async def resolve(self, host: str) -> list[str]:
        try:
            return await asyncio.to_thread(self._ask, host)
        except OSError as exc:
            raise DnsError("timeout", f"lab DNS not reachable ({exc.__class__.__name__})") from exc


class SystemResolver:
    def __init__(self, timeout: float = 5.0):
        self.timeout = timeout

    async def resolve(self, host: str) -> list[str]:
        loop = asyncio.get_running_loop()
        try:
            infos = await asyncio.wait_for(loop.getaddrinfo(host, None, type=socket.SOCK_STREAM), self.timeout)
        except asyncio.TimeoutError as exc:
            raise DnsError("timeout", "DNS lookup timed out") from exc
        except socket.gaierror as exc:
            kind = "nxdomain" if exc.errno in (socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -5)) else "servfail"
            raise DnsError(kind, str(exc)) from exc
        ips = list(dict.fromkeys(i[4][0] for i in infos))
        if not ips:
            raise DnsError("nodata", "name has no address")
        return ips


# ------------------------------------------------------------------ connection log

class ConnLog:
    """Entries per job tag; bounded in tags and entries; read once."""

    def __init__(self, max_tags: int = 2000, max_entries: int = 500):
        self.max_tags, self.max_entries = max_tags, max_entries
        self._tags: OrderedDict[str, deque] = OrderedDict()

    def add(self, tag: str, entry: dict) -> None:
        q = self._tags.get(tag)
        if q is None:
            q = self._tags[tag] = deque(maxlen=self.max_entries)
            while len(self._tags) > self.max_tags:
                self._tags.popitem(last=False)
        q.append(entry)

    def take(self, tag: str) -> list[dict]:
        return list(self._tags.pop(tag, ()))


# ------------------------------------------------------------------ the proxy

def _response(status: str, reason: str = "", extra: str = "") -> bytes:
    body = (reason or status).encode("utf-8", "replace") + b"\n"
    safe = reason.replace("\r", " ").replace("\n", " ")[:300]
    head = f"HTTP/1.1 {status}\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Length: {len(body)}\r\n" \
           f"Connection: close\r\n"
    if safe:
        head += f"X-Thadam-Refused: {safe.encode('ascii', 'replace').decode()}\r\n"
    return (head + extra + "\r\n").encode("ascii", "replace") + body


class Proxy:
    def __init__(self, resolver, *, mode: str, lab_net=None, allowed_ports: frozenset[int] = ALLOWED_PORTS,
                 max_bytes: int = 50 * 1024 * 1024, idle_seconds: float = 30.0, total_seconds: float = 120.0,
                 connect_seconds: float = 10.0, whois_port: int = WHOIS_PORT, lab_resolver=None, lab_cidr=None,
                 mode_file: str | None = None):
        if mode not in ("offline", "lab", "online"):
            raise ValueError(mode)
        self.resolver, self.mode, self.lab_net = resolver, mode, lab_net if mode == "lab" else None
        # C64: with a mode file the mode can change while running; both resolvers are kept ready.
        self.lab_resolver, self.lab_cidr, self.mode_file = lab_resolver, lab_cidr, mode_file
        self._file_seen: tuple[float, str] = (0.0, "offline")
        self.allowed_ports, self.max_bytes = allowed_ports, max_bytes
        self.whois_port = whois_port
        self.idle, self.total, self.connect_timeout = idle_seconds, total_seconds, connect_seconds
        self.log = ConnLog()

    def current(self) -> tuple[str, object, object]:
        """(mode, resolver, lab_net) for a new connection. The mode file is re-read at most once a second."""
        if self.mode_file is None:
            return self.mode, self.resolver, self.lab_net
        now = time.monotonic()
        if now - self._file_seen[0] >= 1.0:
            try:
                with open(self.mode_file, encoding="ascii") as fh:
                    value = fh.read(16).strip()
            except (OSError, UnicodeDecodeError):
                value = "offline"
            self._file_seen = (now, value if value in ("offline", "lab", "online") else "offline")
        mode = self._file_seen[1]
        if mode == "lab":
            return mode, self.lab_resolver or self.resolver, self.lab_cidr
        return mode, self.resolver, None

    # -------------------------------------------------------------- one client connection
    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await self._handle(reader, writer)
        except Exception as exc:  # never let one bad connection stop the proxy
            log.warning("connection error: %s", exc.__class__.__name__)
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _handle(self, reader, writer) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, ValueError):
            return
        lines = head.decode("latin-1").split("\r\n")
        try:
            method, target, _version = lines[0].split(" ", 2)
        except ValueError:
            writer.write(_response("400 Bad Request"))
            return
        headers: dict[str, str] = {}
        order: list[tuple[str, str]] = []
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
                order.append((k.strip(), v.strip()))
        tag = _tag(headers.get("proxy-authorization", ""))
        if tag is None:
            writer.write(_response("407 Proxy Authentication Required", "",
                                   'Proxy-Authenticate: Basic realm="thadam-capture"\r\n'))
            await writer.drain()
            return
        method = method.upper()
        entry = {"at": round(time.time(), 3), "method": method, "host": None, "port": None, "ip": None,
                 "outcome": None, "reason": None, "bytes_down": 0}
        self.log.add(tag, entry)

        def refuse(reason: str, status: str = "403 Forbidden", outcome: str = "refused") -> None:
            entry.update(outcome=outcome, reason=reason)
            log.info(json.dumps({"tag": tag, **{k: entry[k] for k in ("method", "host", "port", "outcome", "reason")}}))
            writer.write(_response(status, reason))

        # where to?
        if method == "CONNECT":
            host_raw, port = _split_hostport(target)
            path = None
        else:
            u = urlsplit(target)
            if u.scheme != "http" or not u.hostname:
                return refuse(f"only absolute http:// requests are accepted, got {target[:80]!r}")
            if u.username or u.password or "@" in u.netloc:
                return refuse("user name in the address is refused")
            host_raw = u.netloc.rsplit(":", 1)[0] if not u.netloc.startswith("[") else u.netloc.split("]")[0] + "]"
            try:
                port = u.port or 80
            except ValueError:
                port = None
            path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        entry["port"] = port
        try:
            host, literal = normalise_host(host_raw)
        except ValueError as exc:
            return refuse(str(exc))
        entry["host"] = host
        mode, resolver, lab_net = self.current()
        if mode == "offline":
            return refuse("network mode is offline: no website visits")
        if method != "CONNECT" and method not in SAFE_METHODS:
            return refuse(f"method {method} refused by the read-only policy")
        if method != "CONNECT" and (headers.get("content-length", "0") not in ("", "0")
                                    or "transfer-encoding" in headers):
            return refuse("request body refused by the read-only policy")
        whois_ok = method == "CONNECT" and port == self.whois_port and tag.startswith(WHOIS_TAG_PREFIX)
        if port not in self.allowed_ports and not whois_ok:
            return refuse(f"port {port} is not a web port")
        if literal is None and name_refused(host):
            return refuse(f"local name {host} refused")

        # resolve once, check every answer
        if literal is not None:
            ips = [literal]
        else:
            try:
                ips = [ipaddress.ip_address(a) for a in await resolver.resolve(host)]
            except DnsError as exc:
                outcome = "dns_nxdomain" if exc.kind in ("nxdomain", "nodata") else "dns_error"
                status = "504 Gateway Timeout" if exc.kind == "timeout" else "502 Bad Gateway"
                return refuse(f"DNS: {exc} ({exc.kind})", status, outcome)
        for ip in ips:
            reason = refuse_reason(ip, lab_net)
            if reason:
                return refuse(reason)
        ip = ips[0]

        # connect to the address we checked
        try:
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(str(ip), port), self.connect_timeout)
        except asyncio.TimeoutError:
            entry["ip"] = str(ip)
            return refuse(f"no answer from {ip}:{port}", "504 Gateway Timeout", "connect_timeout")
        except OSError as exc:
            entry["ip"] = str(ip)
            return refuse(f"connection to {ip}:{port} failed ({exc.__class__.__name__})", "502 Bad Gateway",
                          "connect_failed")
        entry.update(ip=str(ip), outcome="ok")
        log.info(json.dumps({"tag": tag, "method": method, "host": host, "port": port, "ip": str(ip), "outcome": "ok"}))
        try:
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                await writer.drain()
                await self._pipe(reader, writer, up_r, up_w, entry, two_way=True)
            else:
                out = [f"{method} {path} HTTP/1.1"]
                out += [f"{k}: {v}" for k, v in order if k.lower() not in HOP_HEADERS]
                if "host" not in headers:
                    out.append(f"Host: {host_raw}")
                out.append("Connection: close")
                up_w.write(("\r\n".join(out) + "\r\n\r\n").encode("latin-1"))
                await up_w.drain()
                await self._pipe(reader, writer, up_r, up_w, entry, two_way=False)
        finally:
            try:
                up_w.close()
            except Exception:
                pass

    async def _pipe(self, c_r, c_w, u_r, u_w, entry: dict, *, two_way: bool) -> None:
        deadline = time.monotonic() + self.total
        state = {"stop": None}

        async def copy(src, dst, count: bool) -> None:
            while state["stop"] is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    state["stop"] = "total_timeout"
                    return
                try:
                    data = await asyncio.wait_for(src.read(65536), min(self.idle, left))
                except asyncio.TimeoutError:
                    state["stop"] = state["stop"] or ("idle_timeout" if time.monotonic() < deadline else "total_timeout")
                    return
                except (ConnectionError, OSError):
                    return
                if not data:
                    return
                if count:
                    entry["bytes_down"] += len(data)
                    if entry["bytes_down"] > self.max_bytes:
                        state["stop"] = "size_cap"
                        return
                dst.write(data)
                try:
                    await dst.drain()
                except (ConnectionError, OSError):
                    return

        tasks = [asyncio.create_task(copy(u_r, c_w, True))]
        if two_way:
            tasks.append(asyncio.create_task(copy(c_r, u_w, False)))
        _done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        if state["stop"]:
            entry.update(outcome=state["stop"], reason={"size_cap": f"more than {self.max_bytes} bytes",
                                                        "idle_timeout": f"no data for {self.idle} s",
                                                        "total_timeout": f"open longer than {self.total} s"}
                         [state["stop"]])

    # -------------------------------------------------------------- control port (capture service only)
    async def handle_control(self, reader, writer) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            parts = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            path = parts[1] if len(parts) >= 2 else ""
            if parts[0] == "GET" and path == "/health":
                body, status = b'{"status": "ok", "mode": "%s"}' % self.current()[0].encode(), "200 OK"
            elif parts[0] == "GET" and path.startswith("/log/") and TAG_RE.match(path[5:]):
                body, status = json.dumps(self.log.take(path[5:])).encode(), "200 OK"
            else:
                body, status = b"[]", "404 Not Found"
            writer.write(f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                         f"Connection: close\r\n\r\n".encode() + body)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()

    async def serve(self, host: str, port: int, control_port: int) -> None:
        main = await asyncio.start_server(self.handle, host, port, limit=HEAD_LIMIT)
        control = await asyncio.start_server(self.handle_control, host, control_port)
        log.info("egress-proxy ready: mode=%s file=%s ports=%s", self.current()[0], self.mode_file, sorted(self.allowed_ports))
        async with main, control:
            await asyncio.gather(main.serve_forever(), control.serve_forever())


def _tag(value: str) -> str | None:
    if not value.lower().startswith("basic "):
        return None
    try:
        user = base64.b64decode(value[6:].strip(), validate=True).decode("utf-8").split(":", 1)[0]
    except (ValueError, UnicodeDecodeError):
        return None
    return user if TAG_RE.match(user) else None


def _split_hostport(target: str) -> tuple[str, int | None]:
    if target.startswith("["):
        host, _, rest = target.partition("]")
        host += "]"
        port = rest[1:] if rest.startswith(":") else ""
    else:
        host, _, port = target.rpartition(":")
    return host, int(port) if port.isdigit() else None


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    lab_resolver = LabResolver(os.environ.get("LAB_DNS", "10.231.203.53"))
    lab_cidr = ipaddress.ip_network(os.environ.get("LAB_CIDR", "10.231.203.0/24"))
    mode_file = os.environ.get("NETWORK_MODE_FILE", "none")
    if mode_file != "none":  # C64: the in-app switch decides, through the file the backend writes
        proxy = Proxy(SystemResolver(), mode="offline", lab_resolver=lab_resolver, lab_cidr=lab_cidr, mode_file=mode_file)
    else:
        mode = os.environ.get("NETWORK_MODE", "offline")
        proxy = Proxy(lab_resolver if mode == "lab" else SystemResolver(), mode=mode,
                      lab_net=lab_cidr if mode == "lab" else None)
    asyncio.run(proxy.serve("0.0.0.0", int(os.environ.get("PROXY_PORT", "3128")),
                            int(os.environ.get("CONTROL_PORT", "3130"))))


if __name__ == "__main__":
    main()
