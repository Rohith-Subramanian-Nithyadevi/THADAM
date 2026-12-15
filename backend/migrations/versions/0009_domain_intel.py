"""Domain intelligence (F10, PS section (e), DECISIONS C25).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.5):
- app.lookup_status: how one lookup went. Only "ok" and "no_record" are answers; every other value means the field
  is Unknown, with the reason kept beside it. There is deliberately no "not found" value (PS (f) reserves "Not Found"
  for blacklist checks where every current source answered).
- cfg.cdn_marker: names that show a site sits behind a CDN or proxy service (a CNAME ending, or a word in the network
  owner's name). PLACEHOLDER: the lab entry is SYNTHETIC; the others are common CDN names from general knowledge,
  for the owner to review.
- app.enrich_job: one requested lookup of one domain; also the queue (queued -> leased -> done / failed).
- app.dns_snapshot, app.registration_snapshot (RDAP + WHOIS merged, with the source of each field and every
  disagreement), app.ip_snapshot: one row per lookup, never changed. Together they are our own DNS/IP history, the
  "authorised source" for PS (e) "Historical DNS/IP information". Raw RDAP and WHOIS answers are kept as files.
- Design change: ip_snapshot is keyed by the address (inet), not by an indicator, because resolved addresses are
  not indicators from a complaint. tls_snapshot is not built: the certificate comes from the F09 capture.
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TYPE app.lookup_status AS ENUM ('ok', 'no_record', 'timeout', 'error', 'refused', 'offline', 'switched_off',
    'not_built', 'skipped');
COMMENT ON TYPE app.lookup_status IS
  'ok and no_record are answers; every other value makes the field Unknown (reason kept). Never "not found".';

CREATE TABLE cfg.cdn_marker (
    id             smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind           text NOT NULL CHECK (kind IN ('cname_suffix', 'org_keyword')),
    value          text NOT NULL CHECK (value ~ '^[a-z0-9][a-z0-9.-]{1,99}$'),
    cdn_name       text NOT NULL CHECK (length(cdn_name) BETWEEN 1 AND 80),
    is_placeholder boolean NOT NULL DEFAULT true,
    active         boolean NOT NULL DEFAULT true,
    UNIQUE (kind, value)
);
COMMENT ON TABLE cfg.cdn_marker IS
  'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. CDN/proxy markers: a CNAME ending (whole labels) or a word in the IP '
  'network owner''s name. Lab entry SYNTHETIC; the rest from general knowledge, owner to review.';
INSERT INTO cfg.cdn_marker (kind, value, cdn_name) VALUES
    ('cname_suffix', 'edge.lab-cdn.test', 'Lab CDN (SYNTHETIC)'),
    ('cname_suffix', 'cloudflare.net', 'Cloudflare'),
    ('org_keyword', 'cloudflare', 'Cloudflare'),
    ('cname_suffix', 'akamaiedge.net', 'Akamai'),
    ('cname_suffix', 'edgekey.net', 'Akamai'),
    ('org_keyword', 'akamai', 'Akamai'),
    ('cname_suffix', 'cloudfront.net', 'Amazon CloudFront'),
    ('cname_suffix', 'fastly.net', 'Fastly'),
    ('org_keyword', 'fastly', 'Fastly'),
    ('cname_suffix', 'azureedge.net', 'Microsoft Azure CDN');

CREATE TABLE app.enrich_job (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id    bigint NOT NULL REFERENCES app.domain (indicator_id),
    reason          text NOT NULL CHECK (reason IN ('first_seen', 'monitoring', 'analyst_request')),
    requested_by    uuid REFERENCES app.app_user (id),
    idempotency_key text NOT NULL UNIQUE CHECK (length(idempotency_key) BETWEEN 3 AND 120),
    state           app.work_state NOT NULL DEFAULT 'queued',
    attempts        smallint NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    lease_until     timestamptz,
    completed_at    timestamptz,
    last_error      text CHECK (length(last_error) <= 300)
);
COMMENT ON TABLE app.enrich_job IS 'One requested domain lookup (DNS, RDAP, WHOIS, IP); also the queue.';
CREATE INDEX enrich_job_open ON app.enrich_job (state, lease_until) WHERE state IN ('queued', 'leased');
CREATE INDEX enrich_job_indicator ON app.enrich_job (indicator_id);

CREATE TABLE app.dns_snapshot (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    domain_id  bigint NOT NULL REFERENCES app.domain (indicator_id),
    job_id     bigint REFERENCES app.enrich_job (id),
    queried_at timestamptz NOT NULL DEFAULT now(),
    resolver   text CHECK (length(resolver) <= 100),
    status     app.lookup_status NOT NULL,
    detail     text CHECK (length(detail) <= 300),
    a          inet[] NOT NULL DEFAULT '{}',
    aaaa       inet[] NOT NULL DEFAULT '{}',
    cname      text[] NOT NULL DEFAULT '{}',
    ns         text[] NOT NULL DEFAULT '{}',
    mx         jsonb NOT NULL DEFAULT '[]',
    txt        text[] NOT NULL DEFAULT '{}',
    soa        jsonb
);
COMMENT ON TABLE app.dns_snapshot IS 'One DNS lookup of one name; never changed. Our own DNS history (PS (e)).';
CREATE INDEX dns_snapshot_domain ON app.dns_snapshot (domain_id, queried_at);

CREATE TABLE app.registration_snapshot (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    domain_id         bigint NOT NULL REFERENCES app.domain (indicator_id),
    job_id            bigint REFERENCES app.enrich_job (id),
    queried_at        timestamptz NOT NULL DEFAULT now(),
    registrable       text NOT NULL CHECK (length(registrable) BETWEEN 1 AND 253),
    rdap_status       app.lookup_status NOT NULL,
    rdap_detail       text CHECK (length(rdap_detail) <= 300),
    whois_status      app.lookup_status NOT NULL,
    whois_detail      text CHECK (length(whois_detail) <= 300),
    registrar         text CHECK (length(registrar) <= 300),
    registrar_iana_id text CHECK (length(registrar_iana_id) <= 20),
    created_on        date,
    expires_on        date,
    statuses          text[] NOT NULL DEFAULT '{}',
    abuse_email       text CHECK (length(abuse_email) <= 300),
    contact_email     text CHECK (length(contact_email) <= 300),
    registrant        text CHECK (length(registrant) <= 300),
    nameservers       text[] NOT NULL DEFAULT '{}',
    privacy_protected boolean,
    field_sources     jsonb NOT NULL DEFAULT '{}',
    disagreements     jsonb NOT NULL DEFAULT '{}',
    raw_rdap_sha256   bytea REFERENCES app.artifact_blob (sha256),
    raw_whois_sha256  bytea REFERENCES app.artifact_blob (sha256)
);
COMMENT ON TABLE app.registration_snapshot IS
  'RDAP and WHOIS for one registrable name at one time, merged field by field (RDAP first); never changed.';
COMMENT ON COLUMN app.registration_snapshot.field_sources IS '{"registrar": {"source": "rdap", "at": "..."}, ...}';
COMMENT ON COLUMN app.registration_snapshot.disagreements IS '{"created": {"rdap": "...", "whois": "..."}, ...}';
CREATE INDEX registration_snapshot_domain ON app.registration_snapshot (domain_id, queried_at);

CREATE TABLE app.ip_snapshot (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ip                inet NOT NULL,
    job_id            bigint REFERENCES app.enrich_job (id),
    queried_at        timestamptz NOT NULL DEFAULT now(),
    status            app.lookup_status NOT NULL,
    detail            text CHECK (length(detail) <= 300),
    network           text CHECK (length(network) <= 300),
    handle            text CHECK (length(handle) <= 100),
    ip_range          text CHECK (length(ip_range) <= 100),
    org               text CHECK (length(org) <= 300),
    country           text CHECK (length(country) <= 10),
    asn               bigint CHECK (asn BETWEEN 0 AND 4294967295),
    as_name           text CHECK (length(as_name) <= 300),
    abuse_email       text CHECK (length(abuse_email) <= 300),
    raw_sha256        bytea REFERENCES app.artifact_blob (sha256),
    raw_autnum_sha256 bytea REFERENCES app.artifact_blob (sha256)
);
COMMENT ON TABLE app.ip_snapshot IS 'Who holds one IP address (IP RDAP) at one time, with its AS; never changed.';
CREATE INDEX ip_snapshot_ip ON app.ip_snapshot (ip, queried_at);

CREATE TRIGGER dns_snapshot_no_update_delete BEFORE UPDATE OR DELETE ON app.dns_snapshot
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER dns_snapshot_no_truncate BEFORE TRUNCATE ON app.dns_snapshot
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER registration_snapshot_no_update_delete BEFORE UPDATE OR DELETE ON app.registration_snapshot
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER registration_snapshot_no_truncate BEFORE TRUNCATE ON app.registration_snapshot
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER ip_snapshot_no_update_delete BEFORE UPDATE OR DELETE ON app.ip_snapshot
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER ip_snapshot_no_truncate BEFORE TRUNCATE ON app.ip_snapshot
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT ON cfg.cdn_marker TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT, UPDATE ON app.enrich_job TO thadam_app;
GRANT SELECT, INSERT ON app.dns_snapshot, app.registration_snapshot, app.ip_snapshot TO thadam_app;
GRANT SELECT ON app.enrich_job, app.dns_snapshot, app.registration_snapshot, app.ip_snapshot TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.enrich_job) OR EXISTS (SELECT 1 FROM app.dns_snapshot) THEN
        RAISE EXCEPTION 'refusing to downgrade: domain lookups exist';
    END IF;
END $$;
DROP TABLE app.ip_snapshot;
DROP TABLE app.registration_snapshot;
DROP TABLE app.dns_snapshot;
DROP TABLE app.enrich_job;
DROP TABLE cfg.cdn_marker;
DROP TYPE app.lookup_status;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
