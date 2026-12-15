# capture service (F09, DECISIONS C9, C10): Playwright Chromium; no database, no internet route except egress-proxy.
# Base: Microsoft's official Playwright image (Apache-2.0), pinned; owner approved the download 13 Dec 2026.
FROM mcr.microsoft.com/playwright/python:v1.66.0-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
COPY capture/requirements.txt /tmp/requirements.txt
RUN pip install --break-system-packages -r /tmp/requirements.txt && rm /tmp/requirements.txt
# Own user; group 10001 is the backend's "app" group, so the worker can read and remove what is written to /outbox.
RUN groupadd --gid 10001 app && useradd --uid 10002 --gid app --create-home --shell /usr/sbin/nologin capture \
 && mkdir -p /outbox && chown capture:app /outbox && chmod 2770 /outbox
WORKDIR /srv
COPY capture/capture_svc ./capture_svc
USER capture
CMD ["python3", "-m", "capture_svc.main"]
