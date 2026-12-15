"""Human verification and maker-checker (F12, PS (l), DATABASE_DESIGN §4.8, DECISIONS C15, C27).

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.8):
- gov.website_type: the 21 PS (k) website types, verbatim (Tamil labels are drafts).
- app.record: the PS "consolidated record", one per complaint x website named in it. Insert-only.
- app.classification_proposal: what the AI suggested for a record (filled by F20; empty until then). Insert-only.
- app.review_decision: one of the PS (l) actions by an Analyst or Reviewer (owner decision 13 Dec). The author must be
  the transaction's user. The latest decision that is not a remark or evidence gives the record's state. Insert-only.
- app.approval: maker-checker for records and rule configs. A trigger works out the maker itself, checks that the
  checker is the transaction's user, an active Reviewer, and did not make any decision on the record since its last
  approval. Insert-only. Notices join in F14 (owner decision 13 Dec).
- app.flag_confirmation: a person confirms or rejects one rule outcome of a score run. It never changes the score.
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TYPES = [
    ("phishing", "Phishing website", "ஃபிஷிங் இணையதளம்"),
    ("fake_website", "Fake website", "போலி இணையதளம்"),
    ("impersonation", "Impersonation website", "ஆள்மாறாட்ட இணையதளம்"),
    ("fake_government", "Fake government website", "போலி அரசு இணையதளம்"),
    ("fake_banking_financial", "Fake banking/financial website", "போலி வங்கி / நிதி இணையதளம்"),
    ("fake_investment_trading", "Fake investment/trading website", "போலி முதலீடு / வர்த்தக இணையதளம்"),
    ("fake_loan", "Fake loan website", "போலி கடன் இணையதளம்"),
    ("fake_job_recruitment", "Fake job/recruitment website", "போலி வேலை / ஆட்சேர்ப்பு இணையதளம்"),
    ("fake_ecommerce_shopping", "Fake e-commerce/shopping website", "போலி மின்வணிக / ஷாப்பிங் இணையதளம்"),
    ("fake_customer_care", "Fake customer-care/support website", "போலி வாடிக்கையாளர் சேவை / உதவி இணையதளம்"),
    ("fake_service_provider", "Fake service-provider website", "போலி சேவை வழங்குநர் இணையதளம்"),
    ("fake_social_login", "Fake social-media/login page", "போலி சமூக ஊடக / உள்நுழைவுப் பக்கம்"),
    ("malware_download", "Malware/malicious download website", "தீம்பொருள் / தீங்கான பதிவிறக்க இணையதளம்"),
    ("scam_landing", "Scam/fraud landing page", "மோசடி இறங்கும் பக்கம்"),
    ("gambling_betting", "Gambling/betting-related website", "சூதாட்டம் / பந்தயம் தொடர்பான இணையதளம்"),
    ("illegal_content", "Illegal content website", "சட்டவிரோத உள்ளடக்க இணையதளம்"),
    ("fraudulent_payment", "Fraudulent payment website", "மோசடி கட்டண இணையதளம்"),
    ("crypto_scam", "Cryptocurrency/virtual-asset scam website", "கிரிப்டோகரன்சி / மெய்நிகர் சொத்து மோசடி இணையதளம்"),
    ("other_cyber_fraud", "Other cyber-fraud website", "பிற இணைய மோசடி இணையதளம்"),
    ("suspicious_undetermined", "Suspicious website – category undetermined",
     "சந்தேகத்திற்குரிய இணையதளம் – வகை தீர்மானிக்கப்படவில்லை"),
    ("benign_legitimate", "Benign/legitimate website", "தீங்கற்ற / முறையான இணையதளம்"),
]

UPGRADE = r"""
CREATE TYPE app.review_state AS ENUM ('ai_proposed', 'under_review', 'confirmed', 'rejected', 'modified',
                                      'needs_examination', 'benign_false_positive');
CREATE TYPE app.review_action AS ENUM ('accept', 'reject', 'modify', 'select_other_category',
                                       'requires_further_examination', 'mark_benign_false_positive', 'add_remark',
                                       'record_evidence');
CREATE TYPE app.flag_human_state AS ENUM ('pending', 'confirmed', 'rejected');

CREATE TABLE gov.website_type (
    code        text PRIMARY KEY CHECK (code ~ '^[a-z_]{3,40}$'),
    label_ps    text NOT NULL UNIQUE,
    label_ta    text NOT NULL,
    sort        smallint NOT NULL UNIQUE,
    is_official boolean NOT NULL,
    active      boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE gov.website_type IS 'PS (k) Website/URL Type, 21 classes verbatim. Tamil labels are drafts.';

CREATE TABLE app.record (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_id bigint NOT NULL REFERENCES app.complaint (id),
    indicator_id bigint NOT NULL REFERENCES app.indicator (id),
    batch_id     bigint NOT NULL REFERENCES app.batch (id),
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (complaint_id, indicator_id)
);
COMMENT ON TABLE app.record IS 'PS consolidated record: one complaint x one website (URL or domain) named in it.';
CREATE INDEX record_indicator ON app.record (indicator_id);

CREATE TABLE app.classification_proposal (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    record_id         bigint NOT NULL REFERENCES app.record (id),
    created_at        timestamptz NOT NULL DEFAULT now(),
    website_type_top3 jsonb NOT NULL CHECK (jsonb_typeof(website_type_top3) = 'array'
                                            AND jsonb_array_length(website_type_top3) BETWEEN 1 AND 3),
    fraud_type_top3   jsonb CHECK (fraud_type_top3 IS NULL OR jsonb_typeof(fraud_type_top3) = 'array'),
    confidence        numeric(4, 3) NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    abstained         boolean NOT NULL,
    signals_used      jsonb NOT NULL DEFAULT '{}',
    llm_call_id       bigint REFERENCES app.llm_call (id),
    is_synthetic      boolean NOT NULL
);
COMMENT ON TABLE app.classification_proposal IS 'AI suggestion for a record (F20). A recommendation only (PS (l)).';
CREATE INDEX classification_proposal_record ON app.classification_proposal (record_id, id DESC);

CREATE TABLE app.review_decision (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    record_id         bigint NOT NULL REFERENCES app.record (id),
    action            app.review_action NOT NULL,
    resulting_state   app.review_state NOT NULL,
    website_type_code text REFERENCES gov.website_type (code),
    proposal_id       bigint REFERENCES app.classification_proposal (id),
    remarks           text CHECK (length(remarks) BETWEEN 1 AND 2000),
    evidence_sha256   bytea[] NOT NULL DEFAULT '{}' CHECK (cardinality(evidence_sha256) <= 20),
    decided_by        uuid NOT NULL REFERENCES app.app_user (id),
    decided_at        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT review_action_gives_its_state CHECK (CASE action
        WHEN 'accept' THEN resulting_state = 'confirmed' AND proposal_id IS NOT NULL AND website_type_code IS NOT NULL
        WHEN 'reject' THEN resulting_state = 'rejected' AND proposal_id IS NOT NULL
        WHEN 'modify' THEN resulting_state = 'modified' AND proposal_id IS NOT NULL AND website_type_code IS NOT NULL
        WHEN 'select_other_category' THEN resulting_state = 'modified' AND website_type_code IS NOT NULL
        WHEN 'requires_further_examination' THEN resulting_state = 'needs_examination'
        WHEN 'mark_benign_false_positive' THEN resulting_state = 'benign_false_positive'
                                               AND website_type_code = 'benign_legitimate'
        WHEN 'add_remark' THEN remarks IS NOT NULL
        WHEN 'record_evidence' THEN cardinality(evidence_sha256) >= 1
    END)
);
COMMENT ON TABLE app.review_decision IS
  'One PS (l) action on a record. Latest action other than add_remark / record_evidence = the record state.';
CREATE INDEX review_decision_record ON app.review_decision (record_id, id DESC);

CREATE TABLE app.approval (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject_type text NOT NULL CHECK (subject_type IN ('record', 'rule_config')),
    subject_id   bigint NOT NULL,
    decision_id  bigint REFERENCES app.review_decision (id),
    maker_id     uuid NOT NULL REFERENCES app.app_user (id),
    checker_id   uuid NOT NULL REFERENCES app.app_user (id),
    decision     text NOT NULL CHECK (decision IN ('approved', 'returned')),
    remark       text CHECK (length(remark) BETWEEN 1 AND 2000),
    at           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT approval_maker_is_not_checker CHECK (maker_id <> checker_id),
    CONSTRAINT approval_return_says_why CHECK (decision = 'approved' OR remark IS NOT NULL),
    CONSTRAINT approval_record_names_its_decision CHECK ((subject_type = 'record') = (decision_id IS NOT NULL))
);
COMMENT ON TABLE app.approval IS 'Maker-checker. maker_id is set by the trigger from the subject, never by the caller.';
CREATE UNIQUE INDEX approval_once ON app.approval (subject_type, subject_id, coalesce(decision_id, 0))
    WHERE decision = 'approved';
CREATE INDEX approval_subject ON app.approval (subject_type, subject_id, id DESC);

CREATE TABLE app.flag_confirmation (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    flag_result_id bigint NOT NULL REFERENCES app.flag_result (id),
    state          app.flag_human_state NOT NULL CHECK (state <> 'pending'),
    remark         text CHECK (length(remark) BETWEEN 1 AND 2000),
    confirmed_by   uuid NOT NULL REFERENCES app.app_user (id),
    at             timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.flag_confirmation IS
  'A person confirms or rejects one rule outcome (PS (l) "Confirm individual red flags"). Never changes the score.';
CREATE INDEX flag_confirmation_flag ON app.flag_confirmation (flag_result_id, id DESC);

-- The person named on a row must be the person the API set for this transaction (SET LOCAL app.user_id).
CREATE FUNCTION app.require_transaction_user() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, app AS $$
DECLARE
    uid uuid := nullif(current_setting('app.user_id', true), '')::uuid;
    who uuid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
BEGIN
    IF uid IS NULL OR who IS DISTINCT FROM uid THEN
        RAISE EXCEPTION '% must be the transaction user', TG_ARGV[0];
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.app_user u WHERE u.id = who AND u.is_active AND u.role IN ('analyst', 'reviewer'))
    THEN
        RAISE EXCEPTION '% must be an active Analyst or Reviewer', TG_ARGV[0];
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION app.review_decision_check() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, app AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM unnest(NEW.evidence_sha256) e
               WHERE NOT EXISTS (SELECT 1 FROM app.artifact_blob b WHERE b.sha256 = e)) THEN
        RAISE EXCEPTION 'evidence must be stored files';
    END IF;
    IF NEW.proposal_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM app.classification_proposal p
                                                   WHERE p.id = NEW.proposal_id AND p.record_id = NEW.record_id) THEN
        RAISE EXCEPTION 'the proposal belongs to another record';
    END IF;
    IF NEW.action IN ('add_remark', 'record_evidence') THEN
        NEW.resulting_state := app.record_state(NEW.record_id);   -- a remark or evidence never changes the state
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION app.record_state(rid bigint) RETURNS app.review_state LANGUAGE sql STABLE AS $$
    SELECT coalesce(
        (SELECT d.resulting_state FROM app.review_decision d WHERE d.record_id = rid
           AND d.action NOT IN ('add_remark', 'record_evidence') ORDER BY d.id DESC LIMIT 1),
        CASE WHEN EXISTS (SELECT 1 FROM app.classification_proposal p WHERE p.record_id = rid)
             THEN 'ai_proposed'::app.review_state ELSE 'under_review'::app.review_state END)
$$;

CREATE TRIGGER review_decision_user BEFORE INSERT ON app.review_decision
    FOR EACH ROW EXECUTE FUNCTION app.require_transaction_user('decided_by');
CREATE TRIGGER review_decision_check BEFORE INSERT ON app.review_decision
    FOR EACH ROW EXECUTE FUNCTION app.review_decision_check();
CREATE TRIGGER flag_confirmation_user BEFORE INSERT ON app.flag_confirmation
    FOR EACH ROW EXECUTE FUNCTION app.require_transaction_user('confirmed_by');

CREATE FUNCTION app.flag_confirmation_check() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, app AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.flag_result f WHERE f.id = NEW.flag_result_id AND f.result IS NOT NULL) THEN
        RAISE EXCEPTION 'only a TRUE or FALSE rule outcome can be confirmed or rejected';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER flag_confirmation_check BEFORE INSERT ON app.flag_confirmation
    FOR EACH ROW EXECUTE FUNCTION app.flag_confirmation_check();

-- Maker-checker (DECISIONS C15). The maker is worked out here; whatever the caller wrote is replaced.
CREATE FUNCTION app.enforce_maker_checker() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, app, cfg AS $$
DECLARE
    uid     uuid := nullif(current_setting('app.user_id', true), '')::uuid;
    d       record;
    c       record;
    last_ok bigint;
BEGIN
    IF uid IS NULL OR NEW.checker_id IS DISTINCT FROM uid THEN
        RAISE EXCEPTION 'checker must be the transaction user';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.app_user u WHERE u.id = NEW.checker_id AND u.is_active) THEN
        RAISE EXCEPTION 'checker is not an active user';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.app_user u WHERE u.id = NEW.checker_id AND u.role = 'reviewer') THEN
        RAISE EXCEPTION 'checker must be a Reviewer';
    END IF;
    IF NEW.subject_type = 'record' THEN
        SELECT r.id, r.decided_by, r.resulting_state INTO d FROM app.review_decision r
         WHERE r.record_id = NEW.subject_id AND r.action NOT IN ('add_remark', 'record_evidence')
         ORDER BY r.id DESC LIMIT 1;
        IF d.id IS NULL OR d.resulting_state NOT IN ('confirmed', 'modified', 'rejected', 'benign_false_positive') THEN
            RAISE EXCEPTION 'nothing to approve: the record has no final decision';
        END IF;
        NEW.decision_id := d.id;
        NEW.maker_id := d.decided_by;
        last_ok := coalesce((SELECT max(a.decision_id) FROM app.approval a WHERE a.subject_type = 'record'
                              AND a.subject_id = NEW.subject_id AND a.decision = 'approved'), 0);
        IF EXISTS (SELECT 1 FROM app.review_decision r WHERE r.record_id = NEW.subject_id AND r.id > last_ok
                     AND r.action NOT IN ('add_remark', 'record_evidence') AND r.decided_by = NEW.checker_id) THEN
            RAISE EXCEPTION 'checker decided on this record since its last approval';
        END IF;
        IF NEW.decision = 'approved' AND last_ok = d.id THEN
            RAISE EXCEPTION 'nothing to approve: this decision is already approved';
        END IF;
    ELSE
        SELECT x.authored_by, x.state INTO c FROM cfg.rule_config x WHERE x.id = NEW.subject_id;
        IF c.authored_by IS NULL THEN
            RAISE EXCEPTION 'nothing to approve: no such rule config, or it has no author';
        END IF;
        IF c.state <> 'draft' THEN
            RAISE EXCEPTION 'nothing to approve: the rule config is not a draft';
        END IF;
        NEW.maker_id := c.authored_by;
        NEW.decision_id := NULL;
        IF NEW.checker_id = c.authored_by THEN
            RAISE EXCEPTION 'checker is the author of this rule config';
        END IF;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER approval_maker_checker BEFORE INSERT ON app.approval
    FOR EACH ROW EXECUTE FUNCTION app.enforce_maker_checker();

CREATE TRIGGER record_no_update_delete BEFORE UPDATE OR DELETE ON app.record
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER classification_proposal_no_update_delete BEFORE UPDATE OR DELETE ON app.classification_proposal
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER review_decision_no_update_delete BEFORE UPDATE OR DELETE ON app.review_decision
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER approval_no_update_delete BEFORE UPDATE OR DELETE ON app.approval
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER flag_confirmation_no_update_delete BEFORE UPDATE OR DELETE ON app.flag_confirmation
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER review_decision_no_truncate BEFORE TRUNCATE ON app.review_decision
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER approval_no_truncate BEFORE TRUNCATE ON app.approval
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER flag_confirmation_no_truncate BEFORE TRUNCATE ON app.flag_confirmation
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT ON gov.website_type TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON app.record, app.classification_proposal, app.review_decision, app.approval,
    app.flag_confirmation TO thadam_app;
GRANT SELECT ON app.record, app.classification_proposal, app.review_decision, app.approval, app.flag_confirmation
    TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.record) OR EXISTS (SELECT 1 FROM app.approval) THEN
        RAISE EXCEPTION 'refusing to downgrade: records or approvals exist';
    END IF;
END $$;
DROP TABLE app.flag_confirmation;
DROP TABLE app.approval;
DROP TABLE app.review_decision;
DROP TABLE app.classification_proposal;
DROP TABLE app.record;
DROP TABLE gov.website_type;
DROP FUNCTION app.enforce_maker_checker();
DROP FUNCTION app.flag_confirmation_check();
DROP FUNCTION app.review_decision_check();
DROP FUNCTION app.record_state(bigint);
DROP FUNCTION app.require_transaction_user();
DROP TYPE app.flag_human_state;
DROP TYPE app.review_action;
DROP TYPE app.review_state;
"""


def _run(sql: str, params=None) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql, params)


def upgrade() -> None:
    _run(UPGRADE)
    with op.get_bind().connection.cursor() as cur:
        cur.executemany("INSERT INTO gov.website_type (code, label_ps, label_ta, sort, is_official) "
                        "VALUES (%s, %s, %s, %s, true)", [(c, en, ta, i) for i, (c, en, ta) in enumerate(TYPES, 1)])


def downgrade() -> None:
    _run(DOWNGRADE)
