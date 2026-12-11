"""Foundation: extensions, the four schemas, user accounts, and the append-only audit hash chain.

Revision ID: 0001
Revises: (none)
Create Date: 2026-12-12

Plain-words summary (docs/DATABASE_DESIGN.md §1, §4.1, §4.14, §8, §11):
- Four schemas: app (our working data), cfg (settings), gov (government formats), audit (the log).
- app.app_user: one row per officer account. Accounts are never deleted (the log refers to them).
- audit.event: every important action, one row each, linked by SHA-256 into a chain.
  The database itself numbers the rows, stamps the time and computes the hashes; the caller cannot.
  Nobody can UPDATE, DELETE or TRUNCATE it while the triggers are on, not even the owner.
- audit.verify_chain() recomputes the chain and names the first broken row.
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

ZERO_HASH = "decode(repeat('00', 32), 'hex')"
# Fixed key for the advisory lock that puts audit inserts in one line (any constant works; it only has
# to be the same everywhere).
AUDIT_LOCK_KEY = 4100000001

UPGRADE = f"""
-- Extensions (all three are "trusted": the database owner may create them without superuser).
CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- digest() for SHA-256
CREATE EXTENSION IF NOT EXISTS citext;    -- case-insensitive user names
CREATE EXTENSION IF NOT EXISTS pg_trgm;   -- look-alike search (used from F08)

CREATE SCHEMA app;
CREATE SCHEMA cfg;
CREATE SCHEMA gov;
CREATE SCHEMA audit;

GRANT USAGE ON SCHEMA app, cfg, gov, audit TO thadam_app;
GRANT USAGE ON SCHEMA gov, audit TO thadam_readonly;

-- ---------------------------------------------------------------- user accounts
CREATE TYPE app.user_role AS ENUM ('analyst', 'reviewer', 'admin', 'auditor');

CREATE TABLE app.app_user (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username        public.citext NOT NULL UNIQUE CHECK (length(username) BETWEEN 3 AND 64),
    display_name    text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 200),
    role            app.user_role NOT NULL,
    password_hash   text NOT NULL,
    totp_secret_enc bytea,
    totp_enabled    boolean NOT NULL DEFAULT false,
    failed_logins   smallint NOT NULL DEFAULT 0 CHECK (failed_logins >= 0),
    locked_until    timestamptz,
    is_active       boolean NOT NULL DEFAULT true,
    is_synthetic    boolean NOT NULL DEFAULT false,
    created_by      uuid REFERENCES app.app_user (id),
    created_at      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.app_user IS 'One local officer account. Never deleted: set is_active = false instead.';
-- No DELETE for the app: accounts are disabled, not removed.
GRANT SELECT, INSERT, UPDATE ON app.app_user TO thadam_app;

-- ---------------------------------------------------------------- audit log
CREATE TABLE audit.event (
    seq            bigint PRIMARY KEY,           -- set by the trigger, after the lock: 1, 2, 3 ... no gaps
    occurred_at    timestamptz NOT NULL,         -- set by the trigger from the database clock
    actor_id       uuid REFERENCES app.app_user (id),
    actor_kind     text NOT NULL CHECK (actor_kind IN ('user', 'system')),
    action         text NOT NULL CHECK (length(action) BETWEEN 1 AND 100),
    entity_type    text NOT NULL CHECK (length(entity_type) BETWEEN 1 AND 100),
    entity_id      text NOT NULL CHECK (length(entity_id) BETWEEN 1 AND 200),
    payload        jsonb NOT NULL DEFAULT '{{}}'::jsonb CHECK (octet_length(payload::text) <= 8192),
    payload_sha256 bytea NOT NULL CHECK (octet_length(payload_sha256) = 32),
    prev_hash      bytea NOT NULL CHECK (octet_length(prev_hash) = 32),
    event_hash     bytea NOT NULL UNIQUE CHECK (octet_length(event_hash) = 32),
    CONSTRAINT user_events_have_actor CHECK (actor_kind = 'system' OR actor_id IS NOT NULL)
);
COMMENT ON TABLE audit.event IS
  'Append-only, hash-chained log. Small payloads only: no complaint text, no personal data.';

CREATE FUNCTION audit.payload_hash(p jsonb) RETURNS bytea
LANGUAGE sql IMMUTABLE PARALLEL SAFE SET search_path = pg_catalog, public
AS $$ SELECT digest(convert_to(p::text, 'UTF8'), 'sha256') $$;

-- One fixed text form of the fields, hashed. jsonb_build_array quotes every value, so no field
-- can be shifted into its neighbour. Time is written in UTC so the session time zone does not matter.
CREATE FUNCTION audit.compute_event_hash(
    prev bytea, seq bigint, occurred_at timestamptz, actor_id uuid, actor_kind text,
    action text, entity_type text, entity_id text, payload_sha256 bytea) RETURNS bytea
LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog, public
AS $$
  SELECT digest(convert_to(jsonb_build_array(
      encode(prev, 'hex'), seq,
      to_char(occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
      actor_id::text, actor_kind, action, entity_type, entity_id, encode(payload_sha256, 'hex'))::text,
    'UTF8'), 'sha256')
$$;

CREATE FUNCTION audit.event_before_insert() RETURNS trigger
LANGUAGE plpgsql VOLATILE SET search_path = pg_catalog, public
AS $$
DECLARE
    last_seq  bigint;
    last_hash bytea;
BEGIN
    -- One writer at a time, held until this transaction ends. Each query below takes a fresh
    -- snapshot (READ COMMITTED), so it sees the event the previous writer just committed.
    PERFORM pg_advisory_xact_lock({AUDIT_LOCK_KEY});
    SELECT e.seq, e.event_hash INTO last_seq, last_hash FROM audit.event e ORDER BY e.seq DESC LIMIT 1;
    -- Whatever the caller sent for these columns is replaced.
    NEW.seq            := coalesce(last_seq, 0) + 1;
    NEW.prev_hash      := coalesce(last_hash, {ZERO_HASH});
    NEW.occurred_at    := clock_timestamp();
    NEW.payload_sha256 := audit.payload_hash(NEW.payload);
    NEW.event_hash     := audit.compute_event_hash(NEW.prev_hash, NEW.seq, NEW.occurred_at, NEW.actor_id,
                              NEW.actor_kind, NEW.action, NEW.entity_type, NEW.entity_id, NEW.payload_sha256);
    RETURN NEW;
END $$;

-- Reusable guard for every append-only table (later features attach it to their own tables).
CREATE FUNCTION audit.forbid_change() RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION '%.% is append-only: % is not allowed', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'P0001';
END $$;

CREATE TRIGGER event_chain BEFORE INSERT ON audit.event
    FOR EACH ROW EXECUTE FUNCTION audit.event_before_insert();
CREATE TRIGGER event_no_update_delete BEFORE UPDATE OR DELETE ON audit.event
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER event_no_truncate BEFORE TRUNCATE ON audit.event
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();

CREATE FUNCTION audit.verify_chain(from_seq bigint DEFAULT 1, to_seq bigint DEFAULT NULL)
RETURNS TABLE (valid boolean, checked bigint, first_broken_seq bigint, problem text)
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, public
AS $$
DECLARE
    r             record;
    expected_prev bytea;
    expected_seq  bigint := from_seq;
    n             bigint := 0;
BEGIN
    IF from_seq IS NULL OR from_seq < 1 THEN
        RAISE EXCEPTION 'from_seq must be 1 or more';
    END IF;
    IF from_seq = 1 THEN
        expected_prev := {ZERO_HASH};
    ELSE
        SELECT e.event_hash INTO expected_prev FROM audit.event e WHERE e.seq = from_seq - 1;
        IF NOT FOUND THEN
            RETURN QUERY SELECT false, 0::bigint, from_seq - 1, 'the event just before the range is missing'::text;
            RETURN;
        END IF;
    END IF;

    FOR r IN SELECT * FROM audit.event e
             WHERE e.seq >= from_seq AND (to_seq IS NULL OR e.seq <= to_seq) ORDER BY e.seq LOOP
        n := n + 1;
        IF r.seq <> expected_seq THEN
            RETURN QUERY SELECT false, n, r.seq, format('event %s is missing before this one', expected_seq);
            RETURN;
        END IF;
        IF r.prev_hash <> expected_prev THEN
            RETURN QUERY SELECT false, n, r.seq, 'link to the previous event does not match'::text;
            RETURN;
        END IF;
        IF r.payload_sha256 <> audit.payload_hash(r.payload) THEN
            RETURN QUERY SELECT false, n, r.seq, 'payload was changed after it was written'::text;
            RETURN;
        END IF;
        IF r.event_hash <> audit.compute_event_hash(r.prev_hash, r.seq, r.occurred_at, r.actor_id, r.actor_kind,
                                                    r.action, r.entity_type, r.entity_id, r.payload_sha256) THEN
            RETURN QUERY SELECT false, n, r.seq, 'event fields were changed after it was written'::text;
            RETURN;
        END IF;
        expected_prev := r.event_hash;
        expected_seq := expected_seq + 1;
    END LOOP;
    RETURN QUERY SELECT true, n, NULL::bigint, NULL::text;
END $$;
COMMENT ON FUNCTION audit.verify_chain(bigint, bigint) IS
  'Recomputes the chain. Finds edited, inserted or missing rows. Cannot see a full rewrite of all later '
  'hashes, or removal of the newest rows, unless compared with a head hash kept outside the database.';

-- Privileges: the app may add events and read them, nothing else.
GRANT SELECT, INSERT ON audit.event TO thadam_app;
GRANT SELECT ON audit.event TO thadam_readonly;
REVOKE ALL ON FUNCTION audit.payload_hash(jsonb), audit.verify_chain(bigint, bigint),
    audit.compute_event_hash(bytea, bigint, timestamptz, uuid, text, text, text, text, bytea),
    audit.event_before_insert(), audit.forbid_change() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION audit.payload_hash(jsonb), audit.verify_chain(bigint, bigint),
    audit.compute_event_hash(bytea, bigint, timestamptz, uuid, text, text, text, text, bytea)
    TO thadam_app, thadam_readonly;
GRANT EXECUTE ON FUNCTION audit.event_before_insert(), audit.forbid_change() TO thadam_app;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM audit.event) THEN
        RAISE EXCEPTION 'refusing to downgrade: the audit log has events, and they must never be removed';
    END IF;
END $$;
DROP SCHEMA audit CASCADE;
DROP SCHEMA gov CASCADE;
DROP SCHEMA cfg CASCADE;
DROP SCHEMA app CASCADE;
DROP EXTENSION IF EXISTS pg_trgm;
DROP EXTENSION IF EXISTS citext;
DROP EXTENSION IF EXISTS pgcrypto;
"""


def _run(sql: str) -> None:
    # Sent straight to the driver with no parameters, so characters like % and :: in the SQL
    # are passed through unchanged (it runs inside Alembic's transaction).
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
