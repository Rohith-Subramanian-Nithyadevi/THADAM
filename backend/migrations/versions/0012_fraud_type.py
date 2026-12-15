"""Fraud Type list (F12 addition, DATABASE_DESIGN §4.8, DECISIONS A5, C27k).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-13

Plain words:
- gov.fraud_category and gov.fraud_type: the owner's list (13 Dec 2026), 6 categories and 23 sub-categories, based on
  NCRP category names. Every row is PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Tamil labels are drafts.
- One extra row, `category_undetermined` (no category), is for when the AI abstains (PS (k) "category undetermined").
- app.review_decision gains `fraud_type_code`: allowed only for accept (the AI's choice), modify and select another
  category. Each decision states it again (or none); the latest decision that is not a remark or evidence counts.
"""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

NOTE = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA (owner's list, 13 Dec 2026)"

CATEGORIES = [
    ("online_financial_fraud", "Online Financial Fraud", "இணைய நிதி மோசடி"),
    ("online_social_media_crime", "Online and Social Media Related Crime",
     "இணையம் மற்றும் சமூக ஊடகம் தொடர்பான குற்றம்"),
    ("hacking_damage", "Hacking / Damage to Computer, Computer System, etc.",
     "ஹேக்கிங் / கணினி, கணினி அமைப்பு முதலியவற்றுக்குச் சேதம்"),
    ("cryptocurrency_crime", "Cryptocurrency Crime", "கிரிப்டோகரன்சி குற்றம்"),
    ("women_children_crime", "Crime Related to Women / Children", "பெண்கள் / குழந்தைகள் தொடர்பான குற்றம்"),
    ("other_ncrp_domains", "Other Recognized NCRP Domains", "பிற அங்கீகரிக்கப்பட்ட NCRP பிரிவுகள்"),
]

TYPES = [
    ("online_financial_fraud", "bec_email_takeover", "Business Email Compromise / Email Takeover",
     "வணிக மின்னஞ்சல் சமரசம் / மின்னஞ்சல் கைப்பற்றல்"),
    ("online_financial_fraud", "card_sim_swap", "Debit / Credit Card Fraud / SIM Swap Fraud",
     "டெபிட் / கிரெடிட் கார்டு மோசடி / சிம் மாற்று மோசடி"),
    ("online_financial_fraud", "demat_depository", "Demat / Depository Fraud", "டீமேட் / வைப்பக மோசடி"),
    ("online_financial_fraud", "e_wallet", "E-Wallet Related Fraud", "மின்-பணப்பை தொடர்பான மோசடி"),
    ("online_financial_fraud", "fraud_call_vishing", "Fraud Call / Vishing", "மோசடி அழைப்பு / விஷிங்"),
    ("online_financial_fraud", "internet_banking", "Internet Banking Related Fraud",
     "இணைய வங்கி தொடர்பான மோசடி"),
    ("online_financial_fraud", "upi", "UPI Related Frauds", "UPI தொடர்பான மோசடிகள்"),
    ("online_social_media_crime", "cheating_impersonation", "Cheating by Impersonation",
     "ஆள்மாறாட்டம் மூலம் ஏமாற்றுதல்"),
    ("online_social_media_crime", "bullying_stalking_sexting", "Cyber Bullying / Stalking / Sexting",
     "இணைய மிரட்டல் / பின்தொடர்தல் / பாலியல் செய்தி அனுப்புதல்"),
    ("online_social_media_crime", "fake_profile", "Fake / Impersonating Profile", "போலி / ஆள்மாறாட்ட சுயவிவரம்"),
    ("online_social_media_crime", "online_job_fraud", "Online Job Fraud", "இணைய வேலை மோசடி"),
    ("online_social_media_crime", "online_matrimonial_fraud", "Online Matrimonial Fraud", "இணைய திருமண மோசடி"),
    ("online_social_media_crime", "profile_hacking_identity_theft", "Profile Hacking / Identity Theft",
     "சுயவிவர ஹேக்கிங் / அடையாளத் திருட்டு"),
    ("online_social_media_crime", "provocative_speech", "Provocative Speech for Unlawful Acts",
     "சட்டவிரோதச் செயல்களுக்குத் தூண்டும் பேச்சு"),
    ("hacking_damage", "email_hacking", "Email Hacking", "மின்னஞ்சல் ஹேக்கிங்"),
    ("hacking_damage", "unauthorised_access_breach", "Unauthorised Access / Data Breach",
     "அங்கீகாரமற்ற அணுகல் / தரவு மீறல்"),
    ("cryptocurrency_crime", "cryptocurrency_fraud", "Cryptocurrency Fraud", "கிரிப்டோகரன்சி மோசடி"),
    ("women_children_crime", "cseam", "Child Sexual Exploitative and Abuse Material (CSEAM)",
     "குழந்தை பாலியல் சுரண்டல் மற்றும் துஷ்பிரயோகப் பொருள் (CSEAM)"),
    ("women_children_crime", "rgr_content", "Sexually explicit content such as Rape / Gang Rape (RGR) content",
     "பாலியல் வன்கொடுமை / கூட்டுப் பாலியல் வன்கொடுமை (RGR) போன்ற வெளிப்படையான பாலியல் உள்ளடக்கம்"),
    ("other_ncrp_domains", "ransomware", "Ransomware", "ரான்சம்வேர்"),
    ("other_ncrp_domains", "online_cyber_trafficking", "Online Cyber Trafficking", "இணையவழி ஆள் கடத்தல்"),
    ("other_ncrp_domains", "mobile_crimes", "Mobile Crimes", "கைபேசி குற்றங்கள்"),
    ("other_ncrp_domains", "any_other_cyber_crime", "Any Other Cyber Crime (Sub-category: Other)",
     "பிற இணையக் குற்றம் (துணைப் பிரிவு: பிற)"),
    (None, "category_undetermined", "Fraud type undetermined", "மோசடி வகை தீர்மானிக்கப்படவில்லை"),
]

UPGRADE = r"""
CREATE TABLE gov.fraud_category (
    code           text PRIMARY KEY CHECK (code ~ '^[a-z_]{3,40}$'),
    label          text NOT NULL UNIQUE,
    label_ta       text NOT NULL,
    sort           smallint NOT NULL UNIQUE,
    is_placeholder boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE gov.fraud_category IS
    'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Owner''s fraud categories (13 Dec 2026), based on NCRP names.';

CREATE TABLE gov.fraud_type (
    code           text PRIMARY KEY CHECK (code ~ '^[a-z_]{2,40}$'),
    category_code  text REFERENCES gov.fraud_category (code),
    label          text NOT NULL UNIQUE,
    label_ta       text NOT NULL,
    sort           smallint NOT NULL UNIQUE,
    is_placeholder boolean NOT NULL DEFAULT true,
    active         boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE gov.fraud_type IS
    'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Owner''s fraud sub-categories (13 Dec 2026); category_undetermined = abstain.';

ALTER TABLE app.review_decision ADD COLUMN fraud_type_code text REFERENCES gov.fraud_type (code);
ALTER TABLE app.review_decision ADD CONSTRAINT fraud_type_only_with_a_category CHECK (
    fraud_type_code IS NULL OR action IN ('accept', 'modify', 'select_other_category'));

GRANT SELECT ON gov.fraud_category, gov.fraud_type TO thadam_app, thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.review_decision WHERE fraud_type_code IS NOT NULL) THEN
        RAISE EXCEPTION 'decisions name a fraud type; refusing to drop the list';
    END IF;
END $$;
ALTER TABLE app.review_decision DROP CONSTRAINT fraud_type_only_with_a_category;
ALTER TABLE app.review_decision DROP COLUMN fraud_type_code;
DROP TABLE gov.fraud_type;
DROP TABLE gov.fraud_category;
"""


def upgrade() -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(UPGRADE)
        cur.executemany("INSERT INTO gov.fraud_category (code, label, label_ta, sort) "
                        "VALUES (%s, %s, %s, %s)", [(*c, i) for i, c in enumerate(CATEGORIES, 1)])
        cur.executemany("INSERT INTO gov.fraud_type (category_code, code, label, label_ta, sort) "
                        "VALUES (%s, %s, %s, %s, %s)", [(*t, i) for i, t in enumerate(TYPES, 1)])


def downgrade() -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(DOWNGRADE)
