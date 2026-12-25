"""Health checks. Each check really contacts its component; nothing is assumed.

Status words:
  ok      - checked just now (or recently, with the time shown) and it answered correctly
  down    - checked and it did not answer, or answered wrongly
  unknown - could not be checked (for example the job queue is down, so workers cannot be asked)
"""

from __future__ import annotations

import json
import os
import shutil
import time
from typing import Literal

import psycopg
import redis
from celery import Celery
from pydantic import BaseModel

from app.config import Settings

Status = Literal["ok", "down", "unknown"]

# Every reason the checks can give. The UI turns each code into a plain English or Tamil sentence;
# `detail` keeps the technical text (versions, errors) for the Admin and the logs.
REASON_CODES = (
    "db_ok", "db_unreachable",
    "queue_ok", "queue_unreachable", "queue_down",
    "worker_ok", "worker_no_answer", "worker_ping_failed",
    "scheduler_ok", "scheduler_stale", "scheduler_never", "scheduler_unreadable",
    "llm_ok", "llm_down", "llm_no_models", "llm_stale", "llm_never", "llm_unreadable",
    "aiq_ok", "aiq_waiting", "aiq_unreadable",
    "storage_ok", "storage_missing", "storage_readonly",
)


class Component(BaseModel):
    name: str
    label: str
    required: bool
    status: Status
    detail: str
    reason_code: str
    params: dict[str, int] = {}


def overall_status(components: list[Component]) -> Literal["ok", "degraded"]:
    """OK only if every required component was checked and is ok. Unknown is never ok."""
    required = [c for c in components if c.required]
    if not required:
        return "degraded"
    return "ok" if all(c.status == "ok" for c in required) else "degraded"


def _reason(exc: Exception) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    return text[:200]


def redis_client(settings: Settings) -> redis.Redis:
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password.get_secret_value(),
        socket_connect_timeout=settings.check_timeout,
        socket_timeout=settings.check_timeout,
        decode_responses=True,
    )


def _part(name: str, label: str, required: bool):
    def make(status: Status, code: str, detail: str, **params: int) -> Component:
        assert code in REASON_CODES, code
        return Component(name=name, label=label, required=required, status=status, detail=detail,
                         reason_code=code, params=params)
    return make


QUEUE_DOWN = "Cannot check because the job queue is down"


def check_database(settings: Settings) -> Component:
    make = _part("database", "Database", True)
    try:
        with psycopg.connect(**settings.postgres_conninfo()) as conn:
            version = conn.execute("SHOW server_version").fetchone()[0]
        return make("ok", "db_ok", f"PostgreSQL {version}")
    except Exception as exc:  # any failure to connect or query means down
        return make("down", "db_unreachable", f"Cannot connect: {_reason(exc)}")


def check_redis(settings: Settings) -> Component:
    make = _part("job_queue", "Job queue", True)
    try:
        r = redis_client(settings)
        r.ping()
        version = r.info("server").get("redis_version", "?")
        return make("ok", "queue_ok", f"Redis {version}")
    except Exception as exc:
        return make("down", "queue_unreachable", f"Cannot connect: {_reason(exc)}")


def check_worker(settings: Settings, queue: Component | None = None) -> Component:
    make = _part("worker", "Background worker", True)
    queue = queue or check_redis(settings)
    if queue.status != "ok":
        return make("unknown", "queue_down", "Cannot ask the workers because the job queue is down")
    app = Celery(broker=settings.redis_url())
    app.conf.broker_connection_retry_on_startup = False
    # One connection of its own for the question and the answers. By default a ping holds one connection of Celery's shared
    # pool (10 for the whole process) while it waits, with no time limit, for a second: ten at once stopped the api (25 Dec).
    app.control.mailbox.producer_pool = None
    try:
        with app.connection_for_write() as conn:
            replies = app.control.ping(timeout=settings.check_timeout, connection=conn) or []
    except Exception as exc:
        return make("down", "worker_ping_failed", f"Ping failed: {_reason(exc)}")
    finally:
        app.close()
    if replies:
        return make("ok", "worker_ok", f"{len(replies)} worker(s) answered", count=len(replies))
    return make("down", "worker_no_answer", f"No worker answered within {settings.check_timeout:g} s")


def check_scheduler(settings: Settings, queue: Component | None = None) -> Component:
    """The scheduler (Celery beat) sends a heartbeat task; a worker runs it and stores the time."""
    make = _part("scheduler", "Scheduler", True)
    if queue is not None and queue.status != "ok":
        return make("unknown", "queue_down", QUEUE_DOWN)
    try:
        raw = redis_client(settings).get(settings.heartbeat_prefix + "scheduler")
    except Exception as exc:
        return make("unknown", "scheduler_unreadable", f"Cannot read heartbeat: {_reason(exc)}")
    if raw is None:
        return make("unknown", "scheduler_never", "No heartbeat received yet")
    age = int(time.time() - float(raw))
    if age <= settings.heartbeat_stale_after:
        return make("ok", "scheduler_ok", f"Last heartbeat {age} s ago", seconds=age)
    return make("down", "scheduler_stale", f"Last heartbeat {age} s ago (expected every {settings.heartbeat_interval} s)",
                seconds=age, interval=settings.heartbeat_interval)


def check_language_model(settings: Settings, queue: Component | None = None) -> Component:
    """Read the worker's latest report. The model runtime is probed by the worker, not by the api."""
    make = _part("language_model", "Local AI model", False)
    if queue is not None and queue.status != "ok":
        return make("unknown", "queue_down", QUEUE_DOWN)
    try:
        raw = redis_client(settings).get(settings.heartbeat_prefix + "language_model")
    except Exception as exc:
        return make("unknown", "llm_unreadable", f"Cannot read report: {_reason(exc)}")
    if raw is None:
        return make("unknown", "llm_never", "Not checked yet")
    report = json.loads(raw)
    age = int(time.time() - float(report["checked_at"]))
    if age > settings.llm_report_stale_after:
        return make("unknown", "llm_stale", f"Last report is {age} s old; result not current", seconds=age)
    code = report.get("code") or ("llm_ok" if report["status"] == "ok" else "llm_down")
    return make(report["status"], code, f"{report['detail']} (checked {age} s ago)")


def check_ai_queue(settings: Settings) -> Component:
    """F07: how many complaints the rules have read but the model has not yet (owner decision 12 Dec)."""
    from app import roles
    from app.db import connect

    make = _part("ai_queue", "Waiting for AI suggestions", False)
    try:
        with connect(settings, "thadam-health") as conn:
            n = roles.waiting(conn)
    except Exception as exc:
        return make("unknown", "aiq_unreadable", f"Cannot count: {_reason(exc)}")
    if n:
        return make("ok", "aiq_waiting", f"{n} complaint(s) waiting for the model", count=n)
    return make("ok", "aiq_ok", "No complaint is waiting for the model")


def check_storage(settings: Settings) -> Component:
    make = _part("file_storage", "Evidence file storage", True)
    root = settings.blob_root
    if not os.path.isdir(root):
        return make("down", "storage_missing", f"Folder {root} does not exist")
    if not os.access(root, os.W_OK):
        return make("down", "storage_readonly", f"Folder {root} is not writable")
    free_gb = shutil.disk_usage(root).free / 1024**3
    # Inside Docker Desktop this is the free space of Docker's virtual disk, which can be larger than the
    # real free space on the Windows drive that holds it. Say so instead of implying it is the drive.
    return make("ok", "storage_ok", f"Writable; {free_gb:.1f} GB free in Docker's virtual disk "
                                    "(real limit: free space on the host drive)")


def run_all(settings: Settings) -> list[Component]:
    # The job queue is contacted once; the three checks that read from it reuse that result,
    # so a stopped queue costs one failed connection, not four.
    queue = check_redis(settings)
    return [
        check_database(settings),
        queue,
        check_worker(settings, queue),
        check_scheduler(settings, queue),
        check_language_model(settings, queue),
        check_ai_queue(settings),
        check_storage(settings),
    ]
