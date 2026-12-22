"""Frontend upgrade Stage 4 (DECISIONS C56): officers review what was found in a complaint (B10), and the local model
reads a complaint on request (B11). Both approved by the owner, 21 Dec 2026.

- app.sighting_review: one officer's mark on one identifier found in one complaint: confirm, reject (with a reason) or
  set its role; or the note that an officer added a missed identifier. Insert-only: a later mark is a new row, the
  newest counts. A rejection deletes nothing; the records it led to are closed with the normal decision.
- An identifier an officer adds is an ordinary sighting with extractor 'analyst' (in the enum since F06), so the normal
  correlation, visit and scoring steps pick it up.
- app.reading_request / app.complaint_reading: an officer asks the local model to read a complaint; the answer (short
  summary, probable fraud type, points quoted from the complaint) is stored encrypted, like other model answers, with the
  prompt version and model. Advice only: it changes no score and no record.
"""

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE app.sighting_review (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    sighting_id           bigint NOT NULL REFERENCES app.sighting (id),
    action                text NOT NULL CHECK (action IN ('confirm', 'reject', 'role', 'add')),
    role                  app.indicator_role,
    reason                text CHECK (length(btrim(reason)) BETWEEN 1 AND 500),
    created_by            uuid NOT NULL REFERENCES app.app_user (id),
    created_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (action <> 'reject' OR reason IS NOT NULL),
    CHECK ((action IN ('role', 'add')) = (role IS NOT NULL))
);
CREATE INDEX sighting_review_revision ON app.sighting_review (complaint_revision_id, sighting_id, id DESC);
COMMENT ON TABLE app.sighting_review IS
  'Officer marks on identifiers found in a complaint (B10). Insert-only; the newest row per sighting counts.';

-- A sighting reviewed must belong to the complaint revision named on the review.
CREATE FUNCTION app.sighting_review_check() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.sighting s WHERE s.id = NEW.sighting_id
                   AND s.complaint_revision_id = NEW.complaint_revision_id) THEN
        RAISE EXCEPTION 'the identifier is not part of this complaint';
    END IF;
    IF NEW.action = 'add' AND NOT EXISTS (SELECT 1 FROM app.sighting s WHERE s.id = NEW.sighting_id
                                          AND s.extractor = 'analyst') THEN
        RAISE EXCEPTION 'only an identifier an officer added can carry an add note';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER sighting_review_check BEFORE INSERT ON app.sighting_review
    FOR EACH ROW EXECUTE FUNCTION app.sighting_review_check();

CREATE TABLE app.reading_request (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    requested_by          uuid NOT NULL REFERENCES app.app_user (id),
    requested_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX reading_request_revision ON app.reading_request (complaint_revision_id, requested_at DESC);

ALTER TABLE app.llm_call DROP CONSTRAINT llm_call_purpose_check;
ALTER TABLE app.llm_call ADD CONSTRAINT llm_call_purpose_check
    CHECK (purpose IN ('role_label', 'classify', 'complaint_reading'));

CREATE TABLE app.complaint_reading (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    request_id            bigint REFERENCES app.reading_request (id),
    llm_call_id           bigint REFERENCES app.llm_call (id),
    prompt_version        text NOT NULL CHECK (length(prompt_version) BETWEEN 1 AND 40),
    model_name            text NOT NULL CHECK (length(model_name) BETWEEN 1 AND 200),
    abstained             boolean NOT NULL,
    why_abstained         text CHECK (why_abstained ~ '^[a-z_]{1,60}$'),
    summary_enc           bytea,
    points_enc            bytea,
    fraud_type_top3       jsonb NOT NULL CHECK (jsonb_typeof(fraud_type_top3) = 'array'),
    checks                jsonb NOT NULL CHECK (jsonb_typeof(checks) = 'object'),
    is_synthetic          boolean NOT NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    CHECK (abstained = (why_abstained IS NOT NULL))
);
CREATE INDEX complaint_reading_revision ON app.complaint_reading (complaint_revision_id, id DESC);
COMMENT ON TABLE app.complaint_reading IS
  'The local model''s reading of one complaint (B11): advice for a person, never a decision. Summary and points '
  'are encrypted like the complaint text they come from.';

""" + "".join(f"""
CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON app.{t}
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
""" for t in ("sighting_review", "reading_request", "complaint_reading")) + """
GRANT SELECT, INSERT ON app.sighting_review, app.reading_request, app.complaint_reading TO thadam_app;
GRANT SELECT ON app.sighting_review, app.reading_request, app.complaint_reading TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.sighting_review) OR EXISTS (SELECT 1 FROM app.complaint_reading)
       OR EXISTS (SELECT 1 FROM app.llm_call WHERE purpose = 'complaint_reading') THEN
        RAISE EXCEPTION 'refusing to downgrade: officer reviews or model readings exist';
    END IF;
END $$;
DROP TABLE app.complaint_reading;
DROP TABLE app.reading_request;
DROP TABLE app.sighting_review;
DROP FUNCTION app.sighting_review_check();
ALTER TABLE app.llm_call DROP CONSTRAINT llm_call_purpose_check;
ALTER TABLE app.llm_call ADD CONSTRAINT llm_call_purpose_check CHECK (purpose IN ('role_label', 'classify'));
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
