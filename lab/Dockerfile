# Scam lab (F03): lab-infra (DNS, RDAP, WHOIS, lab CA) and lab-web (SYNTHETIC sites). Build context: repo root.
FROM python:3.12.16-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN groupadd --gid 10002 lab && useradd --uid 10002 --gid lab --no-create-home --shell /usr/sbin/nologin lab \
 && mkdir -p /ca /tls /out && chown lab:lab /ca /tls /out && chmod 700 /ca
WORKDIR /srv
COPY lab/requirements.txt .
RUN pip install -r requirements.txt
COPY lab/labkit ./labkit
USER lab
CMD ["python", "-m", "labkit.web"]
