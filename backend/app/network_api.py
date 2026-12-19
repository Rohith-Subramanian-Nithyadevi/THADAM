"""The Online / Offline switch of the System health screen (DECISIONS C54). Analyst, Reviewer and Admin; the Auditor only sees it."""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import netmode
from app.auth_api import CurrentUser, require_role
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1", tags=["network"])
switchers = require_role("analyst", "reviewer", "admin")


class Switch(BaseModel):
    mode: Literal["online", "offline"]


@router.post("/network-mode")
def set_mode(body: Switch, user: CurrentUser = Depends(switchers), conn: psycopg.Connection = Depends(get_db),
             settings: Settings = Depends(get_settings)) -> dict:
    if settings.network_mode != "online":
        raise HTTPException(status_code=409, detail="network_mode_fixed")
    mode = netmode.switch(conn, settings, body.mode, user.id)
    conn.commit()
    return {"network_mode": mode}
