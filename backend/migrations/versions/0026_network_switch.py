"""The Online / Offline switch on the System health screen (DECISIONS C54).

Every press is a new row; the newest row counts and no row means Online. The switch can only pause what NETWORK_MODE=online in
.env already allows: it never turns the internet on by itself.

Revision ID: 0026
Revises: 0025
"""

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE app.network_switch (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mode        text NOT NULL CHECK (mode IN ('online', 'offline')),
    switched_by uuid NOT NULL REFERENCES app.app_user (id),
    switched_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.network_switch IS 'Online / Offline switch, newest row counts. It only pauses what NETWORK_MODE=online allows.';
CREATE TRIGGER network_switch_no_update_delete BEFORE UPDATE OR DELETE ON app.network_switch
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER network_switch_no_truncate BEFORE TRUNCATE ON app.network_switch
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT, INSERT ON app.network_switch TO thadam_app;
GRANT SELECT ON app.network_switch TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.network_switch) THEN RAISE EXCEPTION 'refusing to downgrade: the switch was used'; END IF;
END $$;
DROP TABLE app.network_switch;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
