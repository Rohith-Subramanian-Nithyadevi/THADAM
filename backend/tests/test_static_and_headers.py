"""The api serves the built UI from one folder, with safe headers, and never shadows the API."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>THADAM</title>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("outside", encoding="utf-8")
    return TestClient(create_app(static_dir=str(tmp_path)))


def test_root_serves_index(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "<title>THADAM</title>" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_unknown_page_path_serves_index(client):
    # The UI decides what to show for its own paths.
    r = client.get("/admin/system-health")
    assert r.status_code == 200
    assert "<title>THADAM</title>" in r.text


def test_hashed_asset_is_served_and_cached(client):
    r = client.get("/assets/app-abc123.js")
    assert r.status_code == 200
    assert r.text == "console.log(1)"
    assert "immutable" in r.headers["cache-control"]


def test_unknown_api_path_is_404_not_the_page(client):
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt"])
def test_no_file_outside_the_folder(client, path):
    r = client.get(path)
    assert "outside" not in r.text


@pytest.mark.parametrize("path", ["/", "/assets/app-abc123.js", "/api/v1/does-not-exist"])
def test_security_headers_on_every_response(client, path):
    h = client.get(path).headers
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["x-frame-options"] == "DENY"


def test_without_built_ui_root_says_so(tmp_path):
    client = TestClient(create_app(static_dir=str(tmp_path / "missing")))
    r = client.get("/")
    assert r.status_code == 503
    assert "not built" in r.text


# Frontend Stage 8: gzip copies of the UI's script and style files, written by the build.
import gzip  # noqa: E402

from app.main import accepts_gzip  # noqa: E402


@pytest.fixture()
def packed(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>THADAM</title>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    body = "console.log('THADAM');" * 50
    (assets / "app-abc123.js").write_text(body, encoding="utf-8")
    (assets / "app-abc123.js.gz").write_bytes(gzip.compress(body.encode()))
    (assets / "plain-def456.css").write_text("body{}", encoding="utf-8")  # no copy: sent as it is
    (tmp_path / "robots.txt").write_text("x" * 50, encoding="utf-8")
    (tmp_path / "robots.txt.gz").write_bytes(gzip.compress(b"x" * 50))  # outside assets/: never used
    return TestClient(create_app(static_dir=str(tmp_path))), body


def test_asset_is_sent_compressed_when_the_browser_asks(packed):
    client, body = packed
    r = client.get("/assets/app-abc123.js", headers={"Accept-Encoding": "gzip, deflate, br"})
    assert r.status_code == 200
    assert r.headers["content-encoding"] == "gzip"
    assert r.headers["content-type"].startswith("text/javascript") or r.headers["content-type"].startswith("application/javascript")
    assert r.headers["vary"] == "Accept-Encoding"
    assert "immutable" in r.headers["cache-control"]
    assert r.text == body  # the client unpacks it: same bytes as the original file
    assert int(r.headers["content-length"]) < len(body)
    assert "script-src 'self'" in r.headers["content-security-policy"]


@pytest.mark.parametrize("accept", [None, "identity", "gzip;q=0", "br", "*;q=0", "gzip;q=0, *"])
def test_asset_is_sent_plain_when_the_browser_does_not_take_gzip(packed, accept):
    client, body = packed
    headers = {"Accept-Encoding": accept} if accept is not None else {"Accept-Encoding": ""}
    r = client.get("/assets/app-abc123.js", headers=headers)
    assert r.status_code == 200
    assert "content-encoding" not in r.headers
    assert r.headers["vary"] == "Accept-Encoding"
    assert r.text == body


def test_asset_without_a_copy_is_sent_plain(packed):
    client, _ = packed
    r = client.get("/assets/plain-def456.css", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.text == "body{}"
    assert "content-encoding" not in r.headers


def test_only_assets_are_compressed_and_never_the_page_or_the_api(packed):
    client, _ = packed
    for path in ("/robots.txt", "/", "/queue", "/api/v1/does-not-exist"):
        r = client.get(path, headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in r.headers, path


@pytest.mark.parametrize("header,expected", [
    ("gzip", True), ("GZIP", True), ("deflate, gzip;q=0.5", True), ("x-gzip", True), ("*", True),
    ("gzip;q=0", False), ("gzip;q=0.0", False), ("gzip;q=bad", False), ("br, deflate", False), ("", False),
    (None, False), ("*;q=0", False), ("gzip;q=0, *", False), ("*;q=0, gzip", True),
])
def test_accepts_gzip(header, expected):
    assert accepts_gzip(header) is expected
