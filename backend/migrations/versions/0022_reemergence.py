"""F24 (DECISIONS C42): re-emergence. A website that joins a campaign already marked actioned or closed is recorded as
a lead, with the strong links that tied it and the time since the campaign was actioned. A lead, not proof."""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE app.reemergence_lead (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_id     bigint NOT NULL REFERENCES app.campaign (id),
    website_id      bigint NOT NULL REFERENCES app.domain (indicator_id),
    campaign_status text NOT NULL CHECK (campaign_status IN ('actioned', 'closed')),
    actioned_at     timestamptz NOT NULL,
    detected_at     timestamptz NOT NULL DEFAULT now(),
    reasons         jsonb NOT NULL CHECK (jsonb_typeof(reasons) = 'array' AND jsonb_array_length(reasons) > 0),
    UNIQUE (campaign_id, website_id)
);
COMMENT ON TABLE app.reemergence_lead IS
  'A new website tied by strong links to a campaign that was already actioned or closed. A lead for a person to check.';
CREATE TRIGGER reemergence_lead_no_update_delete BEFORE UPDATE OR DELETE ON app.reemergence_lead
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER reemergence_lead_no_truncate BEFORE TRUNCATE ON app.reemergence_lead
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT, INSERT ON app.reemergence_lead TO thadam_app;
GRANT SELECT ON app.reemergence_lead TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.reemergence_lead) THEN RAISE EXCEPTION 'refusing to downgrade: leads exist'; END IF;
END $$;
DROP TABLE app.reemergence_lead;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
