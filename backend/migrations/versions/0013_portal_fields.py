"""Optional NCRP portal fields (owner decisions 14 Dec 2026; docs/NCRP_PORTAL_FIELDS.md, DECISIONS C29).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-14

Plain words:
- The input file may now be an XLSX with five sheets (layout A): Complaints (one row per complaint, as before),
  Payments, Crypto, Incident_Platforms and Suspects (zero or more rows each, joined by Acknowledgement_No).
  Every portal field is optional. A CSV or a one-sheet XLSX still works as before.
- Field names and value lists come from the owner's capture of the citizen form on cybercrime.gov.in (13 Dec 2026).
  PLACEHOLDER - NOT THE OFFICIAL SCHEMA: the portal shows what a citizen types, not the police download file.
- New complaint fields: Sub_Sub_Category, Lost_Money_INR, Lost_Crypto, Reported_By (new canonical fields and a
  second PLACEHOLDER mapping profile with the 25 old columns plus these four).
- Child rows are stored per complaint revision, insert-only. The victim's own payment details (the payment table is
  "Victim Account Details": the account the money left from, owner 14 Dec) and the victim's sender wallet are kept
  only as keyed hashes plus the last four characters, like the complainant's mobile. Card holder mobile and e-mail
  are not stored at all.
- narrative_lang no longer allows 'hi' (Hindi removed, owner 14 Dec, DECISIONS C28). Added NOT VALID, so revisions
  saved before are not rewritten; every new row is checked.
"""

import hashlib
import json

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

NEW_FIELDS = [  # (code, label, data_type, is_pii)
    ("Sub_Sub_Category", "Sub-sub-category", "text", False),
    ("Lost_Money_INR", "Have you lost money in INR (Yes / No)", "text", False),
    ("Lost_Crypto", "Have you lost crypto currency (Yes / No)", "text", False),
    ("Reported_By", "Who raised this complaint (Self / On behalf of someone known to me)", "text", False),
]
OLD_CODES = ["Acknowledgement_No", "Complaint_Date_Time", "Incident_Date_Time", "Category", "Sub_Category", "State",
             "District", "Police_Station", "Complainant_Name", "Complainant_Mobile", "Complainant_Email",
             "Suspect_Name", "Suspect_Mobile", "Suspect_Email", "Suspect_Website_URL", "Suspect_Social_Handle",
             "Suspect_Bank_Account", "Suspect_IFSC", "Suspect_UPI_ID", "Suspect_Wallet_ID", "Transaction_ID",
             "Transaction_Date", "Fraud_Amount", "Crime_Additional_Information", "Current_NCRP_Status"]
PROFILE_NAME = "Portal fields, Complaints sheet (PLACEHOLDER - NOT THE OFFICIAL SCHEMA, 14 Dec 2026)"


def _sql_list(values) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in values)


MODES = ["Credit Card", "Debit Card", "IMPS", "NEFT", "RTGS", "UPI", "Wallet"]
PLATFORMS = ["Email", "Facebook", "Instagram", "LinkedIn", "Mobile App", "Other", "Snapchat", "Telegram", "Twitter",
             "Website Url", "WhatsApp", "Youtube"]
DOC_TYPES = ["Bank Account Number", "Driving License", "Email", "Gov. Issued Card", "International Call",
             "Landline Call", "Mobile Number", "Other", "PAN Card", "Social Media Profile URL", "URL", "Voter Card",
             "WhatsApp Call"]
RAISED_BY = ["Self", "On behalf of someone known to me"]

UPGRADE = f"""
ALTER TABLE app.complaint_revision
    ADD COLUMN sub_sub_category text CHECK (length(sub_sub_category) <= 300),
    ADD COLUMN lost_money boolean,
    ADD COLUMN lost_crypto boolean,
    ADD COLUMN reported_by text CHECK (reported_by IN ({_sql_list(RAISED_BY)})),
    ADD COLUMN has_portal_children boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN app.complaint_revision.has_portal_children IS
  'True when the file had at least one Payments, Crypto, Incident_Platforms or Suspects row for this complaint.';

ALTER TABLE app.complaint_revision
    ADD CONSTRAINT narrative_lang_supported
    CHECK (narrative_lang IN ('en', 'ta', 'tanglish', 'mixed', 'unknown')) NOT VALID;

ALTER TABLE app.batch_row ADD COLUMN children jsonb CHECK (children IS NULL OR jsonb_typeof(children) = 'object');
COMMENT ON COLUMN app.batch_row.children IS
  'Staging: child sheet rows for this complaint by sheet name. Victim payment details already hashed and masked.';

CREATE TABLE app.revision_payment (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    n                     smallint NOT NULL CHECK (n BETWEEN 1 AND 200),
    mode                  text CHECK (mode IN ({_sql_list(MODES)})),
    bank                  text CHECK (length(bank) <= 200),
    wallet                text CHECK (length(wallet) <= 200),
    account_hmac          bytea CHECK (octet_length(account_hmac) = 32),
    account_last4         text CHECK (account_last4 ~ '^[0-9A-Za-z]{{1,4}}$'),
    wallet_id_hmac        bytea CHECK (octet_length(wallet_id_hmac) = 32),
    vpa_hmac              bytea CHECK (octet_length(vpa_hmac) = 32),
    vpa_handle            text CHECK (vpa_handle ~ '^[a-z0-9.\\-]{{2,64}}$'),
    transaction_id        text CHECK (length(transaction_id) <= 100),
    amount                numeric(14, 2),
    amount_raw            text CHECK (length(amount_raw) <= 100),
    transaction_date_raw  text CHECK (length(transaction_date_raw) <= 100),
    reference_no          text CHECK (length(reference_no) <= 100),
    card_first_six        text CHECK (card_first_six ~ '^[0-9]{{6}}$'),
    card_last_four        text CHECK (card_last_four ~ '^[0-9]{{4}}$'),
    card_length           smallint CHECK (card_length BETWEEN 12 AND 19),
    UNIQUE (complaint_revision_id, n)
);
COMMENT ON TABLE app.revision_payment IS
  'Portal "Victim Account Details" (PLACEHOLDER - NOT THE OFFICIAL SCHEMA). The account the money left from: '
  'the victim''s own, so only hashes and the last four characters are kept; vpa_handle is the part after @.';

CREATE TABLE app.revision_crypto (
    id                      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id   bigint NOT NULL REFERENCES app.complaint_revision (id),
    n                       smallint NOT NULL CHECK (n BETWEEN 1 AND 200),
    asset                   text CHECK (length(asset) <= 100),
    asset_quantity_raw      text CHECK (length(asset_quantity_raw) <= 100),
    current_value_inr       numeric(14, 2),
    network                 text CHECK (length(network) <= 100),
    victim_wallet_type      text CHECK (length(victim_wallet_type) <= 100),
    mode_of_transfer        text CHECK (length(mode_of_transfer) <= 100),
    victim_exchange         text CHECK (length(victim_exchange) <= 100),
    suspect_exchange        text CHECK (length(suspect_exchange) <= 100),
    sender_wallet_hmac      bytea CHECK (octet_length(sender_wallet_hmac) = 32),
    sender_wallet_last4     text CHECK (sender_wallet_last4 ~ '^[0-9A-Za-z]{{1,4}}$'),
    receiver_wallet         text CHECK (length(receiver_wallet) <= 200),
    transaction_hash        text CHECK (length(transaction_hash) <= 200),
    transfer_amount_inr     numeric(14, 2),
    transfer_date_raw       text CHECK (length(transfer_date_raw) <= 100),
    UNIQUE (complaint_revision_id, n)
);
COMMENT ON TABLE app.revision_crypto IS
  'Portal crypto transfer rows (PLACEHOLDER - NOT THE OFFICIAL SCHEMA). Sender wallet = victim, hashed.';

CREATE TABLE app.revision_platform (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    n                     smallint NOT NULL CHECK (n BETWEEN 1 AND 200),
    platform              text NOT NULL CHECK (platform IN ({_sql_list(PLATFORMS)})),
    identifier            text CHECK (length(identifier) <= 2048),
    platform_date_raw     text CHECK (length(platform_date_raw) <= 100),
    UNIQUE (complaint_revision_id, n)
);
COMMENT ON TABLE app.revision_platform IS
  'Portal "Where did the incident occur" rows (PLACEHOLDER - NOT THE OFFICIAL SCHEMA).';

CREATE TABLE app.revision_suspect (
    id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    complaint_revision_id bigint NOT NULL REFERENCES app.complaint_revision (id),
    n                     smallint NOT NULL CHECK (n BETWEEN 1 AND 200),
    suspect_name          text CHECK (length(suspect_name) <= 200),
    document_type         text CHECK (document_type IN ({_sql_list(DOC_TYPES)})),
    country_code          text CHECK (length(country_code) <= 60),
    id_number             text CHECK (length(id_number) <= 2048),
    UNIQUE (complaint_revision_id, n)
);
COMMENT ON TABLE app.revision_suspect IS
  'Portal suspect rows (PLACEHOLDER - NOT THE OFFICIAL SCHEMA). Never shown to the model except identifiers.';

CREATE INDEX revision_payment_rev ON app.revision_payment (complaint_revision_id);
CREATE INDEX revision_crypto_rev ON app.revision_crypto (complaint_revision_id);
CREATE INDEX revision_platform_rev ON app.revision_platform (complaint_revision_id);
CREATE INDEX revision_suspect_rev ON app.revision_suspect (complaint_revision_id);

GRANT SELECT, INSERT ON app.revision_payment, app.revision_crypto, app.revision_platform, app.revision_suspect
    TO thadam_app;
GRANT SELECT ON app.revision_payment, app.revision_crypto, app.revision_platform, app.revision_suspect
    TO thadam_readonly;
"""

DOWNGRADE = """
DROP TABLE app.revision_suspect;
DROP TABLE app.revision_platform;
DROP TABLE app.revision_crypto;
DROP TABLE app.revision_payment;
ALTER TABLE app.batch_row DROP COLUMN children;
ALTER TABLE app.complaint_revision DROP CONSTRAINT narrative_lang_supported;
ALTER TABLE app.complaint_revision DROP COLUMN has_portal_children, DROP COLUMN reported_by,
    DROP COLUMN lost_crypto, DROP COLUMN lost_money, DROP COLUMN sub_sub_category;
DELETE FROM gov.ncrp_canonical_field WHERE code IN ('Sub_Sub_Category', 'Lost_Money_INR', 'Lost_Crypto', 'Reported_By');
"""


def header_signature(headers) -> bytes:
    """Must match app.intake.header_signature."""
    return hashlib.sha256("\n".join(sorted(h.strip().casefold() for h in headers)).encode("utf-8")).digest()


def _run(sql: str, params=None) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql, params)


def upgrade() -> None:
    _run(UPGRADE)
    for code, label, data_type, is_pii in NEW_FIELDS:
        _run("INSERT INTO gov.ncrp_canonical_field (code, label, data_type, is_pii, sort) "
             "SELECT %s, %s, %s, %s, max(sort) + 1 FROM gov.ncrp_canonical_field", (code, label, data_type, is_pii))
    codes = OLD_CODES[:5] + ["Sub_Sub_Category"] + OLD_CODES[5:] + [c for c, *_ in NEW_FIELDS[1:]]
    _run("INSERT INTO gov.mapping_profile (name, header_signature, columns, is_placeholder) VALUES (%s, %s, %s, true)",
         (PROFILE_NAME, header_signature(codes), json.dumps({c: c for c in codes})))


def downgrade() -> None:
    _run("DELETE FROM gov.mapping_profile WHERE name = %s", (PROFILE_NAME,))
    _run(DOWNGRADE)
