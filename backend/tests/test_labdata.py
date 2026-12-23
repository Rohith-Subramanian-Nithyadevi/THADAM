"""Lab data is shown only in Lab mode; an uploaded file is always shown (DECISIONS C64)."""

import psycopg
import pytest

from app import correlate, labdata, monitor
from app.db import hide_lab_data
from tests.authhelp import API
from tests.test_correlate import analyst, batch, ind_id, jobs  # noqa: F401 (fixtures)
from tests.test_intake import q
from tests.test_netmode import press, settings  # noqa: F401 (fixture)

SHARED = "+919000011111"
LAB = f"They sent https://lab-shop.test/join and called {SHARED} for help."
MINE = f"They sent https://my-shop.test/join and called {SHARED} for help."


def load(client, settings, texts, first):  # noqa: F811
    b = batch(client, settings, texts, first)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def mark(settings, ids, lab=True):  # noqa: F811
    with psycopg.connect(**settings.postgres_conninfo()) as conn:
        n = labdata.mark(conn, ids, lab)
        conn.commit()
        return n


@pytest.fixture()
def two(client, analyst, settings, db, jobs):  # noqa: F811
    lab, mine = load(client, settings, [LAB], 1), load(client, settings, [MINE], 50)
    with psycopg.connect(**settings.postgres_conninfo()) as conn:
        uid = conn.execute("SELECT uploaded_by FROM app.batch LIMIT 1").fetchone()[0]
        for name in ("lab-shop.test", "my-shop.test"):
            conn.execute("INSERT INTO app.monitor_target (domain_id, tier, next_due_at, created_by) VALUES (%s, 'daily', now(), %s)",
                         (ind_id(db, name, "domain"), uid))
        conn.commit()
    assert mark(settings, [lab]) == 1
    return lab, mine


def seen(client):
    def get(path):
        r = client.get(f"{API}{path}")
        assert r.status_code == 200, (path, r.text)
        return r.text

    return {p: ("lab-shop.test" in get(p), "my-shop.test" in get(p)) for p in
            ("/websites", "/indicators", "/search?q=shop.test", "/records", "/monitor/targets")}


def test_every_list_follows_the_mode(client, two):
    for mode, lab in (("offline", False), ("online", False), ("lab", True)):
        press(client, mode)
        assert set(seen(client).values()) == {(lab, True)}, mode
        ids = {b["id"] for b in client.get(f"{API}/batches").json()["batches"]}
        assert ids == (set(two) if lab else {two[1]}), mode


def test_direct_addresses_and_counts_are_hidden_too(client, two, db):
    site = ind_id(db, "lab-shop.test", "domain")
    rec = q(db, f"SELECT id FROM app.record WHERE batch_id = {two[0]}")[0][0]
    for mode, status, cases in (("offline", 404, 2), ("lab", 200, 4)):  # one website = its domain and its address
        press(client, mode)
        for path in (f"/batches/{two[0]}", f"/websites/{site}", f"/records/{rec}"):
            assert client.get(f"{API}{path}").status_code == status, (mode, path)
        assert client.get(f"{API}/dashboard").json()["review"]["all"] == cases


def test_the_complaints_list_and_every_part_of_a_lab_complaint_are_hidden(client, two, db):
    rev, cid = q(db, f"SELECT cr.id, cr.complaint_id FROM app.complaint_revision cr JOIN app.batch_row br ON br.id = cr.batch_row_id "
                     f"WHERE br.batch_id = {two[0]}")[0]
    paths = [f"/revisions/{rev}/{x}" for x in ("details", "suspect-details", "identifiers", "indicators", "narrative", "reading")]
    for mode, status, n in (("offline", 404, 1), ("online", 404, 1), ("lab", 200, 2)):
        press(client, mode)
        body = client.get(f"{API}/complaints").json()
        assert (body["counts"]["all"], len(body["complaints"])) == (n, n), mode
        for path in [*paths, f"/complaints/{cid}/websites"]:
            assert client.get(f"{API}{path}").status_code == status, (mode, path)


def test_visits_scores_and_ai_looks_of_lab_websites_are_hidden(client, two, settings, db):  # noqa: F811
    site, mine = ind_id(db, "lab-shop.test", "domain"), ind_id(db, "my-shop.test", "domain")
    with psycopg.connect(**_info(db)) as conn:
        uid = conn.execute("SELECT uploaded_by FROM app.batch LIMIT 1").fetchone()[0]
        for d in (site, mine):
            conn.execute("INSERT INTO app.investigation (website_id, requested_by) VALUES (%s, %s)", (d, uid))
        conn.commit()
        jobs_all = conn.execute("SELECT count(*) FROM app.capture_job").fetchone()[0]
        hide_lab_data(conn, "offline")
        assert conn.execute("SELECT array_agg(website_id) FROM app.investigation").fetchone()[0] == [mine]
        kept = conn.execute("SELECT count(*), count(*) FILTER (WHERE target_url LIKE '%%lab-shop%%') FROM app.capture_job").fetchone()
        assert 0 < kept[0] < jobs_all and kept[1] == 0
    lab_id = q(db, f"SELECT id FROM app.investigation WHERE website_id = {site}")[0][0]
    for mode, status in (("offline", 404), ("lab", 200)):
        press(client, mode)
        assert client.get(f"{API}/investigations/{lab_id}").status_code == status


def test_a_complaint_that_is_also_in_my_file_opens_and_names_my_file(client, two, settings, db):  # noqa: F811
    from app import intake
    from tests.test_correlate import QUIET, csv_bytes, row, upload

    same = row(Acknowledgement_No="SYNTHETIC-2026121300001", Crime_Additional_Information=LAB, **QUIET)
    other = row(Acknowledgement_No="SYNTHETIC-2026121300777", Crime_Additional_Information="Nothing here.", **QUIET)
    b = upload(client, csv_bytes([other, same]), name="mine-too.csv").json()["batch"]["id"]
    assert intake.process_batch(settings, b, "w1") == "done"
    press(client, "offline")
    c = next(c for c in client.get(f"{API}/complaints").json()["complaints"] if c["ack_no"] == "SYNTHETIC-2026121300001")
    assert (c["batch_id"], c["file_name"]) == (b, "mine-too.csv")
    d = client.get(f"{API}/revisions/{c['revision_id']}/details")
    assert d.status_code == 200 and (d.json()["batch_id"], d.json()["file_name"], d.json()["row_no"]) == (b, "mine-too.csv", 3)
    assert [r["file_name"] for r in d.json()["revisions"]] == ["mine-too.csv"]
    press(client, "lab")
    assert client.get(f"{API}/revisions/{c['revision_id']}/details").json()["batch_id"] == two[0]
    again = upload(client, csv_bytes([same, other]), name="SYNTHETIC-late.csv").json()["batch"]["id"]  # a later lab file
    assert intake.process_batch(settings, again, "w1") == "done"
    assert mark(settings, [again]) == 1
    press(client, "offline")
    c = next(c for c in client.get(f"{API}/complaints").json()["complaints"] if c["ack_no"] == "SYNTHETIC-2026121300001")
    assert (c["batch_id"], c["file_name"]) == (b, "mine-too.csv")


def test_an_identifier_also_in_my_file_stays_visible_without_the_lab_complaint(client, two, db):
    press(client, "offline")
    phone = ind_id(db, SHARED, "phone")
    assert SHARED in client.get(f"{API}/indicators").text
    body = client.get(f"{API}/indicators/{phone}/sightings")
    assert body.status_code == 200 and "lab-shop.test" not in body.text
    with psycopg.connect(**_info(db)) as conn:
        assert conn.execute("SELECT count(*) FROM app.sighting WHERE indicator_id = %s", (phone,)).fetchone()[0] == 2
        hide_lab_data(conn, "offline")
        conn.rollback()  # a rollback in a request must not bring lab data back
        assert conn.execute("SELECT count(*) FROM app.sighting WHERE indicator_id = %s", (phone,)).fetchone()[0] == 1


def _info(db):
    from app.config import Settings

    return Settings(postgres_db=db).postgres_conninfo()


def test_an_identifier_becomes_ordinary_when_a_later_file_has_it(client, two, settings, db):  # noqa: F811
    press(client, "offline")
    assert "lab-shop.test" not in client.get(f"{API}/indicators").text
    load(client, settings, ["Same site https://lab-shop.test/join again."], 90)
    assert "lab-shop.test" in client.get(f"{API}/websites").text


def test_uploading_the_same_lab_file_makes_it_mine(client, two, settings, db):  # noqa: F811
    press(client, "offline")
    from tests.test_correlate import QUIET, csv_bytes, row, upload

    data = csv_bytes([row(Acknowledgement_No="SYNTHETIC-2026121300001", Crime_Additional_Information=LAB, **QUIET)])
    r = upload(client, data, name="again.csv")
    b = two[0]
    assert (r.status_code, r.json()["batch"]["id"]) == (200, b)
    assert client.get(f"{API}/batches/{b}").status_code == 200
    assert "lab-shop.test" in client.get(f"{API}/websites").text


def test_a_new_file_is_never_lab_data(client, two, settings, db):  # noqa: F811
    press(client, "lab")
    b = load(client, settings, ["New https://third-shop.test/a here."], 70)
    press(client, "offline")
    assert client.get(f"{API}/batches/{b}").status_code == 200
    assert "third-shop.test" in client.get(f"{API}/websites").text


def test_monitoring_leaves_lab_websites_alone_outside_lab(client, two, settings, db):  # noqa: F811
    press(client, "offline")
    assert monitor.tick(settings)["started"] == 1
    press(client, "lab")
    assert monitor.tick(settings)["started"] == 1


def test_marking_can_be_undone_is_audited_and_refuses_real_data(client, two, settings, db):  # noqa: F811
    assert mark(settings, [two[0]], lab=False) == 1
    assert q(db, "SELECT (SELECT count(*) FROM app.lab_revision), (SELECT count(*) FROM app.lab_indicator)") == [(0, 0)]
    assert [a for (a,) in q(db, "SELECT action FROM audit.event WHERE action LIKE 'batch.lab%%' ORDER BY seq")] == \
        ["batch.lab_marked", "batch.lab_unmarked"]
    q(db, f"UPDATE app.batch SET is_synthetic = false, file_name = 'july.csv' WHERE id = {two[1]} RETURNING 1")
    with pytest.raises(psycopg.errors.RaiseException):
        mark(settings, [two[1]])
