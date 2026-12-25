"""Integration tests: real database, real Redis, real worker and scheduler.

Run inside the compose network (scripts/test.ps1). Failure cases point a check
at an address where nothing listens, so the "down" result comes from a real
failed connection, not from a mock.
"""

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app import health
from app.config import Settings, get_settings
from app.main import app

pytestmark = pytest.mark.integration

NOTHING_LISTENS = ("127.0.0.1", 1)


@pytest.fixture()
def settings() -> Settings:
    return get_settings()


def test_database_ok(settings):
    c = health.check_database(settings)
    assert c.status == "ok", c.detail
    assert "PostgreSQL 16" in c.detail


def test_database_down_when_unreachable(settings):
    s = settings.model_copy(update={"postgres_host": NOTHING_LISTENS[0], "postgres_port": NOTHING_LISTENS[1]})
    c = health.check_database(s)
    assert c.status == "down"
    assert c.detail  # a technical reason is always given
    assert c.reason_code == "db_unreachable"


def test_redis_ok(settings):
    c = health.check_redis(settings)
    assert c.status == "ok", c.detail


def test_redis_down_when_unreachable(settings):
    s = settings.model_copy(update={"redis_host": NOTHING_LISTENS[0], "redis_port": NOTHING_LISTENS[1]})
    assert health.check_redis(s).status == "down"


def test_worker_answers_ping(settings):
    c = health.check_worker(settings)
    assert c.status == "ok", c.detail


def test_many_worker_checks_at_once_all_finish(settings):
    """25 Dec: a check took one connection from Celery's shared pool of 10 and then waited, without a time limit, for a
    second one. Ten checks at the same moment each held one and waited for ever, and the api stopped answering."""
    n = 30
    together, results = threading.Barrier(n), []

    def check():
        together.wait()
        results.append(health.check_worker(settings))

    # daemon: if they hang again the test fails, and the test run can still end
    threads = [threading.Thread(target=check, daemon=True) for _ in range(n)]
    for t in threads:
        t.start()
    deadline = time.time() + 20
    for t in threads:
        t.join(max(0, deadline - time.time()))
    assert sum(t.is_alive() for t in threads) == 0, "worker checks still waiting after 20 s"
    assert [c.status for c in results] == ["ok"] * n, {c.detail for c in results}


def test_worker_unknown_when_queue_down(settings):
    s = settings.model_copy(update={"redis_host": NOTHING_LISTENS[0], "redis_port": NOTHING_LISTENS[1]})
    assert health.check_worker(s).status == "unknown"


def test_scheduler_heartbeat_arrives(settings):
    # The real beat + worker write a heartbeat; wait for it (first run is at start-up).
    deadline = time.time() + 60
    c = health.check_scheduler(settings)
    while c.status != "ok" and time.time() < deadline:
        time.sleep(2)
        c = health.check_scheduler(settings)
    assert c.status == "ok", c.detail


def test_scheduler_states_from_heartbeat_age(settings):
    r = health.redis_client(settings)
    s = settings.model_copy(update={"heartbeat_prefix": "test:heartbeat:"})
    key = s.heartbeat_prefix + "scheduler"
    try:
        r.delete(key)
        never = health.check_scheduler(s)
        assert (never.status, never.reason_code) == ("unknown", "scheduler_never")
        r.set(key, str(time.time()))
        fresh = health.check_scheduler(s)
        assert (fresh.status, fresh.reason_code) == ("ok", "scheduler_ok")
        assert isinstance(fresh.params["seconds"], int)
        r.set(key, str(time.time() - 3600))
        stale = health.check_scheduler(s)
        assert (stale.status, stale.reason_code) == ("down", "scheduler_stale")
        assert stale.params["seconds"] >= 3600 and stale.params["interval"] == s.heartbeat_interval
    finally:
        r.delete(key)


def test_language_model_states_from_worker_report(settings):
    r = health.redis_client(settings)
    s = settings.model_copy(update={"heartbeat_prefix": "test:heartbeat:"})
    key = s.heartbeat_prefix + "language_model"
    try:
        r.delete(key)
        assert health.check_language_model(s).reason_code == "llm_never"
        r.set(key, json.dumps({"status": "down", "detail": "nothing answered", "checked_at": time.time()}))
        down = health.check_language_model(s)
        assert (down.status, down.reason_code) == ("down", "llm_down")
        r.set(key, json.dumps({"status": "ok", "detail": "2 models", "checked_at": time.time() - 3600}))
        stale = health.check_language_model(s)
        assert stale.status == "unknown" and "old" in stale.detail
        assert stale.reason_code == "llm_stale"
    finally:
        r.delete(key)


def test_storage_ok(settings, tmp_path):
    s = settings.model_copy(update={"blob_root": str(tmp_path)})
    c = health.check_storage(s)
    assert c.status == "ok", c.detail
    assert "GB free" in c.detail


def test_storage_down_when_missing(settings, tmp_path):
    s = settings.model_copy(update={"blob_root": str(tmp_path / "does-not-exist")})
    c = health.check_storage(s)
    assert (c.status, c.reason_code) == ("down", "storage_missing")


def test_health_endpoint_reports_every_component():
    client = TestClient(app)
    resp = client.get("/api/v1/health")
    body = resp.json()
    names = [c["name"] for c in body["components"]]
    assert names == ["database", "job_queue", "worker", "scheduler", "language_model", "ai_queue", "file_storage"]
    assert body["network_mode"] in ("offline", "lab", "online")
    for c in body["components"]:
        assert c["status"] in ("ok", "down", "unknown")
        assert c["label"] and c["detail"]
        assert c["reason_code"] in health.REASON_CODES, c
        assert isinstance(c["params"], dict)
    assert resp.status_code == (200 if body["status"] == "ok" else 503)


def test_health_endpoint_503_when_database_down(settings):
    broken = settings.model_copy(update={"postgres_host": NOTHING_LISTENS[0], "postgres_port": NOTHING_LISTENS[1]})
    app.dependency_overrides[get_settings] = lambda: broken
    try:
        resp = TestClient(app).get("/api/v1/health")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 503
    assert resp.json()["status"] == "degraded"
    db = next(c for c in resp.json()["components"] if c["name"] == "database")
    assert db["status"] == "down"


def test_health_endpoint_when_queue_down_marks_dependents_unknown(settings):
    broken = settings.model_copy(update={"redis_host": NOTHING_LISTENS[0], "redis_port": NOTHING_LISTENS[1]})
    app.dependency_overrides[get_settings] = lambda: broken
    try:
        started = time.time()
        resp = TestClient(app).get("/api/v1/health")
        took = time.time() - started
    finally:
        app.dependency_overrides.clear()
    by_name = {c["name"]: c for c in resp.json()["components"]}
    assert resp.status_code == 503
    assert by_name["job_queue"]["status"] == "down"
    for dependent in ("worker", "scheduler", "language_model"):
        assert by_name[dependent]["status"] == "unknown", dependent
        assert by_name[dependent]["reason_code"] == "queue_down", dependent
    assert took < 10, f"health took {took:.1f} s with the queue down"
