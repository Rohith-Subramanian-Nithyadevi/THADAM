"""F17: payment modes and payment infrastructure - PS (g), DATABASE_DESIGN §4.6.

- cfg.payment_mode: the 14 PS (g) modes, exact words.
- cfg.gateway: payment gateways THADAM can name. rbi_status says what an official list says about it; real gateways are
  seeded `unlisted` (= Requires Verification) because the owner has not supplied the RBI list or the I4C watch list yet.
- app.payment_scan: one analysis of one website visit. Insert-only. Reads saved files only; nothing is paid or submitted.
- app.payment_finding: one payment clue, with where it was seen and, for pictures, how sure the reading is. Insert-only.
- app.payment_link_visit: which visit followed which payment link to its landing page.
- capture_job.reason gains 'payment_link'.
- cfg.rule_config: the rule set THADAM ships can be replaced by the next shipped one (`shipped`), but only while the Wing
  still uses the shipped one; a rule set the Wing activated is never replaced (a person can save the shipped text,
  app/data/rule_config_v2.json, as a new draft).
"""

from pathlib import Path

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

BODY = Path(__file__).resolve().parents[2] / "app" / "data" / "rule_config_v2.json"
NOTE = ("PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Shipped with F17: the 16 payment rules and 'same payment identifiers used "
        "again' are now checked. Weights, levels and hard rules are unchanged.")


def _run(sql: str, args=None) -> None:
    op.get_bind().connection.driver_connection.execute(sql, args)


UPGRADE = """
CREATE TYPE app.payment_extractor AS ENUM ('text', 'dom', 'request', 'qr', 'ocr');

CREATE TABLE cfg.payment_mode (
    code     text PRIMARY KEY,
    label_ps text NOT NULL UNIQUE,
    label_ta text NOT NULL,
    sort     smallint NOT NULL UNIQUE
);
COMMENT ON TABLE cfg.payment_mode IS 'The 14 payment modes of PS (g), exact words and order. Tamil is a DRAFT.';
INSERT INTO cfg.payment_mode (code, label_ps, label_ta, sort) VALUES
    ('upi', 'UPI', 'UPI', 1),
    ('upi_qr', 'UPI QR', 'UPI QR', 2),
    ('bank_transfer', 'Bank account transfer', 'வங்கிக் கணக்குப் பரிமாற்றம்', 3),
    ('imps_neft_rtgs', 'IMPS/NEFT/RTGS', 'IMPS/NEFT/RTGS', 4),
    ('card', 'Debit/Credit Card', 'டெபிட்/கிரெடிட் அட்டை', 5),
    ('net_banking', 'Net Banking', 'இணைய வங்கிச் சேவை', 6),
    ('gateway', 'Payment gateway', 'கட்டண நுழைவாயில்', 7),
    ('wallet', 'Wallets', 'மின்-பணப்பைகள்', 8),
    ('crypto', 'Cryptocurrency/virtual digital assets', 'கிரிப்டோ/மெய்நிகர் டிஜிட்டல் சொத்துகள்', 9),
    ('gift_card', 'Gift cards/vouchers', 'பரிசு அட்டைகள்/வவுச்சர்கள்', 10),
    ('payment_link', 'Payment links', 'கட்டண இணைப்புகள்', 11),
    ('qr', 'QR-code based payments', 'QR குறியீட்டுக் கட்டணங்கள்', 12),
    ('international', 'International payment methods', 'சர்வதேசக் கட்டண முறைகள்', 13),
    ('other', 'Other payment mechanisms', 'பிற கட்டண முறைகள்', 14);

CREATE TABLE cfg.gateway (
    id             smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 80),
    domains        text[] NOT NULL CHECK (cardinality(domains) BETWEEN 1 AND 20),
    rbi_status     text NOT NULL CHECK (rbi_status IN ('rbi_authorised', 'i4c_illegal_watchlist', 'unlisted')),
    source_ref     text NOT NULL CHECK (length(source_ref) BETWEEN 1 AND 300),
    is_placeholder boolean NOT NULL DEFAULT true,
    active         boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE cfg.gateway IS
  'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. unlisted = no official list supplied yet: shown as Requires Verification. '
  'Lab entries are SYNTHETIC; real names and domains from general knowledge, owner to review.';
INSERT INTO cfg.gateway (name, domains, rbi_status, source_ref) VALUES
    ('Lab OkayPay (SYNTHETIC)', '{okaypay-lab.test}', 'rbi_authorised', 'SYNTHETIC lab entry; not a real RBI listing'),
    ('Lab ShadowPay (SYNTHETIC)', '{shadowpay-lab.test}', 'i4c_illegal_watchlist', 'SYNTHETIC lab entry; not a real I4C listing'),
    ('Razorpay', '{razorpay.com,rzp.io,razorpay.me}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('PayU', '{payu.in,payubiz.in}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('CCAvenue', '{ccavenue.com}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('Cashfree', '{cashfree.com}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('BillDesk', '{billdesk.com}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('Paytm', '{paytm.in,paytm.com,paytm.me}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('PhonePe', '{phonepe.com,phon.pe}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('Instamojo', '{instamojo.com,imjo.in}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('Stripe', '{stripe.com}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)'),
    ('PayPal', '{paypal.com,paypal.me}', 'unlisted', 'General knowledge; RBI status not checked (owner to supply the list)');

CREATE TABLE app.payment_scan (
    capture_id       bigint PRIMARY KEY REFERENCES app.capture (id),
    analysed_at      timestamptz NOT NULL DEFAULT now(),
    status           text NOT NULL CHECK (status IN ('ok', 'failed')),
    detail           text CHECK (length(detail) <= 300),
    analyser_version text NOT NULL,
    tool_versions    jsonb NOT NULL DEFAULT '{}',
    ocr_ran          boolean NOT NULL DEFAULT false,
    qr_seen          integer NOT NULL DEFAULT 0 CHECK (qr_seen >= 0),
    claims           jsonb NOT NULL DEFAULT '{}'
);
COMMENT ON TABLE app.payment_scan IS
  'One passive payment analysis of one website visit (saved files only). No row or failed = payment facts Unknown.';

CREATE TABLE app.payment_finding (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    capture_id      bigint NOT NULL REFERENCES app.payment_scan (capture_id),
    mode            text NOT NULL REFERENCES cfg.payment_mode (code),
    extractor       app.payment_extractor NOT NULL,
    identifier_id   bigint REFERENCES app.indicator (id),
    beneficiary_name text CHECK (length(beneficiary_name) BETWEEN 1 AND 200),
    gateway_id      smallint REFERENCES cfg.gateway (id),
    gateway_domain  text CHECK (length(gateway_domain) <= 253),
    qr_fields       jsonb,
    evidence_sha256 bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    quote           text CHECK (length(quote) <= 200),
    confidence      numeric(4, 3) CHECK (confidence BETWEEN 0 AND 1),
    CHECK (extractor <> 'ocr' OR confidence IS NOT NULL),
    CHECK (gateway_id IS NULL OR gateway_domain IS NOT NULL)
);
COMMENT ON TABLE app.payment_finding IS
  'One payment clue on one visit. evidence_sha256 = the saved file it was read from (or the QR cut-out). Insert-only.';
CREATE INDEX payment_finding_capture ON app.payment_finding (capture_id);
CREATE INDEX payment_finding_identifier ON app.payment_finding (identifier_id) WHERE identifier_id IS NOT NULL;

CREATE TABLE app.payment_link_visit (
    capture_id    bigint NOT NULL REFERENCES app.payment_scan (capture_id),
    link_url      text NOT NULL CHECK (length(link_url) BETWEEN 8 AND 4000),
    capture_job_id bigint NOT NULL REFERENCES app.capture_job (id),
    PRIMARY KEY (capture_id, link_url)
);
COMMENT ON TABLE app.payment_link_visit IS
  'A payment link on a page and the one visit of its landing page. Links found there are not followed. Insert-only.';

ALTER TABLE app.capture_job DROP CONSTRAINT capture_job_reason_check;
ALTER TABLE app.capture_job ADD CONSTRAINT capture_job_reason_check
    CHECK (reason IN ('first_seen', 'monitoring', 'analyst_request', 'payment_link'));
""" + "".join(f"""
CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON app.{t}
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
""" for t in ("payment_scan", "payment_finding", "payment_link_visit")) + """
GRANT SELECT ON cfg.payment_mode, cfg.gateway TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON app.payment_scan, app.payment_finding, app.payment_link_visit TO thadam_app;
GRANT SELECT ON app.payment_scan, app.payment_finding, app.payment_link_visit TO thadam_readonly;

-- Shipped rule sets. The app role cannot set `shipped` (no INSERT right on the column), so a person's draft still needs
-- an author and a different Reviewer.
ALTER TABLE cfg.rule_config ADD COLUMN shipped boolean NOT NULL DEFAULT false;
ALTER TABLE cfg.rule_config DISABLE TRIGGER rule_config_guard;
UPDATE cfg.rule_config SET shipped = true WHERE version = 1 AND authored_by IS NULL;
ALTER TABLE cfg.rule_config ENABLE TRIGGER rule_config_guard;
ALTER TABLE cfg.rule_config DROP CONSTRAINT rule_config_seed_only_without_author;
ALTER TABLE cfg.rule_config ADD CONSTRAINT rule_config_seed_only_without_author CHECK (shipped = (authored_by IS NULL));
ALTER TABLE cfg.rule_config DROP CONSTRAINT rule_config_active_needs_checker;
ALTER TABLE cfg.rule_config ADD CONSTRAINT rule_config_active_needs_checker
    CHECK (state = 'draft' OR shipped OR (activated_by IS NOT NULL AND activated_at IS NOT NULL));
REVOKE INSERT ON cfg.rule_config FROM thadam_app;
GRANT INSERT (version, body, authored_by, note) ON cfg.rule_config TO thadam_app;

CREATE FUNCTION cfg.ship_rule_config(new_body text, why text) RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    v integer;
BEGIN
    -- The Wing activated its own rule set: leave it alone. A person can save the shipped text as a new draft.
    IF NOT (SELECT shipped FROM cfg.rule_config WHERE state = 'active') THEN
        RETURN 0;
    END IF;
    SELECT max(version) + 1 INTO v FROM cfg.rule_config;
    UPDATE cfg.rule_config SET state = 'retired' WHERE state = 'active';
    INSERT INTO cfg.rule_config (version, body, state, note, shipped) VALUES (v, new_body, 'active', why, true);
    INSERT INTO app.score_job (indicator_id, reason)
        SELECT DISTINCT r.indicator_id, 'config_changed' FROM app.score_run r
        WHERE NOT EXISTS (SELECT 1 FROM app.score_job j WHERE j.indicator_id = r.indicator_id AND j.state = 'queued');
    RETURN v;
END $$;
COMMENT ON FUNCTION cfg.ship_rule_config IS
  'For migrations only: install a new shipped rule set. Replaces the active one only if that is also a shipped one.';
REVOKE ALL ON FUNCTION cfg.ship_rule_config FROM PUBLIC;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.payment_scan) OR EXISTS (SELECT 1 FROM app.score_run)
       OR (SELECT count(*) FROM cfg.rule_config) > 2 THEN
        RAISE EXCEPTION 'refusing to downgrade: payment scans, scores or other rule sets exist';
    END IF;
END $$;
DROP FUNCTION cfg.ship_rule_config(text, text);
ALTER TABLE cfg.rule_config DISABLE TRIGGER rule_config_guard;
ALTER TABLE cfg.rule DISABLE TRIGGER rule_no_update_delete;
DELETE FROM cfg.rule WHERE config_id IN (SELECT id FROM cfg.rule_config WHERE version = 2);
DELETE FROM cfg.rule_config WHERE version = 2;
UPDATE cfg.rule_config SET state = 'active' WHERE version = 1;
ALTER TABLE cfg.rule ENABLE TRIGGER rule_no_update_delete;
ALTER TABLE cfg.rule_config ENABLE TRIGGER rule_config_guard;
ALTER TABLE cfg.rule_config DROP CONSTRAINT rule_config_active_needs_checker;
ALTER TABLE cfg.rule_config DROP CONSTRAINT rule_config_seed_only_without_author;
ALTER TABLE cfg.rule_config DROP COLUMN shipped;
ALTER TABLE cfg.rule_config ADD CONSTRAINT rule_config_seed_only_without_author CHECK (authored_by IS NOT NULL OR version = 1);
ALTER TABLE cfg.rule_config ADD CONSTRAINT rule_config_active_needs_checker
    CHECK (state = 'draft' OR version = 1 OR (activated_by IS NOT NULL AND activated_at IS NOT NULL));
GRANT INSERT ON cfg.rule_config TO thadam_app;
DROP TABLE app.payment_link_visit;
DROP TABLE app.payment_finding;
DROP TABLE app.payment_scan;
DROP TABLE cfg.gateway;
DROP TABLE cfg.payment_mode;
DROP TYPE app.payment_extractor;
ALTER TABLE app.capture_job DROP CONSTRAINT capture_job_reason_check;
ALTER TABLE app.capture_job ADD CONSTRAINT capture_job_reason_check
    CHECK (reason IN ('first_seen', 'monitoring', 'analyst_request'));
"""


def upgrade() -> None:
    _run(UPGRADE)
    _run("SELECT cfg.ship_rule_config(%s, %s)", (BODY.read_text(encoding="utf-8"), NOTE))


def downgrade() -> None:
    _run(DOWNGRADE)
