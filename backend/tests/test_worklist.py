"""Redesign part 2: the complaints list and one decision per website (app/worklist.py). SYNTHETIC data, scratch databases."""

import pytest

from tests.authhelp import API
from tools import scratch_db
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

# ---------------------------------------------------------------- the Excel files (31 Dec 2026)

def files(client, **params):
    r = client.get(f"{API}/complaint-files", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def test_each_file_says_the_same_numbers_as_the_table_it_opens(ring, client, db):  # noqa: F811
    got = files(client)
    assert got["total"] == len(got["files"]) == q(db, "SELECT count(*) FROM app.batch")[0][0] > 0
    for f in got["files"]:
        counts = read(client, batch_id=f["id"])["counts"]
        assert (f["complaints"], f["to_decide"], f["to_approve"], f["done"], f["no_website"]) == tuple(
            counts[k] for k in ("all", "to_decide", "to_approve", "done", "no_website"))
        assert f["reading"] == counts["all"] - sum(counts[k] for k in ("to_decide", "to_approve", "done", "no_website"))
        assert f["high"] == read(client, batch_id=f["id"], high=True)["counts"]["all"]
    assert got["all"] == {"complaints": read(client)["counts"]["all"], "to_decide": read(client)["counts"]["to_decide"],
                          "high": read(client, high=True)["counts"]["all"]}


def test_work_left_and_the_month_choose_the_files(ring, client, db):  # noqa: F811
    def add(name, state, age):
        return q(db, "INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, mapping_profile_id, state, row_count, ok_count, is_synthetic, "
                     "uploaded_by, uploaded_at) SELECT %s, sha256(%s::bytea), file_size, header_list, mapping_profile_id, %s, 0, 0, is_synthetic, uploaded_by, "
                     "now() - %s::interval FROM app.batch ORDER BY id LIMIT 1 RETURNING id", name, name, state, age)[0][0]
    empty_new, empty_old = add("SYNTHETIC_w1.csv", "completed", "1 day"), add("SYNTHETIC_w2.csv", "completed", "8 days")
    failed_new, failed_old = add("SYNTHETIC_w3.csv", "failed", "6 days"), add("SYNTHETIC_w4.csv", "failed", "70 days")
    reading_old = add("SYNTHETIC_w5.csv", "queued", "9 days")
    every, left = files(client), files(client, show="left")
    ids = {f["id"] for f in left["files"]}
    assert {empty_new, failed_new, reading_old} <= ids and not {empty_old, failed_old} & ids
    for f in every["files"]:                                                       # whoever waits for an officer is never left out
        if f["to_decide"] or f["to_approve"] or f["reading"]:
            assert f["id"] in ids
    assert every["counts"] == left["counts"] == {"all": len(every["files"]), "left": len(ids)}
    assert (every["total"], left["total"]) == (len(every["files"]), len(ids))
    # The month is the month in India, and every month that has a file is offered, newest first.
    q(db, "UPDATE app.batch SET uploaded_at = '2026-03-31T19:00:00Z' WHERE id = %s RETURNING id", failed_old)
    april = files(client, month="2026-04")
    assert [f["id"] for f in april["files"]] == [failed_old] and april["counts"] == {"all": 1, "left": 0}
    assert files(client, month="2026-03")["files"] == []
    assert "2026-04" in april["months"] and april["months"] == sorted(set(april["months"]), reverse=True)
    assert client.get(f"{API}/complaint-files", params={"month": "2026-13"}).status_code == 422
    assert client.get(f"{API}/complaint-files", params={"show": "x"}).status_code == 422


def test_a_complaint_in_two_files_counts_in_both_and_once_in_all(ring, client, db):  # noqa: F811
    before = files(client)
    old = q(db, "SELECT batch_id FROM app.batch_row WHERE complaint_revision_id IS NOT NULL ORDER BY id LIMIT 1")[0][0]
    new = q(db, "INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, mapping_profile_id, state, row_count, ok_count, "
                "is_synthetic, uploaded_by) SELECT 'SYNTHETIC_second_100%%.csv', sha256('second'), file_size, header_list, mapping_profile_id, "
                "state, 1, 1, is_synthetic, uploaded_by FROM app.batch WHERE id = %s RETURNING id", old)[0][0]
    q(db, "INSERT INTO app.batch_row (batch_id, row_no, row_sha256, cells, state, complaint_revision_id) SELECT %s, 2, row_sha256, cells, 'done', complaint_revision_id "
          "FROM app.batch_row WHERE batch_id = %s AND complaint_revision_id IS NOT NULL ORDER BY id LIMIT 1 RETURNING id", new, old)
    after = files(client)
    assert after["files"][0]["id"] == new and after["files"][0]["complaints"] == 1       # the newest file is first
    assert next(f for f in after["files"] if f["id"] == old)["complaints"] == next(f for f in before["files"] if f["id"] == old)["complaints"]
    assert after["all"] == before["all"]
    # Search by name, where % is a letter like any other; a limit cuts the list but not the total.
    assert [f["id"] for f in files(client, find="100%")["files"]] == [new]
    assert files(client, find="%%%")["files"] == []
    cut = files(client, limit=1)
    assert (len(cut["files"]), cut["total"]) == (1, after["total"])
    assert [f["id"] for f in files(client, batch_id=old)["files"]] == [old]


def test_an_auditor_reads_the_files_and_an_admin_does_not(ring, client, clock, settings):  # noqa: F811
    as_role(client, settings, clock, "auditor")
    assert files(client)["files"]
    as_role(client, settings, clock, "admin")
    assert client.get(f"{API}/complaint-files").status_code == 403


# ---------------------------------------------------------------- the Filter window (C73)

LEVEL = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 0}


def test_every_filter_and_sort_agrees_with_what_the_rows_show(ring, client, db):  # noqa: F811
    amounts = [None, 0, 1, 10_000, 10_001, 100_000, 100_001, 1_000_000, 1_000_001]
    ids = [r[0] for r in q(db, "SELECT latest_revision_id FROM app.complaint ORDER BY id")]
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("ALTER TABLE app.complaint_revision DISABLE TRIGGER USER")
        for i, rid in enumerate(ids):
            c.execute("UPDATE app.complaint_revision SET fraud_amount = %s, sub_category = %s, complaint_datetime = %s WHERE id = %s",
                      (amounts[i % 9], ["Loan", "loan ", "Job"][i % 3], f"2026-12-{10 + i % 5}T20:00:00+00:00", rid))
        c.execute("ALTER TABLE app.complaint_revision ENABLE TRIGGER USER")
    rows = read(client, limit=100)["complaints"]
    assert len(rows) == len(ids)
    money = lambda c: float(c["amount"] or 0)  # noqa: E731
    top = lambda c: max((LEVEL[w["level"]] for w in c["websites"]), default=None)  # noqa: E731
    day = lambda c: int(c["complaint_at"][8:10]) + 1  # noqa: E731   20:00 UTC is the next day in India
    checks = {
        ("money", "none"): lambda c: money(c) == 0, ("money", "to_10k"): lambda c: 0 < money(c) <= 10_000,
        ("money", "to_1l"): lambda c: 10_000 < money(c) <= 100_000, ("money", "to_10l"): lambda c: 100_000 < money(c) <= 1_000_000,
        ("money", "over_10l"): lambda c: money(c) > 1_000_000,
        ("risk", "high"): lambda c: (top(c) or 0) >= 3, ("risk", "medium"): lambda c: top(c) == 2, ("risk", "low"): lambda c: top(c) == 1,
        ("risk", "unknown"): lambda c: top(c) == 0,             # a website is named, but too little was checked
        ("about", "LOAN"): lambda c: c["sub_category"].strip().lower() == "loan",
        ("date_from", "2026-12-13"): lambda c: day(c) >= 13, ("date_to", "2026-12-13"): lambda c: day(c) <= 13,
    }
    for (key, value), fits in checks.items():
        got = read(client, limit=100, **{key: value})
        assert [c["id"] for c in got["complaints"]] == [c["id"] for c in rows if fits(c)], (key, value)
        assert got["counts"]["all"] == len(got["complaints"])
    both = read(client, limit=100, about="loan", money="none", show="no_website")["complaints"]
    assert [c["id"] for c in both] == [c["id"] for c in rows if "oan" in c["sub_category"] and money(c) == 0 and c["status"] == "no_website"]
    order = lambda **k: [c["id"] for c in read(client, limit=100, **k)["complaints"]]  # noqa: E731
    blank = lambda c: c["amount"] is None  # noqa: E731   a missing amount is last both ways
    assert order(sort="amount_desc") == [c["id"] for c in sorted(rows, key=lambda c: (blank(c), -money(c)))]
    assert order(sort="amount_asc") == [c["id"] for c in sorted(rows, key=lambda c: (blank(c), money(c)))]
    assert order(sort="risk") == [c["id"] for c in sorted(rows, key=lambda c: -(top(c) or 0))]
    assert order(sort="oldest") == [c["id"] for c in sorted(rows, key=day)]
    assert order(sort="newest") == [c["id"] for c in sorted(rows, key=lambda c: -day(c))]
    pages = [read(client, limit=1, offset=i, sort="amount_desc")["complaints"][0]["id"] for i in range(3)]
    assert pages == order(sort="amount_desc")[:3]
    # "Generate all reports" takes the same complaints in the same order.
    from app import worklist
    with scratch_db.connect("thadam_owner", db) as c:
        more = {"about": "loan", "sort": "amount_desc"}
        revs = [r["latest_revision_id"] for r in read(client, limit=100, **more)["complaints"]]
        assert worklist.chosen(c, "all", None, None, False, 500, more) == revs
    kinds = client.get(f"{API}/complaint-types").json()["types"]
    assert [(k["name"].strip().lower(), k["count"]) for k in kinds] == [
        ("job", sum(c["sub_category"] == "Job" for c in rows)), ("loan", sum("oan" in c["sub_category"] for c in rows))]
    for bad in ({"risk": "safe"}, {"money": "1 OR 1=1"}, {"sort": "id; DROP"}, {"date_from": "x"}):
        assert client.get(f"{API}/complaints", params=bad).status_code == 422
