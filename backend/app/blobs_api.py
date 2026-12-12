"""Reading stored files (F04): GET /api/v1/blobs/{sha256}. Analyst, Reviewer and Auditor only.

Every read attempt by a permitted role is written to the audit log *before* any byte is sent: found,
not found, missing on disk, or changed. The file is re-hashed before sending (a changed byte -> 500
`blob_integrity_failed`, nothing sent) and hashed again while sending; if it changed in between, the
connection is cut and a second event is logged.

Stored files are evidence from untrusted sources (captured scam pages, downloads). They are sent as
downloads with a sandbox policy; only raster images are shown inline (screenshots on review screens).
A captured HTML page is sent as application/octet-stream so a browser never runs it as part of THADAM.
"""

import logging

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import StreamingResponse

from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.blobstore import BlobCorrupt, BlobMissing, BlobStore
from app.config import Settings, get_settings
from app.db import connect, get_db

log = logging.getLogger("thadam.blobs")
router = APIRouter(prefix="/api/v1/blobs", tags=["files"])
readers = require_role("analyst", "reviewer", "auditor")

INLINE = {"image/png", "image/jpeg", "image/gif", "image/webp"}
SENT_AS = {"text/html": "application/octet-stream"}
EXTENSION = {
    "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp", "application/pdf": "pdf",
    "text/html": "html.bin", "text/plain": "txt", "application/json": "json", "application/gzip": "gz",
    "application/zip": "zip", "application/wacz": "wacz",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
}


def _log_read(conn: psycopg.Connection, user: CurrentUser, sha: str, result: str, **extra) -> None:
    record_event(conn, action="blob.read", entity_type="blob", entity_id=sha, actor_id=user.id,
                 payload={"result": result, **extra})
    conn.commit()


@router.get("/{sha256}")
def read_blob(
    sha256: str = Path(pattern=r"^[0-9a-f]{64}$"),
    user: CurrentUser = Depends(readers),
    conn: psycopg.Connection = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    row = conn.execute("SELECT size_bytes, mime FROM app.artifact_blob WHERE sha256 = %s",
                       (bytes.fromhex(sha256),)).fetchone()
    if row is None:
        _log_read(conn, user, sha256, "not_found")
        raise HTTPException(status_code=404, detail="not_found")
    size, mime = row
    store = BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)
    try:
        store.check(sha256)
    except BlobMissing:
        _log_read(conn, user, sha256, "missing")
        raise HTTPException(status_code=500, detail="blob_missing") from None
    except BlobCorrupt:
        _log_read(conn, user, sha256, "integrity_failed")
        raise HTTPException(status_code=500, detail="blob_integrity_failed") from None
    _log_read(conn, user, sha256, "ok", size=size)

    def body():
        try:
            yield from store.read_verified(sha256)
        except (BlobCorrupt, BlobMissing):
            # The request's own connection is already closed; log on a fresh one, then cut the response.
            with connect(settings, "thadam-api") as late:
                _log_read(late, user, sha256, "integrity_failed_while_sending")
            log.error("blob %s changed while being sent", sha256)
            raise

    disposition = "inline" if mime in INLINE else "attachment"
    return StreamingResponse(body(), media_type=SENT_AS.get(mime, mime), headers={
        "Content-Length": str(size),
        "Content-Disposition": f'{disposition}; filename="{sha256}.{EXTENSION.get(mime, "bin")}"',
        "Cache-Control": "no-store",
        "X-Thadam-Sha256": sha256,
    })
