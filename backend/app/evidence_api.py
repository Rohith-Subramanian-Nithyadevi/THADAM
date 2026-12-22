"""Evidence bundle API (F13, PS (n), ARCHITECTURE section 5, DECISIONS C31).

Make a bundle: Analyst and Reviewer. List, read, download and verify: also the Auditor. Admin has no access to
evidence (C19). Making, downloading and verifying are each written to the audit log.
"""

import tempfile

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app import evidence
from app.audit import record_event
from app.auth_api import CurrentUser, require_role
from app.blobstore import BlobCorrupt, BlobMissing
from app.bundlecheck import MAX_TOTAL
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["evidence bundles"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")
DAMAGED = "stored_evidence_damaged"


def _bundle(conn, bundle_id: int):
    b = evidence.row(conn, bundle_id)
    if b is None:
        raise HTTPException(status_code=404, detail="not_found")
    return b


def _summary(b) -> dict:
    return {"id": b[0], "record_id": b[1], "capture_id": b[2], "manifest_sha256": b[3], "has_wacz": b[4] is not None,
            "created_by": b[5], "created_at": b[6], "audit_seq": b[7]}


@router.post("/records/{record_id}/evidence-bundles", status_code=201)
def make_bundle(record_id: int, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db),
                settings: Settings = Depends(get_settings)) -> dict:
    try:
        bundle_id = evidence.create(conn, settings, record_id, user.id)
    except evidence.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    return _read(conn, settings, bundle_id)


@router.get("/records/{record_id}/evidence-bundles")
def list_bundles(record_id: int, response: Response, user: CurrentUser = Depends(readers),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    if conn.execute("SELECT 1 FROM app.record WHERE id = %s", (record_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="not_found")
    ids = conn.execute("SELECT id FROM app.evidence_bundle WHERE record_id = %s ORDER BY id DESC",
                       (record_id,)).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {"bundles": [_summary(evidence.row(conn, i)) for (i,) in ids]}


@router.get("/evidence-bundles")
def all_bundles(response: Response, find: str | None = Query(default=None, max_length=200),
                offset: int = Query(default=0, ge=0, le=1_000_000), limit: int = Query(default=50, ge=1, le=200),
                user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    """Frontend Stage 6 (B13): every sealed bundle, newest first, with the case it belongs to and the draft notice it
    was sealed for. Read only. `find` matches the acknowledgement number or the website address, as written."""
    from app.triage_api import _like

    args = {"find": _like(find), "offset": offset, "limit": limit}
    where = ("WHERE %(find)s::text IS NULL OR c.ncrp_ack_no ILIKE %(find)s OR i.value_norm ILIKE %(find)s")
    joins = ("FROM app.evidence_bundle b JOIN app.record r ON r.id = b.record_id "
             "JOIN app.complaint c ON c.id = r.complaint_id JOIN app.indicator i ON i.id = r.indicator_id ")
    total = conn.execute(f"SELECT count(*) {joins} {where}", args).fetchone()[0]
    rows = conn.execute(
        "SELECT b.id, b.record_id, c.ncrp_ack_no, i.value_norm, encode(b.manifest_sha256, 'hex'), "
        "b.wacz_sha256 IS NOT NULL, u.username, b.created_at, c.is_synthetic, n.id, n.ref_no "
        f"{joins} JOIN app.app_user u ON u.id = b.created_by "
        "LEFT JOIN LATERAL (SELECT x.id, x.ref_no FROM app.notice_item ni JOIN app.notice x ON x.id = ni.notice_id "
        "                   WHERE ni.bundle_id = b.id ORDER BY x.id LIMIT 1) n ON true "
        f"{where} ORDER BY b.id DESC LIMIT %(limit)s OFFSET %(offset)s", args).fetchall()
    response.headers["Cache-Control"] = "no-store"
    return {"total": total, "offset": offset, "limit": limit, "bundles": [
        {"id": r[0], "record_id": r[1], "ncrp_ack_no": r[2], "website": r[3], "manifest_sha256": r[4], "has_wacz": r[5],
         "created_by": r[6], "created_at": r[7], "synthetic": r[8],
         "notice": None if r[9] is None else {"id": r[9], "ref_no": r[10]}} for r in rows]}


def _read(conn, settings: Settings, bundle_id: int) -> dict:
    b = _bundle(conn, bundle_id)
    try:
        manifest = evidence.manifest_of(conn, settings, bundle_id)
    except (BlobMissing, BlobCorrupt):
        raise HTTPException(status_code=500, detail=DAMAGED) from None
    return {"bundle": _summary(b), "manifest": manifest}


@router.get("/evidence-bundles/{bundle_id}")
def read_bundle(bundle_id: int, response: Response, user: CurrentUser = Depends(readers),
                conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _read(conn, settings, bundle_id)


@router.get("/evidence-bundles/{bundle_id}/download")
def download(bundle_id: int, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
             settings: Settings = Depends(get_settings)) -> Response:
    _bundle(conn, bundle_id)
    try:
        data = evidence.zip_of(conn, settings, bundle_id)
    except (BlobMissing, BlobCorrupt):
        record_event(conn, action="evidence.download", entity_type="evidence_bundle", entity_id=bundle_id,
                     actor_id=user.id, payload={"result": "damaged"})
        conn.commit()
        raise HTTPException(status_code=500, detail=DAMAGED) from None
    record_event(conn, action="evidence.download", entity_type="evidence_bundle", entity_id=bundle_id, actor_id=user.id,
                 payload={"result": "ok", "size": len(data)})
    conn.commit()
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="thadam_evidence_{bundle_id}.zip"', "Cache-Control": "no-store"})


@router.post("/evidence-bundles/{bundle_id}/verify")
def verify(bundle_id: int, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
           settings: Settings = Depends(get_settings)) -> dict:
    _bundle(conn, bundle_id)
    r = evidence.verify_stored(conn, settings, bundle_id)
    record_event(conn, action="evidence.verified", entity_type="evidence_bundle", entity_id=bundle_id, actor_id=user.id,
                 payload={"valid": r["valid"], "files_checked": r["files_checked"],
                          "problems": [p["file"] for p in r["problems"]][:20]})
    conn.commit()
    return r


@router.get("/evidence-bundles/{bundle_id}/certificate.docx")
def certificate(bundle_id: int, user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db),
                settings: Settings = Depends(get_settings)) -> Response:
    """F25: a DRAFT Section 63(4)(c) certificate, Part A filled from the sealed bundle, Part B blank. Built on request,
    never stored; every download is audited with the file's SHA-256."""
    from app import certificate as cert

    _bundle(conn, bundle_id)
    try:
        body = cert.build_docx(cert.content(conn, settings, bundle_id))
    except (BlobMissing, BlobCorrupt):
        raise HTTPException(status_code=409, detail="stored_file_damaged") from None
    sha = cert.digest(body)
    record_event(conn, action="certificate.drafted", entity_type="evidence_bundle", entity_id=bundle_id,
                 actor_id=user.id, payload={"sha256": sha, "draft": True})
    conn.commit()
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="THADAM-certificate-DRAFT-bundle-{bundle_id}.docx"',
                             "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/evidence-bundles/verify-file")
async def verify_file(request: Request, user: CurrentUser = Depends(readers),
                      conn: psycopg.Connection = Depends(get_db)) -> dict:
    """The body is the bundle ZIP itself. It is checked and thrown away, never stored."""
    size = 0
    with tempfile.TemporaryFile() as f:
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_TOTAL:
                raise HTTPException(status_code=413, detail="file_too_large")
            f.write(chunk)
        if not size:
            raise HTTPException(status_code=422, detail="empty_file")
        f.seek(0)
        r = evidence.verify_upload(conn, f)
    record_event(conn, action="evidence.verified_file", entity_type="evidence_bundle",
                 entity_id=r["bundle_id"] or "unknown", actor_id=user.id,
                 payload={"valid": r["valid"], "files_checked": r["files_checked"], "size": size,
                          "manifest_sha256": r["manifest_sha256"],
                          "problems": [p["file"][:100] for p in r["problems"]][:20]})
    conn.commit()
    return r
