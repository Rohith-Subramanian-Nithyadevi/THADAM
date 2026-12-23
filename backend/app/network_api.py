"""The Lab / Offline / Online switch (DECISIONS C54, C64). Analyst, Reviewer and Admin; the Auditor only sees it."""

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
    mode: Literal["online", "offline", "lab"]


@router.post("/network-mode")
def set_mode(body: Switch, user: CurrentUser = Depends(switchers), conn: psycopg.Connection = Depends(get_db),
             settings: Settings = Depends(get_settings)) -> dict:
    mode = netmode.switch(conn, settings, body.mode, user.id)
    conn.commit()
    if not netmode.publish(settings, mode):
        raise HTTPException(status_code=503, detail="network_mode_not_applied")
    return {"network_mode": mode}
