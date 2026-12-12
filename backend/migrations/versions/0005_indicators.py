"""Indicators and sightings (F06, tier-1 extraction).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12

Plain words (docs/DATABASE_DESIGN.md §3.1, §4.3):
- app.indicator: one distinct thing (a URL, a domain, a phone, a UPI ID...), stored once however many
  complaints mention it. `value_norm` is the normalised value used to find repeats.
- app.sighting: one mention of an indicator in one complaint revision: which field, where in the text, an
  encrypted snippet around it, which extractor and rule found it. The role (suspect's, victim's...) stays
  'unknown' until F07. Append-only for the app role.
- app.extraction: "this revision was read by rules version V". It makes the worker restartable: a crash
  between chunks resumes with the revisions not yet marked.
- Files saved before this migration get an 'extract' work item here; the reaper (every 60 s) sends them to
  the worker, so nothing already ingested is left unread.
Columns for page captures and model calls (capture_id, llm_call_id) are added by the features that create
those tables (F07, F09); until then every sighting comes from a complaint revision.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TYPE app.indicator_type AS ENUM (
    'url', 'domain', 'ip', 'email', 'phone', 'social_profile_url', 'instagram_handle', 'facebook_profile',
    'telegram_handle', 'whatsapp', 'upi_vpa', 'bank_account', 'ifsc', 'crypto_wallet', 'payment_link',
    'other_identifier',
    'asn', 'nameserver', 'certificate', 'registrar', 'gateway', 'page_fingerprint', 'favicon_hash', 'analytics_id');
CREATE TYPE app.extractor_kind AS ENUM ('structured_field', 'regex', 'ner', 'llm', 'capture', 'enrichment', 'analyst');
CREATE TYPE app.indicator_role AS ENUM ('scam_site', 'scam_contact', 'payment_destination', 'victim_own',
    'legitimate_reference', 'evidence_link', 'unknown');

CREATE TABLE app.indicator (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type          app.indicator_type NOT NULL,
    value_norm    text NOT NULL CHECK (length(value_norm) BETWEEN 1 AND 2048),
    value_display text NOT NULL CHECK (length(value_display) BETWEEN 1 AND 2048),
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    is_synthetic  boolean NOT NULL,
    UNIQUE (type, value_norm)
);
COMMENT ON TABLE app.indicator IS
  'One distinct indicator. Values come from untrusted complaint text: show as text, never as a live link.';
COMMENT ON COLUMN app.indicator.value_display IS 'As first written (a defanged hxxp://x[.]y stays defanged).';
COMMENT ON COLUMN app.indicator.is_synthetic IS 'False as soon as any non-SYNTHETIC complaint mentions it.';

CREATE TABLE app.sighting (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id          bigint NOT NULL REFERENCES app.indicator (id),
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    source_field          text NOT NULL CHECK (source_field ~ '^[a-z_]{2,40}$'),
    span_start            integer,
    span_end              integer,
    snippet_enc           bytea,
    extractor             app.extractor_kind NOT NULL,
    rule                  text NOT NULL CHECK (rule ~ '^[a-z0-9_.-]{1,40}$'),
    rules_version         text NOT NULL CHECK (length(rules_version) BETWEEN 1 AND 40),
    role                  app.indicator_role NOT NULL DEFAULT 'unknown',
    role_confidence       numeric(4, 3) CHECK (role_confidence BETWEEN 0 AND 1),
    created_at            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT sighting_span CHECK ((span_start IS NULL AND span_end IS NULL)
                                    OR (span_start >= 0 AND span_end > span_start))
);
COMMENT ON COLUMN app.sighting.snippet_enc IS
  'About 60 characters either side of the span, from the redacted complaint text, encrypted like it.';
CREATE UNIQUE INDEX sighting_once ON app.sighting
    (complaint_revision_id, indicator_id, source_field, coalesce(span_start, -1));
CREATE INDEX sighting_indicator ON app.sighting (indicator_id);

CREATE TABLE app.extraction (
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    rules_version         text NOT NULL CHECK (length(rules_version) BETWEEN 1 AND 40),
    extracted_at          timestamptz NOT NULL DEFAULT now(),
    sighting_count        integer NOT NULL CHECK (sighting_count >= 0),
    PRIMARY KEY (complaint_revision_id, rules_version)
);

GRANT SELECT, INSERT ON app.indicator, app.sighting, app.extraction TO thadam_app;
GRANT UPDATE (last_seen_at, is_synthetic) ON app.indicator TO thadam_app;

INSERT INTO app.work_item (stage, subject_type, subject_id)
SELECT 'extract', 'batch', id FROM app.batch WHERE state IN ('completed', 'completed_with_errors') AND ok_count > 0
ON CONFLICT (stage, subject_type, subject_id) DO NOTHING;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.indicator) THEN
        RAISE EXCEPTION 'refusing to downgrade: indicators exist';
    END IF;
END $$;
DELETE FROM app.work_item WHERE stage = 'extract';  -- queue entries only; no complaint data
DROP TABLE app.extraction;
DROP TABLE app.sighting;
DROP TABLE app.indicator;
DROP TYPE app.indicator_role;
DROP TYPE app.extractor_kind;
DROP TYPE app.indicator_type;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
