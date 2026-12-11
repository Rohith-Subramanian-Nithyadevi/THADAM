"""F02: login with password then TOTP, lockout, sessions, role checks, per-transaction user id."""

import uuid

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app import auth
from app.db import connect
from tools import scratch_db

pytestmark = pytest.mark.integration

from tests.authhelp import API, code, events, login, make_user


# ---------------------------------------------------------------- the happy path


def test_password_then_totp_gives_a_session(client, settings, clock, db):
    user = make_user(settings, "reviewer")
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200 and r.json() == {"next": "totp"}
    # Password alone is not enough.
    assert client.get(f"{API}/auth/me").status_code == 401
    r = client.post(f"{API}/auth/totp", json={"code": code(user, clock)})
    assert r.status_code == 200
    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200
    assert me.json() == {"id": str(user["id"]), "username": user["username"],
                         "display_name": "SYNTHETIC reviewer", "role": "reviewer"}
    assert [e[0] for e in events(db)] == ["auth.password_ok", "auth.login"]


def test_session_cookie_flags(client, settings, clock):
    user = make_user(settings)
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie


def test_session_token_is_replaced_after_totp(client, settings, clock):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    first = client.cookies.get(auth.COOKIE_NAME)
    client.post(f"{API}/auth/totp", json={"code": code(user, clock)})
    assert client.cookies.get(auth.COOKIE_NAME) != first


def test_secrets_are_not_stored_in_clear(client, settings, clock, db):
    user = make_user(settings)
    login(client, user, clock)
    token = client.cookies.get(auth.COOKIE_NAME)
    with scratch_db.connect("thadam_owner", db) as c:
        pw_hash, totp_enc = c.execute("SELECT password_hash, totp_secret_enc FROM app.app_user WHERE id = %s",
                                      (user["id"],)).fetchone()
        sessions = c.execute("SELECT token_sha256 FROM app.session").fetchall()
        dump = repr(c.execute("SELECT * FROM app.app_user").fetchall() + c.execute("SELECT * FROM app.session").fetchall())
    assert pw_hash.startswith("$argon2id$")
    assert user["secret"].encode() not in bytes(totp_enc)
    assert user["password"] not in dump and user["secret"] not in dump and token not in dump
    assert all(len(bytes(s[0])) == 32 for s in sessions)


def test_logout_ends_the_session(client, settings, clock, db):
    user = make_user(settings)
    login(client, user, clock)
    old = client.cookies.get(auth.COOKIE_NAME)
    assert client.post(f"{API}/auth/logout").status_code == 204
    client.cookies.set(auth.COOKIE_NAME, old, path="/api")  # someone kept a copy of the cookie
    assert client.get(f"{API}/auth/me").status_code == 401
    assert events(db)[-1][0] == "auth.logout"


# ---------------------------------------------------------------- refusals


def test_wrong_password_is_401_and_audited(client, settings, db):
    user = make_user(settings)
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": "wrong-password"})
    assert r.status_code == 401
    action, actor, entity, payload = events(db)[-1]
    assert (action, actor, entity) == ("auth.login_failed", "system", str(user["id"]))
    assert payload == {"reason": "wrong_password", "failed_logins": 1}


def test_unknown_user_looks_the_same_as_wrong_password(client, settings, db):
    user = make_user(settings)
    a = client.post(f"{API}/auth/login", json={"username": "nobody_here", "password": "x" * 12})
    b = client.post(f"{API}/auth/login", json={"username": user["username"], "password": "x" * 12})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    action, _, entity, payload = events(db)[0]
    # The typed user name is not written to the log (it could be a mistyped password).
    assert (action, entity, payload) == ("auth.login_failed", "unknown", {"reason": "unknown_user"})


def test_disabled_account_cannot_log_in(client, settings, db):
    user = make_user(settings, active=False)
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert r.status_code == 401
    assert events(db)[-1][3]["reason"] == "inactive"


def test_wrong_totp_is_401_and_audited(client, settings, clock, db):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    wrong = "000000" if code(user, clock) != "000000" else "111111"
    assert client.post(f"{API}/auth/totp", json={"code": wrong}).status_code == 401
    assert events(db)[-1][3] == {"reason": "wrong_totp", "failed_logins": 1}
    assert client.get(f"{API}/auth/me").status_code == 401


def test_totp_code_cannot_be_used_twice(client, settings, clock, make_app):
    user = make_user(settings)
    login(client, user, clock)
    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as other:
        other.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
        assert other.post(f"{API}/auth/totp", json={"code": code(user, clock)}).status_code == 401


def test_totp_from_the_next_or_previous_30_seconds_is_accepted(client, settings, clock):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert client.post(f"{API}/auth/totp", json={"code": code(user, clock, steps_ahead=1)}).status_code == 200


def test_totp_from_two_steps_away_is_refused(client, settings, clock):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert client.post(f"{API}/auth/totp", json={"code": code(user, clock, steps_ahead=3)}).status_code == 401


def test_lockout_after_five_failures(client, settings, db):
    user = make_user(settings)
    statuses = [client.post(f"{API}/auth/login", json={"username": user["username"], "password": "nope-nope"}).status_code
                for _ in range(5)]
    assert statuses == [401, 401, 401, 401, 423]
    # Even the right password is refused while locked.
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert r.status_code == 423
    assert events(db)[-1][3]["reason"] == "locked"
    # When the lock time has passed, the right password works again.
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.app_user SET locked_until = now() - interval '1 second' WHERE id = %s", (user["id"],))
    r = client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200


def test_wrong_totp_counts_towards_lockout(client, settings, clock):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    good = code(user, clock)
    wrong = "000000" if good != "000000" else "111111"
    statuses = [client.post(f"{API}/auth/totp", json={"code": wrong}).status_code for _ in range(5)]
    assert statuses[-1] == 423
    assert client.post(f"{API}/auth/totp", json={"code": good}).status_code == 401  # session was ended


def test_success_resets_the_failure_count(client, settings, clock, db):
    user = make_user(settings)
    for _ in range(3):
        client.post(f"{API}/auth/login", json={"username": user["username"], "password": "nope-nope"})
    login(client, user, clock)
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute("SELECT failed_logins FROM app.app_user WHERE id = %s", (user["id"],)).fetchone()[0] == 0


def test_idle_session_expires(client, settings, clock, db):
    user = make_user(settings)
    login(client, user, clock)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.session SET last_seen_at = now() - interval '31 minutes'")
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["detail"] == "session_expired"


def test_session_expires_after_twelve_hours_even_if_used(client, settings, clock, db):
    user = make_user(settings)
    login(client, user, clock)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.session SET expires_at = now() - interval '1 second'")
    assert client.get(f"{API}/auth/me").status_code == 401


def test_unfinished_login_expires_after_five_minutes(client, settings, clock, db):
    user = make_user(settings)
    client.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.session SET created_at = created_at - interval '6 minutes', "
                  "expires_at = now() - interval '1 minute'")
    assert client.post(f"{API}/auth/totp", json={"code": code(user, clock)}).status_code == 401


def test_no_cookie_is_401(client):
    assert client.get(f"{API}/auth/me").status_code == 401


def test_changes_need_the_thadam_header(make_app, settings):
    """A page on another site cannot add this header without the browser asking first (CSRF guard)."""
    user = make_user(settings)
    with TestClient(make_app()) as bare:
        r = bare.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
        assert r.status_code == 403
        assert bare.get(f"{API}/health").status_code in (200, 503)  # reading needs no header


# ---------------------------------------------------------------- roles and the per-transaction user id


def test_analyst_cannot_call_a_reviewer_endpoint(make_app, settings, clock):
    from app.auth_api import require_role

    app = make_app()

    @app.get(f"{API}/_test/reviewer-only")
    def reviewer_only(user=Depends(require_role("reviewer"))):
        return {"ok": True}

    app.router.routes.insert(0, app.router.routes.pop())  # ahead of the UI catch-all route

    with TestClient(app, headers={"X-Requested-With": "thadam"}) as c:
        login(c, make_user(settings, "analyst"), clock)
        assert c.get(f"{API}/_test/reviewer-only").status_code == 403
    with TestClient(app, headers={"X-Requested-With": "thadam"}) as c:
        login(c, make_user(settings, "reviewer"), clock)
        assert c.get(f"{API}/_test/reviewer-only").status_code == 200


def test_api_sets_app_user_id_for_the_transaction(make_app, settings, clock):
    from app.auth_api import current_user
    from app.db import get_db

    app = make_app()

    @app.get(f"{API}/_test/db-user")
    def db_user(user=Depends(current_user), conn=Depends(get_db)):
        return {"setting": conn.execute("SELECT current_setting('app.user_id', true)").fetchone()[0]}

    app.router.routes.insert(0, app.router.routes.pop())  # ahead of the UI catch-all route

    user = make_user(settings, "auditor")
    with TestClient(app, headers={"X-Requested-With": "thadam"}) as c:
        login(c, user, clock)
        assert c.get(f"{API}/_test/db-user").json() == {"setting": str(user["id"])}


def test_app_user_id_does_not_outlive_the_transaction(settings):
    from app.auth_api import set_transaction_user

    with connect(settings, "thadam-test") as conn:
        set_transaction_user(conn, uuid.uuid4())
        conn.commit()
        assert conn.execute("SELECT coalesce(current_setting('app.user_id', true), '')").fetchone()[0] == ""
