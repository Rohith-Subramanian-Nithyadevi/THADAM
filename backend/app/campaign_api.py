"""Campaigns (F22). Read: Analyst, Reviewer, Auditor. Split, merge and status: Analyst or Reviewer, with a reason."""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app import campaign
from app.auth_api import CurrentUser, require_role
from app.db import get_db

router = APIRouter(prefix="/api/v1/campaigns", tags=["campaigns"])
readers = require_role("analyst", "reviewer", "auditor")
officers = require_role("analyst", "reviewer")


class _Reason(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=3, max_length=1000)


class SplitIn(_Reason):
    website_id: int


class MergeIn(_Reason):
    campaign_ids: list[int] = Field(min_length=2, max_length=2)


class StatusIn(_Reason):
    status: Literal["open", "actioned", "closed"]


def _run(conn: psycopg.Connection, action):
    try:
        out = action()
    except campaign.Refused as exc:
        conn.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.code) from None
    conn.commit()
    return out


@router.get("")
def list_campaigns(response: Response, user: CurrentUser = Depends(readers),
                   conn: psycopg.Connection = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"campaigns": campaign.summaries(conn)}


@router.get("/{campaign_id}")
def read_campaign(campaign_id: int, response: Response, user: CurrentUser = Depends(readers),
                  conn: psycopg.Connection = Depends(get_db)) -> dict:
    found = campaign.detail(conn, campaign_id)
    if found is None:
        raise HTTPException(status_code=404, detail="not_found")
    response.headers["Cache-Control"] = "no-store"
    return found


@router.post("/merge")
def merge(body: MergeIn, user: CurrentUser = Depends(officers), conn: psycopg.Connection = Depends(get_db)) -> dict:
    return {"campaign_id": _run(conn, lambda: campaign.merge(conn, *body.campaign_ids, user.id, body.reason))}


@router.post("/{campaign_id}/split", status_code=204)
def split(campaign_id: int, body: SplitIn, user: CurrentUser = Depends(officers),
          conn: psycopg.Connection = Depends(get_db)) -> None:
    _run(conn, lambda: campaign.split(conn, campaign_id, body.website_id, user.id, body.reason))


@router.post("/{campaign_id}/status", status_code=204)
def status(campaign_id: int, body: StatusIn, user: CurrentUser = Depends(officers),
           conn: psycopg.Connection = Depends(get_db)) -> None:
    _run(conn, lambda: campaign.set_status(conn, campaign_id, body.status, user.id, body.reason))
