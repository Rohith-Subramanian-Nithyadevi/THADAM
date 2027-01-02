"""Frontend Stage 5 read routes (DECISIONS C57). All GET, all additive, Analyst / Reviewer / Auditor (Admin has no
access to case data, C19). `{id}` is any URL or domain indicator of the website, as in the existing website routes.

GET /websites                    B6: one row per website (registrable domain), filtered, sorted and paged on the server
GET /websites/{id}               the website's addresses, records with who acts next, campaign, watch state, history
GET /websites/{id}/links         B7: every active strong and weak link with an end on this website
GET /indicators                  B5: every extracted identifier with how many complaints named it
GET /indicators/{id}/sightings   B5: where each identifier was found (complaint, field, method, officer's mark)
"""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app import websites
from app.auth_api import CurrentUser, require_role
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["websites"])
readers = require_role("analyst", "reviewer", "auditor")

Status = Literal["blacklisted", "previously_actioned", "under_monitoring", "previously_reported",
                 "whitelisted_benign", "new"]
Blacklist = Literal["confirmed_blacklisted", "reported", "suspected", "not_found", "unknown"]
Visit = Literal["none", "waiting", "success", "page_unavailable", "login_required", "private_profile",
                "account_suspended", "access_denied", "captcha_bot_protection", "geo_blocked", "timeout",
                "domain_expired", "dns_resolution_failure", "blocked_by_safety_guard", "skipped_allow_listed",
                "not_attempted_offline", "error_other"]


def _like(text: str | None) -> str | None:
    text = (text or "").strip()
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" if text else None


def _refused(e: websites.Refused) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.code)


@router.get("/websites")
def list_websites(response: Response, find: str | None = Query(default=None, max_length=200),
                  level: Literal["critical", "high", "medium", "low", "not_scored"] | None = None,
                  status: Status | None = None, blacklist: Blacklist | None = None, visit: Visit | None = None,
                  review: Literal["to_decide", "to_approve", "done"] | None = None, watching: bool | None = None,
                  sort: Literal["risk", "complaints", "newest", "name"] = "risk",
                  offset: int = Query(default=0, ge=0, le=1_000_000), limit: int = Query(default=50, ge=1, le=200),
                  user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return websites.sites(conn, find=_like(find), level=level, status=status, blacklist=blacklist, visit=visit,
                          review=review, watching=watching, sort=sort, offset=offset, limit=limit)


@router.get("/websites/{indicator_id}")
def one_website(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        out = websites.overview(conn, indicator_id)
    except websites.Refused as e:
        raise _refused(e) from None
    response.headers["Cache-Control"] = "no-store"
    return out


@router.get("/websites/{indicator_id}/links")
def website_links(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                  conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        out = websites.links(conn, indicator_id)
    except websites.Refused as e:
        raise _refused(e) from None
    response.headers["Cache-Control"] = "no-store"
    return out


@router.get("/indicators")
def list_indicators(response: Response, type: str | None = Query(default=None, pattern=r"^[a-z_]{1,40}(,[a-z_]{1,40}){0,29}$"),
                    find: str | None = Query(default=None, max_length=200), repeated: bool = False,
                    sort: Literal["complaints", "newest", "value"] = "complaints",
                    offset: int = Query(default=0, ge=0, le=1_000_000), limit: int = Query(default=50, ge=1, le=200),
                    user: CurrentUser = Depends(readers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return websites.indicators(conn, types=type.split(",") if type else None, find=_like(find),
                               repeated=repeated, sort=sort, offset=offset, limit=limit)


@router.get("/indicators/{indicator_id}/sightings")
def indicator_sightings(indicator_id: int, response: Response, offset: int = Query(default=0, ge=0, le=1_000_000),
                        limit: int = Query(default=50, ge=1, le=200), user: CurrentUser = Depends(readers),
                        conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        out = websites.sightings(conn, indicator_id, offset, limit)
    except websites.Refused as e:
        raise _refused(e) from None
    response.headers["Cache-Control"] = "no-store"
    return out
