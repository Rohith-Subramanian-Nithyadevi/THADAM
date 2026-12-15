"""Draft Section 79(3)(b) notices (F14, PS (o), DECISIONS C32).

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-15

Plain words:
- gov.notice_template = the justification wording, chosen by the category a person confirmed (never by the AI's
  suggestion). gov.legal_setting = the office name, citation, response period and direction. gov.legal_mapping = legal
  provisions per fraud type; it is empty until counsel supplies it, and THADAM never suggests a provision itself.
  All three are PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW.
- app.notice = one draft; app.notice_item = the records (websites) it covers, each with its sealed evidence bundle;
  app.notice_file = the DOCX and the PDF made from it; app.notice_job = the queue of the document worker.
- Two human decisions come first: a record can only go into a notice when its latest decision is confirmed or modified
  AND a different Reviewer approved that decision. The notice itself then needs its own approval, by a Reviewer who did
  not write it and who neither decided on nor approved any of its records. Triggers enforce all of this.
"""

from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

LEGAL = "PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW"

# code, website types, subject EN, subject TA, justification EN, justification TA. Plain facts only; no legal claim.
TEMPLATES = [
    ("impersonation", ["phishing", "fake_website", "impersonation", "fake_government", "fake_banking_financial",
                       "fake_social_login", "fake_customer_care", "fake_service_provider"],
     "Website that presents itself as another person or organisation",
     "வேறொரு நபர் அல்லது நிறுவனமாகத் தன்னைக் காட்டும் இணையதளம்",
     "The addresses in Annex A were named in complaints received by this office. After examination, an officer "
     "classified them as: {category}. The pages present themselves as an organisation or service that they are not, "
     "and ask visitors for information or payment on that basis.",
     "இணைப்பு அ-வில் உள்ள முகவரிகள் இந்த அலுவலகத்திற்கு வந்த புகார்களில் குறிப்பிடப்பட்டுள்ளன. ஆய்வுக்குப் பின் ஒரு "
     "அதிகாரி இவற்றை இவ்வாறு வகைப்படுத்தினார்: {category}. இந்தப் பக்கங்கள் தாங்கள் அல்லாத ஒரு நிறுவனம் அல்லது "
     "சேவையாகத் தங்களைக் காட்டி, அதன் அடிப்படையில் தகவல் அல்லது பணம் கேட்கின்றன."),
    ("financial", ["fake_investment_trading", "fake_loan", "fake_job_recruitment", "fake_ecommerce_shopping",
                   "scam_landing", "fraudulent_payment", "crypto_scam", "other_cyber_fraud"],
     "Website used to obtain money by deception", "ஏமாற்றிப் பணம் பெறப் பயன்படும் இணையதளம்",
     "The addresses in Annex A were named in complaints received by this office. After examination, an officer "
     "classified them as: {category}. The pages make offers to obtain money from visitors, and complaints report that "
     "what was offered was not provided.",
     "இணைப்பு அ-வில் உள்ள முகவரிகள் இந்த அலுவலகத்திற்கு வந்த புகார்களில் குறிப்பிடப்பட்டுள்ளன. ஆய்வுக்குப் பின் ஒரு "
     "அதிகாரி இவற்றை இவ்வாறு வகைப்படுத்தினார்: {category}. இந்தப் பக்கங்கள் பணம் பெறுவதற்காகச் சலுகைகளை "
     "வழங்குகின்றன; கூறியவை வழங்கப்படவில்லை என்று புகார்கள் தெரிவிக்கின்றன."),
    ("content", ["malware_download", "gambling_betting", "illegal_content"],
     "Website offering harmful or unlawful content or files",
     "தீங்கான அல்லது சட்டவிரோத உள்ளடக்கம் அல்லது கோப்புகளை வழங்கும் இணையதளம்",
     "The addresses in Annex A were named in complaints received by this office. After examination, an officer "
     "classified them as: {category}. The grounds on which this content is unlawful are to be completed by counsel.",
     "இணைப்பு அ-வில் உள்ள முகவரிகள் இந்த அலுவலகத்திற்கு வந்த புகார்களில் குறிப்பிடப்பட்டுள்ளன. ஆய்வுக்குப் பின் ஒரு "
     "அதிகாரி இவற்றை இவ்வாறு வகைப்படுத்தினார்: {category}. இந்த உள்ளடக்கம் எந்த அடிப்படையில் சட்டவிரோதமானது என்பதைச் "
     "சட்ட ஆலோசகர் பூர்த்தி செய்ய வேண்டும்."),
]

SETTINGS = [
    ("issuing_office", "PLACEHOLDER - name and address of the issuing office",
     "PLACEHOLDER - நோட்டீஸ் வழங்கும் அலுவலகத்தின் பெயர் மற்றும் முகவரி"),
    ("statutory_citation", "Section 79(3)(b), Information Technology Act, 2000",
     "பிரிவு 79(3)(b), தகவல் தொழில்நுட்பச் சட்டம், 2000"),
    ("response_period", "PLACEHOLDER - response period to be confirmed by counsel",
     "PLACEHOLDER - பதிலளிக்கும் கால அளவைச் சட்ட ஆலோசகர் உறுதி செய்ய வேண்டும்"),
    ("compliance_direction", "PLACEHOLDER - direction to be confirmed by counsel. Proposed: remove or disable access to "
     "the addresses listed in Annex A, keep the related records, and confirm in writing what was done.",
     "PLACEHOLDER - உத்தரவைச் சட்ட ஆலோசகர் உறுதி செய்ய வேண்டும். முன்மொழிவு: இணைப்பு அ-வில் உள்ள முகவரிகளை நீக்கவும் "
     "அல்லது அணுகலை முடக்கவும், தொடர்புடைய பதிவுகளைப் பாதுகாக்கவும், எடுத்த நடவடிக்கையை எழுத்துப்பூர்வமாகத் தெரிவிக்கவும்."),
]

UPGRADE = r"""
CREATE TABLE gov.notice_template (
    id               smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code             text NOT NULL CHECK (code ~ '^[a-z_]{3,40}$'),
    version          integer NOT NULL DEFAULT 1 CHECK (version > 0),
    website_types    text[] NOT NULL CHECK (cardinality(website_types) > 0),
    subject_en       text NOT NULL CHECK (length(subject_en) BETWEEN 1 AND 300),
    subject_ta       text NOT NULL CHECK (length(subject_ta) BETWEEN 1 AND 300),
    justification_en text NOT NULL CHECK (length(justification_en) BETWEEN 1 AND 5000),
    justification_ta text NOT NULL CHECK (length(justification_ta) BETWEEN 1 AND 5000),
    is_placeholder   boolean NOT NULL DEFAULT true,
    active           boolean NOT NULL DEFAULT true,
    UNIQUE (code, version)
);
COMMENT ON TABLE gov.notice_template IS
  'PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW. Justification wording per human-confirmed website type.';

CREATE TABLE gov.legal_setting (
    key            text PRIMARY KEY CHECK (key ~ '^[a-z_]{3,40}$'),
    value_en       text NOT NULL CHECK (length(value_en) BETWEEN 1 AND 2000),
    value_ta       text NOT NULL CHECK (length(value_ta) BETWEEN 1 AND 2000),
    is_placeholder boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE gov.legal_setting IS 'PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW. Values counsel must set (A10).';

CREATE TABLE gov.legal_mapping (
    id              smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fraud_type_code text NOT NULL REFERENCES gov.fraud_type (code),
    version         integer NOT NULL DEFAULT 1 CHECK (version > 0),
    provisions      text NOT NULL CHECK (length(btrim(provisions)) BETWEEN 1 AND 2000),
    is_placeholder  boolean NOT NULL DEFAULT true,
    reviewed_by     text CHECK (length(reviewed_by) BETWEEN 1 AND 200),
    active          boolean NOT NULL DEFAULT true,
    UNIQUE (fraud_type_code, version)
);
COMMENT ON TABLE gov.legal_mapping IS
  'PLACEHOLDER - DRAFT FOR LEGAL COUNSEL REVIEW. Fraud type -> legal provisions (A12). Empty until counsel gives it.';

CREATE TABLE app.notice (
    id                       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ref_no                   text NOT NULL UNIQUE CHECK (ref_no ~ '^THADAM-DRAFT-[0-9]{4}-[0-9]{6}$'),
    template_id              smallint NOT NULL REFERENCES gov.notice_template (id),
    addressee                jsonb NOT NULL CHECK (length(btrim(coalesce(addressee ->> 'name', ''))) > 0
                                                   AND length(btrim(coalesce(addressee ->> 'email', ''))) > 0),
    provisions               text NOT NULL CHECK (length(btrim(provisions)) BETWEEN 1 AND 2000),
    provisions_source        text NOT NULL CHECK (provisions_source IN ('officer', 'legal_mapping')),
    officer_name             text NOT NULL CHECK (btrim(officer_name) <> '' AND length(officer_name) <= 200),
    officer_rank             text NOT NULL CHECK (btrim(officer_rank) <> '' AND length(officer_rank) <= 200),
    authorisation_order_no   text NOT NULL CHECK (btrim(authorisation_order_no) <> ''
                                                  AND length(authorisation_order_no) <= 200),
    authorisation_order_date date NOT NULL,
    content_sha256           bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    created_by               uuid NOT NULL REFERENCES app.app_user (id),
    created_at               timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.notice IS
  'One draft notice. content_sha256 = the exact words (JSON); the DOCX and the PDF are both made from it.';

CREATE TABLE app.notice_item (
    notice_id   bigint NOT NULL REFERENCES app.notice (id),
    record_id   bigint NOT NULL REFERENCES app.record (id),
    decision_id bigint NOT NULL REFERENCES app.review_decision (id),
    bundle_id   bigint NOT NULL REFERENCES app.evidence_bundle (id),
    PRIMARY KEY (notice_id, record_id)
);
COMMENT ON TABLE app.notice_item IS 'A record in a notice, the approved decision it rests on and its evidence bundle.';
CREATE INDEX notice_item_record ON app.notice_item (record_id);

CREATE TABLE app.notice_file (
    notice_id     bigint PRIMARY KEY REFERENCES app.notice (id),
    docx_sha256   bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    pdf_sha256    bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    tool_versions jsonb NOT NULL,
    rendered_at   timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.notice_file IS 'The two files of a notice; the PDF is converted from the DOCX.';

CREATE TABLE app.notice_job (
    notice_id    bigint PRIMARY KEY REFERENCES app.notice (id),
    state        app.work_state NOT NULL DEFAULT 'queued',
    attempts     smallint NOT NULL DEFAULT 0,
    lease_until  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    last_error   text CHECK (length(last_error) <= 300)
);
COMMENT ON TABLE app.notice_job IS 'Queue of the document worker (doc-worker).';
CREATE INDEX notice_job_open ON app.notice_job (state, lease_until) WHERE state IN ('queued', 'leased');

-- The approved final decision of a record, or NULL: latest decision confirmed/modified AND approved (A3: two people).
CREATE FUNCTION app.approved_decision(rid bigint) RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, app AS $$
    SELECT d.id FROM app.review_decision d
     WHERE d.id = (SELECT max(x.id) FROM app.review_decision x WHERE x.record_id = rid
                     AND x.action NOT IN ('add_remark', 'record_evidence'))
       AND d.resulting_state IN ('confirmed', 'modified')
       AND (SELECT a.decision FROM app.approval a WHERE a.subject_type = 'record' AND a.decision_id = d.id
             ORDER BY a.id DESC LIMIT 1) = 'approved'
$$;

CREATE FUNCTION app.notice_item_check() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, app, gov AS $$
BEGIN
    NEW.decision_id := app.approved_decision(NEW.record_id);   -- worked out here, whatever the caller wrote
    IF NEW.decision_id IS NULL THEN
        RAISE EXCEPTION 'record % has no approved human decision', NEW.record_id;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.notice n JOIN gov.notice_template t ON t.id = n.template_id
                     JOIN app.review_decision d ON d.id = NEW.decision_id
                    WHERE n.id = NEW.notice_id AND d.website_type_code = ANY (t.website_types)) THEN
        RAISE EXCEPTION 'the template is not for the category a person confirmed on record %', NEW.record_id;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app.evidence_bundle b WHERE b.id = NEW.bundle_id AND b.record_id = NEW.record_id) THEN
        RAISE EXCEPTION 'the evidence bundle belongs to another record';
    END IF;
    IF EXISTS (SELECT 1 FROM app.notice_file f WHERE f.notice_id = NEW.notice_id) THEN
        RAISE EXCEPTION 'the notice is already written';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER notice_user BEFORE INSERT ON app.notice
    FOR EACH ROW EXECUTE FUNCTION app.require_transaction_user('created_by');
CREATE TRIGGER notice_item_check BEFORE INSERT ON app.notice_item
    FOR EACH ROW EXECUTE FUNCTION app.notice_item_check();

ALTER TABLE app.approval DROP CONSTRAINT approval_subject_type_check;
ALTER TABLE app.approval ADD CONSTRAINT approval_subject_type_check
    CHECK (subject_type IN ('record', 'rule_config', 'notice'));

@MAKER_CHECKER@

CREATE TRIGGER notice_no_update_delete BEFORE UPDATE OR DELETE ON app.notice
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER notice_no_truncate BEFORE TRUNCATE ON app.notice
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER notice_item_no_update_delete BEFORE UPDATE OR DELETE ON app.notice_item
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER notice_item_no_truncate BEFORE TRUNCATE ON app.notice_item
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER notice_file_no_update_delete BEFORE UPDATE OR DELETE ON app.notice_file
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER notice_file_no_truncate BEFORE TRUNCATE ON app.notice_file
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT ON gov.notice_template, gov.legal_setting, gov.legal_mapping TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON app.notice, app.notice_item, app.notice_file TO thadam_app;
GRANT SELECT, INSERT, UPDATE ON app.notice_job TO thadam_app;
GRANT USAGE ON SEQUENCE app.notice_id_seq TO thadam_app;  -- the number is part of the text, so it is taken first
GRANT SELECT ON app.notice, app.notice_item, app.notice_file, app.notice_job TO thadam_readonly;
"""

# The notice part added to the F12 trigger. Records and rule configs: the same text as migration 0011.
NOTICE_PART = """
    ELSIF NEW.subject_type = 'notice' THEN
        SELECT n.id, n.created_by INTO c FROM app.notice n WHERE n.id = NEW.subject_id;
        IF c.id IS NULL OR NOT EXISTS (SELECT 1 FROM app.notice_item i WHERE i.notice_id = c.id)
           OR NOT EXISTS (SELECT 1 FROM app.notice_file f WHERE f.notice_id = c.id) THEN
            RAISE EXCEPTION 'nothing to approve: no such notice, or its files are not ready';
        END IF;
        IF EXISTS (SELECT 1 FROM app.approval a WHERE a.subject_type = 'notice' AND a.subject_id = c.id
                     AND a.decision = 'approved') THEN
            RAISE EXCEPTION 'nothing to approve: this notice is already approved';
        END IF;
        IF NEW.decision = 'approved' AND EXISTS (SELECT 1 FROM app.notice_item i WHERE i.notice_id = c.id
                     AND app.approved_decision(i.record_id) IS DISTINCT FROM i.decision_id) THEN
            RAISE EXCEPTION 'records changed: a record in this notice has a newer decision';
        END IF;
        NEW.maker_id := c.created_by;
        NEW.decision_id := NULL;
        IF NEW.checker_id = c.created_by THEN
            RAISE EXCEPTION 'checker is the author of this notice';
        END IF;
        IF EXISTS (SELECT 1 FROM app.notice_item i JOIN app.review_decision r ON r.record_id = i.record_id
                    WHERE i.notice_id = c.id AND r.action NOT IN ('add_remark', 'record_evidence')
                      AND r.decided_by = NEW.checker_id)
           OR EXISTS (SELECT 1 FROM app.notice_item i JOIN app.approval a ON a.subject_type = 'record'
                       AND a.subject_id = i.record_id WHERE i.notice_id = c.id AND a.checker_id = NEW.checker_id) THEN
            RAISE EXCEPTION 'checker reviewed a record of this notice';
        END IF;
"""


def _old_function() -> str:
    """The F12 trigger function, taken from migration 0011 so there is only one copy of its text."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).with_name("0011_review.py")
    spec = importlib.util.spec_from_file_location("m0011", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    start = mod.UPGRADE.index("CREATE FUNCTION app.enforce_maker_checker()")
    end = mod.UPGRADE.index("END $$;", start) + len("END $$;")
    return mod.UPGRADE[start:end].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)


def _new_function() -> str:
    old = _old_function()
    marker = "\n    ELSE\n        SELECT x.authored_by"
    if old.count(marker) != 1:
        raise RuntimeError("migration 0011 changed: the notice part cannot be added")
    return old.replace(marker, NOTICE_PART + marker.lstrip("\n"))


DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.notice) THEN
        RAISE EXCEPTION 'refusing to downgrade: notices exist';
    END IF;
END $$;
DROP TABLE app.notice_job;
DROP TABLE app.notice_file;
DROP TABLE app.notice_item;
DROP TABLE app.notice;
DROP TABLE gov.legal_mapping;
DROP TABLE gov.legal_setting;
DROP TABLE gov.notice_template;
DROP FUNCTION app.notice_item_check();
ALTER TABLE app.approval DROP CONSTRAINT approval_subject_type_check;
ALTER TABLE app.approval ADD CONSTRAINT approval_subject_type_check CHECK (subject_type IN ('record', 'rule_config'));
"""


def _run(sql: str, params=None, many=False) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.executemany(sql, params) if many else cur.execute(sql, params)


def upgrade() -> None:
    _run(UPGRADE.replace("@MAKER_CHECKER@", _new_function()))
    _run("INSERT INTO gov.notice_template (code, website_types, subject_en, subject_ta, justification_en, "
         "justification_ta) VALUES (%s, %s, %s, %s, %s, %s)", TEMPLATES, many=True)
    _run("INSERT INTO gov.legal_setting (key, value_en, value_ta) VALUES (%s, %s, %s)", SETTINGS, many=True)


def downgrade() -> None:
    _run(DOWNGRADE)
    _run(_old_function())
    _run("DROP FUNCTION app.approved_decision(bigint)")
