"""F09 egress-proxy (DECISIONS C10): the SSRF guard between the capture browser and every website.

These run the proxy code in-process against small local servers. Lab mode is simulated with a fake resolver and
a one-address "lab network" on 127.0.0.2, so no outside network is used. The live checks against the running
containers are in test_capture_live.py and scripts/capture-isolation.ps1.
"""

import asyncio
import base64
import ipaddress
import json
import os
import socket
import struct
import sys
from pathlib import Path

import pytest

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "capture"))

from egress_proxy import proxy as P  # noqa: E402

UP_IP = "127.0.0.2"
TAG = "job_test_0001"
AUTH = "Basic " + base64.b64encode(f"{TAG}:x".encode()).decode()


# ------------------------------------------------------------------ address policy

@pytest.mark.parametrize("ip, words", [
    ("127.0.0.1", "loopback"), ("127.8.9.10", "loopback"), ("::1", "loopback"),
    ("169.254.169.254", "metadata"), ("169.254.1.1", "link-local"), ("fe80::1", "link-local"),
    ("10.0.0.5", "private"), ("172.16.3.4", "private"), ("192.168.1.1", "private"), ("fd00::1", "private"),
    ("100.64.0.1", "not a public"), ("0.0.0.0", "not a public"), ("::", "not a public"),
    ("224.0.0.1", "not a public"), ("255.255.255.255", "not a public"), ("192.0.2.10", "not a public"),
    ("198.18.0.1", "not a public"), ("240.0.0.1", "not a public"),
    ("::ffff:127.0.0.1", "loopback"), ("::ffff:169.254.169.254", "metadata"), ("64:ff9b::a00:1", "private"),
    ("2002:7f00:1::", "loopback"), ("fd00:ec2::254", "metadata"), ("fd00:ec2::1", "private"),
])
def test_refused_addresses(ip, words):
    reason = P.refuse_reason(ipaddress.ip_address(ip))
    assert reason is not None and words in reason, (ip, reason)


@pytest.mark.parametrize("ip", ["1.1.1.1", "8.8.8.8", "2606:4700:4700::1111"])
def test_public_addresses_allowed(ip):
    assert P.refuse_reason(ipaddress.ip_address(ip)) is None


def test_lab_mode_allows_only_the_lab_network():
    lab = ipaddress.ip_network("10.231.203.0/24")
    assert P.refuse_reason(ipaddress.ip_address("10.231.203.80"), lab) is None
    assert "loopback" in P.refuse_reason(ipaddress.ip_address("127.0.0.1"), lab)
    assert "lab" in P.refuse_reason(ipaddress.ip_address("1.1.1.1"), lab)
    assert "private" in P.refuse_reason(ipaddress.ip_address("10.231.204.1"), lab)


@pytest.mark.parametrize("raw, host, ip", [
    ("Shop.Example.TEST.", "shop.example.test", None),
    ("2130706433", "2130706433", "127.0.0.1"),
    ("0x7f.0.0.1", "0x7f.0.0.1", "127.0.0.1"),
    ("0177.0.0.1", "0177.0.0.1", "127.0.0.1"),
    ("[::ffff:127.0.0.1]", "[::ffff:127.0.0.1]", "::ffff:127.0.0.1"),
    ("169.254.169.254", "169.254.169.254", "169.254.169.254"),
    ("bücher.test", "xn--bcher-kva.test", None),
    ("face.be", "face.be", None),
])
def test_host_forms(raw, host, ip):
    got_host, got_ip = P.normalise_host(raw)
    assert got_host == host
    assert (str(got_ip) if got_ip else None) == ip


@pytest.mark.parametrize("raw", ["bad_host!", "a..b", "", "x" * 300, "user@host.test", "host.test:80"])
def test_bad_host_names_refused(raw):
    with pytest.raises(ValueError):
        P.normalise_host(raw)


@pytest.mark.parametrize("name", ["localhost", "a.localhost", "metadata.google.internal", "LOCALHOST."])
def test_local_names_refused(name):
    host, _ = P.normalise_host(name)
    assert P.name_refused(host)


# ------------------------------------------------------------------ the small DNS client (lab mode)

def _answer(qid: int, name: str, rcode: int = 0, ips=()) -> bytes:
    q = P.build_query(qid, name)[12:]
    head = struct.pack("!HHHHHH", qid, 0x8180 | rcode, 1, len(ips), 0, 0)
    ans = b"".join(b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + socket.inet_aton(ip) for ip in ips)
    return head + q + ans


def test_dns_answer_with_name_compression():
    assert P.parse_answer(_answer(7, "shop.test", ips=["10.231.203.80", "10.231.203.81"]), 7) == \
        ["10.231.203.80", "10.231.203.81"]


def test_dns_nxdomain_and_wrong_id():
    with pytest.raises(P.DnsError) as e:
        P.parse_answer(_answer(9, "gone.test", rcode=3), 9)
    assert e.value.kind == "nxdomain"
    with pytest.raises(P.DnsError):
        P.parse_answer(_answer(9, "x.test", ips=["10.0.0.1"]), 10)


def test_dns_no_address_is_nodata():
    with pytest.raises(P.DnsError) as e:
        P.parse_answer(_answer(3, "mx-only.test"), 3)
    assert e.value.kind == "nodata"


# ------------------------------------------------------------------ the proxy, in-process

class FakeResolver:
    def __init__(self, table):
        self.table, self.calls = table, []

    async def resolve(self, host):
        self.calls.append(host)
        answer = self.table.get(host)
        if answer is None:
            raise P.DnsError("nxdomain", f"{host} does not exist")
        if callable(answer):
            return answer(len(self.calls))
        return list(answer)


class Upstream:
    """A tiny origin server on 127.0.0.2: GET returns 'hello', /big returns a lot, /hold never answers;
    every raw connection is recorded."""

    def __init__(self):
        self.seen: list[bytes] = []

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._handle, UP_IP, 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *exc):
        self.server.close()

    async def _handle(self, reader, writer):
        try:
            data = await asyncio.wait_for(reader.read(65536), 2)
            self.seen.append(data)
            if data.startswith(b"PING"):
                writer.write(b"PONG")  # raw bytes through a CONNECT tunnel
            elif b" /hold " in data:
                await asyncio.sleep(5)
            elif b" /big " in data:
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 3000000\r\n\r\n")
                for _ in range(30):
                    writer.write(b"x" * 100_000)
                    await writer.drain()
            else:
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()


async def _start(proxy):
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0, limit=P.HEAD_LIMIT)
    return server, server.sockets[0].getsockname()[1]


async def _send(port, raw: bytes, read_timeout=4.0) -> bytes:
    r, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(raw)
    await w.drain()
    chunks = []
    try:
        while True:
            chunk = await asyncio.wait_for(r.read(65536), read_timeout)
            if not chunk:
                break
            chunks.append(chunk)
    except asyncio.TimeoutError:
        pass
    w.close()
    return b"".join(chunks)


def _lab_proxy(table, up_port, **kw):
    return P.Proxy(FakeResolver(table), mode="lab", lab_net=ipaddress.ip_network(f"{UP_IP}/32"),
                   allowed_ports=frozenset({80, 443, up_port}), **kw)


def _get(url, auth=True, method="GET"):
    head = f"{method} {url} HTTP/1.1\r\nHost: {url.split('/')[2]}\r\n"
    if auth:
        head += f"Proxy-Authorization: {AUTH}\r\n"
    return (head + "\r\n").encode()


def run(coro):
    return asyncio.run(coro)


def test_no_credentials_gets_407():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://shop.test:{up.port}/", auth=False))
            server.close()
            return out, up.seen
    out, seen = run(go())
    assert out.startswith(b"HTTP/1.1 407") and b"Proxy-Authenticate: Basic" in out
    assert seen == []


def test_get_goes_through_and_is_logged():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://shop.test:{up.port}/a?b=1"))
            server.close()
            return out, up.seen, proxy.log.take(TAG)
    out, seen, log = run(go())
    assert out.endswith(b"hello")
    assert seen[0].startswith(b"GET /a?b=1 HTTP/1.1\r\n")
    assert b"proxy-authorization" not in seen[0].lower()
    assert b"connection: close" in seen[0].lower()
    assert log[0]["outcome"] == "ok" and log[0]["ip"] == UP_IP and log[0]["host"] == "shop.test"


def test_post_refused_and_never_reaches_the_site():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://shop.test:{up.port}/register", method="POST"))
            server.close()
            return out, up.seen, proxy.log.take(TAG)
    out, seen, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and b"X-Thadam-Refused:" in out
    assert seen == []
    assert log[0]["outcome"] == "refused" and "read-only" in log[0]["reason"]


def test_connect_tunnel_works_for_allowed_address():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(f"CONNECT shop.test:{up.port} HTTP/1.1\r\nProxy-Authorization: {AUTH}\r\n\r\n".encode())
            await w.drain()
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 3)
            w.write(b"PING")
            await w.drain()
            body = await asyncio.wait_for(r.read(4), 3)
            w.close()
            server.close()
            return head, body
    head, body = run(go())
    assert head.startswith(b"HTTP/1.1 200")
    assert body == b"PONG"


@pytest.mark.parametrize("target, words", [
    ("127.0.0.1", "loopback"), ("169.254.169.254", "metadata"), ("2130706433", "loopback"),
    ("localhost", "local name"), ("[::1]", "loopback"), ("10.1.2.3", "private"),
])
def test_public_mode_refuses_private_targets(target, words):
    async def go():
        proxy = P.Proxy(FakeResolver({"localhost": ["127.0.0.1"]}), mode="online")
        server, port = await _start(proxy)
        out = await _send(port, _get(f"http://{target}/latest/meta-data/"))
        out2 = await _send(port, f"CONNECT {target}:443 HTTP/1.1\r\nProxy-Authorization: {AUTH}\r\n\r\n".encode())
        server.close()
        return out, out2, proxy.log.take(TAG)
    out, out2, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and out2.startswith(b"HTTP/1.1 403")
    assert all(e["outcome"] == "refused" and words in e["reason"] for e in log), log


def test_name_with_one_private_answer_is_refused_without_connecting():
    async def go():
        proxy = P.Proxy(FakeResolver({"mixed.example": ["8.8.8.8", "10.0.0.1"]}), mode="online")
        server, port = await _start(proxy)
        out = await _send(port, _get("http://mixed.example/"))
        server.close()
        return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403")
    assert log[0]["ip"] is None and "10.0.0.1" in log[0]["reason"]


def test_rebinding_name_is_resolved_once_and_the_checked_address_is_used():
    async def go():
        async with Upstream() as up:
            res = FakeResolver({"rebind.test": lambda n: [UP_IP] if n == 1 else ["127.0.0.1"]})
            proxy = P.Proxy(res, mode="lab", lab_net=ipaddress.ip_network(f"{UP_IP}/32"),
                            allowed_ports=frozenset({up.port}))
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://rebind.test:{up.port}/"))
            server.close()
            return out, res.calls, up.seen
    out, calls, seen = run(go())
    assert out.endswith(b"hello") and calls == ["rebind.test"] and len(seen) == 1


def test_redirect_target_is_checked_as_a_new_connection():
    """The browser follows a redirect with a new request; the proxy checks that one on its own."""
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            first = await _send(port, _get(f"http://shop.test:{up.port}/"))
            second = await _send(port, _get("http://127.0.0.1/"))
            server.close()
            return first, second, proxy.log.take(TAG)
    first, second, log = run(go())
    assert first.endswith(b"hello") and second.startswith(b"HTTP/1.1 403")
    assert [e["outcome"] for e in log] == ["ok", "refused"]


def test_unknown_name_gives_502_and_dns_outcome():
    async def go():
        proxy = _lab_proxy({}, 80)
        server, port = await _start(proxy)
        out = await _send(port, _get("http://no-such-host.test/"))
        server.close()
        return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 502") and log[0]["outcome"] == "dns_nxdomain"


def test_port_not_allowed():
    async def go():
        proxy = P.Proxy(FakeResolver({}), mode="online")
        server, port = await _start(proxy)
        out = await _send(port, f"CONNECT 8.8.8.8:22 HTTP/1.1\r\nProxy-Authorization: {AUTH}\r\n\r\n".encode())
        server.close()
        return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and "port 22" in log[0]["reason"]


def test_offline_mode_refuses_everything():
    async def go():
        proxy = P.Proxy(FakeResolver({"shop.test": ["8.8.8.8"]}), mode="offline")
        server, port = await _start(proxy)
        out = await _send(port, _get("http://shop.test/"))
        server.close()
        return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and "offline" in log[0]["reason"]


def test_size_cap_cuts_the_connection():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port, max_bytes=1_000_000)
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://shop.test:{up.port}/big"))
            server.close()
            return out, proxy.log.take(TAG)
    out, log = run(go())
    assert len(out) <= 1_000_000 + 65536
    assert log[0]["outcome"] == "size_cap"


def test_idle_timeout_cuts_the_connection():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port, idle_seconds=0.5)
            server, port = await _start(proxy)
            out = await _send(port, _get(f"http://shop.test:{up.port}/hold"), read_timeout=3)
            server.close()
            return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out == b"" and log[0]["outcome"] == "idle_timeout"


def test_request_body_on_get_is_refused():
    async def go():
        async with Upstream() as up:
            proxy = _lab_proxy({"shop.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            raw = (f"GET http://shop.test:{up.port}/ HTTP/1.1\r\nHost: shop.test\r\nProxy-Authorization: {AUTH}\r\n"
                   "Content-Length: 4\r\n\r\nabcd").encode()
            out = await _send(port, raw)
            server.close()
            return out, up.seen
    out, seen = run(go())
    assert out.startswith(b"HTTP/1.1 403") and seen == []


def test_log_is_per_tag_read_once_and_bounded():
    log = P.ConnLog(max_tags=3, max_entries=2)
    for i in range(5):
        log.add(f"tag_{i:05d}", {"n": i})
    assert log.take("tag_00000") == []           # oldest tags dropped
    log.add("tag_00004", {"n": 9})
    log.add("tag_00004", {"n": 10})
    assert [e["n"] for e in log.take("tag_00004")] == [9, 10]  # newest two kept
    assert log.take("tag_00004") == []           # read once


def test_control_endpoint_returns_the_log_as_json():
    async def go():
        proxy = P.Proxy(FakeResolver({}), mode="offline")
        proxy.log.add(TAG, {"outcome": "refused"})
        server = await asyncio.start_server(proxy.handle_control, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        out = await _send(port, f"GET /log/{TAG} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        bad = await _send(port, b"GET /log/../../etc HTTP/1.1\r\nHost: x\r\n\r\n")
        server.close()
        return out, bad
    out, bad = run(go())
    assert out.startswith(b"HTTP/1.1 200")
    assert json.loads(out.split(b"\r\n\r\n", 1)[1]) == [{"outcome": "refused"}]
    assert bad.startswith(b"HTTP/1.1 404")


# ------------------------------------------------------------------ F10: WHOIS (port 43) for lookup tags only

WHOIS_TAG = "whois-lookup-0001"
WHOIS_AUTH = "Basic " + base64.b64encode(f"{WHOIS_TAG}:x".encode()).decode()


def _whois_proxy(table, up_port):
    return P.Proxy(FakeResolver(table), mode="lab", lab_net=ipaddress.ip_network(f"{UP_IP}/32"), whois_port=up_port)


def test_whois_tag_may_open_a_tunnel_to_the_whois_port():
    async def go():
        async with Upstream() as up:
            proxy = _whois_proxy({"whois.lab.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(f"CONNECT whois.lab.test:{up.port} HTTP/1.1\r\nProxy-Authorization: {WHOIS_AUTH}\r\n\r\n".encode())
            await w.drain()
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 3)
            w.write(b"PING")
            await w.drain()
            body = await asyncio.wait_for(r.read(4), 3)
            w.close()
            server.close()
            return head, body, proxy.log.take(WHOIS_TAG)
    head, body, log = run(go())
    assert head.startswith(b"HTTP/1.1 200") and body == b"PONG"
    assert log[0]["outcome"] == "ok" and log[0]["ip"] == UP_IP


def test_a_capture_tag_cannot_use_the_whois_port():
    async def go():
        async with Upstream() as up:
            proxy = _whois_proxy({"whois.lab.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            out = await _send(port, f"CONNECT whois.lab.test:{up.port} HTTP/1.1\r\n"
                                    f"Proxy-Authorization: {AUTH}\r\n\r\n".encode())
            server.close()
            return out, proxy.log.take(TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and f"port {log[0]['port']}" in log[0]["reason"]


def test_the_whois_port_is_tunnel_only():
    async def go():
        async with Upstream() as up:
            proxy = _whois_proxy({"whois.lab.test": [UP_IP]}, up.port)
            server, port = await _start(proxy)
            out = await _send(port, f"GET http://whois.lab.test:{up.port}/ HTTP/1.1\r\nHost: whois.lab.test\r\n"
                                    f"Proxy-Authorization: {WHOIS_AUTH}\r\n\r\n".encode())
            server.close()
            return out, proxy.log.take(WHOIS_TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and "port" in log[0]["reason"]


def test_whois_lookups_still_refuse_private_addresses():
    async def go():
        proxy = P.Proxy(FakeResolver({"whois.evil.example": ["10.0.0.5"]}), mode="online")
        server, port = await _start(proxy)
        out = await _send(port, f"CONNECT whois.evil.example:43 HTTP/1.1\r\n"
                                f"Proxy-Authorization: {WHOIS_AUTH}\r\n\r\n".encode())
        server.close()
        return out, proxy.log.take(WHOIS_TAG)
    out, log = run(go())
    assert out.startswith(b"HTTP/1.1 403") and "private" in log[0]["reason"]


def test_by_default_the_whois_port_is_43():
    assert P.Proxy(FakeResolver({}), mode="online").whois_port == 43 and 43 not in P.ALLOWED_PORTS


# ---------------------------------------------------------------- C64: the mode comes from a file and may change

def test_mode_file_is_followed_and_anything_unreadable_is_offline(tmp_path):
    f = tmp_path / "mode"
    lab, system, net = FakeResolver({}), FakeResolver({}), ipaddress.ip_network("10.231.203.0/24")
    proxy = P.Proxy(system, mode="online", lab_resolver=lab, lab_cidr=net, mode_file=str(f))

    def now(text):
        f.write_text(text) if text is not None else f.unlink(missing_ok=True)
        proxy._file_seen = (float("-inf"), "online")  # as if a second had passed
        return proxy.current()

    assert now(None)[0] == "offline"
    assert now("lab") == ("lab", lab, net)
    assert now("online") == ("online", system, None)
    for bad in ("", "ONLINE", "online please, now", "offline"):
        assert now(bad)[0] == "offline", bad
