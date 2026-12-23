"""Lab data hidden in the tables that 0028 left open (DECISIONS C64).

The live check on 23 Dec 2026 showed two gaps outside Lab mode: the Complaints list still counted lab complaints, and some
addresses (suspect details, identifiers, complaint text, one website visit, one AI look) answered for lab data when somebody
typed the number. They read tables without a rule. The same display rule now covers those tables too; workers and
connections that have not set thadam.hide_lab see everything, as before.

Revision ID: 0029
Revises: 0028
"""

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

SHOWN = "(SELECT current_setting('thadam.hide_lab', true)) IS DISTINCT FROM 'on'"
# The inner read of app.capture_job follows its own rule, so it returns only what may be shown.
# app.batch_row has no rule: intake loads it with COPY, which PostgreSQL refuses on a table with row-level security. Its
# readers join app.batch or app.complaint_revision.
RULES = {
    "complaint_revision": "id NOT IN (SELECT revision_id FROM app.lab_revision)",
    "capture_job": "indicator_id NOT IN (SELECT indicator_id FROM app.lab_indicator)",
    "capture": "job_id IN (SELECT id FROM app.capture_job)",
    "score_run": "indicator_id NOT IN (SELECT indicator_id FROM app.lab_indicator)",
    "investigation": "website_id NOT IN (SELECT indicator_id FROM app.lab_indicator)",
}

UPGRADE = "CREATE INDEX batch_row_revision ON app.batch_row (complaint_revision_id);\n" + "".join(f"""
ALTER TABLE app.{t} ENABLE ROW LEVEL SECURITY;
CREATE POLICY {t}_all ON app.{t} USING (true) WITH CHECK (true);
CREATE POLICY {t}_lab ON app.{t} AS RESTRICTIVE FOR SELECT USING ({SHOWN} OR ({rule}));
""" for t, rule in RULES.items())

DOWNGRADE = "".join(f"""
DROP POLICY {t}_lab ON app.{t};
DROP POLICY {t}_all ON app.{t};
ALTER TABLE app.{t} DISABLE ROW LEVEL SECURITY;
""" for t in reversed(RULES)) + "DROP INDEX app.batch_row_revision;"


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
