"""One report per complaint for a whole list (F30b, PS section A, DECISIONS C69).

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-24

Plain words:
- app.report_batch = one press of "Generate all reports": who, when, the options and how many complaints. Every report in it is an ordinary
  app.report row with its own number, key and SHA-256; app.report.report_batch_id says which batch it belongs to.
- What was asked never changes, and a finished batch cannot be changed at all. A report joins a batch only when it is made, only by the
  same person and only while the batch runs.
- The waiting line and the retries of every report now live in app.work_item (stage and subject_type 'report'), as for the other steps,
  so app.report loses its own two columns for that (attempts, lease_until).
- One running report per person AND complaint (it was one per person: with a button on every row that refused the second press), and one
  running batch per person.
"""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

SHOWN = "(SELECT current_setting('thadam.hide_lab', true)) IS DISTINCT FROM 'on'"
OPEN = "('queued', 'building', 'rendering')"

GUARD = """
CREATE OR REPLACE FUNCTION app.report_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE who text;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.created_by IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid THEN
            RAISE EXCEPTION 'created_by must be the transaction user';
        END IF;
        SELECT u.role::text INTO who FROM app.app_user u WHERE u.id = NEW.created_by AND u.is_active;
        IF who IS NULL OR who NOT IN ('analyst', 'reviewer', 'auditor') THEN
            RAISE EXCEPTION 'this account may not make reports';
        END IF;
        SELECT c.id, c.is_synthetic INTO NEW.complaint_id, NEW.is_synthetic FROM app.complaint_revision cr
          JOIN app.complaint c ON c.id = cr.complaint_id WHERE cr.id = NEW.revision_id;
        NEW.officers_only := who <> 'auditor';
        IF who = 'auditor' AND coalesce((NEW.options ->> 'include_narrative')::boolean, false) THEN
            RAISE EXCEPTION 'an auditor may not open the complaint text';
        END IF;{batch}
        RETURN NEW;
    END IF;
    IF OLD.state IN ('ready', 'failed', 'cancelled') THEN
        RAISE EXCEPTION 'a finished report cannot be changed';
    END IF;
    RETURN NEW;
END $$;
"""
OWN_BATCH = """
        IF NEW.report_batch_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM app.report_batch b WHERE b.id = NEW.report_batch_id
             AND b.created_by = NEW.created_by AND b.state = 'running') THEN
            RAISE EXCEPTION 'this report belongs to another batch';
        END IF;"""

UPGRADE = f"""
CREATE TABLE app.report_batch (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ref_no        text NOT NULL UNIQUE CHECK (ref_no ~ '^THADAM-RPB-[0-9]{{4}}-[0-9]{{6}}$'),
    created_by    uuid NOT NULL REFERENCES app.app_user (id),
    created_at    timestamptz NOT NULL DEFAULT now(),
    options       jsonb NOT NULL CHECK (jsonb_typeof(options) = 'object'),
    total         integer NOT NULL CHECK (total > 0),
    state         text NOT NULL DEFAULT 'running' CHECK (state IN ('running', 'done', 'cancelled')),
    is_synthetic  boolean NOT NULL,
    officers_only boolean NOT NULL,
    finished_at   timestamptz
);
COMMENT ON TABLE app.report_batch IS 'One press of "Generate all reports" (F30b): a separate app.report for every complaint of the list.';
COMMENT ON COLUMN app.report_batch.options IS 'Language and report options. The search words of the list are not kept: they can be personal data.';
COMMENT ON COLUMN app.report_batch.is_synthetic IS 'True when at least one of its complaints is synthetic; each report carries its own mark.';
CREATE UNIQUE INDEX report_batch_one_running ON app.report_batch (created_by) WHERE state = 'running';

ALTER TABLE app.report ADD COLUMN report_batch_id bigint REFERENCES app.report_batch (id);
CREATE INDEX report_of_batch ON app.report (report_batch_id, id) WHERE report_batch_id IS NOT NULL;
DROP INDEX app.report_one_running;
CREATE UNIQUE INDEX report_one_running ON app.report (created_by, complaint_id) WHERE state IN {OPEN} AND report_batch_id IS NULL;

-- the waiting line moves to app.work_item; a report that was being made during the upgrade starts again
INSERT INTO app.work_item (stage, subject_type, subject_id, max_attempts) SELECT 'report', 'report', id, 2 FROM app.report WHERE state IN {OPEN};
UPDATE app.report SET state = 'queued' WHERE state IN ('building', 'rendering');
ALTER TABLE app.report DROP COLUMN attempts, DROP COLUMN lease_until;
CREATE INDEX report_open ON app.report (id) WHERE state IN {OPEN};

CREATE FUNCTION app.report_batch_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE who text;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.created_by IS DISTINCT FROM nullif(current_setting('app.user_id', true), '')::uuid THEN
            RAISE EXCEPTION 'created_by must be the transaction user';
        END IF;
        SELECT u.role::text INTO who FROM app.app_user u WHERE u.id = NEW.created_by AND u.is_active;
        IF who IS NULL OR who NOT IN ('analyst', 'reviewer', 'auditor') THEN
            RAISE EXCEPTION 'this account may not make reports';
        END IF;
        IF who = 'auditor' AND coalesce((NEW.options ->> 'include_narrative')::boolean, false) THEN
            RAISE EXCEPTION 'an auditor may not open the complaint text';
        END IF;
        NEW.officers_only := who <> 'auditor';
        RETURN NEW;
    END IF;
    IF OLD.state <> 'running' THEN
        RAISE EXCEPTION 'a finished batch cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER report_batch_guard BEFORE INSERT OR UPDATE ON app.report_batch FOR EACH ROW EXECUTE FUNCTION app.report_batch_guard();
CREATE TRIGGER report_batch_no_delete BEFORE DELETE ON app.report_batch FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER report_batch_no_truncate BEFORE TRUNCATE ON app.report_batch FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
{GUARD.replace("{batch}", OWN_BATCH)}
-- a batch is as visible as its reports: outside Lab mode a batch of lab complaints is not there
ALTER TABLE app.report_batch ENABLE ROW LEVEL SECURITY;
CREATE POLICY report_batch_all ON app.report_batch USING (true) WITH CHECK (true);
CREATE POLICY report_batch_lab ON app.report_batch AS RESTRICTIVE FOR SELECT
    USING ({SHOWN} OR EXISTS (SELECT 1 FROM app.report r WHERE r.report_batch_id = report_batch.id));

GRANT SELECT, INSERT ON app.report_batch TO thadam_app;
GRANT UPDATE (state, finished_at) ON app.report_batch TO thadam_app;
GRANT USAGE ON SEQUENCE app.report_batch_id_seq TO thadam_app;
GRANT SELECT ON app.report_batch TO thadam_readonly;
"""

DOWNGRADE = f"""
UPDATE app.report SET state = 'cancelled', finished_at = now() WHERE state IN {OPEN};
DELETE FROM app.work_item WHERE stage = 'report';  -- queue entries only; no complaint data
DROP INDEX app.report_open;
DROP INDEX app.report_one_running;
DROP POLICY report_batch_lab ON app.report_batch;
{GUARD.replace("{batch}", "")}
ALTER TABLE app.report DROP COLUMN report_batch_id,
    ADD COLUMN attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3), ADD COLUMN lease_until timestamptz;
CREATE INDEX report_open ON app.report (state, lease_until) WHERE state IN {OPEN};
CREATE UNIQUE INDEX report_one_running ON app.report (created_by) WHERE state IN {OPEN};
GRANT UPDATE (attempts, lease_until) ON app.report TO thadam_app;
DROP TABLE app.report_batch;
DROP FUNCTION app.report_batch_guard();
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
