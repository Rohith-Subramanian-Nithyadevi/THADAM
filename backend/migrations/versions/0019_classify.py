"""F20 (DECISIONS C38): website type and fraud type suggestion by the local model.

- app.llm_call: a second purpose, 'classify', and the record it was asked for. Still one row per attempt, text encrypted.
- app.classification_proposal (table from F12, empty until now): what was asked with (prompt version, model, the visit whose
  page was read, the hash of the facts), why THADAM abstained, and the checked reasons. The reasons quote the complaint and
  the page, so they are stored encrypted; signals_used holds only THADAM's own words.
- app.classify_request: a person asked for a new suggestion. Insert-only; it is answered by the next proposal.
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE app.llm_call DROP CONSTRAINT llm_call_purpose_check;
ALTER TABLE app.llm_call ADD CONSTRAINT llm_call_purpose_check CHECK (purpose IN ('role_label', 'classify'));
ALTER TABLE app.llm_call ADD COLUMN record_id bigint REFERENCES app.record (id);
ALTER TABLE app.llm_call ADD CONSTRAINT llm_call_record_only_for_classify CHECK ((purpose = 'classify') = (record_id IS NOT NULL));

ALTER TABLE app.classification_proposal
    ADD COLUMN prompt_version text NOT NULL CHECK (length(prompt_version) BETWEEN 1 AND 40),
    ADD COLUMN model_name     text NOT NULL CHECK (length(model_name) BETWEEN 1 AND 200),
    ADD COLUMN revision_id    bigint NOT NULL REFERENCES app.complaint_revision (id),
    ADD COLUMN capture_id     bigint REFERENCES app.capture (id),
    ADD COLUMN facts_sha256   bytea NOT NULL CHECK (length(facts_sha256) = 32),
    ADD COLUMN why_abstained  text CHECK (why_abstained ~ '^[a-z_]{3,60}$'),
    ADD COLUMN reasons_enc    bytea,
    ADD CONSTRAINT abstained_says_why CHECK (abstained = (why_abstained IS NOT NULL)),
    ADD CONSTRAINT abstained_first CHECK (NOT abstained OR website_type_top3 -> 0 ->> 'code' = 'suspicious_undetermined');
COMMENT ON COLUMN app.classification_proposal.capture_id IS 'The visit whose page text was read. NULL = no page was read.';
COMMENT ON COLUMN app.classification_proposal.confidence IS 'The model''s own estimate for its best type. Not a measured probability.';
COMMENT ON COLUMN app.classification_proposal.reasons_enc IS 'Checked reasons (quotes of the complaint and page), encrypted.';

CREATE TABLE app.classify_request (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    record_id    bigint NOT NULL REFERENCES app.record (id),
    requested_by uuid NOT NULL REFERENCES app.app_user (id),
    requested_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.classify_request IS 'A person asked the model again. Open until a later proposal exists. Insert-only.';
CREATE INDEX classify_request_record ON app.classify_request (record_id, requested_at DESC);
CREATE TRIGGER classify_request_no_update_delete BEFORE UPDATE OR DELETE ON app.classify_request
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER classify_request_no_truncate BEFORE TRUNCATE ON app.classify_request
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT, INSERT ON app.classify_request TO thadam_app;
GRANT SELECT ON app.classify_request TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.classification_proposal) OR EXISTS (SELECT 1 FROM app.llm_call WHERE purpose = 'classify') THEN
        RAISE EXCEPTION 'refusing to downgrade: classification suggestions exist';
    END IF;
END $$;
DROP TABLE app.classify_request;
ALTER TABLE app.classification_proposal
    DROP CONSTRAINT abstained_first, DROP CONSTRAINT abstained_says_why,
    DROP COLUMN reasons_enc, DROP COLUMN why_abstained, DROP COLUMN facts_sha256, DROP COLUMN capture_id,
    DROP COLUMN revision_id, DROP COLUMN model_name, DROP COLUMN prompt_version;
ALTER TABLE app.llm_call DROP CONSTRAINT llm_call_record_only_for_classify;
ALTER TABLE app.llm_call DROP COLUMN record_id;
ALTER TABLE app.llm_call DROP CONSTRAINT llm_call_purpose_check;
ALTER TABLE app.llm_call ADD CONSTRAINT llm_call_purpose_check CHECK (purpose IN ('role_label'));
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
