"""FastAPI application: the API under /api/v1 and the built UI (one folder of static files)."""

import mimetypes
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app import __version__
from app import (netmode, network_api, complaint_api, websites_api, dashboard_api, auth_api, blobs_api, campaign_api, capture_api, monitor_api, investigator_api, audit_api, classify_api, enrich_api, evidence_api, indicators_api, intake_api, intel_api, notice_api, output_api, report_api, payreport_api, pii,
                 review_api, score_api, triage_api, users_api)
from app.config import Settings, get_settings
from app.health import overall_status, run_all

# Strict browser rules: only files from THADAM itself, no inline or injected script, no framing.
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; "
        "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}

# Stored evidence files (F04) are untrusted: no script, no plugins, no same-origin rights, even if opened.
BLOB_CSP = "sandbox; default-src 'none'; img-src 'self'; style-src 'none'; frame-ancestors 'none'"

# Requests that change something must carry this header. A page on another site cannot add a custom
# header without the browser first asking THADAM (CORS), and THADAM never says yes (DECISIONS D20).
CHANGE_HEADER = ("X-Requested-With", "thadam")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def accepts_gzip(header: str | None) -> bool:
    """True when the browser's Accept-Encoding allows gzip (q > 0). "gzip;q=0" says no; "*" counts unless gzip is named."""
    named = wildcard = None
    for part in (header or "").split(","):
        token, _, params = part.strip().partition(";")
        q = 1.0
        for p in params.split(";"):
            k, _, v = p.strip().partition("=")
            if k.strip().lower() == "q":
                try:
                    q = float(v)
                except ValueError:
                    q = 0.0
        token = token.strip().lower()
        if token in ("gzip", "x-gzip"):
            named = q > 0
        elif token == "*":
            wildcard = q > 0
    return named if named is not None else bool(wildcard)


def create_app(static_dir: str | None) -> FastAPI:
    app = FastAPI(title="THADAM", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            same_origin = origin is None or origin == f"{request.url.scheme}://{request.headers.get('host')}"
            if request.headers.get(CHANGE_HEADER[0]) != CHANGE_HEADER[1] or not same_origin:
                response = JSONResponse({"detail": "request_not_allowed"}, status_code=403)
                response.headers.update(SECURITY_HEADERS)
                return response
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/v1/blobs/"):
            response.headers["Content-Security-Policy"] = BLOB_CSP
        return response

    app.include_router(auth_api.router)
    app.include_router(users_api.router)
    app.include_router(blobs_api.router)
    app.include_router(intake_api.router)
    app.include_router(indicators_api.router)
    app.include_router(capture_api.router)
    app.include_router(enrich_api.router)
    app.include_router(score_api.router)
    app.include_router(review_api.router)
    app.include_router(classify_api.router)
    app.include_router(evidence_api.router)
    app.include_router(notice_api.router)
    app.include_router(intel_api.router)
    app.include_router(payreport_api.router)
    app.include_router(output_api.router)
    app.include_router(report_api.router)
    app.include_router(triage_api.router)
    app.include_router(campaign_api.router)
    app.include_router(monitor_api.router)
    app.include_router(investigator_api.router)
    app.include_router(audit_api.router)
    app.include_router(network_api.router)
    app.include_router(complaint_api.router)
    app.include_router(websites_api.router)
    app.include_router(dashboard_api.router)

    @app.get("/api/v1/health")
    def health(response: Response, settings: Settings = Depends(get_settings)) -> dict:
        components = run_all(settings)
        status = overall_status(components)
        response.status_code = 200 if status == "ok" else 503
        response.headers["Cache-Control"] = "no-store"
        return {
            "status": status,
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "version": __version__,
            "network_mode": netmode.current_mode(settings),  # as it counts now; null = could not be read
            "network_setting": settings.network_mode,        # the starting mode from .env
            "components": [c.model_dump() for c in components],
        }

    root = Path(static_dir).resolve() if static_dir else None

    @app.get("/{path:path}", include_in_schema=False)
    def ui(path: str, request: Request):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        if root is None or not (root / "index.html").is_file():
            return HTMLResponse("THADAM: the screen is not built. Run scripts\\start.ps1 again.", status_code=503)
        if path:
            candidate = (root / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                if candidate.parent.name != "assets":
                    return FileResponse(candidate, headers={"Cache-Control": "no-cache"})
                # Frontend Stage 8: the build writes a gzip copy next to each script and style file in assets/
                # (Dockerfile, frontend-build). It is sent only for assets/, only when the browser asks for gzip.
                # API answers are never compressed (no secrets next to attacker-chosen text in one compressed body).
                headers = {"Cache-Control": "public, max-age=31536000, immutable", "Vary": "Accept-Encoding"}
                packed = candidate.with_name(candidate.name + ".gz")
                if accepts_gzip(request.headers.get("accept-encoding")) and packed.is_file():
                    kind = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
                    return FileResponse(packed, media_type=kind, headers={**headers, "Content-Encoding": "gzip"})
                return FileResponse(candidate, headers=headers)
        # Any other path is a screen inside the UI; the UI decides what to show.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-store"})

    return app


pii.check_text_key(get_settings())  # refuse to start with a text key that does not match the app key (F06)
app = create_app(get_settings().static_dir)
