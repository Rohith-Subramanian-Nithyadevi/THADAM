"""Celery application: background worker and scheduler (beat).

F00 has one scheduled task, the heartbeat. It proves the scheduler and a worker are alive,
and checks whether the local language model runtime answers.
"""

import json
import time

import httpx
from celery import Celery

from app.config import get_settings
from app.health import redis_client

settings = get_settings()

celery_app = Celery("thadam", broker=settings.redis_url())
celery_app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,  # a task is re-delivered if the worker dies before finishing
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    # F07: model calls go to their own queue, served by the llm-worker one at a time (owner decision 12 Dec).
    task_routes={"thadam.label_batch": {"queue": "llm"}},
    beat_schedule={
        "heartbeat": {"task": "thadam.heartbeat", "schedule": float(settings.heartbeat_interval)},
        "reap-leases": {"task": "thadam.reap", "schedule": 60.0},
    },
)


def probe_language_model(base_url: str, timeout: float) -> dict:
    """Ask the OpenAI-compatible endpoint which models it serves."""
    try:
        resp = httpx.get(f"{base_url.rstrip('/')}/models", timeout=timeout)
        resp.raise_for_status()
        models = [m.get("id", "?") for m in resp.json().get("data", [])]
    except Exception as exc:
        return {"status": "down", "code": "llm_down",
                "detail": f"No model runtime answered at {base_url} ({exc.__class__.__name__})"}
    if not models:
        return {"status": "down", "code": "llm_no_models", "detail": f"Runtime at {base_url} answered but serves no model"}
    return {"status": "ok", "code": "llm_ok", "detail": f"{len(models)} model(s): {', '.join(models[:3])}"}


@celery_app.task(name="thadam.heartbeat")
def heartbeat() -> None:
    r = redis_client(settings)
    report = probe_language_model(settings.llm_base_url, timeout=3.0)
    report["checked_at"] = time.time()
    r.set(settings.heartbeat_prefix + "language_model", json.dumps(report))
    r.set(settings.heartbeat_prefix + "scheduler", str(time.time()))


@celery_app.task(name="thadam.ingest_batch")
def ingest_batch(batch_id: int, db_name: str) -> str:
    """F05: turn a queued batch's rows into complaints. Safe to run twice (lease + upserts)."""
    from app import intake

    if db_name != settings.postgres_db:
        return "wrong_database"  # a task for another database (for example a test's scratch database)
    return intake.process_batch(settings, int(batch_id), f"worker@{__import__('socket').gethostname()}")


@celery_app.task(name="thadam.extract_batch")
def extract_batch(batch_id: int, db_name: str) -> str:
    """F06: find indicators in a batch's saved complaints. Safe to run twice (lease + markers + upserts)."""
    from app import extract

    if db_name != settings.postgres_db:
        return "wrong_database"
    return extract.process_batch(settings, int(batch_id), f"worker@{__import__('socket').gethostname()}")


@celery_app.task(name="thadam.label_batch")
def label_batch(batch_id: int, db_name: str) -> str:
    """F07: ask the local model for roles, a slice of complaints at a time. Safe to run twice."""
    from app import roles

    if db_name != settings.postgres_db:
        return "wrong_database"
    return roles.process_batch(settings, int(batch_id), f"llm@{__import__('socket').gethostname()}")


@celery_app.task(name="thadam.reap")
def reap() -> list[int]:
    """F05-F07: re-queue ingest, extraction and labelling work whose lease expired; give up after max attempts."""
    from app import intake

    return intake.reap(settings)
