"""Complaint report as PDF (F30, PS section A, DECISIONS C68).

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-24

Plain words:
- app.report = one report an officer or auditor asked for: which version of the complaint, the language and options, how far
  the work is, and the SHA-256 of the finished PDF.
- The PDF and the data it was made from are stored encrypted, each report with its own key (key_enc, itself encrypted with the
  complaint-text key). So GET /blobs never gives a readable report; only the report's own route does, after its role check.
- officers_only is worked out here from the role of the person who asked: a report made by an Analyst or Reviewer holds suspect
  details (and the complaint text, if chosen), which an Auditor may not open.
- What was asked never changes; only the progress columns can be updated, and a finished report cannot be changed at all.
- One report at a time per person (partial unique index).
"""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

SHOWN = "(SELECT current_setting('thadam.hide_lab', true)) IS DISTINCT FROM 'on'"
OPEN = "('queued', 'building', 'rendering')"

UPGRADE = f"""
CREATE TABLE app.report (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ref_no           text NOT NULL UNIQUE CHECK (ref_no ~ '^THADAM-RPT-[0-9]{{4}}-[0-9]{{6}}$'),
    complaint_id     bigint NOT NULL REFERENCES app.complaint (id),
    revision_id      bigint NOT NULL REFERENCES app.complaint_revision (id),
    language         text NOT NULL CHECK (language IN ('en', 'ta')),
    options          jsonb NOT NULL CHECK (jsonb_typeof(options) = 'object'),
    officers_only    boolean NOT NULL,
    is_synthetic     boolean NOT NULL,
    state            text NOT NULL DEFAULT 'queued'
                     CHECK (state IN ('queued', 'building', 'rendering', 'ready', 'failed', 'cancelled')),
    attempts         smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 3),
    lease_until      timestamptz,
    error_code       text CHECK (error_code ~ '^[a-z_]{{3,40}}$'),
    warnings         text[] NOT NULL DEFAULT '{{}}',
    key_enc          bytea,
    model_blob       bytea REFERENCES app.artifact_blob (sha256),
    pdf_blob         bytea REFERENCES app.artifact_blob (sha256),
    data_fingerprint bytea CHECK (octet_length(data_fingerprint) = 32),
    pdf_sha256       bytea CHECK (octet_length(pdf_sha256) = 32),
    pdf_size         integer CHECK (pdf_size > 0),
    pages            integer CHECK (pages > 0),
    created_by       uuid NOT NULL REFERENCES app.app_user (id),
    created_at       timestamptz NOT NULL DEFAULT now(),
    finished_at      timestamptz,
    CHECK (state <> 'ready' OR (pdf_sha256 IS NOT NULL AND pdf_blob IS NOT NULL AND key_enc IS NOT NULL
                                AND data_fingerprint IS NOT NULL AND pdf_size IS NOT NULL)),
    CHECK (state <> 'failed' OR error_code IS NOT NULL)
);
COMMENT ON TABLE app.report IS 'Complaint reports as PDF (F30). The files are stored encrypted, one key per report.';
COMMENT ON COLUMN app.report.pdf_sha256 IS 'SHA-256 of the PDF as downloaded; pdf_blob is the stored, encrypted file.';
COMMENT ON COLUMN app.report.officers_only IS 'Holds suspect details or complaint text: not for Auditors. Set by a trigger.';
CREATE INDEX report_complaint ON app.report (complaint_id, id DESC);
CREATE INDEX report_open ON app.report (state, lease_until) WHERE state IN {OPEN};
CREATE UNIQUE INDEX report_one_running ON app.report (created_by) WHERE state IN {OPEN};

CREATE FUNCTION app.report_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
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
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state IN ('ready', 'failed', 'cancelled') THEN
        RAISE EXCEPTION 'a finished report cannot be changed';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER report_guard BEFORE INSERT OR UPDATE ON app.report FOR EACH ROW EXECUTE FUNCTION app.report_guard();
CREATE TRIGGER report_no_delete BEFORE DELETE ON app.report FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER report_no_truncate BEFORE TRUNCATE ON app.report FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

ALTER TABLE app.report ENABLE ROW LEVEL SECURITY;
CREATE POLICY report_all ON app.report USING (true) WITH CHECK (true);
CREATE POLICY report_lab ON app.report AS RESTRICTIVE FOR SELECT
    USING ({SHOWN} OR revision_id NOT IN (SELECT revision_id FROM app.lab_revision));

GRANT SELECT, INSERT ON app.report TO thadam_app;
GRANT UPDATE (state, attempts, lease_until, error_code, warnings, key_enc, model_blob, pdf_blob, data_fingerprint, pdf_sha256,
              pdf_size, pages, finished_at) ON app.report TO thadam_app;
GRANT USAGE ON SEQUENCE app.report_id_seq TO thadam_app;  -- the number is part of the reference, so it is taken first
GRANT SELECT ON app.report TO thadam_readonly;
"""

DOWNGRADE = """
DROP TABLE app.report;
DROP FUNCTION app.report_guard();
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
