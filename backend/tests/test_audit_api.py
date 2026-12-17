"""F29 audit screen backend: Auditor and Admin read the log, check the chain and export it; others cannot."""

import csv
import io

import pytest

from tests.authhelp import API, events, login, make_user
from tools import scratch_db


def as_(client, settings, clock, role):
    client.post(f"{API}/auth/logout")
    login(client, make_user(settings, role), clock)


@pytest.mark.parametrize("role,code", [("auditor", 200), ("admin", 200), ("analyst", 403), ("reviewer", 403)])
def test_who_may_read_the_log(client, settings, clock, role, code):
    as_(client, settings, clock, role)
    assert client.get(f"{API}/audit/events").status_code == code
    assert client.get(f"{API}/audit/events.csv").status_code == code


def test_newest_first_filters_and_paging(client, settings, clock, db):
    as_(client, settings, clock, "auditor")
    got = client.get(f"{API}/audit/events", params={"limit": 2}).json()
    seqs = [e["seq"] for e in got["events"]]
    assert seqs == sorted(seqs, reverse=True) and got["total"] >= 2 and got["older"] == seqs[-1]
    more = client.get(f"{API}/audit/events", params={"limit": 2, "before_seq": got["older"]}).json()
    assert all(e["seq"] < got["older"] for e in more["events"])
    logins = client.get(f"{API}/audit/events", params={"action": "auth.login"}).json()["events"]
    assert logins and all(e["action"].startswith("auth.login") for e in logins)
    assert client.get(f"{API}/audit/events", params={"action": "x' OR 1=1"}).status_code == 422


def test_chain_check_says_valid_and_is_itself_logged(client, settings, clock, db):
    as_(client, settings, clock, "admin")
    r = client.post(f"{API}/audit/verify")
    assert r.status_code == 200 and r.json()["valid"] is True and r.json()["checked"] >= 1
    assert events(db, "audit.chain_verified")


def test_chain_check_finds_a_changed_event(client, settings, clock, db):
    as_(client, settings, clock, "auditor")
    with scratch_db.connect("thadam_owner", db) as c:  # the owner role bypasses nothing: triggers must be off to tamper
        c.execute("ALTER TABLE audit.event DISABLE TRIGGER USER")
        c.execute("UPDATE audit.event SET action = 'auth.tampered' WHERE seq = 1")
        c.execute("ALTER TABLE audit.event ENABLE TRIGGER USER")
    got = client.post(f"{API}/audit/verify").json()
    assert got["valid"] is False and got["first_broken_seq"] == 1


def test_export_is_spreadsheet_safe_and_logged(client, settings, clock, db):
    as_(client, settings, clock, "auditor")
    from app.audit import record_event
    from app.db import connect
    with connect(settings) as conn:
        record_event(conn, action="test.formula", entity_type="=cmd|' /C calc'!A0", entity_id="1", payload={})
        conn.commit()
    body = client.get(f"{API}/audit/events.csv").content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(body)))
    assert rows[0][:3] == ["seq", "occurred_at", "actor"]
    bad = [r for r in rows if r[4] == "test.formula"][0]
    assert bad[5].startswith("'=")
    assert events(db, "audit.exported")
