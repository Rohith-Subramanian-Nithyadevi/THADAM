"""capture service main loop (F09, DECISIONS C9): take a job from the capture-bus, visit, put the token back.

This container has no database access, no internet route except the egress-proxy, and one secret: its own
capture-bus password, which only allows taking jobs and returning results (Redis ACL).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time

import redis
from playwright.sync_api import sync_playwright

from capture_svc.visit import visit

log = logging.getLogger("capture")
JOBS_KEY = "capture:jobs"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
DB_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
OUTBOX = os.environ.get("OUTBOX", "/outbox")


def valid_job(raw: str) -> dict | None:
    try:
        job = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(job, dict) or job.get("schema") != "thadam.capture-job.v1":
        return None
    url = job.get("url")
    if not isinstance(url, str) or not url.lower().startswith(("http://", "https://")):
        return None
    if not TOKEN_RE.match(str(job.get("token"))) or not DB_RE.match(str(job.get("db"))):
        return None
    if not isinstance(job.get("persona"), dict) or len(url) > 4000:
        return None
    return job


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    os.umask(0o007)
    bus = redis.Redis(host=os.environ.get("CAPTURE_BUS_HOST", "capture-bus"), port=6379, username="capture",
                      password=os.environ["CAPTURE_BUS_PASSWORD"], decode_responses=True, socket_timeout=40)
    sandbox = os.environ.get("CHROMIUM_SANDBOX", "1") == "1"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, chromium_sandbox=sandbox,
            proxy={"server": f"http://{os.environ.get('PROXY_HOST', 'egress-proxy')}:{os.environ.get('PROXY_PORT', '3128')}"},
            args=["--disable-dev-shm-usage", "--no-first-run", "--disable-background-networking",
                  "--disable-component-update", "--disable-sync", "--metrics-recording-only",
                  "--disable-domain-reliability", "--disable-client-side-phishing-detection"])
        log.info("capture ready: chromium %s, sandbox %s", browser.version, "on" if sandbox else "OFF")
        while True:
            try:
                item = bus.blpop([JOBS_KEY], timeout=30)
            except redis.RedisError as exc:
                log.warning("capture-bus: %s", exc.__class__.__name__)
                time.sleep(3)
                continue
            if not item:
                continue
            job = valid_job(item[1])
            if job is None:
                log.warning("refused a malformed job")
                continue
            if os.path.exists(os.path.join(OUTBOX, job["token"])):
                log.warning("job %s already visited; skipped", job["token"])
                continue
            t0 = time.monotonic()
            try:
                result = visit(pw, browser, job, OUTBOX)
                log.info("job %s: status=%s error=%s files=%d in %.1fs", job["token"], result["http_status"],
                         (result["nav_error"] or "-")[:60], len(result["files"]), time.monotonic() - t0)
            except Exception as exc:  # the worker records "no result" after its wait; the browser keeps running
                log.warning("job %s failed: %s", job["token"], exc.__class__.__name__)
                continue
            try:
                bus.rpush(f"capture:results:{job['db']}", job["token"])
            except redis.RedisError as exc:
                log.warning("could not return job %s (%s)", job["token"], exc.__class__.__name__)


if __name__ == "__main__":
    main()
