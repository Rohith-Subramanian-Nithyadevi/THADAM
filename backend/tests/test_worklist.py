"""Redesign part 2: the complaints list and one decision per website (app/worklist.py). SYNTHETIC data, scratch databases."""

import pytest

from tests.authhelp import API
from tests.test_campaign import ring  # noqa: F401
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role


def read(client, **params):
    r = client.get(f"{API}/complaints", params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def pair(visited, client, db):  # noqa: F811
    """(complaint id, website) of a website with more than one record: an address and its domain."""
    for c in read(client, limit=100)["complaints"]:
        for w in c["websites"]:
            if len(w["records"]) > 1:
                return c["id"], w
    # The file names only addresses: the domain is named in the same complaint too.
    cid, dom = q(db, "SELECT r.complaint_id, u.domain_id FROM app.record r JOIN app.url u ON u.indicator_id = r.indicator_id "
                     "WHERE u.domain_id IS NOT NULL ORDER BY r.id LIMIT 1")[0]
    q(db, "INSERT INTO app.record (complaint_id, indicator_id, batch_id) SELECT %s, %s, batch_id FROM app.record "
          "WHERE complaint_id = %s LIMIT 1 RETURNING id", cid, dom, cid)
    return cid, next(w for w in client.get(f"{API}/complaints/{cid}/websites").json()["websites"] if len(w["records"]) > 1)


def send(client, cid, rid, kind, **body):
    return client.post(f"{API}/complaints/{cid}/websites/{rid}/{kind}", json=body)


def test_every_complaint_once_with_its_place_in_the_file(ring, client, db):  # noqa: F811
    got = read(client, limit=100)
    total = q(db, "SELECT count(*) FROM app.complaint")[0][0]
    assert got["counts"]["all"] == total == len({c["id"] for c in got["complaints"]})
    assert all(c["number"] == c["row_no"] - 1 >= 1 for c in got["complaints"])
    assert [c["row_no"] for c in got["complaints"]] == sorted(c["row_no"] for c in got["complaints"])
    named = q(db, "SELECT count(DISTINCT complaint_id) FROM app.record")[0][0]
    assert got["counts"]["to_decide"] == named and got["counts"]["done"] == 0
    assert got["counts"]["no_website"] == total - named


def test_filters_page_and_search_agree_with_the_counts(ring, client):  # noqa: F811
    every = read(client, limit=100)
    assert every["counts"]["all"] > 1
    for show, n in every["counts"].items():
        assert len(read(client, show=show, limit=100)["complaints"]) == n
    two = [read(client, limit=1, offset=i)["complaints"][0]["id"] for i in range(2)]
    assert two == [c["id"] for c in every["complaints"][:2]]
    one = every["complaints"][0]
    assert [c["id"] for c in read(client, find=one["ack_no"])["complaints"]] == [one["id"]]
    assert read(client, find="100%_none")["counts"]["all"] == 0
    assert read(client, batch_id=999_999)["complaints"] == []


def test_one_decision_is_stored_for_every_record_and_audited(pair, client, db):
    cid, w = pair
    ids = {r["id"] for r in w["records"]}
    r = send(client, cid, w["record_id"], "decision", action="select_other_category", website_type="fake_loan", remarks="SYNTHETIC")
    assert r.status_code == 201, r.text
    assert {x["record_id"] for x in r.json()["records"]} == ids
    stored = q(db, "SELECT record_id, action::text, website_type_code FROM app.review_decision")
    assert {(a, b, c) for a, b, c in stored} == {(i, "select_other_category", "fake_loan") for i in ids}
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'review.decision'")[0][0] == len(ids)
    after = next(x for x in client.get(f"{API}/complaints/{cid}/websites").json()["websites"] if x["site"] == w["site"])
    assert (after["same"], after["step"]) == (True, "to_approve")


def test_a_refused_decision_stores_nothing(pair, client, db):
    cid, w = pair
    assert send(client, cid, w["record_id"], "decision", action="accept").json()["detail"] == "no_ai_classification"
    assert send(client, cid, w["record_id"], "decision", action="select_other_category", website_type="nope").status_code == 422
    assert send(client, cid, 999_999, "decision", action="refer").status_code in (404, 422)
    assert send(client, cid + 9_999, w["record_id"], "decision", action="mark_benign_false_positive").status_code == 404
    assert q(db, "SELECT count(*) FROM app.review_decision")[0][0] == 0


def test_approval_is_all_or_none_and_never_by_the_maker(pair, client, clock, settings, db):  # noqa: F811
    cid, w = pair
    first, *rest = sorted(r["id"] for r in w["records"])
    assert send(client, cid, first, "decision", action="mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    assert send(client, cid, first, "approval", decision="approved").status_code == 403          # an Analyst never approves
    as_role(client, settings, clock, "reviewer")
    # This Reviewer decides again on the last record only, so may not approve that one, and therefore none.
    body = {"action": "mark_benign_false_positive", "remarks": "SYNTHETIC"}
    assert client.post(f"{API}/records/{rest[-1]}/decisions", json=body).status_code == 201
    assert send(client, cid, first, "approval", decision="approved").status_code == 403
    assert q(db, "SELECT count(*) FROM app.approval")[0][0] == 0


def test_approval_finishes_the_complaint_and_a_return_brings_it_back(pair, client, clock, settings, db):  # noqa: F811
    cid, _ = pair
    sites = client.get(f"{API}/complaints/{cid}/websites").json()["websites"]
    for w in sites:
        assert send(client, cid, w["record_id"], "decision", action="mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    status = lambda: next(c for c in read(client, limit=100)["complaints"] if c["id"] == cid)  # noqa: E731
    assert status()["status"] == "to_approve"
    as_role(client, settings, clock, "reviewer")
    assert send(client, cid, sites[0]["record_id"], "approval", decision="returned").status_code == 422   # a reason is needed
    for w in sites:
        assert send(client, cid, w["record_id"], "approval", decision="approved").status_code == 201
    assert status()["status"] == "done"
    assert send(client, cid, sites[0]["record_id"], "approval", decision="approved").json()["detail"] == "nothing_to_approve"


def test_roles(visited, client, clock, settings):  # noqa: F811
    cid = read(client)["complaints"][0]["id"]
    as_role(client, settings, clock, "auditor")
    assert client.get(f"{API}/complaints").status_code == 200
    assert send(client, cid, 1, "decision", action="mark_benign_false_positive").status_code == 403
    as_role(client, settings, clock, "admin")
    assert client.get(f"{API}/complaints").status_code == 403
    assert client.get(f"{API}/complaints/{cid}/websites").status_code == 403


def waiting(client):
    r = client.get(f"{API}/approvals")
    assert r.status_code == 200, r.text
    return r.json()


def test_approvals_show_a_website_once_and_say_whose_decision_it_is(pair, client, clock, db, settings):  # noqa: F811
    cid, w = pair
    assert client.get(f"{API}/approvals").status_code == 403                   # only a Reviewer approves
    assert send(client, cid, w["record_id"], "decision", action="select_other_category", website_type="fake_loan",
                remarks="SYNTHETIC why").status_code == 201
    as_role(client, settings, clock, "reviewer")
    got = waiting(client)
    assert (got["can_approve"], got["own_waiting"], len(got["approvals"])) == (1, 0, 1)
    a = got["approvals"][0]
    assert (a["complaint_id"], a["website"], a["own"], a["remarks"]) == (cid, w["site"], False, "SYNTHETIC why")
    assert a["records"] == len(w["records"]) and a["decided_by"] and a["type_ps"]
    assert send(client, cid, a["record_id"], "approval", decision="returned", remark="SYNTHETIC").status_code == 201
    assert waiting(client)["approvals"] == []
    # The Reviewer decides it themself: it is listed, but as theirs, and approving it is refused.
    assert send(client, cid, w["record_id"], "decision", action="mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    mine = waiting(client)
    assert (mine["can_approve"], mine["own_waiting"], mine["approvals"][0]["own"]) == (0, 1, True)
    assert send(client, cid, w["record_id"], "approval", decision="approved").status_code in (403, 409)


def test_high_risk_filter_holds_only_undecided_high_risk_complaints(pair, client, db):
    cid, w = pair
    got = read(client, high="true", limit=100)
    assert got["counts"]["all"] == len(got["complaints"])
    want = {c["id"] for c in read(client, limit=100)["complaints"]
            if any(r["level"] in ("high", "critical") and r["step"] == "to_decide" for x in c["websites"] for r in x["records"])}
    assert {c["id"] for c in got["complaints"]} == want
    assert read(client, high="true", find="100%_none")["counts"]["all"] == 0


def test_the_website_list_counts_a_complaint_once(pair, client):
    """The address and the domain in one complaint are one decision, so the list must not say two."""
    cid, w = pair
    site = lambda: next(x for x in client.get(f"{API}/websites").json()["websites"] if x["name"] == w["site"])  # noqa: E731
    before = site()
    assert before["records"] > before["complaints"] == sum(before["review"].values()) == before["review"]["to_decide"]
    assert send(client, cid, w["record_id"], "decision", action="mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    assert site()["review"] == {"to_decide": before["complaints"] - 1, "to_approve": 1, "done": 0}
