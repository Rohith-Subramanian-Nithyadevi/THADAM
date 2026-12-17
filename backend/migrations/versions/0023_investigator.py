"""F28 (DECISIONS C46): the investigator. An officer asks; the local model takes at most 12 steps, each one call of a
read-only tool from a fixed list; every step is stored (the trace). Its notes are advice: they never change a score,
a label or a record. The 12-step limit is also a CHECK here."""

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE app.investigation (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    website_id     bigint NOT NULL REFERENCES app.domain (indicator_id),
    requested_by   uuid NOT NULL REFERENCES app.app_user (id),
    requested_at   timestamptz NOT NULL DEFAULT now(),
    status         text NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued', 'running', 'done', 'stopped_budget', 'failed')),
    model          text CHECK (length(model) <= 200),
    prompt_version text CHECK (length(prompt_version) <= 50),
    finished_at    timestamptz,
    summary        text CHECK (length(summary) <= 4000),
    stop_reason    text CHECK (length(stop_reason) <= 500),
    CHECK ((status IN ('queued', 'running')) = (finished_at IS NULL)),
    CHECK (summary IS NULL OR status = 'done')
);
CREATE UNIQUE INDEX investigation_one_open ON app.investigation (website_id) WHERE status IN ('queued', 'running');
COMMENT ON TABLE app.investigation IS 'One request to the AI investigator. Its summary is advice for an officer, never a finding.';

CREATE TABLE app.investigation_step (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    investigation_id bigint NOT NULL REFERENCES app.investigation (id),
    n                smallint NOT NULL CHECK (n BETWEEN 1 AND 12),
    kind             text NOT NULL CHECK (kind IN ('tool', 'finish', 'refused', 'unusable')),
    tool             text CHECK (length(tool) <= 60),
    argument         text CHECK (length(argument) <= 300),
    reason           text CHECK (length(reason) <= 1000),
    result           jsonb,
    at               timestamptz NOT NULL DEFAULT now(),
    UNIQUE (investigation_id, n)
);
CREATE TRIGGER investigation_step_no_update_delete BEFORE UPDATE OR DELETE ON app.investigation_step
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER investigation_step_no_truncate BEFORE TRUNCATE ON app.investigation_step
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT, INSERT ON app.investigation, app.investigation_step TO thadam_app;
GRANT UPDATE (status, model, prompt_version, finished_at, summary, stop_reason) ON app.investigation TO thadam_app;
GRANT SELECT ON app.investigation, app.investigation_step TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.investigation) THEN RAISE EXCEPTION 'refusing to downgrade: investigations exist'; END IF;
END $$;
DROP TABLE app.investigation_step;
DROP TABLE app.investigation;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
