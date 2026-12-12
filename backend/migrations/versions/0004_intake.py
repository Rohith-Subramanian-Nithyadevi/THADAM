"""Daily NCRP intake (F05): canonical fields, mapping profiles, batches, rows, complaints, work items.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12

Plain words (docs/DATABASE_DESIGN.md §4.2, §4.13, §10, §13):
- gov.ncrp_canonical_field: the column names THADAM understands. Seeded with the owner's Working Reference
  Schema: PLACEHOLDER - NOT THE OFFICIAL SCHEMA (DECISIONS A8).
- gov.mapping_profile: "this file header means that field". Picked automatically by the header signature
  (SHA-256 of the sorted, lower-cased headers). One placeholder profile is seeded.
- app.batch: one uploaded file. The file itself is never kept: only its hash, size, name and headers.
- app.batch_row: one data row. Complainant name/mobile/email are already keyed hashes + a mask. The
  narrative is staged here *encrypted* and cleared when the worker has copied it to complaint_revision.
- app.complaint / app.complaint_revision: one complaint per acknowledgement number, one revision per distinct
  content. Narrative only encrypted (narrative_enc).
- app.work_item: restartable steps with leases (one per batch for ingest).
- thadam_readonly gets no access to schema app at all (narratives, hashes).
"""

import hashlib

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# (code, label, data_type, is_pii). Order = the owner's Working Reference Schema.
FIELDS = [
    ("Acknowledgement_No", "Acknowledgement number / Complaint ID", "text", False),
    ("Complaint_Date_Time", "Complaint date and time", "datetime", False),
    ("Incident_Date_Time", "Incident date and time", "datetime", False),
    ("Category", "Category", "text", False),
    ("Sub_Category", "Sub-category", "text", False),
    ("State", "State", "text", False),
    ("District", "District", "text", False),
    ("Police_Station", "Police station", "text", False),
    ("Complainant_Name", "Complainant name", "text", True),
    ("Complainant_Mobile", "Complainant mobile", "phone", True),
    ("Complainant_Email", "Complainant e-mail", "email", True),
    ("Suspect_Name", "Suspect name", "text", False),
    ("Suspect_Mobile", "Suspect mobile", "phone", False),
    ("Suspect_Email", "Suspect e-mail", "email", False),
    ("Suspect_Website_URL", "Suspect website URL", "url", False),
    ("Suspect_Social_Handle", "Suspect social media handle", "text", False),
    ("Suspect_Bank_Account", "Suspect bank account", "text", False),
    ("Suspect_IFSC", "Suspect IFSC", "text", False),
    ("Suspect_UPI_ID", "Suspect UPI ID", "text", False),
    ("Suspect_Wallet_ID", "Suspect wallet ID", "text", False),
    ("Transaction_ID", "Transaction ID", "text", False),
    ("Transaction_Date", "Transaction date", "date", False),
    ("Fraud_Amount", "Fraud amount", "amount", False),
    ("Crime_Additional_Information", "Complaint narrative", "narrative", False),
    ("Current_NCRP_Status", "Current NCRP status", "text", False),
]


def header_signature(headers) -> bytes:
    """Must match app.intake.header_signature."""
    return hashlib.sha256("\n".join(sorted(h.strip().casefold() for h in headers)).encode("utf-8")).digest()


UPGRADE = r"""
CREATE TYPE app.batch_state AS ENUM ('received', 'mapping_required', 'queued', 'processing', 'completed',
                                     'completed_with_errors', 'failed');
CREATE TYPE app.row_state AS ENUM ('pending', 'quarantined', 'parsed', 'extracted', 'done', 'error');
CREATE TYPE app.work_state AS ENUM ('queued', 'leased', 'done', 'failed', 'dead');

CREATE TABLE gov.ncrp_canonical_field (
    code           text PRIMARY KEY CHECK (code ~ '^[A-Za-z][A-Za-z0-9_]{1,63}$'),
    label          text NOT NULL,
    data_type      text NOT NULL CHECK (data_type IN ('text', 'datetime', 'date', 'phone', 'email', 'url',
                                                      'amount', 'narrative')),
    is_pii         boolean NOT NULL,
    sort           smallint NOT NULL UNIQUE,
    is_placeholder boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE gov.ncrp_canonical_field IS
  'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Owner''s Working Reference Schema (DECISIONS A8).';

CREATE TABLE gov.mapping_profile (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name             text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 200),
    version          integer NOT NULL DEFAULT 1,
    header_signature bytea NOT NULL UNIQUE CHECK (octet_length(header_signature) = 32),
    columns          jsonb NOT NULL CHECK (jsonb_typeof(columns) = 'object'),
    is_placeholder   boolean NOT NULL,
    created_by       uuid REFERENCES app.app_user (id),
    created_at       timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE gov.mapping_profile IS
  'File header -> canonical field. columns: {"<header as in file>": "<canonical code or null>"}.';

CREATE TABLE app.batch (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_name          text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 200),
    file_sha256        bytea NOT NULL UNIQUE CHECK (octet_length(file_sha256) = 32),
    file_size          bigint NOT NULL CHECK (file_size > 0),
    header_list        text[] NOT NULL,
    mapping_profile_id bigint REFERENCES gov.mapping_profile (id),
    state              app.batch_state NOT NULL,
    row_count          integer NOT NULL DEFAULT 0,
    ok_count           integer NOT NULL DEFAULT 0,
    quarantined_count  integer NOT NULL DEFAULT 0,
    error_count        integer NOT NULL DEFAULT 0,
    uploaded_by        uuid NOT NULL REFERENCES app.app_user (id),
    uploaded_at        timestamptz NOT NULL DEFAULT now(),
    completed_at       timestamptz,
    is_synthetic       boolean NOT NULL,
    CONSTRAINT mapped_when_past_mapping CHECK (state IN ('received', 'mapping_required') OR mapping_profile_id IS NOT NULL)
);
COMMENT ON TABLE app.batch IS 'One uploaded daily file. The file itself is not kept (DECISIONS C5).';
CREATE INDEX batch_uploaded_at ON app.batch (uploaded_at DESC);

CREATE TABLE app.complaint (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ncrp_ack_no        text NOT NULL UNIQUE CHECK (length(ncrp_ack_no) BETWEEN 1 AND 64),
    latest_revision_id bigint,
    first_batch_id     bigint NOT NULL REFERENCES app.batch (id),
    is_synthetic       boolean NOT NULL
);

CREATE TABLE app.batch_row (
    id                     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id               bigint NOT NULL REFERENCES app.batch (id),
    row_no                 integer NOT NULL CHECK (row_no >= 2),
    row_sha256             bytea NOT NULL CHECK (octet_length(row_sha256) = 32),
    cells                  jsonb NOT NULL,
    ncrp_ack_no            text,
    complainant_name_hmac   bytea,
    complainant_mobile_hmac bytea,
    complainant_email_hmac  bytea,
    complainant_mobile_mask text CHECK (complainant_mobile_mask ~ '^\*{6}[0-9]{4}$'),
    narrative_enc          bytea,
    narrative_redactions   jsonb,
    narrative_lang         text,
    state                  app.row_state NOT NULL DEFAULT 'pending',
    quarantine_reason      text CHECK (length(quarantine_reason) <= 300),
    error                  text CHECK (length(error) <= 300),
    complaint_revision_id  bigint,
    UNIQUE (batch_id, row_no),
    CONSTRAINT quarantine_has_reason CHECK ((state = 'quarantined') = (quarantine_reason IS NOT NULL))
);
COMMENT ON COLUMN app.batch_row.cells IS
  'Non-personal cells by canonical field. Complainant columns are hashed (separate columns); no narrative.';
COMMENT ON COLUMN app.batch_row.narrative_enc IS
  'Staging only: encrypted narrative, set to NULL once copied to app.complaint_revision.';
CREATE INDEX batch_row_pending ON app.batch_row (batch_id, row_no) WHERE state = 'pending';

CREATE TABLE app.complaint_revision (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_id            bigint NOT NULL REFERENCES app.complaint (id),
    batch_row_id            bigint NOT NULL REFERENCES app.batch_row (id),
    row_sha256              bytea NOT NULL,
    complaint_datetime      timestamptz,
    incident_datetime       timestamptz,
    category                text,
    sub_category            text,
    state_name              text,
    district                text,
    police_station          text,
    complainant_name_hmac   bytea,
    complainant_mobile_hmac bytea,
    complainant_email_hmac  bytea,
    complainant_mobile_mask text,
    suspect_name            text,
    suspect_mobile          text,
    suspect_email           text,
    suspect_website_url     text,
    suspect_social_handle   text,
    suspect_bank_account    text,
    suspect_ifsc            text,
    suspect_upi_id          text,
    suspect_wallet_id       text,
    transaction_id          text,
    transaction_date_raw    text,
    fraud_amount            numeric(14, 2),
    fraud_amount_raw        text,
    narrative_enc           bytea,
    narrative_redactions    jsonb,
    narrative_cleared_at    timestamptz,
    narrative_lang          text CHECK (narrative_lang IN ('en', 'ta', 'hi', 'tanglish', 'mixed', 'unknown')),
    ncrp_status             text,
    created_at              timestamptz NOT NULL DEFAULT now(),
    UNIQUE (complaint_id, row_sha256)
);
COMMENT ON COLUMN app.complaint_revision.narrative_enc IS
  'Complainant''s own name/mobile/e-mail replaced by tokens, then encrypted (Fernet). May still contain other '
  'personal data (DATABASE_DESIGN §13).';
ALTER TABLE app.complaint ADD CONSTRAINT complaint_latest_fk
    FOREIGN KEY (latest_revision_id) REFERENCES app.complaint_revision (id);
ALTER TABLE app.batch_row ADD CONSTRAINT batch_row_revision_fk
    FOREIGN KEY (complaint_revision_id) REFERENCES app.complaint_revision (id);

CREATE TABLE app.work_item (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    stage        text NOT NULL CHECK (stage ~ '^[a-z_]{2,32}$'),
    subject_type text NOT NULL,
    subject_id   bigint NOT NULL,
    state        app.work_state NOT NULL DEFAULT 'queued',
    attempts     smallint NOT NULL DEFAULT 0,
    max_attempts smallint NOT NULL DEFAULT 3,
    lease_owner  text,
    lease_until  timestamptz,
    last_error   text CHECK (length(last_error) <= 300),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (stage, subject_type, subject_id)
);
CREATE INDEX work_item_open ON app.work_item (state, lease_until) WHERE state IN ('queued', 'leased');

GRANT SELECT ON gov.ncrp_canonical_field TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON gov.mapping_profile TO thadam_app;
GRANT SELECT ON gov.mapping_profile TO thadam_readonly;
GRANT SELECT, INSERT, UPDATE ON app.batch, app.batch_row, app.complaint, app.work_item TO thadam_app;
GRANT SELECT, INSERT ON app.complaint_revision TO thadam_app;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.batch) THEN
        RAISE EXCEPTION 'refusing to downgrade: intake tables have batches';
    END IF;
END $$;
DROP TABLE app.work_item;
ALTER TABLE app.batch_row DROP CONSTRAINT batch_row_revision_fk;
ALTER TABLE app.complaint DROP CONSTRAINT complaint_latest_fk;
DROP TABLE app.complaint_revision;
DROP TABLE app.batch_row;
DROP TABLE app.complaint;
DROP TABLE app.batch;
DROP TABLE gov.mapping_profile;
DROP TABLE gov.ncrp_canonical_field;
DROP TYPE app.work_state;
DROP TYPE app.row_state;
DROP TYPE app.batch_state;
"""


def _run(sql: str, params=None) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql, params)


def upgrade() -> None:
    import json

    _run(UPGRADE)
    for sort, (code, label, data_type, is_pii) in enumerate(FIELDS, start=1):
        _run("INSERT INTO gov.ncrp_canonical_field (code, label, data_type, is_pii, sort) VALUES (%s, %s, %s, %s, %s)",
             (code, label, data_type, is_pii, sort))
    codes = [f[0] for f in FIELDS]
    _run("INSERT INTO gov.mapping_profile (name, header_signature, columns, is_placeholder) VALUES (%s, %s, %s, true)",
         ("Working Reference Schema (PLACEHOLDER - NOT THE OFFICIAL SCHEMA)", header_signature(codes),
          json.dumps({c: c for c in codes})))


def downgrade() -> None:
    _run(DOWNGRADE)
