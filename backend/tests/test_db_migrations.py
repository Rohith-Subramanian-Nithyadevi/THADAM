"""F01: migrations build the schema on an empty database, and roles get only what they need."""

import psycopg
import pytest

from tools import scratch_db

pytestmark = pytest.mark.integration

SCHEMAS = ("app", "cfg", "gov", "audit")


def test_upgrade_head_on_empty_database(db):
    with scratch_db.connect("thadam_owner", db) as c:
        schemas = {r[0] for r in c.execute("SELECT nspname FROM pg_namespace")}
        extensions = {r[0] for r in c.execute("SELECT extname FROM pg_extension")}
        tables = {r[0] for r in c.execute(
            "SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname = ANY(%s)", (list(SCHEMAS),))}
        version = c.execute("SELECT version_num FROM public.alembic_version").fetchone()[0]
    assert set(SCHEMAS) <= schemas
    assert {"pgcrypto", "citext", "pg_trgm"} <= extensions
    assert {"app.app_user", "app.session", "audit.event"} <= tables
    assert version == scratch_db.head() == "0004"


def test_downgrade_and_upgrade_again_on_empty_chain(db):
    scratch_db.downgrade(db, "base")
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute("SELECT count(*) FROM pg_namespace WHERE nspname = 'audit'").fetchone()[0] == 0
    scratch_db.upgrade(db)
    with scratch_db.connect("thadam_owner", db) as c:
        assert c.execute("SELECT count(*) FROM pg_namespace WHERE nspname = 'audit'").fetchone()[0] == 1


def test_downgrade_refused_when_audit_log_has_events(db, app_conn):
    app_conn.execute("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
                     "VALUES ('system', 'test.event', 'test', '1', '{}')")
    with pytest.raises(Exception, match="audit"):
        scratch_db.downgrade(db, "base")
    assert app_conn.execute("SELECT count(*) FROM audit.event").fetchone()[0] == 1


def test_app_role_owns_nothing(db, owner_conn):
    owned = owner_conn.execute(
        """SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
           WHERE pg_get_userbyid(c.relowner) <> 'thadam_owner' AND n.nspname = ANY(%s)""", (list(SCHEMAS),)).fetchall()
    assert owned == []


def test_app_role_has_no_delete_or_truncate_anywhere(db, owner_conn):
    rows = owner_conn.execute(
        """SELECT table_schema || '.' || table_name, privilege_type FROM information_schema.role_table_grants
           WHERE grantee = 'thadam_app' AND privilege_type IN ('DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER')""").fetchall()
    assert rows == []


def test_app_role_on_audit_event_is_insert_and_select_only(db, owner_conn):
    privs = {r[0] for r in owner_conn.execute(
        """SELECT privilege_type FROM information_schema.role_table_grants
           WHERE grantee = 'thadam_app' AND table_schema = 'audit' AND table_name = 'event'""")}
    assert privs == {"INSERT", "SELECT"}


def test_app_role_cannot_create_objects(db, app_conn):
    for schema in ("public", *SCHEMAS):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(f"CREATE TABLE {schema}.sneaky (x int)")


def test_app_role_cannot_disable_audit_triggers(db, app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("ALTER TABLE audit.event DISABLE TRIGGER USER")


def test_readonly_role_can_read_audit_but_not_write(db):
    with scratch_db.connect("postgres", db) as c:
        c.execute("SET ROLE thadam_readonly")
        assert c.execute("SELECT count(*) FROM audit.event").fetchone()[0] == 0
        assert c.execute("SELECT valid FROM audit.verify_chain()").fetchone()[0] is True
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
                      "VALUES ('system', 'x', 'x', 'x', '{}')")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM app.app_user")


def test_user_accounts_can_be_added_and_changed_but_never_deleted(db, app_conn):
    uid = app_conn.execute(
        "INSERT INTO app.app_user (username, display_name, role, password_hash) "
        "VALUES ('Analyst1', 'SYNTHETIC Analyst One', 'analyst', 'x') RETURNING id").fetchone()[0]
    # citext: user names are case-insensitive
    assert app_conn.execute("SELECT id FROM app.app_user WHERE username = 'analyst1'").fetchone()[0] == uid
    with pytest.raises(psycopg.errors.UniqueViolation):
        app_conn.execute("INSERT INTO app.app_user (username, display_name, role, password_hash) "
                         "VALUES ('ANALYST1', 'dup', 'analyst', 'x')")
    app_conn.execute("UPDATE app.app_user SET is_active = false WHERE id = %s", (uid,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("DELETE FROM app.app_user WHERE id = %s", (uid,))


def test_role_must_be_one_of_the_four(db, app_conn):
    with pytest.raises(psycopg.errors.InvalidTextRepresentation):
        app_conn.execute("INSERT INTO app.app_user (username, display_name, role, password_hash) "
                         "VALUES ('x', 'x', 'superofficer', 'x')")


def test_real_database_is_at_head():
    """The migrate service ran on the real database before the api started."""
    with scratch_db.connect("thadam_owner", "thadam") as c:
        assert c.execute("SELECT version_num FROM public.alembic_version").fetchone()[0] == scratch_db.head()


def test_sessions_can_be_ended_but_not_deleted(db, app_conn):
    uid = app_conn.execute("INSERT INTO app.app_user (username, display_name, role, password_hash) "
                           "VALUES ('sess_user', 'SYNTHETIC', 'analyst', 'x') RETURNING id").fetchone()[0]
    sid = app_conn.execute("INSERT INTO app.session (user_id, token_sha256, expires_at) "
                           "VALUES (%s, %s, now() + interval '1 hour') RETURNING id", (uid, b"\x01" * 32)).fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):  # an ended session must say why
        app_conn.execute("UPDATE app.session SET revoked_at = now() WHERE id = %s", (sid,))
    app_conn.execute("UPDATE app.session SET revoked_at = now(), revoke_reason = 'logout' WHERE id = %s", (sid,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("DELETE FROM app.session WHERE id = %s", (sid,))


def test_totp_cannot_be_on_without_a_secret(db, app_conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        app_conn.execute("INSERT INTO app.app_user (username, display_name, role, password_hash, totp_enabled) "
                         "VALUES ('no_secret', 'SYNTHETIC', 'analyst', 'x', true)")


def test_downgrade_refused_when_files_are_recorded(db, app_conn):
    """F04: rows for stored evidence files are never removed, not even by a downgrade."""
    import hashlib

    sha = hashlib.sha256(b"SYNTHETIC").digest()
    app_conn.execute("INSERT INTO app.artifact_blob (sha256, size_bytes, mime, storage_path, created_by_component) "
                     "VALUES (%s, 9, 'text/plain', %s, 'test')",
                     (sha, f"sha256/{sha.hex()[:2]}/{sha.hex()[2:4]}/{sha.hex()}"))
    app_conn.commit()
    with pytest.raises(Exception, match="artifact_blob has rows"):
        scratch_db.downgrade(db, "0002")
