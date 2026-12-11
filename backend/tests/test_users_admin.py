"""F02: user administration (Admin only) and the SYNTHETIC demo accounts."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app import auth
from app.db import connect
from tests.authhelp import API, events, login, make_user
from tools import scratch_db

pytestmark = pytest.mark.integration


@pytest.fixture()
def admin_client(client, settings, clock):
    admin = make_user(settings, "admin")
    login(client, admin, clock)
    client.admin = admin
    return client


def test_only_admin_can_list_users(client, settings, clock):
    for role in ("analyst", "reviewer", "auditor"):
        client.cookies.clear()
        login(client, make_user(settings, role), clock)
        assert client.get(f"{API}/users").status_code == 403, role


def test_list_users_never_shows_secrets(admin_client):
    r = admin_client.get(f"{API}/users")
    assert r.status_code == 200
    row = r.json()[0]
    assert set(row) == {"id", "username", "display_name", "role", "is_active", "totp_enrolled", "locked",
                        "locked_until", "is_synthetic", "created_at"}


def test_admin_creates_a_user_who_must_enrol_totp(admin_client, make_app, clock, db):
    from fastapi.testclient import TestClient

    r = admin_client.post(f"{API}/users", json={"username": "new.analyst", "display_name": "New Analyst",
                                                "role": "analyst"})
    assert r.status_code == 201
    body = r.json()
    temp_password = body.pop("temporary_password")
    assert len(temp_password) >= 16 and body["role"] == "analyst" and body["totp_enrolled"] is False
    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as c:
        r = c.post(f"{API}/auth/login", json={"username": "new.analyst", "password": temp_password})
        assert r.status_code == 200 and r.json()["next"] == "totp_enrol"
        uri = r.json()["otpauth_uri"]
        assert uri.startswith("otpauth://totp/THADAM:new.analyst?")
        # Same answer if the login is repeated before the code is confirmed.
        again = c.post(f"{API}/auth/login", json={"username": "new.analyst", "password": temp_password})
        assert again.json()["otpauth_uri"] == uri
        import pyotp

        secret = pyotp.parse_uri(uri).secret
        assert c.post(f"{API}/auth/totp", json={"code": pyotp.TOTP(secret).at(clock())}).status_code == 200
        assert c.get(f"{API}/auth/me").json()["role"] == "analyst"
    assert ("users.create" in [e[0] for e in events(db, "users.")])
    assert "auth.totp_enrolled" in [e[0] for e in events(db)]


def test_duplicate_user_name_is_409(admin_client):
    payload = {"username": "Same.Name", "display_name": "A", "role": "auditor"}
    assert admin_client.post(f"{API}/users", json=payload).status_code == 201
    payload["username"] = "same.name"
    assert admin_client.post(f"{API}/users", json=payload).status_code == 409


@pytest.mark.parametrize("bad", [
    {"username": "ab", "display_name": "x", "role": "analyst"},
    {"username": "has space", "display_name": "x", "role": "analyst"},
    {"username": "ok.name", "display_name": "x", "role": "superuser"},
    {"username": "ok.name", "display_name": "", "role": "analyst"},
])
def test_bad_user_details_are_422(admin_client, bad):
    assert admin_client.post(f"{API}/users", json=bad).status_code == 422


def test_disabling_a_user_ends_their_sessions(admin_client, make_app, settings, clock, db):
    from fastapi.testclient import TestClient

    victim = make_user(settings, "reviewer")
    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as c:
        login(c, victim, clock)
        assert admin_client.patch(f"{API}/users/{victim['id']}", json={"is_active": False}).status_code == 200
        assert c.get(f"{API}/auth/me").status_code == 401
    assert events(db, "users.")[-1][0] == "users.update"


def test_role_change_ends_sessions(admin_client, make_app, settings, clock):
    from fastapi.testclient import TestClient

    user = make_user(settings, "analyst")
    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as c:
        login(c, user, clock)
        r = admin_client.patch(f"{API}/users/{user['id']}", json={"role": "reviewer"})
        assert r.status_code == 200 and r.json()["role"] == "reviewer"
        assert c.get(f"{API}/auth/me").status_code == 401


def test_admin_cannot_disable_or_demote_themself(admin_client):
    me = admin_client.admin["id"]
    assert admin_client.patch(f"{API}/users/{me}", json={"is_active": False}).status_code == 409
    assert admin_client.patch(f"{API}/users/{me}", json={"role": "analyst"}).status_code == 409


def test_unlock(admin_client, settings, db):
    user = make_user(settings)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.app_user SET failed_logins = 5, locked_until = now() + interval '10 minutes' "
                  "WHERE id = %s", (user["id"],))
    listed = {u["id"]: u for u in admin_client.get(f"{API}/users").json()}[str(user["id"])]
    assert listed["locked"] is True and listed["locked_until"] is not None  # the screen shows "Locked until HH:MM"
    r = admin_client.patch(f"{API}/users/{user['id']}", json={"unlock": True})
    assert r.status_code == 200 and r.json()["locked"] is False and r.json()["locked_until"] is None


def test_reset_totp_makes_the_user_enrol_again(admin_client, make_app, settings, clock, db):
    from fastapi.testclient import TestClient

    user = make_user(settings, "auditor")
    assert admin_client.post(f"{API}/users/{user['id']}/reset-totp").status_code == 200
    with TestClient(make_app(), headers={"X-Requested-With": "thadam"}) as c:
        r = c.post(f"{API}/auth/login", json={"username": user["username"], "password": user["password"]})
        assert r.json()["next"] == "totp_enrol"
    assert events(db, "users.")[-1][0] == "users.reset_totp"


def test_unknown_user_id_is_404(admin_client):
    assert admin_client.patch(f"{API}/users/00000000-0000-0000-0000-000000000000",
                              json={"is_active": False}).status_code == 404


def test_users_cannot_be_deleted(admin_client, settings):
    user = make_user(settings)
    assert admin_client.delete(f"{API}/users/{user['id']}").status_code == 405


# ---------------------------------------------------------------- SYNTHETIC demo accounts


def test_seed_creates_synthetic_accounts_with_two_reviewers(settings, db, clock):
    from app.seed_demo import seed

    with connect(settings, "thadam-test") as conn:
        accounts = seed(conn, settings)
        conn.commit()
    roles = sorted(a["role"] for a in accounts)
    assert roles == ["admin", "analyst", "analyst", "auditor", "reviewer", "reviewer"]
    with scratch_db.connect("thadam_owner", db) as c:
        rows = c.execute("SELECT username, is_synthetic, totp_enabled, display_name FROM app.app_user").fetchall()
    assert all(r[1] and r[2] and r[3].startswith("SYNTHETIC") for r in rows)
    assert events(db, "users.")[-1][0] == "users.seed_demo"


def test_seed_accounts_can_log_in(settings, client, clock):
    from app.seed_demo import seed

    with connect(settings, "thadam-test") as conn:
        accounts = seed(conn, settings)
        conn.commit()
    rev = next(a for a in accounts if a["role"] == "reviewer")
    import pyotp

    user = {"username": rev["username"], "password": rev["password"],
            "secret": pyotp.parse_uri(rev["otpauth_uri"]).secret}
    login(client, user, clock)
    assert client.get(f"{API}/auth/me").json()["role"] == "reviewer"


def test_reseeding_makes_new_passwords_and_ends_sessions(settings, client, clock):
    from app.seed_demo import seed

    with connect(settings, "thadam-test") as conn:
        first = {a["username"]: a for a in seed(conn, settings)}
        conn.commit()
    a = first["demo.analyst1"]
    import pyotp

    login(client, {"username": a["username"], "password": a["password"],
                   "secret": pyotp.parse_uri(a["otpauth_uri"]).secret}, clock)
    with connect(settings, "thadam-test") as conn:
        second = {a["username"]: a for a in seed(conn, settings)}
        conn.commit()
    assert all(first[u]["password"] != second[u]["password"] for u in first)
    assert client.get(f"{API}/auth/me").status_code == 401


def test_seed_refuses_to_touch_a_real_account_with_a_demo_name(settings):
    from app.seed_demo import seed

    with connect(settings, "thadam-test") as conn:
        auth.create_user(conn, settings, username="demo.admin", display_name="Real person", role="admin",
                         password=auth.generate_password(), totp_secret=None, is_synthetic=False)
        conn.commit()
        with pytest.raises(RuntimeError, match="not SYNTHETIC"):
            seed(conn, settings)


def test_demo_password_file_is_kept_out_of_git_and_images():
    repo = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
    assert "demo-accounts.txt" in (repo / ".gitignore").read_text(encoding="utf-8").split()
    assert "demo-accounts.txt" in (repo / ".dockerignore").read_text(encoding="utf-8").split()
    if (repo / ".git").exists() and shutil.which("git"):
        out = subprocess.run(["git", "-C", str(repo), "ls-files", "demo-accounts.txt"],
                             capture_output=True, text=True)
        assert out.stdout.strip() == ""
