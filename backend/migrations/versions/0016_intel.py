"""F16: blacklist and threat-intelligence checks with local mirrors - PS (f), DATABASE_DESIGN §4.5.

- cfg.intel_source: which lists exist. A source counts only when it is authorised AND enabled. The seed has one
  SYNTHETIC lab feed (counts in lab mode only) and one list an Admin fills from a file (off until a file is loaded).
  No internet feed is seeded: terms of use must be confirmed first (owner).
- app.intel_source_refresh: every attempt to refresh a mirror. Insert-only.
- app.intel_feed_entry: the local mirror. A value that left the list keeps its row with removed_at set.
- app.intel_check + app.intel_hit: the five-state PS (f) answer for one domain at one time, with every source asked.
  Insert-only. A trigger refuses "Not Found" unless every source in the check was current and negative.
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def _run(sql: str) -> None:
    op.get_bind().connection.driver_connection.execute(sql)


def _status_functions(where: str) -> str:
    """F08's two status functions with their condition on the facts."""
    return f"""
CREATE OR REPLACE FUNCTION app.primary_status(p_indicator bigint) RETURNS app.correlation_status
LANGUAGE sql STABLE AS $$
    WITH f AS (
        SELECT DISTINCT s.status, p.rank FROM app.indicator_status_fact s
        JOIN cfg.status_precedence p ON p.status = s.status
        WHERE {where} AND s.valid_to IS NULL
    )
    SELECT coalesce(
        (SELECT 'whitelisted_benign'::app.correlation_status FROM f WHERE f.status = 'whitelisted_benign'
         AND NOT EXISTS (SELECT 1 FROM f g WHERE g.status <> 'whitelisted_benign' AND g.rank >= 30)),
        (SELECT f.status FROM f WHERE f.status <> 'whitelisted_benign' ORDER BY f.rank DESC LIMIT 1),
        'new')
$$;
CREATE OR REPLACE FUNCTION app.status_tags(p_indicator bigint) RETURNS app.correlation_status[]
LANGUAGE sql STABLE AS $$
    SELECT coalesce(array_agg(t.status ORDER BY t.rank DESC), '{{}}') FROM (
        SELECT DISTINCT s.status, p.rank FROM app.indicator_status_fact s
        JOIN cfg.status_precedence p ON p.status = s.status
        WHERE {where} AND s.valid_to IS NULL AND s.status <> app.primary_status(p_indicator)
    ) t
$$;
"""


OWN = "s.indicator_id = p_indicator"
# A link on a blacklisted domain is shown as Blacklisted too, never as "New".
OWN_OR_DOMAIN = ("(s.indicator_id = p_indicator OR (s.status = 'blacklisted' AND s.indicator_id = "
                 "(SELECT u.domain_id FROM app.url u WHERE u.indicator_id = p_indicator)))")

UPGRADE = """
CREATE TYPE app.blacklist_state AS ENUM ('confirmed_blacklisted', 'reported', 'suspected', 'not_found', 'unknown');

CREATE TABLE cfg.intel_source (
    code         text PRIMARY KEY CHECK (code ~ '^[a-z][a-z0-9_]{1,39}$'),
    name         text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    kind         text NOT NULL CHECK (kind IN ('lab_feed', 'file_list')),
    endpoint     text CHECK (length(endpoint) <= 300),
    reliability  numeric(3, 2) NOT NULL CHECK (reliability BETWEEN 0 AND 1),
    ttl_hours    integer NOT NULL CHECK (ttl_hours BETWEEN 1 AND 8760),
    licence_note text NOT NULL CHECK (length(licence_note) BETWEEN 1 AND 500),
    authorised   boolean NOT NULL DEFAULT false,
    enabled      boolean NOT NULL DEFAULT false,
    switched_at  timestamptz,
    lab_only     boolean NOT NULL DEFAULT false,
    is_placeholder boolean NOT NULL DEFAULT true,
    CHECK ((kind = 'lab_feed') = (endpoint IS NOT NULL)),
    CHECK (NOT enabled OR authorised)
);
COMMENT ON TABLE cfg.intel_source IS
  'Blacklist sources. Used only when authorised and enabled. reliability and ttl_hours are PLACEHOLDER values.';
INSERT INTO cfg.intel_source (code, name, kind, endpoint, reliability, ttl_hours, licence_note, authorised, enabled,
                              lab_only) VALUES
    ('lab_blacklist', 'Lab blacklist feed (SYNTHETIC)', 'lab_feed', 'http://feed.lab.test/feeds/blacklist.csv', 0.90,
     24, 'Our own SYNTHETIC test feed. Used only in lab mode.', true, true, true),
    ('wing_list', 'Blacklist supplied by the Wing (file)', 'file_list', NULL, 0.90, 720,
     'PLACEHOLDER: filled by an Admin from a list the Wing is allowed to use.', true, false, false);

CREATE TABLE app.intel_source_refresh (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_code   text NOT NULL REFERENCES cfg.intel_source (code),
    started_at    timestamptz NOT NULL,
    finished_at   timestamptz NOT NULL DEFAULT now(),
    status        app.lookup_status NOT NULL,
    detail        text CHECK (length(detail) <= 300),
    entry_count   integer CHECK (entry_count >= 0),
    bad_rows      integer NOT NULL DEFAULT 0 CHECK (bad_rows >= 0),
    file_sha256   bytea REFERENCES app.artifact_blob (sha256),
    requested_by  uuid REFERENCES app.app_user (id),
    CHECK ((status = 'ok') = (entry_count IS NOT NULL)),
    CHECK (status <> 'ok' OR file_sha256 IS NOT NULL)
);
COMMENT ON TABLE app.intel_source_refresh IS 'Every attempt to refresh one local blacklist copy. Insert-only.';
CREATE INDEX intel_refresh_latest ON app.intel_source_refresh (source_code, id DESC);

CREATE TABLE app.intel_feed_entry (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_code   text NOT NULL REFERENCES cfg.intel_source (code),
    value_type    text NOT NULL CHECK (value_type IN ('domain', 'url')),
    value_norm    text NOT NULL CHECK (length(value_norm) BETWEEN 1 AND 2048),
    registrable   text NOT NULL CHECK (length(registrable) BETWEEN 1 AND 253),
    category      text CHECK (length(category) <= 120),
    listed_at     timestamptz,
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_refresh_id bigint NOT NULL REFERENCES app.intel_source_refresh (id),
    removed_at    timestamptz,
    UNIQUE (source_code, value_type, value_norm)
);
COMMENT ON TABLE app.intel_feed_entry IS 'Local copy of one blacklist. removed_at set = no longer on the list.';
CREATE INDEX intel_entry_registrable ON app.intel_feed_entry (registrable) WHERE removed_at IS NULL;

CREATE TABLE app.intel_check (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id   bigint NOT NULL REFERENCES app.domain (indicator_id),
    checked_at     timestamptz NOT NULL DEFAULT now(),
    state          app.blacklist_state NOT NULL,
    reason_en      text NOT NULL CHECK (length(reason_en) BETWEEN 1 AND 1000),
    reason_ta      text NOT NULL CHECK (length(reason_ta) BETWEEN 1 AND 1000),
    sources        jsonb NOT NULL CHECK (jsonb_typeof(sources) = 'array'),
    related        jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(related) = 'array'),
    prior_complaints integer NOT NULL CHECK (prior_complaints >= 0),
    prior_actions    integer NOT NULL CHECK (prior_actions >= 0)
);
COMMENT ON TABLE app.intel_check IS
  'PS (f) answer for one domain at one time. An intelligence indicator, not a finding of fraud. Insert-only.';
CREATE INDEX intel_check_latest ON app.intel_check (indicator_id, id DESC);

CREATE FUNCTION app.intel_check_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.state = 'not_found' AND (jsonb_array_length(NEW.sources) = 0 OR EXISTS (
            SELECT 1 FROM jsonb_array_elements(NEW.sources) s
            WHERE (s->>'current') IS DISTINCT FROM 'true' OR (s->>'listed') IS DISTINCT FROM 'false')) THEN
        RAISE EXCEPTION 'Not Found needs every source current and negative';
    END IF;
    IF NEW.state = 'confirmed_blacklisted' AND NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(NEW.sources) s
            WHERE s->>'current' = 'true' AND s->>'listed' = 'true') THEN
        RAISE EXCEPTION 'Confirmed Blacklisted needs a current source that lists it';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER intel_check_guard BEFORE INSERT ON app.intel_check
    FOR EACH ROW EXECUTE FUNCTION app.intel_check_guard();

CREATE TABLE app.intel_hit (
    intel_check_id bigint NOT NULL REFERENCES app.intel_check (id),
    feed_entry_id  bigint NOT NULL REFERENCES app.intel_feed_entry (id),
    source_code    text NOT NULL,
    matched_value  text NOT NULL,
    listed_at      timestamptz,
    category       text,
    reliability    numeric(3, 2) NOT NULL,
    PRIMARY KEY (intel_check_id, feed_entry_id)
);
COMMENT ON TABLE app.intel_hit IS 'The listings behind one check, as they were at that time. Insert-only.';

-- Repair (F08 bug): links on www.x were saved without their domain x, because domains are stored without "www.".
UPDATE app.url u SET domain_id = d.indicator_id FROM app.domain d JOIN app.indicator i ON i.id = d.indicator_id
WHERE u.domain_id IS NULL AND u.host LIKE 'www.%' AND i.value_norm = substr(u.host, 5);

-- F08's status facts: until now nothing could change them. F16 ends a "blacklisted" claim when the list drops the
-- domain: only valid_to, only once, only for facts that came from a list.
CREATE FUNCTION app.status_fact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.valid_to IS NULL AND NEW.valid_to IS NOT NULL AND OLD.source LIKE 'intel:%'
       AND (NEW.id, NEW.indicator_id, NEW.status, NEW.source, NEW.reason, NEW.valid_from)
           = (OLD.id, OLD.indicator_id, OLD.status, OLD.source, OLD.reason, OLD.valid_from)
       AND NEW.created_by IS NOT DISTINCT FROM OLD.created_by THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'status facts cannot be changed (only a list entry can be ended, once)';
END $$;
CREATE TRIGGER status_fact_guard BEFORE UPDATE OR DELETE ON app.indicator_status_fact
    FOR EACH ROW EXECUTE FUNCTION app.status_fact_guard();
""" + "".join(f"""
CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON app.{t}
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
""" for t in ("intel_source_refresh", "intel_check", "intel_hit")) + """
GRANT SELECT ON cfg.intel_source TO thadam_app, thadam_readonly;
GRANT UPDATE (valid_to) ON app.indicator_status_fact TO thadam_app;
GRANT UPDATE (enabled, switched_at) ON cfg.intel_source TO thadam_app;
GRANT SELECT, INSERT ON app.intel_source_refresh, app.intel_check, app.intel_hit, app.intel_feed_entry TO thadam_app;
GRANT UPDATE (category, listed_at, last_refresh_id, removed_at) ON app.intel_feed_entry TO thadam_app;
GRANT SELECT ON app.intel_source_refresh, app.intel_check, app.intel_hit, app.intel_feed_entry TO thadam_readonly;
""" + _status_functions(OWN_OR_DOMAIN)

DOWNGRADE = """
REVOKE UPDATE (valid_to) ON app.indicator_status_fact FROM thadam_app;
DROP TRIGGER status_fact_guard ON app.indicator_status_fact;
DROP FUNCTION app.status_fact_guard();
DROP TABLE app.intel_hit;
DROP TABLE app.intel_check;
DROP FUNCTION app.intel_check_guard();
DROP TABLE app.intel_feed_entry;
DROP TABLE app.intel_source_refresh;
DROP TABLE cfg.intel_source;
DROP TYPE app.blacklist_state;
""" + _status_functions(OWN)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
