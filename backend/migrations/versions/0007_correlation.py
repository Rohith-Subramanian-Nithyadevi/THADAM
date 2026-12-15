"""Correlation: domain parts, status facts with precedence, look-alikes (F08, ARCHITECTURE step S3).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.3, §4.12, §7):
- app.domain / app.url: the parts of each domain and URL indicator (registrable name from the Public Suffix List,
  the name without its ending, the ending, the readable form of an international name, the homoglyph skeleton).
  Written once per indicator; the app cannot change them.
- app.indicator_status_fact: one status claim about an indicator, with its source and plain reason. F08 writes
  "previously_reported" (seen in an earlier batch) and "whitelisted_benign" (allow-list). Blacklisted, under
  monitoring and previously actioned come from later features through the same table.
- app.primary_status() / app.status_tags(): ONE primary status by cfg.status_precedence (higher rank wins); the other
  active statuses are tags. Whitelisted wins only when no active fact ranked 30 or more exists, so an allow-list
  never hides intelligence. With no active fact the status is "new".
- app.lookalike_match: "this new domain resembles that known one": which method fired and its score (0-1). The
  known one is either another domain seen in complaints (matched_indicator_id) or a brand's genuine site (brand_id);
  exactly one of the two. Change from the design: brand sites are not indicators, so matched_indicator_id may be NULL
  and matched_domain holds the registrable name compared.
- cfg.brand / cfg.allow_list_entry: PLACEHOLDER configuration. Only SYNTHETIC lab brands are seeded; the real brand
  list and allow-list must come from the Wing (not in the PS).
- Batches whose extraction finished before this migration get a 'correlate' work item; the reaper sends them.
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TYPE app.correlation_status AS ENUM ('new', 'previously_reported', 'blacklisted', 'under_monitoring',
    'previously_actioned', 'whitelisted_benign');
CREATE TYPE app.lookalike_method AS ENUM ('tld_variant', 'edit_distance', 'jaro_winkler', 'confusable_skeleton',
    'brand_lure', 'permutation', 'html_tlsh', 'screenshot_phash');

CREATE TABLE app.domain (
    indicator_id bigint PRIMARY KEY REFERENCES app.indicator (id),
    registrable  text NOT NULL CHECK (length(registrable) BETWEEN 1 AND 253),
    label        text NOT NULL CHECK (length(label) BETWEEN 1 AND 253),
    suffix       text NOT NULL CHECK (length(suffix) BETWEEN 1 AND 253),
    unicode_form text NOT NULL CHECK (length(unicode_form) BETWEEN 1 AND 253),
    skeleton     text NOT NULL CHECK (length(skeleton) BETWEEN 1 AND 1000),
    label_len    smallint NOT NULL CHECK (label_len > 0),
    psl_version  text NOT NULL CHECK (length(psl_version) BETWEEN 1 AND 40)
);
COMMENT ON COLUMN app.domain.label IS 'Registrable name minus its suffix (sbi-kyc for sbi-kyc.top): the look-alike key.';
COMMENT ON COLUMN app.domain.skeleton IS 'Unicode confusables skeleton of the readable label, lower case (D5).';
CREATE INDEX domain_label_trgm ON app.domain USING gin (label gin_trgm_ops);
CREATE INDEX domain_label ON app.domain (label);
CREATE INDEX domain_skeleton ON app.domain (skeleton);
CREATE INDEX domain_registrable ON app.domain (registrable);

CREATE TABLE app.url (
    indicator_id bigint PRIMARY KEY REFERENCES app.indicator (id),
    domain_id    bigint REFERENCES app.domain (indicator_id),
    scheme       text NOT NULL CHECK (scheme ~ '^[a-z][a-z0-9+.-]{0,19}$'),
    host         text NOT NULL CHECK (length(host) BETWEEN 1 AND 253),
    path         text NOT NULL CHECK (length(path) <= 2048),
    query_kept   text CHECK (length(query_kept) <= 2048)
);
COMMENT ON COLUMN app.url.domain_id IS 'The host''s domain indicator; NULL when the host is an IP address.';

CREATE TABLE app.indicator_status_fact (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id bigint NOT NULL REFERENCES app.indicator (id),
    status       app.correlation_status NOT NULL,
    source       text NOT NULL CHECK (source ~ '^[a-z_]{2,40}(:[A-Za-z0-9._-]{1,60})?$'),
    reason       text NOT NULL CHECK (length(reason) BETWEEN 1 AND 300),
    valid_from   timestamptz NOT NULL DEFAULT now(),
    valid_to     timestamptz,
    created_by   uuid REFERENCES app.app_user (id),
    CHECK (status <> 'new'),
    CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
COMMENT ON TABLE app.indicator_status_fact IS
  'One status claim with its source. "new" is never stored: it is the status when no active fact exists.';
CREATE UNIQUE INDEX status_fact_once ON app.indicator_status_fact (indicator_id, status, source) WHERE valid_to IS NULL;
CREATE INDEX status_fact_indicator ON app.indicator_status_fact (indicator_id) WHERE valid_to IS NULL;

CREATE TABLE cfg.status_precedence (
    status app.correlation_status PRIMARY KEY,
    rank   smallint NOT NULL UNIQUE CHECK (rank BETWEEN 1 AND 100)
);
INSERT INTO cfg.status_precedence VALUES
    ('blacklisted', 60), ('previously_actioned', 50), ('under_monitoring', 40), ('previously_reported', 30),
    ('whitelisted_benign', 20), ('new', 10);

CREATE TABLE cfg.brand (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          text NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 200),
    keywords      text[] NOT NULL DEFAULT '{}',
    legit_domains text[] NOT NULL,
    sector        text NOT NULL CHECK (length(sector) BETWEEN 1 AND 60),
    is_synthetic  boolean NOT NULL,
    active        boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE cfg.brand IS 'PLACEHOLDER - NOT THE OFFICIAL LIST. Brands and their genuine sites, for look-alikes.';

CREATE TABLE cfg.allow_list_entry (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('domain')),
    value_norm   text NOT NULL CHECK (length(value_norm) BETWEEN 1 AND 253),
    brand_id     bigint REFERENCES cfg.brand (id),
    source       text NOT NULL CHECK (length(source) BETWEEN 1 AND 100),
    added_by     uuid REFERENCES app.app_user (id),
    is_synthetic boolean NOT NULL,
    active       boolean NOT NULL DEFAULT true,
    UNIQUE (kind, value_norm)
);
COMMENT ON TABLE cfg.allow_list_entry IS
  'PLACEHOLDER - NOT THE OFFICIAL LIST. A domain entry matches the registrable name or the exact host.';

-- SYNTHETIC lab brands only (the .test names used by the scam lab and the SYNTHETIC eval sets).
INSERT INTO cfg.brand (name, keywords, legit_domains, sector, is_synthetic) VALUES
    ('SYNTHETIC LabBank', '{labbank}', '{labbank-official.test}', 'bank', true),
    ('SYNTHETIC TN Transport', '{tn-transport}', '{tn-transport-official.test}', 'government', true);
INSERT INTO cfg.allow_list_entry (kind, value_norm, brand_id, source, is_synthetic)
SELECT 'domain', d, b.id, 'SYNTHETIC lab seed (F08)', true FROM cfg.brand b, unnest(b.legit_domains) AS d;

CREATE TABLE app.lookalike_match (
    id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id         bigint NOT NULL REFERENCES app.indicator (id),
    matched_indicator_id bigint REFERENCES app.indicator (id),
    brand_id             bigint REFERENCES cfg.brand (id),
    matched_domain       text NOT NULL CHECK (length(matched_domain) BETWEEN 1 AND 253),
    method               app.lookalike_method NOT NULL,
    score                numeric(5, 4) NOT NULL CHECK (score BETWEEN 0 AND 1),
    computed_at          timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(matched_indicator_id, brand_id) = 1),
    CHECK (matched_indicator_id IS NULL OR matched_indicator_id <> indicator_id),
    UNIQUE (indicator_id, matched_domain, method)
);
COMMENT ON TABLE app.lookalike_match IS 'A domain resembles a known one: which similarity fired (always shown) and its score.';
CREATE INDEX lookalike_matched ON app.lookalike_match (matched_indicator_id);

CREATE FUNCTION app.primary_status(p_indicator bigint) RETURNS app.correlation_status
LANGUAGE sql STABLE AS $$
    WITH f AS (
        SELECT DISTINCT s.status, p.rank FROM app.indicator_status_fact s
        JOIN cfg.status_precedence p ON p.status = s.status
        WHERE s.indicator_id = p_indicator AND s.valid_to IS NULL
    )
    SELECT coalesce(
        (SELECT 'whitelisted_benign'::app.correlation_status FROM f WHERE f.status = 'whitelisted_benign'
         AND NOT EXISTS (SELECT 1 FROM f g WHERE g.status <> 'whitelisted_benign' AND g.rank >= 30)),
        (SELECT f.status FROM f WHERE f.status <> 'whitelisted_benign' ORDER BY f.rank DESC LIMIT 1),
        'new')
$$;
COMMENT ON FUNCTION app.primary_status(bigint) IS
  'The one status shown: highest cfg.status_precedence rank among active facts; whitelisted only with no fact ranked 30+.';

CREATE FUNCTION app.status_tags(p_indicator bigint) RETURNS app.correlation_status[]
LANGUAGE sql STABLE AS $$
    SELECT coalesce(array_agg(t.status ORDER BY t.rank DESC), '{}') FROM (
        SELECT DISTINCT s.status, p.rank FROM app.indicator_status_fact s
        JOIN cfg.status_precedence p ON p.status = s.status
        WHERE s.indicator_id = p_indicator AND s.valid_to IS NULL AND s.status <> app.primary_status(p_indicator)
    ) t
$$;

GRANT SELECT, INSERT ON app.domain, app.url, app.indicator_status_fact, app.lookalike_match TO thadam_app;
GRANT SELECT ON cfg.status_precedence, cfg.brand, cfg.allow_list_entry TO thadam_app;
GRANT EXECUTE ON FUNCTION app.primary_status(bigint), app.status_tags(bigint) TO thadam_app;

INSERT INTO app.work_item (stage, subject_type, subject_id)
SELECT 'correlate', 'batch', subject_id FROM app.work_item WHERE stage = 'extract' AND state = 'done'
ON CONFLICT (stage, subject_type, subject_id) DO NOTHING;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.indicator_status_fact) OR EXISTS (SELECT 1 FROM app.lookalike_match) THEN
        RAISE EXCEPTION 'refusing to downgrade: status facts or look-alike matches exist';
    END IF;
END $$;
DELETE FROM app.work_item WHERE stage = 'correlate';  -- queue entries only; no complaint data
DROP FUNCTION app.status_tags(bigint);
DROP FUNCTION app.primary_status(bigint);
DROP TABLE app.lookalike_match;
DROP TABLE cfg.allow_list_entry;
DROP TABLE cfg.brand;
DROP TABLE cfg.status_precedence;
DROP TABLE app.indicator_status_fact;
DROP TABLE app.url;
DROP TABLE app.domain;
DROP TYPE app.lookalike_method;
DROP TYPE app.correlation_status;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
