"""F15 backend: the triage queue (who acts next, highest risk first) and the extra fields the case view needs."""

import pytest

from tests.authhelp import API, make_user
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, record_id, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import URL, as_role, as_user, approve, decide


def queue(client, **params):
    r = client.get(f"{API}/records", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def test_before_scoring_every_website_waits_and_is_shown_as_not_scored(queued, client):  # noqa: F811
    got = queue(client)
    assert got["counts"] == {"to_decide": 6, "to_approve": 0, "done": 0, "all": 6, "returned": 0, "further": 0}
    assert all(r["score"] is None and r["step"] == "to_decide" and r["state"] == "under_review" for r in got["records"])
    assert queue(client, level="not_scored")["counts"]["all"] == 6
    assert queue(client, level="low")["records"] == []       # no score is never "low"


def test_highest_risk_first_and_the_score_matches_the_score_api(visited, client, db):  # noqa: F811
    got = queue(client)["records"]
    assert len(got) == 6
    rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 0}
    keys = [(rank[r["score"]["level"]], float(r["score"]["red_flag_pct"] or -1)) for r in got]
    assert keys == sorted(keys, reverse=True)
    one = got[0]
    full = client.get(f"{API}/websites/{one['website']['id']}/score").json()["score"]
    for k in ("level", "red_flag_pct", "pct_label", "coverage_pct", "red_flags", "evaluated_criteria",
              "applicable_criteria"):
        assert one["score"][k] == full[k], k
    assert [r["id"] for r in queue(client, sort="newest")["records"]] == sorted((r["id"] for r in got), reverse=True)


def test_low_with_little_checked_is_not_shown_as_low_anywhere(visited, client, db):  # noqa: F811
    """C51: the stored level stays; the queue, its filter, the case and the record all say it is not known."""
    from tests.test_output import fields, rescore

    one = queue(client)["records"][0]
    rid, ind = one["id"], one["website"]["id"]
    for pct, shown in ((13, None), (80, "low")):
        rescore(db, ind, "low", coverage=pct)
        got = next(r for r in queue(client)["records"] if r["id"] == rid)
        assert got["score"]["level"] == shown
        assert client.get(f"{API}/websites/{ind}/score").json()["score"]["level"] == shown
        assert (rid in [r["id"] for r in queue(client, level="low")["records"]]) is (shown == "low")
        assert (rid in [r["id"] for r in queue(client, level="not_scored")["records"]]) is (shown is None)
        assert fields(client, rid)["Risk Level"] == ("Low" if shown else "Unknown")
    rescore(db, ind, "high", coverage=13)                     # red flags that were found always stand
    assert next(r for r in queue(client)["records"] if r["id"] == rid)["score"]["level"] == "high"


def test_steps_follow_decisions_and_approvals(visited, client, clock, db, settings):  # noqa: F811
    rid = record_id(db)
    decide(client, rid, "requires_further_examination")
    assert queue(client)["counts"]["to_decide"] == 6
    decide(client, rid, "select_other_category", website_type="fake_investment_trading")
    got = queue(client, step="to_approve")
    assert [r["id"] for r in got["records"]] == [rid] and got["counts"] == \
        {"to_decide": 5, "to_approve": 1, "done": 0, "all": 6, "returned": 0, "further": 0}
    assert got["records"][0]["website_type"]["label_ps"] and got["records"][0]["state"] == "modified"
    decide(client, rid, "add_remark", remarks="SYNTHETIC remark")           # a remark changes nothing
    assert queue(client, step="to_approve")["counts"]["to_approve"] == 1
    as_role(client, settings, clock, "reviewer")
    assert approve(client, rid, "returned", remark="SYNTHETIC look again").status_code == 201
    back = [r for r in queue(client)["records"] if r["id"] == rid]
    assert back and back[0]["returned"] is True
    assert approve(client, rid).status_code == 201
    assert [r["id"] for r in queue(client, step="done")["records"]] == [rid]
    assert len(queue(client, step="all")["records"]) == 6


def test_returned_and_further_examination_lists(visited, client, clock, db, settings):  # noqa: F811
    """Stage 6 (B14): two views of "to decide" that the queue tabs need. Nothing else about the steps changes."""
    rid = record_id(db)
    other = next(r["id"] for r in queue(client)["records"] if r["id"] != rid)
    decide(client, other, "requires_further_examination", remarks="SYNTHETIC look at the payment page")
    decide(client, rid, "select_other_category", website_type="fake_investment_trading")
    as_role(client, settings, clock, "reviewer")
    assert approve(client, rid, "returned", remark="SYNTHETIC look again").status_code == 201
    got = queue(client, step="returned")
    assert [r["id"] for r in got["records"]] == [rid] and got["records"][0]["returned"] is True
    assert got["counts"] == {"to_decide": 6, "to_approve": 0, "done": 0, "all": 6, "returned": 1, "further": 1}
    further = queue(client, step="further")["records"]
    assert [r["id"] for r in further] == [other] and further[0]["state"] == "needs_examination"
    assert {r["id"] for r in queue(client)["records"]} >= {rid, other}       # both are still "to decide"
    decide(client, other, "mark_benign_false_positive", remarks="SYNTHETIC checked")
    assert queue(client, step="further")["records"] == []                    # a later decision ends the examination
    one = client.get(f"{API}/output-records.csv", params={"step": "returned"})   # the export takes the same lists
    assert one.status_code == 200, one.text
    assert len([x for x in one.text.splitlines() if x.strip()]) == 2             # the header and the returned record
    assert client.get(f"{API}/output-records.csv", params={"step": "further"}).json()["detail"] == "no_records"


def test_find_batch_and_pages(visited, client, db):  # noqa: F811
    assert [r["website"]["value"] for r in queue(client, find="refund-help")["records"]] == ["refund-helpdesk.test"]
    assert len(queue(client, find="SYNTHETIC-2026121300001")["records"]) == 6
    assert queue(client, find="%")["records"] == [] and queue(client, find="_")["records"] == []   # taken as written
    assert queue(client, batch_id=999999)["counts"]["all"] == 0
    first = queue(client, limit=4)["records"]
    rest = queue(client, limit=4, offset=4)["records"]
    assert len(first) == 4 and len(rest) == 2 and not {r["id"] for r in first} & {r["id"] for r in rest}


@pytest.mark.parametrize("params", [{"step": "x"}, {"sort": "id; DROP TABLE app.record"}, {"level": "x"},
                                    {"limit": 0}, {"limit": 1000}, {"offset": -1}])
def test_bad_filters_are_refused(queued, client, params):  # noqa: F811
    assert client.get(f"{API}/records", params=params).status_code == 422


@pytest.mark.parametrize("role,code", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_read_the_queue(queued, client, clock, settings, role, code):  # noqa: F811
    as_user(client, make_user(settings, role), clock)
    assert client.get(f"{API}/records").status_code == code


def test_the_case_view_fields(visited, client, db):  # noqa: F811
    rec = client.get(f"{API}/records/{record_id(db)}").json()["record"]
    rev = q(db, "SELECT max(id) FROM app.complaint_revision WHERE complaint_id = %s", rec["complaint"]["id"])[0][0]
    assert rec["complaint"]["revision_id"] == rev and rec["complaint"]["synthetic"] is True
    assert {o["value"] for o in rec["other_websites"]} == {"quickprofit-trade.test", "refund-helpdesk.test", "example.com",
                                                             "https://example.com/offer", "labbank-official.test"}
    flags = client.get(f"{API}/websites/{rec['website']['id']}/score").json()["score"]["flags"]
    fid = next(f["id"] for f in flags if f["result"] is not None)
    assert client.post(f"{API}/flags/{fid}/confirmation", json={"state": "confirmed"}).status_code == 201
    assert rec["website"]["value"] == URL
