"""Rule scoring (F11, PS (j), DATABASE_DESIGN §4.7 and §7, DECISIONS C14, C26).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.7):
- cfg.rule_config: one version of the whole rule set, kept as canonical JSON text (owner decision 13 Dec: JSON, not
  YAML). Its SHA-256 is computed by the database from the text, so the "score config hash" always matches the text.
  The text never changes; a change is a new version. Exactly one version is active. Maker-checker: the person who
  activates a version is never its author (CHECK). Version 1 is the seed: PLACEHOLDER values, no author, read from
  backend/app/data/rule_config_v1.json (frozen; a test pins its hash).
- cfg.rule: the rules of each version, expanded from the JSON by a trigger, for querying and for the screens.
- app.score_job: one requested scoring of one website (URL or domain); also the queue. At most one queued job per
  website.
- app.score_run, app.flag_result: one scoring and its per-rule outcomes (TRUE / FALSE / UNKNOWN = NULL). Insert-only.
  Each run keeps the config it used (and its hash, checked by a trigger), the input snapshot file (blob) and the
  scorer version, so it can be recomputed exactly.
- Change from the design: a run points at the website indicator (URL or domain), not url_id; "latest" is the newest
  run, there is no superseded_by column (that would need an UPDATE on an insert-only table).
"""

from pathlib import Path

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

SEED = Path(__file__).resolve().parents[2] / "app" / "data" / "rule_config_v1.json"

UPGRADE = r"""
CREATE TYPE app.risk_level AS ENUM ('low', 'medium', 'high', 'critical');
CREATE TYPE cfg.config_state AS ENUM ('draft', 'active', 'retired');

CREATE TABLE cfg.rule_family (
    code     text PRIMARY KEY,
    label_ps text NOT NULL
);
INSERT INTO cfg.rule_family VALUES
    ('domain_infrastructure', 'Domain & Infrastructure Red Flags'),
    ('website_content', 'Website Content Red Flags'),
    ('payment', 'Payment Red Flags'),
    ('intelligence_correlation', 'Intelligence Correlation Red Flags');

CREATE TABLE cfg.rule_config (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version      integer NOT NULL UNIQUE CHECK (version >= 1),
    body         text NOT NULL CHECK (length(body) BETWEEN 2 AND 1000000 AND (body::jsonb) IS NOT NULL),
    sha256       bytea NOT NULL UNIQUE,
    state        cfg.config_state NOT NULL DEFAULT 'draft',
    authored_by  uuid REFERENCES app.app_user (id),
    activated_by uuid REFERENCES app.app_user (id),
    activated_at timestamptz,
    note         text NOT NULL CHECK (length(note) BETWEEN 1 AND 1000),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT rule_config_seed_only_without_author CHECK (authored_by IS NOT NULL OR version = 1),
    CONSTRAINT rule_config_maker_is_not_checker CHECK (activated_by IS NULL OR activated_by <> authored_by),
    CONSTRAINT rule_config_active_needs_checker CHECK (state = 'draft' OR version = 1
                                                       OR (activated_by IS NOT NULL AND activated_at IS NOT NULL))
);
COMMENT ON TABLE cfg.rule_config IS
  'One version of the scoring rules (canonical JSON). sha256 = the score config hash, computed from the text by a trigger.';
CREATE UNIQUE INDEX rule_config_one_active ON cfg.rule_config (state) WHERE state = 'active';

-- The hash is always computed by the database from the text (convert_to is not immutable, so not a generated column).
CREATE FUNCTION cfg.rule_config_hash() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.sha256 := sha256(convert_to(NEW.body, 'UTF8'));
    RETURN NEW;
END $$;
CREATE TRIGGER rule_config_hash BEFORE INSERT ON cfg.rule_config
    FOR EACH ROW EXECUTE FUNCTION cfg.rule_config_hash();

CREATE FUNCTION cfg.rule_config_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION 'rule configs cannot be removed (append-only)';
    END IF;
    IF NEW.version <> OLD.version OR NEW.body <> OLD.body OR NEW.sha256 <> OLD.sha256
       OR NEW.authored_by IS DISTINCT FROM OLD.authored_by
       OR NEW.created_at <> OLD.created_at OR NEW.note <> OLD.note THEN
        RAISE EXCEPTION 'rule config text, version, author and note cannot change; save a new version';
    END IF;
    IF NOT ((OLD.state = 'draft' AND NEW.state IN ('active', 'retired'))
            OR (OLD.state = 'active' AND NEW.state = 'retired') OR OLD.state = NEW.state) THEN
        RAISE EXCEPTION 'rule config cannot change from % to %', OLD.state, NEW.state;
    END IF;
    IF OLD.activated_by IS NOT NULL AND NEW.activated_by IS DISTINCT FROM OLD.activated_by THEN
        RAISE EXCEPTION 'rule config activation cannot change';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER rule_config_guard BEFORE UPDATE OR DELETE ON cfg.rule_config
    FOR EACH ROW EXECUTE FUNCTION cfg.rule_config_guard();
CREATE TRIGGER rule_config_no_truncate BEFORE TRUNCATE ON cfg.rule_config
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

CREATE TABLE cfg.rule (
    config_id     bigint NOT NULL REFERENCES cfg.rule_config (id),
    rule_code     text NOT NULL,
    position      smallint NOT NULL,
    family        text NOT NULL REFERENCES cfg.rule_family (code),
    ps_reference  text NOT NULL,
    title_en      text NOT NULL,
    title_ta      text NOT NULL,
    weight        smallint NOT NULL CHECK (weight BETWEEN 1 AND 10),
    detector      text NOT NULL,
    needs         text,
    applies_to    text NOT NULL,
    counts_for_payment_risk boolean NOT NULL,
    PRIMARY KEY (config_id, rule_code),
    UNIQUE (config_id, position)
);
COMMENT ON TABLE cfg.rule IS 'The rules of one config version, expanded from its JSON by a trigger. Never changed.';

CREATE FUNCTION cfg.rule_config_expand() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, cfg AS $$
BEGIN
    INSERT INTO cfg.rule (config_id, rule_code, position, family, ps_reference, title_en, title_ta, weight, detector,
                          needs, applies_to, counts_for_payment_risk)
    SELECT NEW.id, r->>'code', o::smallint, r->>'family', r->>'ps_reference', r->>'title_en', r->>'title_ta',
           (r->>'weight')::smallint, r->>'detector', r->>'needs', r->>'applies_to', r->>'family' = 'payment'
    FROM jsonb_array_elements(NEW.body::jsonb -> 'rules') WITH ORDINALITY AS t(r, o);
    RETURN NULL;
END $$;
CREATE TRIGGER rule_config_expand AFTER INSERT ON cfg.rule_config
    FOR EACH ROW EXECUTE FUNCTION cfg.rule_config_expand();
CREATE TRIGGER rule_no_update_delete BEFORE UPDATE OR DELETE ON cfg.rule
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();

CREATE TABLE app.score_job (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id    bigint NOT NULL REFERENCES app.indicator (id),
    reason          text NOT NULL CHECK (reason IN ('first_seen', 'inputs_changed', 'analyst_request',
                                                    'config_changed')),
    requested_by    uuid REFERENCES app.app_user (id),
    idempotency_key text UNIQUE CHECK (length(idempotency_key) BETWEEN 3 AND 120),
    state           app.work_state NOT NULL DEFAULT 'queued',
    attempts        smallint NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    lease_until     timestamptz,
    completed_at    timestamptz,
    last_error      text CHECK (length(last_error) <= 300)
);
COMMENT ON TABLE app.score_job IS 'One requested scoring of one website; also the queue (one queued job per website).';
CREATE UNIQUE INDEX score_job_one_queued ON app.score_job (indicator_id) WHERE state = 'queued';
CREATE INDEX score_job_open ON app.score_job (state, lease_until) WHERE state IN ('queued', 'leased');

CREATE TABLE app.score_run (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id       bigint NOT NULL REFERENCES app.indicator (id),
    job_id             bigint REFERENCES app.score_job (id),
    config_id          bigint NOT NULL REFERENCES cfg.rule_config (id),
    config_sha256      bytea NOT NULL,
    inputs_sha256      bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    scorer_version     text NOT NULL CHECK (length(scorer_version) BETWEEN 3 AND 60),
    as_of              timestamptz NOT NULL DEFAULT now(),
    computed_at        timestamptz NOT NULL DEFAULT now(),
    applicable_weight  integer NOT NULL CHECK (applicable_weight >= 0),
    evaluated_weight   integer NOT NULL CHECK (evaluated_weight BETWEEN 0 AND applicable_weight),
    triggered_weight   integer NOT NULL CHECK (triggered_weight BETWEEN 0 AND evaluated_weight),
    applicable_count   smallint NOT NULL CHECK (applicable_count >= 0),
    evaluated_count    smallint NOT NULL CHECK (evaluated_count BETWEEN 0 AND applicable_count),
    triggered_count    smallint NOT NULL CHECK (triggered_count BETWEEN 0 AND evaluated_count),
    payment_flag_count smallint NOT NULL CHECK (payment_flag_count >= 0),
    website_flag_count smallint NOT NULL CHECK (website_flag_count >= 0),
    weighted_score     numeric(6, 5) CHECK (weighted_score BETWEEN 0 AND 1),
    red_flag_pct       numeric(5, 2) CHECK (red_flag_pct BETWEEN 0 AND 100),
    payment_risk_pct   numeric(5, 2) CHECK (payment_risk_pct BETWEEN 0 AND 100),
    coverage_pct       numeric(5, 2) CHECK (coverage_pct BETWEEN 0 AND 100),
    level              app.risk_level,
    hard_rule_code     text CHECK (length(hard_rule_code) <= 20),
    CONSTRAINT score_run_not_enough_data CHECK ((evaluated_weight = 0) = (red_flag_pct IS NULL)
                                                 AND (red_flag_pct IS NULL) = (weighted_score IS NULL)),
    CONSTRAINT score_run_flag_counts CHECK (payment_flag_count + website_flag_count = triggered_count)
);
COMMENT ON TABLE app.score_run IS
  'One scoring of one website: PS (j) numbers, config + hash, input snapshot file, scorer version. Insert-only.';
CREATE INDEX score_run_indicator ON app.score_run (indicator_id, id DESC);

CREATE FUNCTION app.score_run_check_config() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, cfg AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM cfg.rule_config c WHERE c.id = NEW.config_id AND c.sha256 = NEW.config_sha256) THEN
        RAISE EXCEPTION 'score run config hash does not match its config';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER score_run_check_config BEFORE INSERT ON app.score_run
    FOR EACH ROW EXECUTE FUNCTION app.score_run_check_config();

CREATE TABLE app.flag_result (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    score_run_id bigint NOT NULL REFERENCES app.score_run (id),
    rule_code    text NOT NULL CHECK (length(rule_code) BETWEEN 2 AND 10),
    family       text NOT NULL REFERENCES cfg.rule_family (code),
    applicable   boolean NOT NULL,
    result       boolean,
    weight       smallint NOT NULL CHECK (weight BETWEEN 1 AND 10),
    evidence     jsonb NOT NULL DEFAULT '[]',
    reason_en    text NOT NULL CHECK (length(reason_en) BETWEEN 1 AND 1000),
    reason_ta    text NOT NULL CHECK (length(reason_ta) BETWEEN 1 AND 1000),
    UNIQUE (score_run_id, rule_code),
    CHECK (applicable OR result IS NULL)
);
COMMENT ON COLUMN app.flag_result.result IS 'TRUE, FALSE, or NULL = UNKNOWN (or not applicable). Insert-only.';

CREATE TRIGGER score_run_no_update_delete BEFORE UPDATE OR DELETE ON app.score_run
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER score_run_no_truncate BEFORE TRUNCATE ON app.score_run
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER flag_result_no_update_delete BEFORE UPDATE OR DELETE ON app.flag_result
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER flag_result_no_truncate BEFORE TRUNCATE ON app.flag_result
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT ON cfg.rule_family, cfg.rule TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON cfg.rule_config TO thadam_app;
GRANT UPDATE (state, activated_by, activated_at) ON cfg.rule_config TO thadam_app;
GRANT SELECT ON cfg.rule_config TO thadam_readonly;
GRANT SELECT, INSERT, UPDATE ON app.score_job TO thadam_app;
GRANT SELECT, INSERT ON app.score_run, app.flag_result TO thadam_app;
GRANT SELECT ON app.score_job, app.score_run, app.flag_result TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.score_run) OR EXISTS (SELECT 1 FROM app.score_job)
       OR (SELECT count(*) FROM cfg.rule_config) > 1 THEN
        RAISE EXCEPTION 'refusing to downgrade: scores or saved rule configs exist';
    END IF;
END $$;
DROP TABLE app.flag_result;
DROP TABLE app.score_run;
DROP FUNCTION app.score_run_check_config();
DROP TABLE app.score_job;
ALTER TABLE cfg.rule_config DISABLE TRIGGER rule_config_guard;
DROP TABLE cfg.rule;
DROP TABLE cfg.rule_config;
DROP FUNCTION cfg.rule_config_expand();
DROP FUNCTION cfg.rule_config_guard();
DROP FUNCTION cfg.rule_config_hash();
DROP TABLE cfg.rule_family;
DROP TYPE cfg.config_state;
DROP TYPE app.risk_level;
"""


def _run(sql: str, params=None) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql, params)


def upgrade() -> None:
    _run(UPGRADE)
    body = SEED.read_bytes().decode("utf-8")
    _run("INSERT INTO cfg.rule_config (version, body, state, note) VALUES (1, %s, 'active', %s)",
         (body, "PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Seed v1: starting weights, thresholds and hard rules for "
                "the Cyber Crime Wing to change."))


def downgrade() -> None:
    _run(DOWNGRADE)
