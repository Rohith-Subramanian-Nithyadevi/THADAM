"""F01: the audit log is append-only and hash-chained, and the chain check finds edits."""

import threading

import psycopg
import pytest

from app.audit import record_event
from tools import scratch_db

pytestmark = pytest.mark.integration

INSERT = ("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
          "VALUES ('system', %s, 'test', %s, %s::jsonb)")


def add(conn, n: int) -> None:
    for i in range(n):
        conn.execute(INSERT, ("test.event", str(i), f'{{"n": {i}}}'))


def verify(conn, from_seq: int = 1, to_seq: int | None = None):
    return conn.execute("SELECT valid, checked, first_broken_seq, problem FROM audit.verify_chain(%s, %s)",
                        (from_seq, to_seq)).fetchone()


def test_three_events_make_a_valid_chain(app_conn):
    add(app_conn, 3)
    rows = app_conn.execute("SELECT seq, prev_hash, event_hash FROM audit.event ORDER BY seq").fetchall()
    assert [r[0] for r in rows] == [1, 2, 3]
    assert rows[0][1] == bytes(32)  # first event links to 32 zero bytes
    assert rows[1][1] == rows[0][2] and rows[2][1] == rows[1][2]
    assert verify(app_conn) == (True, 3, None, None)


def test_empty_chain_is_valid(app_conn):
    assert verify(app_conn) == (True, 0, None, None)


def test_database_sets_seq_time_and_hashes_not_the_caller(app_conn):
    app_conn.execute(
        "INSERT INTO audit.event (seq, occurred_at, actor_kind, action, entity_type, entity_id, payload, "
        "payload_sha256, prev_hash, event_hash) VALUES (999, '2000-01-01', 'system', 'x', 'x', 'x', '{}', "
        "%s, %s, %s)", (b"\x01" * 32, b"\x02" * 32, b"\x03" * 32))
    seq, when, prev, h = app_conn.execute(
        "SELECT seq, occurred_at, prev_hash, event_hash FROM audit.event").fetchone()
    assert seq == 1 and when.year >= 2026 and prev == bytes(32) and h != b"\x03" * 32
    assert verify(app_conn)[0] is True


@pytest.mark.parametrize("statement", [
    "UPDATE audit.event SET action = 'changed'",
    "DELETE FROM audit.event",
    "TRUNCATE audit.event",
])
def test_app_cannot_change_or_remove_events(app_conn, statement):
    add(app_conn, 2)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute(statement)
    assert verify(app_conn) == (True, 2, None, None)


@pytest.mark.parametrize("statement", [
    "UPDATE audit.event SET action = 'changed'",
    "DELETE FROM audit.event",
    "TRUNCATE audit.event CASCADE",  # since F13 evidence_bundle points here, so a plain TRUNCATE stops even earlier
])
def test_even_the_owner_is_stopped_by_the_triggers(app_conn, owner_conn, statement):
    add(app_conn, 2)
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        owner_conn.execute(statement)
    assert verify(app_conn) == (True, 2, None, None)


def tamper(owner_conn, statement: str) -> None:
    """What someone with owner rights could do: switch the guard off, edit, switch it back on."""
    owner_conn.execute("ALTER TABLE audit.event DISABLE TRIGGER USER")
    owner_conn.execute(statement)
    owner_conn.execute("ALTER TABLE audit.event ENABLE TRIGGER USER")


def test_edited_payload_is_found_by_sequence_number(app_conn, owner_conn):
    add(app_conn, 5)
    tamper(owner_conn, "UPDATE audit.event SET payload = '{\"n\": 99}' WHERE seq = 3")
    valid, checked, broken, problem = verify(app_conn)
    assert (valid, broken) == (False, 3)
    assert "payload" in problem


def test_edited_action_is_found(app_conn, owner_conn):
    add(app_conn, 5)
    tamper(owner_conn, "UPDATE audit.event SET action = 'innocent' WHERE seq = 4")
    assert verify(app_conn)[:3] == (False, 4, 4)


def test_deleted_event_is_found(app_conn, owner_conn):
    add(app_conn, 5)
    tamper(owner_conn, "DELETE FROM audit.event WHERE seq = 2")
    valid, _, broken, problem = verify(app_conn)
    assert (valid, broken) == (False, 3) and "missing" in problem


def test_known_limit_full_rewrite_is_not_detected_without_an_outside_copy(app_conn, owner_conn):
    """Honest limit (DATABASE_DESIGN §8): someone with owner rights who recomputes every later hash
    makes a chain that checks as valid. Only a copy of the head hash kept elsewhere reveals it."""
    add(app_conn, 3)
    head_before = app_conn.execute("SELECT event_hash FROM audit.event ORDER BY seq DESC LIMIT 1").fetchone()[0]
    owner_conn.execute("ALTER TABLE audit.event DISABLE TRIGGER USER")
    owner_conn.execute("UPDATE audit.event SET payload = '{\"n\": 99}' WHERE seq = 2")
    owner_conn.execute("""
        DO $$ DECLARE r record; prev bytea := decode(repeat('00', 32), 'hex');
        BEGIN FOR r IN SELECT * FROM audit.event ORDER BY seq LOOP
          UPDATE audit.event SET payload_sha256 = audit.payload_hash(r.payload), prev_hash = prev,
            event_hash = audit.compute_event_hash(prev, r.seq, r.occurred_at, r.actor_id, r.actor_kind, r.action,
                                                  r.entity_type, r.entity_id, audit.payload_hash(r.payload))
          WHERE seq = r.seq RETURNING event_hash INTO prev; END LOOP; END $$""")
    owner_conn.execute("ALTER TABLE audit.event ENABLE TRIGGER USER")
    assert verify(app_conn)[0] is True  # the rewrite is not visible from inside the database
    head_after = app_conn.execute("SELECT event_hash FROM audit.event ORDER BY seq DESC LIMIT 1").fetchone()[0]
    assert head_after != head_before  # ...but a head hash saved outside (backup manifest) no longer matches


def test_verify_a_range(app_conn):
    add(app_conn, 6)
    assert verify(app_conn, 3, 5) == (True, 3, None, None)


def test_user_event_needs_an_actor(app_conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        app_conn.execute("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
                         "VALUES ('user', 'x', 'x', 'x', '{}')")


def test_payload_size_is_limited(app_conn):
    big = '{"x": "' + "a" * 9000 + '"}'
    with pytest.raises(psycopg.errors.CheckViolation):
        app_conn.execute(INSERT, ("test.big", "1", big))


def test_concurrent_writers_keep_one_unbroken_chain(db):
    """8 writers at once: the lock must give one chain with no gaps and no forks."""
    errors: list[Exception] = []

    def writer(k: int) -> None:
        try:
            with scratch_db.connect("thadam_app", db) as c:
                for i in range(50):
                    c.execute(INSERT, ("test.concurrent", f"{k}-{i}", "{}"))
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with scratch_db.connect("thadam_app", db) as c:
        seqs = [r[0] for r in c.execute("SELECT seq FROM audit.event ORDER BY seq")]
        assert seqs == list(range(1, 401))
        assert verify(c) == (True, 400, None, None)


def test_many_rows_in_one_statement_still_chain(app_conn):
    app_conn.execute("INSERT INTO audit.event (actor_kind, action, entity_type, entity_id, payload) "
                     "SELECT 'system', 'test.bulk', 'test', g::text, '{}' FROM generate_series(1, 5) g")
    assert verify(app_conn) == (True, 5, None, None)


def test_rolled_back_event_leaves_no_gap(db):
    with scratch_db.connect("thadam_app", db, autocommit=False) as c:
        c.execute(INSERT, ("test.rollback", "1", "{}"))
        c.rollback()
        c.execute(INSERT, ("test.kept", "2", "{}"))
        c.commit()
        assert c.execute("SELECT seq, action FROM audit.event").fetchall() == [(1, "test.kept")]


def test_record_event_helper(app_conn):
    seq, event_hash = record_event(app_conn, action="test.helper", entity_type="test", entity_id="7",
                                   payload={"count": 3})
    assert seq == 1 and len(event_hash) == 32
    row = app_conn.execute("SELECT actor_kind, payload FROM audit.event").fetchone()
    assert row == ("system", {"count": 3})
