"""Redesign part 1: what each role's dashboard says (app/desk.py). All data SYNTHETIC; scratch databases only."""

from app import desk
from tests.authhelp import API
from tests.test_campaign import ring  # noqa: F401
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, record_id, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role, decide
from tools import scratch_db


def read(client):
    r = client.get(f"{API}/dashboard")
    assert r.status_code == 200, r.text
    return r.json()["desk"]


def test_analyst_gets_each_complaint_once_most_urgent_first(visited, client, db):  # noqa: F811
    d = read(client)
    open_complaints = q(db, "SELECT count(DISTINCT complaint_id) FROM app.record")[0][0]
    assert d["complaints"] == open_complaints and len(d["next"]) == min(open_complaints, desk.NEXT)
    assert len({x["ack_no"] for x in d["next"]}) == len(d["next"])
    order = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 0}
    keys = [(order[x["level"]], float(x["amount"] or -1)) for x in d["next"]]
    assert keys == sorted(keys, reverse=True)
    assert all(x["website"] and "/" not in x["website"] for x in d["next"])      # the website, not one of its addresses
    client.get(f"{API}/records/{d['next'][0]['record_id']}").raise_for_status()   # the button opens something real


def test_shared_detail_counts_other_complaints_and_only_the_scammers(ring, db):  # noqa: F811
    rev, kind, others = q(db, """
        SELECT s.complaint_revision_id, i.type::text, count(DISTINCT c2.complaint_id) FROM app.sighting s
          JOIN app.complaint_revision c1 ON c1.id = s.complaint_revision_id JOIN app.indicator i ON i.id = s.indicator_id
          JOIN app.sighting s2 ON s2.indicator_id = i.id JOIN app.complaint_revision c2 ON c2.id = s2.complaint_revision_id
         WHERE c2.complaint_id <> c1.complaint_id AND s.role::text IN ('scam_site', 'scam_contact', 'payment_destination')
         GROUP BY 1, i.id, 2 ORDER BY 3 DESC, i.id LIMIT 1""")[0]
    with scratch_db.connect("thadam_owner", db) as c:
        assert desk._shared(c, rev) == {"type": kind, "others": others} and others >= 1
        c.execute("SELECT 1")
        assert desk._shared(c, 0) is None


def test_reviewer_is_offered_others_decisions_never_their_own(visited, client, clock, settings, db):  # noqa: F811
    mine, theirs = [r[0] for r in q(db, "SELECT id FROM app.record ORDER BY id LIMIT 2")]
    assert decide(client, theirs, "mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    as_role(client, settings, clock, "reviewer")
    assert decide(client, mine, "mark_benign_false_positive", remarks="SYNTHETIC").status_code == 201
    d = read(client)
    assert (d["can_approve"], d["own_waiting"]) == (1, 1)
    assert [a["record_id"] for a in d["approvals"]] == [theirs]
    assert d["approvals"][0]["state"] == "benign_false_positive" and d["approvals"][0]["decided_by"]
    assert client.post(f"{API}/records/{mine}/approval", json={"decision": "approved"}).status_code == 403
    assert client.post(f"{API}/records/{theirs}/approval", json={"decision": "approved"}).status_code == 201
    after = read(client)
    assert (after["can_approve"], after["approvals"], after["own_waiting"]) == (0, [], 1)


def test_reviewer_sees_scams_that_grew_this_week(ring, client, clock, settings, db):  # noqa: F811
    as_role(client, settings, clock, "reviewer")
    grown = read(client)["growing"]
    want = q(db, "SELECT count(*) FROM app.campaign_member m JOIN app.campaign c ON c.id = m.campaign_id "
                 "WHERE m.removed_at IS NULL AND c.id = %s", grown[0]["id"])[0][0]
    assert grown[0]["added"] == grown[0]["websites"] == want >= 2


def test_auditor_counts_come_from_the_log(visited, client, clock, settings, db):  # noqa: F811
    assert decide(client, record_id(db), "requires_further_examination", remarks="SYNTHETIC").status_code == 201
    as_role(client, settings, clock, "auditor")
    before = read(client)
    assert before["chain"] is None and before["week"]["decisions"] == 1 and before["week"]["approvals"] == 0
    assert client.get(f"{API}/users").status_code == 403
    checked = client.post(f"{API}/audit/verify").json()
    after = read(client)
    assert after["week"]["refused"] == q(db, "SELECT count(*) FROM audit.event WHERE action = 'access.denied'")[0][0]
    assert after["week"]["refused"] > before["week"]["refused"]
    assert after["chain"]["valid"] is True and after["chain"]["checked"] == checked["checked"]


def test_admin_gets_accounts_and_no_case_data(visited, client, clock, settings, db):  # noqa: F811
    as_role(client, settings, clock, "admin")
    d = read(client)
    assert set(d) == {"accounts", "mode_since"}
    unset = q(db, "SELECT count(*) FROM app.app_user WHERE is_active AND NOT totp_enabled")[0][0]
    assert d["accounts"] == {"locked": 0, "not_set_up": unset}
