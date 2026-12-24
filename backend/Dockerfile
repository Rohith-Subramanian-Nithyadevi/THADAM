# One image for api, worker and beat. Build context: the repository root.
# Stages: frontend-test (typecheck + UI tests) -> frontend-build (only if tests pass) -> runtime (api, worker, beat)
#         docs-os (LibreOffice + Noto fonts) + runtime's files -> docs (doc-worker, F14) -> test.

FROM node:22.24.0-bookworm-slim AS frontend-test
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
# --ignore-scripts: no package install script runs during the build.
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm run typecheck && npm test

FROM frontend-test AS frontend-build
# Frontend Stage 8: a gzip copy next to each script and style file (fonts are already compressed). -n: no name or time
# inside, so the same build gives the same bytes. The api sends the copy only to browsers that ask for gzip.
RUN npm run build \
 && find dist/assets -type f \( -name '*.js' -o -name '*.css' -o -name '*.svg' \) -exec gzip -k -9 -n {} +

FROM python:3.12.16-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data/blobs /outbox /netmode && chown app:app /data/blobs /outbox /netmode && chmod 2770 /outbox
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
# F30: the Wing's logo for complaint reports, if the owner has put it there (the folder always holds a README).
COPY assets/branding ./branding
COPY --from=frontend-build /fe/dist ./static
USER app
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]

# F17: Tesseract (English, Tamil) reads payment details shown only as a picture.
# F14: LibreOffice turns the notice DOCX into the PDF. Only the doc-worker (no internet, no text key) has it.
# Its own stage, so a code change does not download it again (131 MB, Debian bookworm, MEASURED 15 Dec).
FROM python:3.12.16-slim-bookworm AS docs-os
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-writer-nogui fonts-noto-core \
      tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data/blobs /outbox && chown app:app /data/blobs /outbox && chmod 2770 /outbox

FROM docs-os AS docs
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv
COPY --from=runtime /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=runtime /usr/local/bin /usr/local/bin
COPY --from=runtime /srv /srv
USER app
CMD ["celery", "-A", "app.worker", "worker", "-Q", "docs", "--loglevel=INFO", "--concurrency=1"]

FROM docs AS test
USER root
# F30: pdffonts and pdftoppm check the finished PDFs. In the test image only (owner decision 24 Dec).
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils && rm -rf /var/lib/apt/lists/*
COPY backend/requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY backend/pyproject.toml .
COPY backend/tools ./tools
COPY backend/tests ./tests
USER app
CMD ["pytest", "-v"]
