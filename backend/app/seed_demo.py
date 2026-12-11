"""Create or refresh the SYNTHETIC demo accounts (F02).

Run inside the api container (scripts/seed-demo.ps1 does this and saves the output to
demo-accounts.txt, which is git-ignored and docker-ignored):

    python -m app.seed_demo

Every run makes new passwords and new TOTP secrets and ends the demo accounts' open sessions.
It refuses to change an account with a demo name that is not marked SYNTHETIC.
"""

import sys
from datetime import datetime, timezone

import psycopg

from app import auth
from app.audit import record_event
from app.config import Settings, get_settings
from app.db import connect

DEMO_ACCOUNTS = (
    ("demo.analyst1", "analyst", "SYNTHETIC Analyst One"),
    ("demo.analyst2", "analyst", "SYNTHETIC Analyst Two"),
    ("demo.reviewer1", "reviewer", "SYNTHETIC Reviewer One"),
    ("demo.reviewer2", "reviewer", "SYNTHETIC Reviewer Two"),
    ("demo.admin", "admin", "SYNTHETIC Admin"),
    ("demo.auditor", "auditor", "SYNTHETIC Auditor"),
)


def seed(conn: psycopg.Connection, settings: Settings) -> list[dict]:
    names = [a[0] for a in DEMO_ACCOUNTS]
    real = conn.execute("SELECT username::text FROM app.app_user WHERE username = ANY(%s) AND NOT is_synthetic",
                        (names,)).fetchall()
    if real:
        raise RuntimeError(f"account {real[0][0]} exists and is not SYNTHETIC; refusing to change it")
    out = []
    for username, role, display_name in DEMO_ACCOUNTS:
        password = auth.generate_password()
        secret = auth.new_totp_secret()
        user_id = conn.execute(
            "INSERT INTO app.app_user (username, display_name, role, password_hash, totp_secret_enc, totp_enabled, "
            "is_synthetic) VALUES (%s, %s, %s, %s, %s, true, true) "
            "ON CONFLICT (username) DO UPDATE SET display_name = EXCLUDED.display_name, role = EXCLUDED.role, "
            "password_hash = EXCLUDED.password_hash, totp_secret_enc = EXCLUDED.totp_secret_enc, "
            "totp_enabled = true, totp_last_step = NULL, failed_logins = 0, locked_until = NULL, is_active = true "
            "WHERE app.app_user.is_synthetic RETURNING id",
            (username, display_name, role, auth.hash_password(password), auth.encrypt_secret(settings, secret)),
        ).fetchone()[0]
        conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = 'reseeded' "
                     "WHERE user_id = %s AND revoked_at IS NULL", (user_id,))
        out.append({"username": username, "role": role, "display_name": display_name, "password": password,
                    "totp_secret": secret, "otpauth_uri": auth.provisioning_uri(secret, username)})
    record_event(conn, action="users.seed_demo", entity_type="app_user", entity_id="demo",
                 payload={"count": len(out), "usernames": names})
    return out


def main() -> int:
    settings = get_settings()
    with connect(settings, "thadam-seed") as conn:
        accounts = seed(conn, settings)
        conn.commit()
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"SYNTHETIC demo accounts for THADAM, made {when}.",
        "Keep this file private. It is git-ignored; never commit or share it.",
        "Running scripts\\seed-demo.ps1 again replaces every password and TOTP secret below.",
        "Add each TOTP link (or type the secret) into an authenticator app. Every account needs password + code.",
        "",
    ]
    for a in accounts:
        lines += [f"{a['username']}  ({a['role']}, {a['display_name']})",
                  f"  password:    {a['password']}",
                  f"  TOTP secret: {a['totp_secret']}",
                  f"  TOTP link:   {a['otpauth_uri']}", ""]
    sys.stdout.write("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
