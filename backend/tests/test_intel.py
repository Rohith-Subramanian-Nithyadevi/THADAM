"""F16: blacklist checks with local mirrors, PS (f). Every name and list here is SYNTHETIC.

Acceptance (FEATURES F16): a listed domain -> Confirmed Blacklisted with source, time, reason and reliability; a stale
mirror -> Unknown, never Not Found; related blacklisted domains are listed; feeds are off by default.
"""

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app import correlate, intel, scoring
from app.blobstore import BlobStore
from tests.authhelp import API, events, login, make_user
from tests.test_correlate import analyst, batch, ind_id, jobs, run, status  # noqa: F401  (fixtures and helpers)
from tests.test_intake import q
from tools import scratch_db

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
FEED = (b"value,category,listed_at\r\n"
        b"quickprofit-trade.test,investment scam,2026-12-01T10:00:00Z\r\n"
        b"https://instaloan-cash.test/apply,loan scam,2026-12-02\r\n"
        b"pay.gov-scheme-subsidy.test,fake government,\r\n"
        b"not a domain,,\r\n")
TEXTS = ["They used https://www.quickprofit-trade.test/join and green-garden-tips.test.",
         "I paid on https://instaloan-cash.test/apply and http://gov-scheme-subsidy.test/x.",
         "The site login.quickprofit-trade.test asked for money, also quickprofit-trades.test."]


@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), network_mode="lab")


@pytest.fixture()
def store(settings):
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def feed(raw=FEED, status_="ok", calls=None):
    def get(settings, url, n):
        if calls is not None:
            calls.append(url)
        return (status_, None, raw) if status_ == "ok" else (status_, "SYNTHETIC failure", None)
    return get


@pytest.fixture()
def cases(client, analyst, settings, db, jobs):  # noqa: F811
    b = batch(client, settings, TEXTS, 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    return b


def look(settings, db, value, now=NOW):
    with scratch_db.connect("thadam_app", db) as c:
        return intel.view(c, settings, ind_id(db, value), now)


def states(db):
    return dict(q(db, "SELECT DISTINCT ON (c.indicator_id) i.value_norm, c.state::text FROM app.intel_check c "
                      "JOIN app.indicator i ON i.id = c.indicator_id ORDER BY c.indicator_id, c.id DESC"))


# ------------------------------------------------------------------ reading a list
def test_a_list_is_read_and_bad_rows_are_counted():
    entries, bad = intel.parse_list(FEED)
    assert bad == 1
    assert [(e.value_type, e.value, e.registrable, e.category) for e in entries] == [
        ("domain", "quickprofit-trade.test", "quickprofit-trade.test", "investment scam"),
        ("url", "https://instaloan-cash.test/apply", "instaloan-cash.test", "loan scam"),
        ("domain", "pay.gov-scheme-subsidy.test", "gov-scheme-subsidy.test", "fake government")]
    assert entries[0].listed_at == datetime(2026, 12, 1, 10, tzinfo=timezone.utc) and entries[2].listed_at is None


@pytest.mark.parametrize("raw,why", [
    (b"", "no 'value' column"), (b"<html>Service unavailable</html>", "no 'value' column"),
    (b"value,category\r\n", "no usable entry"), (b"value\r\n???\r\n!!\r\na.test\r\n", "could not be read"),
    ("value\r\n\xe9.test".encode("latin-1"), "not UTF-8")])
def test_a_broken_download_is_never_an_empty_blacklist(raw, why):
    with pytest.raises(ValueError, match=why):
        intel.parse_list(raw)


# ------------------------------------------------------------------ the five states
def test_a_listed_domain_is_confirmed_with_source_time_reason_and_reliability(cases, settings, db, store):
    assert intel.tick(settings, store, feed(), NOW)["refreshed"] == 1
    v = look(settings, db, "quickprofit-trade.test")
    assert (v["state"], v["state_label"], v["blacklist_status"]) == ("confirmed_blacklisted", "Confirmed Blacklisted", "Yes")
    i = v["items"]
    assert list(i) == ["blacklisted_domain", "source", "blacklist_time", "category", "reliability",
                       "previous_complaints", "previous_actions", "related_blacklisted"]  # PS (f), in its order
    assert i["source"] == "Lab blacklist feed (SYNTHETIC)" and i["category"] == "investment scam"
    assert i["blacklist_time"]["listed_at"] == datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    assert i["blacklist_time"]["copy_refreshed_at"] == NOW and float(i["reliability"]) == 0.9
    assert (i["previous_complaints"], i["previous_actions"]) == (1, 0)
    assert "not, by itself, a final determination of fraud" in v["note"]
    # The F08 label follows, with its source.
    assert status(db, "quickprofit-trade.test")[0] == "blacklisted"
    assert q(db, "SELECT source, reason FROM app.indicator_status_fact WHERE status = 'blacklisted' AND indicator_id = %s",
             ind_id(db, "quickprofit-trade.test")) == [
        ("intel:lab_blacklist", "Listed by Lab blacklist feed (SYNTHETIC): investment scam, listed 2026-12-01")]


def test_a_link_on_a_blacklisted_domain_is_not_shown_as_new(cases, settings, db, store):
    url = "https://www.quickprofit-trade.test/join"
    assert status(db, url, "url")[0] == "new"
    intel.tick(settings, store, feed(), NOW)
    assert status(db, url, "url") == ("blacklisted", [])
    assert status(db, "http://gov-scheme-subsidy.test/x", "url")[0] == "new"  # its domain is not listed itself


def test_a_listed_parent_covers_sub_names_but_not_the_reverse(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    assert look(settings, db, "login.quickprofit-trade.test")["state"] == "confirmed_blacklisted"
    v = look(settings, db, "gov-scheme-subsidy.test")  # only pay.gov-scheme-subsidy.test is listed
    assert v["state"] == "suspected" and v["blacklist_status"] == "Unknown"
    assert [(r["domain"], r["link"]) for r in v["items"]["related_blacklisted"]] == [
        ("pay.gov-scheme-subsidy.test", "same_site")]


def test_a_listed_address_is_a_sign_not_a_listing_of_the_domain(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    v = look(settings, db, "instaloan-cash.test")
    assert v["state"] == "suspected" and v["items"]["blacklisted_domain"] is None
    assert v["items"]["related_blacklisted"][0]["link"] == "listed_address"


def test_every_source_current_and_negative_is_not_found(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    v = look(settings, db, "green-garden-tips.test")
    assert (v["state"], v["blacklist_status"]) == ("not_found", "No")


def test_a_lookalike_of_a_blacklisted_domain_is_suspected_and_related(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    intel.tick(settings, store, feed(), NOW + timedelta(hours=25))  # checked again now the other one is blacklisted
    v = look(settings, db, "quickprofit-trades.test", NOW + timedelta(hours=25))
    assert v["state"] == "suspected"
    assert ("quickprofit-trade.test", "lookalike") in {(r["domain"], r["link"]) for r in v["items"]["related_blacklisted"]}


def test_an_out_of_date_copy_is_unknown_never_not_found(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    later = NOW + timedelta(hours=24, minutes=1)
    v = look(settings, db, "green-garden-tips.test", later)  # nobody re-checked: the age is judged when read
    assert (v["state"], v["blacklist_status"]) == ("unknown", "Unknown") and "out of date" in v["reason"]["en"]
    out = intel.tick(settings, store, feed(status_="timeout"), later)
    assert out["failed"] == 1 and states(db)["green-garden-tips.test"] == "unknown"
    # A listing known only from the old copy is no longer "Confirmed", and nobody is cleared by it either.
    v = look(settings, db, "quickprofit-trade.test", later)
    assert v["state"] == "suspected" and "out of date" in v["reason"]["en"]
    assert status(db, "quickprofit-trade.test")[0] == "blacklisted"


def test_never_refreshed_is_unknown(cases, settings, db, store):
    intel.tick(settings, store, feed(status_="refused"), NOW)
    assert set(states(db).values()) <= {"unknown", "suspected"}
    v = look(settings, db, "green-garden-tips.test")
    assert v["state"] == "unknown" and v["sources"][0]["last_status"] == "refused"


def test_a_broken_list_keeps_the_old_copy(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    out = intel.tick(settings, store, feed(b"<html>maintenance</html>"), NOW + timedelta(hours=13))
    assert out["failed"] == 1
    assert q(db, "SELECT count(*) FROM app.intel_feed_entry WHERE removed_at IS NULL") == [(3,)]
    assert look(settings, db, "green-garden-tips.test", NOW + timedelta(hours=13))["state"] == "not_found"


@pytest.mark.parametrize("mode", ["offline", "online"])
def test_outside_the_lab_no_feed_is_used_and_nothing_is_fetched(cases, settings, db, store, mode):
    calls = []
    s = settings.model_copy(update={"network_mode": mode})
    intel.tick(s, store, feed(calls=calls), NOW)
    assert calls == []
    v = look(s, db, "green-garden-tips.test")
    assert v["state"] == "unknown" and v["sources"] == [] and "switched on" in v["reason"]["en"]


def test_a_domain_from_an_earlier_batch_is_reported(cases, client, settings, db, store):
    b2 = batch(client, settings, ["Again green-garden-tips.test took my money."], 50)
    correlate.process_batch(settings, b2, "w1")
    intel.tick(settings, store, feed(), NOW)
    v = look(settings, db, "green-garden-tips.test")
    assert v["state"] == "reported" and v["items"]["previous_complaints"] == 2 and v["blacklist_status"] == "Unknown"


def test_watching_a_website_is_not_a_report(cases, settings, db, store):
    """C65: our own watching changes nothing in the answer; a real report beside it still counts."""
    did = ind_id(db, "green-garden-tips.test")
    intel.tick(settings, store, feed(), NOW)
    with scratch_db.connect("thadam_app", db) as c:
        before = intel.view(c, settings, did, NOW)["state"]
    assert before != "reported"
    run(db, "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES "
            "(%s, 'under_monitoring', 'monitoring', 'SYNTHETIC: watched')", did)
    with scratch_db.connect("thadam_app", db) as c:
        assert intel.view(c, settings, did, NOW)["state"] == before
    run(db, "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES "
            "(%s, 'previously_reported', 'test', 'SYNTHETIC: a report')", did)
    with scratch_db.connect("thadam_app", db) as c:
        v = intel.view(c, settings, did, NOW)
    assert v["state"] == "reported" and "SYNTHETIC: a report" in v["reason"]["en"]


def test_previous_action_is_counted(cases, settings, db, store):
    run(db, "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES "
            "(%s, 'previously_actioned', 'test', 'SYNTHETIC block')", ind_id(db, "green-garden-tips.test"))
    assert look(settings, db, "green-garden-tips.test")["items"]["previous_actions"] == 1


# ------------------------------------------------------------------ keeping the copy and the labels in step
def test_a_delisted_domain_loses_the_label_but_the_history_stays(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    second = b"value\r\npay.gov-scheme-subsidy.test\r\n"
    intel.tick(settings, store, feed(second), NOW + timedelta(hours=13))
    assert status(db, "quickprofit-trade.test")[0] == "new"
    assert look(settings, db, "quickprofit-trade.test", NOW + timedelta(hours=13))["state"] == "not_found"
    assert q(db, "SELECT valid_to IS NOT NULL FROM app.indicator_status_fact WHERE source = 'intel:lab_blacklist' "
                 "AND indicator_id = %s", ind_id(db, "quickprofit-trade.test")) == [(True,)]
    assert q(db, "SELECT count(*) FROM app.intel_feed_entry WHERE removed_at IS NOT NULL") == [(2,)]
    states_ = [r[0] for r in q(db, "SELECT state::text FROM app.intel_check WHERE indicator_id = %s ORDER BY id",
                               ind_id(db, "quickprofit-trade.test"))]
    assert states_ == ["confirmed_blacklisted", "not_found"]


def test_a_tick_repeats_nothing_until_something_changes(cases, settings, db, store):
    first = intel.tick(settings, store, feed(), NOW)
    assert first["checked"] == len(states(db)) > 0
    assert intel.tick(settings, store, feed(), NOW + timedelta(minutes=1)) == {"refreshed": 0, "failed": 0, "checked": 0}
    with scratch_db.connect("thadam_owner", db) as c:  # switching a source off or on asks every domain again
        c.execute("UPDATE cfg.intel_source SET enabled = false, switched_at = %s WHERE code = 'lab_blacklist'",
                  (NOW + timedelta(minutes=2),))
    assert intel.tick(settings, store, feed(), NOW + timedelta(minutes=3))["checked"] == first["checked"]
    assert states(db)["green-garden-tips.test"] == "unknown"


def test_after_a_failure_the_feed_rests_ten_minutes(cases, settings, store):
    calls = []
    for minutes in (0, 5, 11):
        intel.tick(settings, store, feed(status_="timeout", calls=calls), NOW + timedelta(minutes=minutes))
    assert calls == ["http://feed.lab.test/feeds/blacklist.csv"] * 2


def test_a_changed_answer_asks_for_a_new_score(cases, settings, db, store):
    run(db, "DELETE FROM app.score_job")
    intel.tick(settings, store, feed(), NOW)
    queued = {r[0] for r in q(db, "SELECT i.value_norm FROM app.score_job j JOIN app.indicator i ON i.id = j.indicator_id")}
    assert {"quickprofit-trade.test", "https://www.quickprofit-trade.test/join"} <= queued
    run(db, "DELETE FROM app.score_job")
    intel.tick(settings, store, feed(), NOW + timedelta(hours=13))  # refreshed, same answers
    assert q(db, "SELECT count(*) FROM app.score_job") == [(0,)]


def test_a_shared_cdn_address_is_no_link_a_shared_server_is(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    a, b = ind_id(db, "quickprofit-trade.test"), ind_id(db, "green-garden-tips.test")
    for d in (a, b):
        run(db, "INSERT INTO app.dns_snapshot (domain_id, queried_at, resolver, status, a, cname) VALUES "
                "(%s, %s, 'SYNTHETIC', 'ok', '{10.231.203.80}', '{}')", d, NOW)
    v = look(settings, db, "green-garden-tips.test")
    assert [(r["domain"], r["link"]) for r in v["items"]["related_blacklisted"]] == [
        ("quickprofit-trade.test", "same_address")] and v["state"] == "suspected"
    run(db, "INSERT INTO app.dns_snapshot (domain_id, queried_at, resolver, status, a, cname) VALUES "
            "(%s, %s, 'SYNTHETIC', 'ok', '{10.231.203.80}', '{x.edge.lab-cdn.test}')", b, NOW + timedelta(minutes=1))
    assert look(settings, db, "green-garden-tips.test")["items"]["related_blacklisted"] == []


# ------------------------------------------------------------------ the scorer (rule "Blacklisted")
def test_the_blacklist_rule_is_three_valued():
    run_ = scoring.blacklist_listed
    src = {"source": "x", "current": True, "listed": False}
    assert run_({"statuses": [{"status": "blacklisted", "source": "intel:x"}]}, {}).result is True
    assert run_({"statuses": [], "intel": None}, {}).result is None
    assert run_({"statuses": [], "intel": {"state": "unknown", "sources": []}}, {}).result is None
    assert run_({"statuses": [], "intel": {"state": "unknown", "sources": [{**src, "current": False}]}}, {}).result is None
    assert run_({"statuses": [], "intel": {"state": "not_found", "sources": [src]}}, {}).result is False
    assert run_({"statuses": [], "intel": {"state": "reported", "sources": [src]}}, {}).result is False


def test_the_score_snapshot_holds_the_latest_check(cases, settings, db, store):
    from app import score

    intel.tick(settings, store, feed(), NOW)
    with scratch_db.connect("thadam_app", db) as c:
        got = score.gather(c, ind_id(db, "green-garden-tips.test"), NOW)["intel"]
    assert got["state"] == "not_found" and got["sources"] == [
        {"source": "lab_blacklist", "current": True, "listed": False}]


# ------------------------------------------------------------------ the database refuses wrong answers
def test_sql_not_found_needs_current_negative_sources(cases, db):
    ind = ind_id(db, "green-garden-tips.test")
    ins = ("INSERT INTO app.intel_check (indicator_id, state, reason_en, reason_ta, sources, prior_complaints, "
           "prior_actions) VALUES (%s, %s, 'x', 'x', %s, 0, 0)")
    for state, src in (("not_found", "[]"), ("not_found", '[{"current": false, "listed": false}]'),
                       ("not_found", '[{"current": true, "listed": true}]'), ("not_found", '[{"listed": false}]'),
                       ("confirmed_blacklisted", "[]"), ("confirmed_blacklisted", '[{"current": false, "listed": true}]')):
        with scratch_db.connect("thadam_app", db) as c, pytest.raises(psycopg.errors.RaiseException):
            c.execute(ins, (ind, state, src))


def test_checks_are_insert_only_and_only_a_list_fact_can_end(cases, settings, db, store):
    intel.tick(settings, store, feed(), NOW)
    for t in ("app.intel_check", "app.intel_hit", "app.intel_source_refresh"):
        with scratch_db.connect("thadam_owner", db) as c, pytest.raises(psycopg.errors.RaiseException):
            c.execute(f"DELETE FROM {t}")
    ind = ind_id(db, "quickprofit-trade.test")
    run(db, "INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason) VALUES "
            "(%s, 'under_monitoring', 'test', 'SYNTHETIC')", ind)
    with scratch_db.connect("thadam_app", db) as c, pytest.raises(psycopg.errors.RaiseException):
        c.execute("UPDATE app.indicator_status_fact SET valid_to = now() WHERE source = 'test'")
    with scratch_db.connect("thadam_owner", db) as c, pytest.raises(psycopg.errors.RaiseException):
        c.execute("UPDATE app.indicator_status_fact SET reason = 'x' WHERE source = 'intel:lab_blacklist'")


# ------------------------------------------------------------------ API
WING = "value,category,listed_at\r\ngreen-garden-tips.test,SYNTHETIC entry,2026-12-10\r\n".encode()


def load(client, code="wing_list", data=WING):
    return client.post(f"{API}/intel-sources/{code}/list", content=data,
                       headers={"Content-Type": "application/octet-stream"})


def test_an_admin_loads_a_list_and_switches_it_on(cases, client, settings, clock, db, store):
    ind = ind_id(db, "green-garden-tips.test")
    clock.advance(30)
    login(client, make_user(settings, "admin"), clock)
    r = load(client)
    assert r.status_code == 201 and r.json()["entries"] == 1, r.text
    assert client.post(f"{API}/intel-sources/wing_list/enabled", json={"enabled": True}).status_code == 200
    s = {x["code"]: x for x in client.get(f"{API}/intel-sources").json()["sources"]}
    assert s["wing_list"]["in_use"] and s["wing_list"]["current"] and s["wing_list"]["entries"] == 1
    assert s["wing_list"]["is_placeholder"] is True
    assert [e[0] for e in events(db, "intel.")] == ["intel.refreshed", "intel.source_switched"]
    assert client.get(f"{API}/domains/{ind}/blacklist").status_code == 403  # an Admin does not read cases
    offline = settings.model_copy(update={"network_mode": "offline"})
    with scratch_db.connect("thadam_app", db) as c:  # a file list works with the network off
        assert intel.view(c, offline, ind)["state"] == "confirmed_blacklisted"


def test_a_bad_list_is_refused_with_the_reason(client, settings, clock):
    login(client, make_user(settings, "admin"), clock)
    r = load(client, data=b"domain\r\nx.test\r\n")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "list_refused"
    assert load(client, code="lab_blacklist").status_code == 409
    assert load(client, code="nope").status_code == 404


@pytest.mark.parametrize("role,read,write", [("analyst", 200, 403), ("reviewer", 200, 403), ("auditor", 200, 403)])
def test_who_may_read_and_load(cases, client, settings, clock, db, role, read, write):
    clock.advance(30)
    login(client, make_user(settings, role), clock)
    ind = ind_id(db, "green-garden-tips.test")
    r = client.get(f"{API}/domains/{ind}/blacklist")
    assert r.status_code == read and r.json()["state"] == "unknown" and r.headers["cache-control"] == "no-store"
    assert load(client).status_code == write
    assert client.post(f"{API}/intel-sources/wing_list/enabled", json={"enabled": True}).status_code == write
