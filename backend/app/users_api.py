"""Local account administration (F02). Admin role only. Accounts are disabled, never deleted.

A new account gets a generated temporary password, shown once in the answer to the Admin, and
must enrol TOTP at its first login. Changing a role, disabling an account or resetting its TOTP
ends that person's open sessions.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app import auth
from app.audit import record_event
from app.auth_api import CurrentUser, require_role, revoke_sessions
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1/users", tags=["users"])
admin_only = require_role("admin")
Role = Literal["analyst", "reviewer", "admin", "auditor"]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=200)
    role: Role


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: Role | None = None
    is_active: bool | None = None
    unlock: bool | None = None


class UserOut(BaseModel):
    id: UUID
    username: str
    display_name: str
    role: Role
    is_active: bool
    totp_enrolled: bool
    locked: bool
    locked_until: datetime | None
    is_synthetic: bool
    created_at: datetime


SELECT_USER = ("SELECT id, username::text, display_name, role::text, is_active, totp_enabled, "
               "coalesce(locked_until > now(), false), "
               "CASE WHEN locked_until > now() THEN locked_until END, is_synthetic, created_at FROM app.app_user")
FIELDS = ("id", "username", "display_name", "role", "is_active", "totp_enrolled", "locked", "locked_until",
          "is_synthetic", "created_at")


def _one(conn, user_id: UUID) -> UserOut:
    row = conn.execute(SELECT_USER + " WHERE id = %s", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    return UserOut(**dict(zip(FIELDS, row)))


@router.get("")
def list_users(response: Response, user: CurrentUser = Depends(admin_only),
               conn: psycopg.Connection = Depends(get_db)) -> list[UserOut]:
    rows = conn.execute(SELECT_USER + " ORDER BY username").fetchall()
    record_event(conn, action="users.list", entity_type="app_user", entity_id="all", actor_id=user.id,
                 payload={"count": len(rows)})
    conn.commit()
    response.headers["Cache-Control"] = "no-store"
    return [UserOut(**dict(zip(FIELDS, r))) for r in rows]


@router.post("", status_code=201)
def create(body: UserCreate, response: Response, user: CurrentUser = Depends(admin_only),
           conn: psycopg.Connection = Depends(get_db), settings: Settings = Depends(get_settings)) -> dict:
    password = auth.generate_password()
    try:
        new_id = auth.create_user(conn, settings, username=body.username, display_name=body.display_name,
                                  role=body.role, password=password, created_by=user.id)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="username_taken") from None
    record_event(conn, action="users.create", entity_type="app_user", entity_id=str(new_id), actor_id=user.id,
                 payload={"role": body.role})
    out = _one(conn, new_id)
    conn.commit()
    response.headers["Cache-Control"] = "no-store"
    return {**out.model_dump(mode="json"), "temporary_password": password}


@router.patch("/{user_id}")
def update(user_id: UUID, body: UserPatch, user: CurrentUser = Depends(admin_only),
           conn: psycopg.Connection = Depends(get_db)) -> UserOut:
    current = _one(conn, user_id)
    conn.execute("SELECT 1 FROM app.app_user WHERE id = %s FOR UPDATE", (user_id,))
    if user_id == user.id and (body.is_active is False or (body.role and body.role != "admin")):
        raise HTTPException(status_code=409, detail="cannot_lock_yourself_out")
    changed: list[str] = []
    if body.display_name is not None and body.display_name != current.display_name:
        conn.execute("UPDATE app.app_user SET display_name = %s WHERE id = %s", (body.display_name, user_id))
        changed.append("display_name")
    if body.role is not None and body.role != current.role:
        conn.execute("UPDATE app.app_user SET role = %s WHERE id = %s", (body.role, user_id))
        revoke_sessions(conn, user_id, "user_changed")
        changed.append("role")
    if body.is_active is not None and body.is_active != current.is_active:
        conn.execute("UPDATE app.app_user SET is_active = %s WHERE id = %s", (body.is_active, user_id))
        if not body.is_active:
            revoke_sessions(conn, user_id, "disabled")
        changed.append("is_active")
    if body.unlock:
        conn.execute("UPDATE app.app_user SET failed_logins = 0, locked_until = NULL WHERE id = %s", (user_id,))
        changed.append("unlock")
    record_event(conn, action="users.update", entity_type="app_user", entity_id=str(user_id), actor_id=user.id,
                 payload={"changed": changed, "role": body.role, "is_active": body.is_active})
    out = _one(conn, user_id)
    conn.commit()
    return out


@router.post("/{user_id}/reset-totp")
def reset_totp(user_id: UUID, user: CurrentUser = Depends(admin_only),
               conn: psycopg.Connection = Depends(get_db)) -> UserOut:
    _one(conn, user_id)
    conn.execute("UPDATE app.app_user SET totp_enabled = false, totp_secret_enc = NULL, totp_last_step = NULL "
                 "WHERE id = %s", (user_id,))
    ended = revoke_sessions(conn, user_id, "totp_reset")
    record_event(conn, action="users.reset_totp", entity_type="app_user", entity_id=str(user_id),
                 actor_id=user.id, payload={"sessions_ended": ended})
    out = _one(conn, user_id)
    conn.commit()
    return out
