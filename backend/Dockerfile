# One image for api, worker and beat. Build context: the repository root.
# Stages: frontend-test (typecheck + UI tests) -> frontend-build (only if tests pass) -> runtime -> test.

FROM node:22.24.0-bookworm-slim AS frontend-test
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
# --ignore-scripts: no package install script runs during the build.
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm run typecheck && npm test

FROM frontend-test AS frontend-build
RUN npm run build

FROM python:3.12.16-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data/blobs /outbox && chown app:app /data/blobs /outbox && chmod 2770 /outbox
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install -r requirements.txt
COPY backend/app ./app
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY --from=frontend-build /fe/dist ./static
USER app
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]

FROM runtime AS test
USER root
COPY backend/requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY backend/pyproject.toml .
COPY backend/tools ./tools
COPY backend/tests ./tests
USER app
CMD ["pytest", "-v"]
