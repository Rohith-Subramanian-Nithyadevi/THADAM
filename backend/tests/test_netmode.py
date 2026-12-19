"""The Online / Offline switch (DECISIONS C54): it pauses visits and lookups, never goes beyond .env, and is audited."""

import psycopg
import pytest

from app import correlate, enrich, netmode
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_capture_flow import FakeBus, run_tick
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_enrich_flow import FakeLookups
from tests.test_intake import q

SITE = "quickprofit-trade.test"
TEXTS = [f"They sent https://{SITE}/join for help."]


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    return Settings(postgres_db=db, network_mode="online", capture_online=True, dns_online=True,
                    blob_root=str(tmp_path / "blobs"), capture_outbox=str(tmp_path / "outbox"), capture_host_gap_seconds=0)


def press(client, mode):
    return client.post(f"{API}/network-mode", json={"mode": mode})


def add_site(client, settings):
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"


def outcomes(db):
    return [r[0] for r in q(db, "SELECT c.outcome::text FROM app.capture_job j LEFT JOIN app.capture c ON c.job_id = j.id "
                                "ORDER BY j.id")]


def look_up(settings, lookups):
    return enrich.tick(settings, BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes), lambda job_id: lookups)


def test_health_follows_the_switch_and_every_change_is_audited(client, analyst, db):  # noqa: F811
    body = client.get(f"{API}/health").json()
    assert (body["network_mode"], body["network_setting"]) == ("online", "online")
    assert press(client, "offline").json() == {"network_mode": "offline"}
    body = client.get(f"{API}/health").json()
    assert (body["network_mode"], body["network_setting"]) == ("offline", "online")
    assert press(client, "offline").status_code == 200            # pressing it again changes nothing
    assert press(client, "online").json() == {"network_mode": "online"}
    got = events(db, "network.")
    assert [e[3] for e in got] == [{"from": "online", "to": "offline"}, {"from": "offline", "to": "online"}]
    assert {e[1] for e in got} == {"user"}


def test_offline_stops_new_visits_and_lookups(client, analyst, settings, db, jobs):  # noqa: F811
    press(client, "offline")
    add_site(client, settings)
    assert set(outcomes(db)) == {"not_attempted_offline"}
    bus = FakeBus()
    run_tick(settings, bus)
    assert bus.jobs == []
    assert look_up(settings, FakeLookups(forbid=True))["done"] >= 1
    assert {r[0] for r in q(db, "SELECT status::text FROM app.dns_snapshot")} == {"offline"}


def test_visits_already_queued_wait_until_online(client, analyst, settings, db, jobs):  # noqa: F811
    add_site(client, settings)
    press(client, "offline")
    bus = FakeBus()
    run_tick(settings, bus)
    assert bus.jobs == [] and outcomes(db) == [None]
    press(client, "online")
    run_tick(settings, bus)
    assert len(bus.jobs) == 1


def test_a_request_refused_while_offline_can_be_made_again_at_once(client, analyst, settings, db, jobs):  # noqa: F811
    add_site(client, settings)
    press(client, "offline")
    site = ind_id(db, f"https://{SITE}/join", "url")
    first = client.post(f"{API}/websites/{site}/captures")
    look = client.post(f"{API}/domains/{site}/intel")
    assert (first.status_code, look.status_code) == (201, 201)
    assert first.json()["state"] == "done" and look.json()["network_mode"] == "offline"      # recorded, not visited
    press(client, "online")
    again = client.post(f"{API}/websites/{site}/captures")
    assert again.status_code == 201 and again.json()["state"] == "queued"
    look = client.post(f"{API}/domains/{site}/intel")
    assert look.status_code == 201 and look.json()["network_mode"] == "online"
    assert client.post(f"{API}/websites/{site}/captures").status_code == 200                   # still one per hour


@pytest.mark.parametrize("mode", ["offline", "lab"])
def test_the_switch_never_goes_beyond_the_setting(client, analyst, settings, db, mode):  # noqa: F811
    press(client, "offline")
    press(client, "online")
    settings.network_mode = mode
    for wanted in ("online", "offline"):
        r = press(client, wanted)
        assert r.status_code == 409 and r.json()["detail"] == "network_mode_fixed"
    with psycopg.connect(**settings.postgres_conninfo()) as conn:
        assert netmode.effective(conn, settings).network_mode == mode
    assert netmode.current_mode(settings) == mode


def test_who_may_switch(client, settings, clock, db):
    assert press(client, "offline").status_code == 401
    for role, status in (("analyst", 200), ("reviewer", 200), ("admin", 200), ("auditor", 403)):
        client.post(f"{API}/auth/logout")
        login(client, make_user(settings, role), clock)
        assert press(client, "offline").status_code == status, role
    assert q(db, "SELECT count(*) FROM app.network_switch") == [(1,)]


def test_other_modes_are_refused(client, analyst):  # noqa: F811
    for mode in ("lab", "", None):
        assert press(client, mode).status_code == 422


def test_mode_is_not_guessed_when_the_database_is_down(settings):
    down = settings.model_copy(update={"postgres_host": "127.0.0.1", "postgres_port": 1})
    assert netmode.current_mode(down) is None


def test_the_history_cannot_be_changed(client, analyst, settings):  # noqa: F811
    press(client, "offline")
    for sql in ("UPDATE app.network_switch SET mode = 'online'", "DELETE FROM app.network_switch"):
        with psycopg.connect(**settings.postgres_conninfo()) as conn, pytest.raises(psycopg.Error):
            conn.execute(sql)
