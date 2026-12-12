"""Model calls and role labelling (F07).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.3):
- app.llm_call: one request to the local model (one row per attempt). The prompt and the answer both hold
  complaint text, so both are stored encrypted like the narrative; only the SHA-256 of the prompt, the model
  name and digest, timing, token counts and whether the answer fitted the schema are in plain. Insert-only.
- app.role_pass: "this revision was labelled by prompt version P": the outcome (labelled, needs_human when two
  answers were unusable, no_text), the last call, and counts. It makes the slow model job restartable. Insert-only.
- app.sighting gets llm_call_id (which call proposed its role), and the app role may now change only
  role, role_confidence and llm_call_id on a sighting. What was found, where, and by which rule stay fixed.
- Files extracted before this migration get an 'llm_label' work item; the reaper sends them to the model queue.
A role set here is the model's proposal for a human to check. It is never the final label (master prompt §16).
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE app.llm_call (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    purpose               text NOT NULL CHECK (purpose IN ('role_label')),
    complaint_revision_id bigint REFERENCES app.complaint_revision (id),
    runtime_url           text NOT NULL CHECK (length(runtime_url) BETWEEN 1 AND 200),
    model_name            text NOT NULL CHECK (length(model_name) BETWEEN 1 AND 200),
    model_digest          text CHECK (length(model_digest) <= 128),
    prompt_version        text NOT NULL CHECK (length(prompt_version) BETWEEN 1 AND 40),
    prompt_sha256         bytea NOT NULL CHECK (length(prompt_sha256) = 32),
    prompt_enc            bytea NOT NULL,
    response_enc          bytea,
    schema_valid          boolean NOT NULL,
    attempt               smallint NOT NULL CHECK (attempt BETWEEN 1 AND 5),
    latency_ms            integer CHECK (latency_ms >= 0),
    tokens_in             integer CHECK (tokens_in >= 0),
    tokens_out            integer CHECK (tokens_out >= 0),
    error_code            text CHECK (error_code ~ '^[a-z0-9_]{1,40}$'),
    injection_suspected   boolean,
    created_at            timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN app.llm_call.model_digest IS 'NULL = the runtime did not report one (llama-server); never guessed.';
COMMENT ON COLUMN app.llm_call.injection_suspected IS 'NULL = not checked. The injection detector is F26.';
COMMENT ON COLUMN app.llm_call.prompt_enc IS 'Prompt as sent (complainant identifiers already replaced), encrypted.';
CREATE INDEX llm_call_revision ON app.llm_call (complaint_revision_id);

CREATE TABLE app.role_pass (
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    prompt_version        text NOT NULL CHECK (length(prompt_version) BETWEEN 1 AND 40),
    model_name            text NOT NULL CHECK (length(model_name) BETWEEN 1 AND 200),
    outcome               text NOT NULL CHECK (outcome IN ('labelled', 'needs_human', 'no_text')),
    llm_call_id           bigint REFERENCES app.llm_call (id),
    labelled              integer NOT NULL CHECK (labelled >= 0),
    recovered             integer NOT NULL CHECK (recovered >= 0),
    dropped               integer NOT NULL CHECK (dropped >= 0),
    created_at            timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (complaint_revision_id, prompt_version)
);
COMMENT ON TABLE app.role_pass IS
  'One per revision and prompt version. needs_human: two unusable answers; a person must label it.';

ALTER TABLE app.sighting ADD COLUMN llm_call_id bigint REFERENCES app.llm_call (id);
COMMENT ON COLUMN app.sighting.role IS 'unknown, or a role proposed by the model (llm_call_id set) for a person to check.';

GRANT SELECT, INSERT ON app.llm_call, app.role_pass TO thadam_app;
GRANT UPDATE (role, role_confidence, llm_call_id) ON app.sighting TO thadam_app;

INSERT INTO app.work_item (stage, subject_type, subject_id)
SELECT DISTINCT 'llm_label', 'batch', br.batch_id FROM app.batch_row br
JOIN app.extraction e ON e.complaint_revision_id = br.complaint_revision_id
ON CONFLICT (stage, subject_type, subject_id) DO NOTHING;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.llm_call) OR EXISTS (SELECT 1 FROM app.role_pass) THEN
        RAISE EXCEPTION 'refusing to downgrade: model calls or role labels exist';
    END IF;
END $$;
DELETE FROM app.work_item WHERE stage = 'llm_label';  -- queue entries only; no complaint data
REVOKE UPDATE (role, role_confidence, llm_call_id) ON app.sighting FROM thadam_app;
ALTER TABLE app.sighting DROP COLUMN llm_call_id;
DROP TABLE app.role_pass;
DROP TABLE app.llm_call;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
