"""Login sessions, and the last TOTP time step used per account (stops a code being used twice).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12

Plain words (docs/DATABASE_DESIGN.md §4.1):
- app.session: one row per login. The cookie holds a random token; only its SHA-256 is stored.
  Sessions are ended (revoked_at), never deleted, so the audit log can always point at them.
- app.app_user.totp_last_step: the 30-second step of the last accepted TOTP code. A code from the
  same or an earlier step is refused, so a code seen over someone's shoulder cannot be reused.
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE app.app_user ADD COLUMN totp_last_step bigint;
ALTER TABLE app.app_user ADD CONSTRAINT totp_enabled_needs_secret
    CHECK (NOT totp_enabled OR totp_secret_enc IS NOT NULL);
COMMENT ON COLUMN app.app_user.totp_enabled IS
    'TOTP enrolment confirmed. Every role must use TOTP; until this is true the account can only finish enrolment.';

CREATE TABLE app.session (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       uuid NOT NULL REFERENCES app.app_user (id),
    token_sha256  bytea NOT NULL UNIQUE CHECK (octet_length(token_sha256) = 32),
    totp_passed   boolean NOT NULL DEFAULT false,
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    expires_at    timestamptz NOT NULL,
    revoked_at    timestamptz,
    revoke_reason text CHECK (revoke_reason IN ('logout', 'expired', 'locked', 'user_changed', 'totp_reset',
                                                'reseeded', 'disabled')),
    client_ip     text CHECK (length(client_ip) <= 64),
    user_agent    text CHECK (length(user_agent) <= 500),
    CONSTRAINT revoked_has_reason CHECK ((revoked_at IS NULL) = (revoke_reason IS NULL))
);
COMMENT ON TABLE app.session IS 'One login. The token itself is never stored. Ended, never deleted.';
CREATE INDEX session_user_open ON app.session (user_id) WHERE revoked_at IS NULL;
GRANT SELECT, INSERT, UPDATE ON app.session TO thadam_app;
"""

DOWNGRADE = """
DROP TABLE app.session;
ALTER TABLE app.app_user DROP CONSTRAINT totp_enabled_needs_secret;
ALTER TABLE app.app_user DROP COLUMN totp_last_step;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
