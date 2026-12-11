"""Shared helpers for the F02 tests."""

import uuid

import pyotp

from app import auth
from app.db import connect
from tools import scratch_db

API = "/api/v1"


def make_user(settings, role="analyst", enrolled=True, active=True):
    username = f"{role}_{uuid.uuid4().hex[:6]}"
    password = auth.generate_password()
    secret = pyotp.random_base32() if enrolled else None
    with connect(settings, "thadam-test") as conn:
        uid = auth.create_user(conn, settings, username=username, display_name=f"SYNTHETIC {role}",
                               role=role, password=password, totp_secret=secret, is_synthetic=True)
        if not active:
            conn.execute("UPDATE app.app_user SET is_active = false WHERE id = %s", (uid,))
        conn.commit()
    return {"id": uid, "username": username, "password": password, "secret": secret}


def code(user, clock, steps_ahead=0):
    return pyotp.TOTP(user["secret"]).at(clock() + 30 * steps_ahead)


def login(client, user, clock):
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/auth/totp", json={"code": code(user, clock)})
    assert r.status_code == 200, r.text
    return r


def events(db, action_prefix="auth."):
    with scratch_db.connect("thadam_owner", db) as c:
        return c.execute("SELECT action, actor_kind, entity_id, payload FROM audit.event "
                         "WHERE action LIKE %s ORDER BY seq", (action_prefix + "%",)).fetchall()
