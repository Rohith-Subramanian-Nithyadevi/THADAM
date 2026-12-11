"""Login (password, then TOTP), logout, who-am-I, and the permission checks every endpoint uses (F02).

Status codes: 401 = not logged in, wrong password or code, or session ended; 423 = account locked;
403 = logged in but the role may not do this.
Every login attempt, success or failure, is one audit event. The typed user name of an unknown
account is never logged (people sometimes type their password into the name box).
"""

from dataclasses import dataclass
from uuid import UUID

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app import auth
from app.audit import record_event
from app.config import Settings, get_settings
from app.db import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)


class TotpIn(BaseModel):
    code: str = Field(min_length=1, max_length=10)


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    username: str
    display_name: str
    role: str
    session_id: UUID

    def public(self) -> dict:
        return {"id": str(self.id), "username": self.username, "display_name": self.display_name, "role": self.role}


def set_transaction_user(conn: psycopg.Connection, user_id: UUID) -> None:
    """Tell the database who is acting, for this transaction only (SET LOCAL). Triggers that check
    people (maker-checker, F12) read it with current_setting('app.user_id')."""
    conn.execute("SELECT set_config('app.user_id', %s, true)", (str(user_id),))


def _set_cookie(response: Response, token: str) -> None:
    # No "Secure" flag: THADAM is served over plain HTTP on 127.0.0.1 only (see DECISIONS D20).
    response.set_cookie(auth.COOKIE_NAME, token, httponly=True, samesite="strict", path="/api")


def _client(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    return ip, (request.headers.get("user-agent") or "")[:500] or None


def _fail(conn, *, user_id: UUID | None, reason: str, status: int = 401, detail: str = "login_failed",
          failed_logins: int | None = None) -> HTTPException:
    payload = {"reason": reason}
    if failed_logins is not None:
        payload["failed_logins"] = failed_logins
    record_event(conn, action="auth.login_failed", entity_type="app_user",
                 entity_id=str(user_id) if user_id else "unknown", payload=payload)
    conn.commit()
    return HTTPException(status_code=status, detail=detail)


def _count_failure(conn, user_id: UUID, settings: Settings) -> tuple[int, bool]:
    return conn.execute(
        "UPDATE app.app_user SET failed_logins = failed_logins + 1, "
        "locked_until = CASE WHEN failed_logins + 1 >= %s THEN now() + make_interval(mins => %s) "
        "                    ELSE locked_until END "
        "WHERE id = %s RETURNING failed_logins, coalesce(locked_until > now(), false)",
        (settings.max_failed_logins, settings.lockout_minutes, user_id)).fetchone()


def _clear_expired_lock(conn, user_id: UUID) -> None:
    conn.execute("UPDATE app.app_user SET failed_logins = 0, locked_until = NULL "
                 "WHERE id = %s AND locked_until IS NOT NULL AND locked_until <= now()", (user_id,))


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, conn: psycopg.Connection = Depends(get_db),
          settings: Settings = Depends(get_settings)) -> dict:
    row = conn.execute(
        "SELECT id, password_hash, is_active, totp_enabled, totp_secret_enc FROM app.app_user "
        "WHERE username = %s FOR UPDATE", (body.username,)).fetchone()
    if row is None:
        auth.spend_equal_time(body.password)
        raise _fail(conn, user_id=None, reason="unknown_user")
    user_id, password_hash, is_active, totp_enabled, secret_enc = row

    _clear_expired_lock(conn, user_id)
    locked = conn.execute("SELECT coalesce(locked_until > now(), false) FROM app.app_user WHERE id = %s",
                          (user_id,)).fetchone()[0]
    if locked:
        raise _fail(conn, user_id=user_id, reason="locked", status=423, detail="account_locked")
    if not auth.verify_password(password_hash, body.password):
        failed, now_locked = _count_failure(conn, user_id, settings)
        raise _fail(conn, user_id=user_id, reason="wrong_password", failed_logins=failed,
                    status=423 if now_locked else 401, detail="account_locked" if now_locked else "login_failed")
    if not is_active:
        raise _fail(conn, user_id=user_id, reason="inactive")

    if auth.needs_rehash(password_hash):
        conn.execute("UPDATE app.app_user SET password_hash = %s WHERE id = %s",
                     (auth.hash_password(body.password), user_id))

    result: dict = {"next": "totp"}
    if not totp_enabled:
        # Enrolment: the same secret is shown again until the first code confirms it.
        if secret_enc is None:
            secret = auth.new_totp_secret()
            conn.execute("UPDATE app.app_user SET totp_secret_enc = %s WHERE id = %s",
                         (auth.encrypt_secret(settings, secret), user_id))
        else:
            secret = auth.decrypt_secret(settings, secret_enc)
        result = {"next": "totp_enrol", "otpauth_uri": auth.provisioning_uri(secret, body.username)}

    token, digest = auth.new_session_token()
    ip, agent = _client(request)
    conn.execute(
        "INSERT INTO app.session (user_id, token_sha256, expires_at, client_ip, user_agent) "
        "VALUES (%s, %s, now() + make_interval(mins => %s), %s, %s)",
        (user_id, digest, settings.login_pending_minutes, ip, agent))
    record_event(conn, action="auth.password_ok", entity_type="app_user", entity_id=str(user_id),
                 payload={"next": result["next"]})
    conn.commit()
    _set_cookie(response, token)
    return result


@router.post("/totp")
def totp(body: TotpIn, request: Request, response: Response, conn: psycopg.Connection = Depends(get_db),
         settings: Settings = Depends(get_settings)) -> dict:
    token = request.cookies.get(auth.COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="login_required")
    row = conn.execute(
        "SELECT s.id, u.id, u.totp_secret_enc, u.totp_enabled, u.totp_last_step, u.is_active, "
        "       coalesce(u.locked_until > now(), false) "
        "FROM app.session s JOIN app.app_user u ON u.id = s.user_id "
        "WHERE s.token_sha256 = %s AND s.revoked_at IS NULL AND NOT s.totp_passed AND s.expires_at > now() "
        "FOR UPDATE", (auth.token_hash(token),)).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="login_required")
    session_id, user_id, secret_enc, was_enrolled, last_step, is_active, locked = row
    if locked or not is_active:
        conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = 'locked' WHERE id = %s",
                     (session_id,))
        raise _fail(conn, user_id=user_id, reason="locked" if locked else "inactive",
                    status=423 if locked else 401, detail="account_locked" if locked else "login_failed")

    step = auth.matching_step(auth.decrypt_secret(settings, secret_enc), body.code)
    if step is None or (last_step is not None and step <= last_step):
        failed, now_locked = _count_failure(conn, user_id, settings)
        if now_locked:
            conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = 'locked' WHERE id = %s",
                         (session_id,))
        raise _fail(conn, user_id=user_id, reason="wrong_totp", failed_logins=failed,
                    status=423 if now_locked else 401, detail="account_locked" if now_locked else "login_failed")

    conn.execute("UPDATE app.app_user SET failed_logins = 0, locked_until = NULL, totp_last_step = %s, "
                 "totp_enabled = true WHERE id = %s", (step, user_id))
    # New token once the login is complete, so a token seen before the second factor is worthless.
    new_token, digest = auth.new_session_token()
    conn.execute(
        "UPDATE app.session SET token_sha256 = %s, totp_passed = true, last_seen_at = now(), "
        "expires_at = now() + make_interval(hours => %s) WHERE id = %s",
        (digest, settings.session_absolute_hours, session_id))
    if not was_enrolled:
        record_event(conn, action="auth.totp_enrolled", entity_type="app_user", entity_id=str(user_id),
                     actor_id=user_id)
    record_event(conn, action="auth.login", entity_type="session", entity_id=str(session_id), actor_id=user_id)
    me = conn.execute("SELECT id, username, display_name, role FROM app.app_user WHERE id = %s",
                      (user_id,)).fetchone()
    conn.commit()
    _set_cookie(response, new_token)
    return {"id": str(me[0]), "username": me[1], "display_name": me[2], "role": me[3]}


def current_user(request: Request, conn: psycopg.Connection = Depends(get_db),
                 settings: Settings = Depends(get_settings)) -> CurrentUser:
    """The logged-in person, or 401. Also sets app.user_id for the rest of the request's transaction."""
    token = request.cookies.get(auth.COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail="login_required")
    row = conn.execute(
        "SELECT s.id, s.totp_passed, s.expires_at > now(), "
        "       s.last_seen_at > now() - make_interval(mins => %s), "
        "       u.id, u.username, u.display_name, u.role, u.is_active "
        "FROM app.session s JOIN app.app_user u ON u.id = s.user_id "
        "WHERE s.token_sha256 = %s AND s.revoked_at IS NULL",
        (settings.session_idle_minutes, auth.token_hash(token))).fetchone()
    if row is None or not row[1] or not row[8]:
        raise HTTPException(status_code=401, detail="login_required")
    session_id, _, live, fresh, user_id, username, display_name, role, _ = row
    if not (live and fresh):
        conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = 'expired' WHERE id = %s",
                     (session_id,))
        conn.commit()
        raise HTTPException(status_code=401, detail="session_expired")
    conn.execute("UPDATE app.session SET last_seen_at = now() WHERE id = %s", (session_id,))
    conn.commit()
    set_transaction_user(conn, user_id)  # starts the request's own transaction
    return CurrentUser(user_id, username, display_name, role, session_id)


def require_role(*roles: str):
    unknown = set(roles) - set(auth.ROLES)
    if unknown:
        raise ValueError(f"unknown roles {unknown}")

    def check(request: Request, user: CurrentUser = Depends(current_user),
              conn: psycopg.Connection = Depends(get_db)) -> CurrentUser:
        if user.role not in roles:
            record_event(conn, action="access.denied", entity_type="endpoint",
                         entity_id=f"{request.method} {request.url.path}"[:200], actor_id=user.id,
                         payload={"role": user.role})
            conn.commit()
            raise HTTPException(status_code=403, detail="forbidden")
        return user

    return check


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, conn: psycopg.Connection = Depends(get_db)) -> Response:
    token = request.cookies.get(auth.COOKIE_NAME)
    if token:
        row = conn.execute(
            "UPDATE app.session SET revoked_at = now(), revoke_reason = 'logout' "
            "WHERE token_sha256 = %s AND revoked_at IS NULL RETURNING id, user_id",
            (auth.token_hash(token),)).fetchone()
        if row:
            record_event(conn, action="auth.logout", entity_type="session", entity_id=str(row[0]), actor_id=row[1])
        conn.commit()
    out = Response(status_code=204)
    out.delete_cookie(auth.COOKIE_NAME, path="/api", httponly=True, samesite="strict")
    return out


@router.get("/me")
def me(response: Response, user: CurrentUser = Depends(current_user)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return user.public()


def revoke_sessions(conn: psycopg.Connection, user_id: UUID, reason: str) -> int:
    return conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = %s "
                        "WHERE user_id = %s AND revoked_at IS NULL", (reason, user_id)).rowcount
