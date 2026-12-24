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
    # F14: notices are written by the doc-worker, the only container with LibreOffice.
    task_routes={"thadam.label_batch": {"queue": "llm"}, "thadam.classify_tick": {"queue": "llm"}, "thadam.investigate_tick": {"queue": "llm"},
                 "thadam.reading_tick": {"queue": "llm"}, "thadam.notice_tick": {"queue": "docs"},
                 "thadam.report_render": {"queue": "docs"},  # F30: only LibreOffice's part; the data is collected by the worker
                 "thadam.payment_tick": {"queue": "docs"}, "thadam.content_tick": {"queue": "docs"}},
    beat_schedule={
        "heartbeat": {"task": "thadam.heartbeat", "schedule": float(settings.heartbeat_interval)},
        "reap-leases": {"task": "thadam.reap", "schedule": 60.0},
        # F09: collect capture results, re-send overdue visits, send queued ones (rate-limited).
        "capture-tick": {"task": "thadam.capture_tick", "schedule": 5.0, "args": [settings.postgres_db]},
        # F10: domain lookups (DNS, RDAP/WHOIS, IP RDAP), gated by NETWORK_MODE and the *_ONLINE switches.
        "enrich-tick": {"task": "thadam.enrich_tick", "schedule": 10.0, "args": [settings.postgres_db]},
        # F16: refresh the local blacklist copies that are due, then check domains against them.
        "intel-tick": {"task": "thadam.intel_tick", "schedule": 30.0, "args": [settings.postgres_db]},
        # F17: payment analysis of finished visits (doc-worker: Tesseract is there, no internet).
        "payment-tick": {"task": "thadam.payment_tick", "schedule": 10.0, "args": [settings.postgres_db]},
        # F19: what the visited pages say and ask for (doc-worker, no internet).
        "content-tick": {"task": "thadam.content_tick", "schedule": 10.0, "args": [settings.postgres_db]},
        "score-tick": {"task": "thadam.score_tick", "schedule": 10.0, "args": [settings.postgres_db]},
        # F20: AI suggestions for records that need one (llm-worker). A tick nobody took in time is dropped.
        "classify-tick": {"task": "thadam.classify_tick", "schedule": 30.0, "args": [settings.postgres_db],
                          "options": {"expires": 25}},
        # Stage 4 (C56): a complaint reading an officer asked for; the button also sends the task at once.
        "reading-tick": {"task": "thadam.reading_tick", "schedule": 60.0, "args": [settings.postgres_db],
                         "options": {"expires": 55}},
        "investigate-tick": {"task": "thadam.investigate_tick", "schedule": 30.0, "args": [settings.postgres_db]},
        "monitor-tick": {"task": "thadam.monitor_tick", "schedule": 30.0, "args": [settings.postgres_db]},
        "campaign-tick": {"task": "thadam.campaign_tick", "schedule": 60.0, "args": [settings.postgres_db]},
        # F30: complaint reports; the button also sends the task at once. This one picks up lost work.
        "report-tick": {"task": "thadam.report_tick", "schedule": 10.0, "args": [settings.postgres_db]},
        "notice-tick": {"task": "thadam.notice_tick", "schedule": 15.0, "args": [settings.postgres_db]},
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


@celery_app.task(name="thadam.correlate_batch")
def correlate_batch(batch_id: int, db_name: str) -> str:
    """F08: domain parts, Previously Reported, allow-list and look-alikes for a batch. Safe to run twice."""
    from app import correlate

    if db_name != settings.postgres_db:
        return "wrong_database"
    return correlate.process_batch(settings, int(batch_id), f"worker@{__import__('socket').gethostname()}")


@celery_app.task(name="thadam.capture_tick")
def capture_tick(db_name: str) -> dict | str:
    """F09: collect results from the capture service, re-send overdue visits, send queued ones. One tick at a time."""
    from app import capture
    from app.blobstore import BlobStore

    if db_name != settings.postgres_db:
        return "wrong_database"
    if settings.capture_bus_worker_password is None:
        return "no_capture_bus"
    return capture.tick(settings, capture.RedisBus(settings),
                        BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))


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


@celery_app.task(name="thadam.enrich_tick")
def enrich_tick(db_name: str) -> dict | str:
    """F10: look up queued domains (DNS, RDAP/WHOIS, IP RDAP) through the egress-proxy. One tick at a time."""
    from app import enrich
    from app.blobstore import BlobStore

    if db_name != settings.postgres_db:
        return "wrong_database"
    return enrich.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes),
                       lambda job_id: enrich.Lookups(settings, job_id))


@celery_app.task(name="thadam.score_tick")
def score_tick(db_name: str) -> dict | str:
    """F11: score queued websites with the active rule config (no model involved). One tick at a time."""
    from app import score
    from app.blobstore import BlobStore

    if db_name != settings.postgres_db:
        return "wrong_database"
    return score.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))


@celery_app.task(name="thadam.report_tick")
def report_tick(db_name: str) -> dict | str:
    """F30 (worker, has the complaint-text key): collect the data of requested complaint reports."""
    from app import report

    if db_name != settings.postgres_db:
        return "wrong_database"
    return report.tick(settings)


@celery_app.task(name="thadam.report_render")
def report_render(db_name: str, report_id: int, key: str) -> str:
    """F30 (doc-worker only): lay out one report as DOCX and PDF. `key` opens this one report's data and nothing else."""
    from app import report

    if db_name != settings.postgres_db:
        return "wrong_database"
    return report.render(settings, report_id, key)


@celery_app.task(name="thadam.notice_tick")
def notice_tick(db_name: str) -> dict | str:
    """F14 (doc-worker only): write the DOCX and PDF of drafted notices."""
    from app import notice

    if db_name != settings.postgres_db:
        return "wrong_database"
    return notice.tick(settings)


@celery_app.task(name="thadam.intel_tick")
def intel_tick(db_name: str) -> dict | str:
    """F16: refresh local blacklist copies and check domains against them. One tick at a time."""
    from app import intel
    from app.blobstore import BlobStore

    if db_name != settings.postgres_db:
        return "wrong_database"
    return intel.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes))


@celery_app.task(name="thadam.payment_tick")
def payment_tick(db_name: str) -> dict | str:
    """F17 (doc-worker only): passive payment analysis of finished website visits."""
    from app import payflow

    if db_name != settings.postgres_db:
        return "wrong_database"
    return payflow.tick(settings)


@celery_app.task(name="thadam.content_tick")
def content_tick(db_name: str) -> dict | str:
    """F19 (doc-worker only): what the pages of finished website visits say and ask for."""
    from app import contentflow

    if db_name != settings.postgres_db:
        return "wrong_database"
    return contentflow.tick(settings)


@celery_app.task(name="thadam.classify_tick")
def classify_tick(db_name: str) -> dict | str:
    """F20 (llm-worker only): ask the local model for website type suggestions."""
    from app import classifyflow

    if db_name != settings.postgres_db:
        return "wrong_database"
    return classifyflow.tick(settings)


@celery_app.task(name="thadam.reading_tick")
def reading_tick(db_name: str) -> dict | str:
    """Stage 4 B11 (llm-worker only): read the complaints officers asked about."""
    from app import reading

    if db_name != settings.postgres_db:
        return "wrong_database"
    return reading.tick(settings)


@celery_app.task(name="thadam.campaign_tick")
def campaign_tick(db_name: str) -> dict | str:
    """F22: find the links between websites again and regroup the campaigns."""
    from app import campaign

    if db_name != settings.postgres_db:
        return "wrong_database"
    return campaign.tick(settings)


@celery_app.task(name="thadam.monitor_tick")
def monitor_tick(db_name: str) -> dict | str:
    """F23: start due monitoring runs and finish those whose answers are in."""
    from app import monitor

    if db_name != settings.postgres_db:
        return "wrong_database"
    return monitor.tick(settings)


@celery_app.task(name="thadam.investigate_tick")
def investigate_tick(db_name: str) -> dict | str:
    """F28: run one queued investigation (llm queue, one at a time)."""
    from app import investigator

    if db_name != settings.postgres_db:
        return "wrong_database"
    return investigator.tick(settings)
