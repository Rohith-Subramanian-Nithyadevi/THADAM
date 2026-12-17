"""Scores and rule configs API (F11, PS (j), ARCHITECTURE §5, DECISIONS C26).

Scores: read by Analyst, Reviewer, Auditor; asked for by Analyst and Reviewer (one per website per hour). Admin has
no access to case data (C19). Rule configs: listed and read by every role; drafted by Admin; activated by a Reviewer
who is not the author (maker-checker, also a CHECK in the database). The numbers come from the rule scorer only;
"Not enough data" is shown when no rule could be evaluated, never 0%.
"""

import json

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app import review, riskprofile, score, whatif
from app.audit import record_event
from app.blobstore import BlobStore
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["scores"])
readers = require_role("analyst", "reviewer", "auditor")
requesters = require_role("analyst", "reviewer")
everyone = require_role("analyst", "reviewer", "auditor", "admin")
authors = require_role("admin")
checkers = require_role("reviewer")


def _website(conn: psycopg.Connection, indicator_id: int) -> tuple[int, str, str]:
    row = conn.execute("SELECT id, type::text, value_norm FROM app.indicator WHERE id = %s", (indicator_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    if row[1] not in ("url", "domain"):
        raise HTTPException(status_code=422, detail="not_a_website")
    return row


@router.get("/websites/{indicator_id}/score")
def read_score(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
               conn: psycopg.Connection = Depends(get_db)) -> dict:
    ind, typ, value = _website(conn, indicator_id)
    response.headers["Cache-Control"] = "no-store"
    queued = conn.execute("SELECT EXISTS (SELECT 1 FROM app.score_job WHERE indicator_id = %s "
                          "AND state IN ('queued', 'leased'))", (ind,)).fetchone()[0]
    return {"website": {"id": ind, "type": typ, "value": value}, "score": score.latest(conn, ind), "queued": queued}


@router.get("/websites/{indicator_id}/risk-profile")
def read_risk_profile(indicator_id: int, response: Response, user: CurrentUser = Depends(readers),
                      conn: psycopg.Connection = Depends(get_db)) -> dict:
    """F19: the 37 PS (i) parameters in their four families, answered from the latest score."""
    ind, _, _ = _website(conn, indicator_id)
    response.headers["Cache-Control"] = "no-store"
    return riskprofile.view(conn, ind)


@router.post("/websites/{indicator_id}/score")
def request_score(indicator_id: int, response: Response, user: CurrentUser = Depends(requesters),
                  conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    ind, _, _ = _website(conn, indicator_id)
    job_id, created = score.request_score(conn, settings, ind, user.id)
    conn.commit()
    if created:
        score.dispatch(settings)
    response.status_code = 201 if created else 200
    state = conn.execute("SELECT state::text FROM app.score_job WHERE id = %s", (job_id,)).fetchone()[0]
    return {"job_id": job_id, "indicator_id": ind, "state": state}


def _config_row(r) -> dict:
    return {"id": r[0], "version": r[1], "state": r[2], "sha256": r[3], "note": r[4], "authored_by": r[5],
            "activated_by": r[6], "activated_at": r[7], "created_at": r[8]}


CONFIG_COLS = ("SELECT c.id, c.version, c.state::text, encode(c.sha256, 'hex'), c.note, a.username, b.username, "
               "c.activated_at, c.created_at FROM cfg.rule_config c LEFT JOIN app.app_user a ON a.id = c.authored_by "
               "LEFT JOIN app.app_user b ON b.id = c.activated_by")


@router.get("/rule-configs")
def list_configs(user: CurrentUser = Depends(everyone), conn: psycopg.Connection = Depends(get_db)) -> dict:
    return {"configs": [_config_row(r) for r in conn.execute(CONFIG_COLS + " ORDER BY c.version").fetchall()]}


@router.get("/rule-configs/{config_id}")
def read_config(config_id: int, user: CurrentUser = Depends(everyone),
                conn: psycopg.Connection = Depends(get_db)) -> dict:
    row = conn.execute(CONFIG_COLS + " WHERE c.id = %s", (config_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    body = conn.execute("SELECT body FROM cfg.rule_config WHERE id = %s", (config_id,)).fetchone()[0]
    return {**_config_row(row), "config": json.loads(body)}


class ConfigDraft(BaseModel):
    config: dict
    note: str


@router.post("/rule-configs", status_code=201)
def draft_config(draft: ConfigDraft, user: CurrentUser = Depends(authors),
                 conn: psycopg.Connection = Depends(get_db)) -> dict:
    try:
        cid, version = score.create_config(conn, draft.config, user.id, draft.note)
    except score.ConfigInvalid as exc:
        conn.rollback()
        raise HTTPException(status_code=422, detail={"errors": exc.errors[:100]}) from None
    except score.ConfigExists:
        conn.rollback()
        raise HTTPException(status_code=409, detail="same_rules_already_saved") from None
    conn.commit()
    return {"id": cid, "version": version, "state": "draft"}


@router.get("/rule-configs/{config_id}/back-test")
def back_test(config_id: int, user: CurrentUser = Depends(everyone), conn: psycopg.Connection = Depends(get_db),
              settings: Settings = Depends(get_settings)) -> dict:
    """F27: the rank and level of every scored website under the active configuration and under this one."""
    try:
        out = whatif.back_test(conn, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes), config_id, user.id)
    except LookupError as exc:
        conn.rollback()
        raise HTTPException(status_code=404, detail="not_found" if isinstance(exc.args[0], int) else "no_active_config") from None
    except OverflowError:
        conn.rollback()
        raise HTTPException(status_code=413, detail="too_many_websites") from None
    conn.commit()
    return out


@router.post("/rule-configs/{config_id}/activate")
def activate_config(config_id: int, user: CurrentUser = Depends(checkers), conn: psycopg.Connection = Depends(get_db),
                    settings: Settings = Depends(get_settings)) -> dict:
    try:
        queued = score.activate_config(conn, config_id, user.id)
    except LookupError:
        conn.rollback()
        raise HTTPException(status_code=404, detail="not_found") from None
    except score.ConfigState:
        conn.rollback()
        raise HTTPException(status_code=409, detail="not_a_draft") from None
    except score.MakerChecker:
        conn.rollback()
        raise HTTPException(status_code=403, detail="author_cannot_activate") from None
    except whatif.Unreachable as exc:
        conn.rollback()
        record_event(conn, action="rule_config.activation_refused", entity_type="rule_config", entity_id=config_id,
                     actor_id=user.id, payload={"reasons": exc.reasons})
        conn.commit()
        raise HTTPException(status_code=409, detail={"code": "action_unreachable", "reasons": exc.reasons}) from None
    except review.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    if queued:
        score.dispatch(settings)
    return {"id": config_id, "state": "active", "rescore_queued": queued}
