"""Frontend Stage 7 (DECISIONS C59): Today counts (B4), global search (B8) and the reference lists (B9).
All read-only; all data SYNTHETIC; scratch databases only."""

from datetime import datetime, timedelta, timezone

import pytest

from app import dashboard_api, roles
from tests.authhelp import API
from tests.test_campaign import SITES, ring, site_id  # noqa: F401
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, record_id, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role, decide
from tools import scratch_db

LEVELS = ("critical", "high", "medium", "low", "not_scored")
GROUPS = {"complaints", "websites", "identifiers", "notices", "campaigns"}


def get(client, path, **params):
    r = client.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


# ------------------------------------------------------------------ B4 Today

def test_today_counts_are_the_queue_counts(visited, client, db):  # noqa: F811
    d = get(client, "/dashboard")
    assert d["view"] == "cases"
    counts = get(client, "/records", step="all")["counts"]
    assert {k: d["review"][k] for k in counts} == counts and counts["all"] >= 3
    for level in LEVELS:   # every number links to the queue filtered the same way, so they must agree
        want = get(client, "/records", step="to_decide", level=level)["counts"]["to_decide"]
        assert d["review"]["to_decide_by_level"][level] == want, level
    assert sum(d["review"]["to_decide_by_level"].values()) == counts["to_decide"]
    assert d["monitoring"] == {"open_alerts": 0, "by_level": {"high": 0, "medium": 0, "low": 0}, "watched": 0,
                               "next_check_at": None}
    assert d["notices"] == {"waiting_approval": 0}
    with scratch_db.connect("thadam_owner", db) as c:
        assert d["ai"]["waiting"] == roles.waiting(c)
    newest = q(db, "SELECT id, file_name, state::text, row_count FROM app.batch ORDER BY id DESC")
    assert [b["id"] for b in d["batches"]] == [r[0] for r in newest][:dashboard_api.RECENT_BATCHES]
    first = d["batches"][0]
    assert (first["file_name"], first["state"], first["rows"], first["synthetic"]) == (*newest[0][1:], True)
    read_at = datetime.fromisoformat(d["read_at"])
    assert abs((datetime.now(timezone.utc) - read_at).total_seconds()) < 60


def test_a_decision_moves_today_with_the_queue(visited, client, db):  # noqa: F811
    before = get(client, "/dashboard")["review"]
    assert decide(client, record_id(db), "requires_further_examination", remarks="SYNTHETIC").status_code == 201
    after = get(client, "/dashboard")["review"]
    assert after["further"] == before["further"] + 1 and after["to_decide"] == before["to_decide"]
    assert after == {**get(client, "/records", step="all")["counts"], "to_decide_by_level": after["to_decide_by_level"]}


def test_visits_that_ended_in_the_window_by_outcome(visited, db):  # noqa: F811
    """Every visit that ended at or after the start of the window is counted; one that ended before it is not."""
    rows = dict(q(db, "SELECT outcome::text, count(*) FROM app.capture GROUP BY 1"))
    first, last = q(db, "SELECT min(finished_at), max(finished_at) FROM app.capture")[0]
    with scratch_db.connect("thadam_owner", db) as c:
        early = dashboard_api._visits(c, first)
        late = dashboard_api._visits(c, last + timedelta(microseconds=1))
    assert early["succeeded"] == rows.pop("success") > 0
    assert early["failed"] == sum(rows.values()) and early["by_outcome"] == rows
    assert (late["succeeded"], late["failed"], late["by_outcome"]) == (0, 0, {})


def test_the_admin_sees_system_counts_and_no_case_data(visited, client, clock, settings, db):  # noqa: F811
    as_role(client, settings, clock, "admin")
    d = get(client, "/dashboard")
    assert d["view"] == "system" and set(d) == {"read_at", "view", "ai", "visits", "batches", "desk"}
    states = dict(q(db, "SELECT state::text, count(*) FROM app.batch GROUP BY 1"))
    assert d["batches"]["by_state"] == states
    assert d["batches"]["last"]["state"] == q(db, "SELECT state::text FROM app.batch ORDER BY id DESC")[0][0]
    names = [r[0] for r in q(db, "SELECT file_name FROM app.batch")]
    assert names and not any(n in str(d) for n in names)        # no file name, no acknowledgement number
    assert "SYNTHETIC-" not in str(d)
    as_role(client, settings, clock, "auditor")
    assert get(client, "/dashboard")["view"] == "cases"


# ------------------------------------------------------------------ B8 search

def test_search_groups_complaints_websites_and_identifiers(visited, client, db):  # noqa: F811
    ack, rev = q(db, "SELECT c.ncrp_ack_no, max(r.id) FROM app.complaint c JOIN app.complaint_revision r "
                     "ON r.complaint_id = c.id GROUP BY c.id ORDER BY c.id LIMIT 1")[0]
    got = get(client, "/search", q=ack)
    assert got["q"] == ack and set(got["groups"]) == GROUPS
    assert got["groups"]["complaints"] == {"total": 1, "hits": [{"ncrp_ack_no": ack, "revision_id": rev,
                                                                 "synthetic": True}]}
    sites = get(client, "/search", q="quickprofit")["groups"]
    want = q(db, "SELECT count(*) FROM app.indicator WHERE type IN ('url', 'domain') AND value_norm ILIKE %s",
             "%quickprofit%")[0][0]
    assert sites["websites"]["total"] == want >= 2
    assert all("quickprofit" in h["value"] and h["type"] in ("url", "domain") for h in sites["websites"]["hits"])
    assert sites["websites"]["hits"][0]["value"] == "quickprofit-trade.test"     # the shortest match first
    others = q(db, "SELECT count(*) FROM app.indicator WHERE type NOT IN ('url', 'domain') AND value_norm ILIKE %s",
               "%quickprofit%")[0][0]
    assert sites["identifiers"]["total"] == others                               # websites are not counted twice


def test_search_finds_identifiers_other_than_websites(ring, client, db):  # noqa: F811
    upi = q(db, "SELECT id, value_norm FROM app.indicator WHERE type = 'upi_vpa' ORDER BY id LIMIT 1")[0]
    found = get(client, "/search", q=upi[1])["groups"]
    assert {"id": upi[0], "type": "upi_vpa", "value": upi[1]} in found["identifiers"]["hits"]
    assert found["websites"]["total"] == 0


def test_search_shows_five_per_group_and_says_how_many(ring, client, db):  # noqa: F811
    every = q(db, "SELECT count(*) FROM app.indicator WHERE type IN ('url', 'domain') AND value_norm LIKE %s", "%.%")[0][0]
    got = get(client, "/search", q=".test")["groups"]["websites"]
    assert every > 5 and got["total"] == q(db, "SELECT count(*) FROM app.indicator WHERE type IN ('url', 'domain') "
                                               "AND value_norm ILIKE %s", "%.test%")[0][0]
    assert len(got["hits"]) == dashboard_api.SEARCH_PER_GROUP


def test_search_text_is_taken_as_written(visited, client):  # noqa: F811
    for text in ("%%", "__", "  "):
        got = get(client, "/search", q=text)["groups"]
        assert all(g["total"] == 0 and g["hits"] == [] for g in got.values()), text
    for bad in ("a", "x" * 201):
        assert client.get(f"{API}/search", params={"q": bad}).status_code == 422
    assert client.get(f"{API}/search").status_code == 422


def test_search_finds_a_campaign_by_a_member_website(ring, client, db):  # noqa: F811
    cid, made, value = q(db, "SELECT c.id, c.created_at, i.value_norm FROM app.campaign c JOIN app.campaign_member m "
                             "ON m.campaign_id = c.id JOIN app.indicator i ON i.id = m.indicator_id "
                             "WHERE m.removed_at IS NULL ORDER BY c.id, i.value_norm LIMIT 1")[0]
    hits = get(client, "/search", q=value)["groups"]["campaigns"]["hits"]
    assert {"id": cid, "code": f"CMP-{made.year}-{cid:04d}", "status": "open", "website": value} in hits


@pytest.mark.parametrize("role,code", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_search(visited, client, clock, settings, role, code):  # noqa: F811
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/search", params={"q": "quickprofit"}).status_code == code


# ------------------------------------------------------------------ B9 reference lists

def test_reference_lists_are_the_stored_lists_in_their_order(client, clock, settings, db):  # noqa: F811
    as_role(client, settings, clock, "reviewer")
    ref = get(client, "/config/reference")
    types = client.get(f"{API}/website-types").json()["website_types"]
    assert [t["code"] for t in ref["website_types"] if t["active"]] == [t["code"] for t in types]
    assert len(ref["website_types"]) == 21
    fraud = client.get(f"{API}/fraud-types").json()
    assert [t["code"] for t in ref["fraud_types"] if t["active"]] == [t["code"] for t in fraud["fraud_types"]]
    assert [c["code"] for c in ref["fraud_categories"]] == [c["code"] for c in fraud["categories"]]
    assert all(t["placeholder"] for t in ref["fraud_types"])
    assert [m["code"] for m in ref["payment_modes"]][:2] == ["upi", "upi_qr"] and len(ref["payment_modes"]) == 14
    assert {e["code"]: e["strength"] for e in ref["link_types"]} == dict(q(db, "SELECT code, strength FROM cfg.edge_type"))
    strengths = [e["strength"] for e in ref["link_types"]]
    assert strengths == sorted(strengths)                       # strong before weak
    assert [s["status"] for s in ref["status_order"]][0] == "blacklisted"
    assert [s["rank"] for s in ref["status_order"]] == sorted((s["rank"] for s in ref["status_order"]), reverse=True)
    outcomes = [o["code"] for o in ref["visit_outcomes"]]
    assert outcomes == [r[0] for r in q(db, "SELECT unnest(enum_range(NULL::app.capture_outcome))::text")]
    assert outcomes[0] == "success" and len(outcomes) == 15
    assert [c["code"] for c in ref["change_types"]] == [r[0] for r in q(db, "SELECT code FROM cfg.change_type ORDER BY sort")]
    assert len(ref["change_types"]) == 11 and all(c["placeholder"] for c in ref["change_types"])
    assert sorted(b["name"] for b in ref["brands"]) == sorted(r[0] for r in q(db, "SELECT name FROM cfg.brand"))
    assert {b["name"]: b["synthetic"] for b in ref["brands"]} == dict(q(db, "SELECT name, is_synthetic FROM cfg.brand"))
    assert any(b["synthetic"] for b in ref["brands"])            # the lab brands are marked SYNTHETIC
    assert len(ref["allow_list"]) == q(db, "SELECT count(*) FROM cfg.allow_list_entry")[0][0]


@pytest.mark.parametrize("role,code", [("analyst", 403), ("reviewer", 200), ("auditor", 200), ("admin", 200)])
def test_who_may_read_the_reference_lists(client, clock, settings, role, code):  # noqa: F811
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/config/reference").status_code == code


def test_nothing_here_writes(client, clock, settings):  # noqa: F811
    as_role(client, settings, clock, "reviewer")
    for path in ("/dashboard", "/search", "/config/reference"):
        assert client.post(f"{API}{path}", json={}).status_code == 405
