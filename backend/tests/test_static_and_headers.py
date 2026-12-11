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
