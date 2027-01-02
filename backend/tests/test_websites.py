"""Stage 5 (DECISIONS C57): websites list (B6), one website, links (B7), identifiers and their sightings (B5).
All read-only; all data SYNTHETIC; scratch databases only."""

import pytest

from tests.authhelp import API
from tests.test_campaign import SITES, ring, site_id  # noqa: F401
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_evidence import queued, record_id, visited  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import URL, approve, as_role, decide



def names(db):
    """The registrable domains of every website that has a record: what the list must show, one row each."""
    return {r[0] for r in q(db, "SELECT DISTINCT coalesce(d.registrable, ud.registrable) FROM app.record r "
                                "LEFT JOIN app.domain d ON d.indicator_id = r.indicator_id "
                                "LEFT JOIN app.url u ON u.indicator_id = r.indicator_id "
                                "LEFT JOIN app.domain ud ON ud.indicator_id = u.domain_id")}


def get(client, path, **params):
    r = client.get(f"{API}{path}", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


def by_name(client, **params):
    return {w["name"]: w for w in get(client, "/websites", **params)["websites"]}


# ------------------------------------------------------------------ B6 list

def test_one_row_per_website_with_its_addresses_and_the_queue_counts(visited, client, db):  # noqa: F811
    want = names(db)
    got = get(client, "/websites")
    assert len(want) >= 3 and got["total"] == len(want) and set(by_name(client)) == want
    sites = by_name(client)
    assert sites["quickprofit-trade.test"]["addresses"] == 2          # the URL and the domain
    assert sites["refund-helpdesk.test"]["addresses"] == 1
    queue = get(client, "/records", step="all")
    assert sum(w["records"] for w in sites.values()) == queue["counts"]["all"]
    for w in sites.values():          # one decision per complaint, however many addresses of the website it names
        assert sum(w["review"].values()) == w["complaints"] <= w["records"]
    # The row's score is the score of the address it opens, exactly as the score route reads it.
    for w in sites.values():
        full = get(client, f"/websites/{w['id']}/score")["score"]
        for k in ("level", "red_flag_pct", "pct_label", "coverage_pct", "red_flags", "evaluated_criteria",
                  "applicable_criteria"):
            assert w["score"][k] == full[k], (w["name"], k)
        assert (w["visit"]["outcome"] is None) is (w["visit"]["at"] is None)
        assert w["blacklist"] in ("confirmed_blacklisted", "reported", "suspected", "not_found", "unknown")
        assert w["watching"] is False


def test_highest_risk_first_and_other_orders(visited, client, db):  # noqa: F811
    rows = get(client, "/websites")["websites"]
    rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, None: 0}
    keys = [(rank[w["score"]["level"]], float(w["score"]["red_flag_pct"] or -1)) for w in rows]
    assert keys == sorted(keys, reverse=True)
    assert [w["name"] for w in get(client, "/websites", sort="name")["websites"]] == sorted(names(db))
    assert [w["complaints"] for w in get(client, "/websites", sort="complaints")["websites"]] == \
        sorted((w["complaints"] for w in rows), reverse=True)


def test_the_risk_order_itself(db):
    """The lab fixture scores too few websites to show the order, so the ORDER clause is checked on its own rows:
    the highest shown level first, then the higher red-flag %, then more complaints; not scored last."""
    from app import websites
    got = [r[0] for r in q(db, "SELECT registrable FROM (VALUES ('low', 1, 90.0, 9), ('crit', 4, 10.0, 1), "
                               "('none', NULL, NULL, 50), ('high-a', 3, 20.0, 1), ('high-b', 3, 60.0, 1), "
                               "('high-b-more', 3, 60.0, 7)) AS t(registrable, shown_rank, red_flag_pct, complaints) "
                               f"ORDER BY {websites.ORDER['risk']}")]
    assert got == ["crit", "high-b-more", "high-b", "high-a", "low", "none"]


def test_before_scoring_nothing_is_low(queued, client, db):  # noqa: F811
    rows = get(client, "/websites")["websites"]
    n = len(names(db))
    assert len(rows) == n, rows
    assert all(w["score"] is None for w in rows), [(w["name"], w["score"]) for w in rows]
    assert get(client, "/websites", level="low")["websites"] == []
    assert get(client, "/websites", level="not_scored")["total"] == n
    # Nothing was visited yet: an allow-listed site may say "skipped", a real site in lab mode "not attempted" (F09),
    # but no website says "success", and the ones still waiting say so.
    assert not any(w["visit"]["outcome"] == "success" for w in rows), [(w["name"], w["visit"]) for w in rows]
    none = sum(1 for w in rows if w["visit"]["outcome"] is None)
    assert none >= 1 and get(client, "/websites", visit="none")["total"] == none
    assert get(client, "/websites", visit="waiting")["total"] == sum(1 for w in rows if w["visit"]["waiting"])


def test_filters_and_pages(visited, client, db):  # noqa: F811
    assert set(by_name(client, find="refund")) == {"refund-helpdesk.test"}
    assert set(by_name(client, find="/join")) == {"quickprofit-trade.test"}   # any address of the site
    assert get(client, "/websites", find="100%_")["total"] == 0                # LIKE characters are plain text
    n = len(names(db))
    rows = get(client, "/websites")["websites"]
    ok = sum(1 for w in rows if w["visit"]["outcome"] == "success")
    assert ok >= 1 and get(client, "/websites", visit="success")["total"] == ok
    assert get(client, "/websites", watching="true")["total"] == 0
    assert get(client, "/websites", review="to_decide")["total"] == n
    assert get(client, "/websites", review="done")["total"] == 0
    one = get(client, "/websites", limit=1)
    assert one["total"] == n and len(one["websites"]) == 1
    assert get(client, "/websites", limit=1, offset=1)["websites"][0]["name"] != one["websites"][0]["name"]


@pytest.mark.parametrize("params", [{"level": "safe"}, {"sort": "random"}, {"limit": 500}, {"visit": "fine"},
                                    {"blacklist": "clean"}, {"status": "safe"}, {"find": "x" * 201}])
def test_bad_filters_are_refused(queued, client, params):  # noqa: F811
    assert client.get(f"{API}/websites", params=params).status_code == 422


def test_review_counts_follow_decisions(visited, client, clock, settings, db):  # noqa: F811
    rid = record_id(db)
    cid = q(db, "SELECT complaint_id FROM app.record WHERE id = %s", rid)[0][0]
    body = {"action": "select_other_category", "website_type": "fake_investment_trading"}
    assert client.post(f"{API}/complaints/{cid}/websites/{rid}/decision", json=body).status_code == 201
    site = by_name(client)["quickprofit-trade.test"]
    assert site["review"]["to_approve"] == 1
    assert get(client, "/websites", review="to_approve")["total"] == 1
    assert sum(w["review"]["to_approve"] for w in by_name(client).values()) == 1
    # Sent back by the checker: to decide again, not done (the triage queue's rule).
    before = by_name(client)["quickprofit-trade.test"]["review"]
    as_role(client, settings, clock, "reviewer")
    assert approve(client, rid, "returned", remark="SYNTHETIC look again").status_code == 201
    after = by_name(client)["quickprofit-trade.test"]["review"]
    assert after == {"to_decide": before["to_decide"] + 1, "to_approve": 0, "done": 0}


# ------------------------------------------------------------------ one website

def test_one_website_from_any_of_its_addresses(visited, client, db):  # noqa: F811
    url_id = q(db, "SELECT id FROM app.indicator WHERE value_norm = %s", URL)[0][0]
    dom_id = site_id(db, "quickprofit-trade.test")
    a, b = get(client, f"/websites/{url_id}"), get(client, f"/websites/{dom_id}")
    assert a == b
    assert a["website"]["name"] == "quickprofit-trade.test" and a["website"]["addresses"] == 2
    assert {x["value"] for x in a["addresses"]} == {URL, "quickprofit-trade.test"}
    assert all(x["score"] for x in a["addresses"])
    # The URL was visited; the bare domain has no visit of its own (the URL's visit covers it), and says so.
    assert {x["value"]: x["visit"]["outcome"] for x in a["addresses"]}[URL] == "success"
    rec = {r["address"]["value"] for r in a["records"]}
    assert rec == {URL, "quickprofit-trade.test"}
    assert all(r["step"] == "to_decide" and r["ncrp_ack_no"].startswith("SYNTHETIC") and r["revision_id"]
               for r in a["records"])
    kinds = {h["kind"] for h in a["history"]}
    assert {"visit", "score"} <= kinds
    times = [h["at"] for h in a["history"] if h["at"]]
    assert times == sorted(times, reverse=True)
    assert a["website"]["campaign"] is None and a["website"]["watching"] is None
    assert a["ai"] is None                                  # no suggestion stored in this fixture: none is made up


def test_history_shows_decisions_with_their_author(visited, client, db):  # noqa: F811
    rid = record_id(db)
    decide(client, rid, "add_remark", remarks="SYNTHETIC remark for the history")
    got = get(client, f"/websites/{site_id(db, 'quickprofit-trade.test')}")["history"]
    line = next(h for h in got if h["kind"] == "decision")
    assert line["record_id"] == rid and line["value"] == "add_remark" and line["by"] and \
        line["remark"] == "SYNTHETIC remark for the history"


def test_not_a_website(ring, client, db):  # noqa: F811
    assert client.get(f"{API}/websites/999999").status_code == 404
    other = q(db, "SELECT id FROM app.indicator WHERE type NOT IN ('url', 'domain') LIMIT 1")
    assert other, "the ring fixture names payment IDs, so a non-website identifier must exist"
    r = client.get(f"{API}/websites/{other[0][0]}")
    assert r.status_code == 422 and r.json()["detail"] == "not_a_website"
    assert client.get(f"{API}/websites/{other[0][0]}/links").status_code == 422


# ------------------------------------------------------------------ B7 links

def test_links_name_the_other_website_its_proof_and_strength(ring, client, db):  # noqa: F811
    one = site_id(db, SITES[0])
    got = get(client, f"/websites/{one}/links")
    assert got["website"] == SITES[0] and got["links"]
    for link in got["links"]:
        assert link["other"]["name"] != SITES[0] and link["other"]["name"] in SITES
        assert link["strength"] in ("strong", "weak") and link["label_en"] and link["label_ta"]
        assert link["proof_here"]["source"] and link["proof_other"]["source"]
        assert link["first_seen_at"]
    # The same links the campaign route shows for this website.
    camp = get(client, "/campaigns")["campaigns"][0]
    detail = get(client, f"/campaigns/{camp['id']}")
    mine = {(lk["type"], lk["b"]["name"] if lk["a"]["name"] == SITES[0] else lk["a"]["name"])
            for lk in detail["links"] if SITES[0] in (lk["a"]["name"], lk["b"]["name"])}
    assert {(lk["type"], lk["other"]["name"]) for lk in got["links"]} == mine
    over = get(client, f"/websites/{one}")
    assert over["website"]["campaign"]["id"] == camp["id"] and over["website"]["campaign"]["code"] == camp["code"]
    # A link no longer found (not active) is not shown.
    gone = got["links"][0]
    off = q(db, "UPDATE app.edge SET active = false WHERE edge_type = %s AND %s IN (src_id, dst_id) AND "
                "(SELECT registrable FROM app.domain WHERE indicator_id = CASE WHEN src_id = %s THEN dst_id ELSE src_id END)"
                " = %s RETURNING id", gone["type"], one, one, gone["other"]["name"])
    assert len(off) == 1
    left = {(lk["type"], lk["other"]["name"]) for lk in get(client, f"/websites/{one}/links")["links"]}
    assert (gone["type"], gone["other"]["name"]) not in left and len(left) == len(got["links"]) - 1


def test_a_website_without_links(visited, client, db):  # noqa: F811
    got = get(client, f"/websites/{site_id(db, 'refund-helpdesk.test')}/links")
    assert got == {"website": "refund-helpdesk.test", "links": []}


# ------------------------------------------------------------------ B5 identifiers

def test_identifiers_with_complaint_counts_and_where_they_were_found(visited, client, db):  # noqa: F811
    got = get(client, "/indicators")
    assert got["total"] == q(db, "SELECT count(*) FROM app.indicator")[0][0]
    assert {t["type"] for t in got["types"]} >= {"url", "domain"}
    counts = [i["complaints"] for i in got["indicators"]]
    assert counts == sorted(counts, reverse=True)
    urls = get(client, "/indicators", type="url")["indicators"]
    assert urls and all(i["type"] == "url" for i in urls)
    # Several kinds at once (C75): exactly the sum of both, and nothing else.
    both = get(client, "/indicators", type="url,domain", limit=200)
    count = {t["type"]: t["count"] for t in got["types"]}
    assert both["total"] == count["url"] + count["domain"] and {i["type"] for i in both["indicators"]} == {"url", "domain"}
    assert get(client, "/indicators", type="url,no_such_kind")["total"] == count["url"]
    url = next(i for i in urls if i["value"] == URL)
    want = q(db, "SELECT count(DISTINCT cr.complaint_id) FROM app.sighting s JOIN app.complaint_revision cr "
                 "ON cr.id = s.complaint_revision_id WHERE s.indicator_id = %s", url["id"])[0][0]
    assert url["complaints"] == want and url["status"]
    rep = get(client, "/indicators", repeated="true")["indicators"]
    assert all(i["complaints"] > 1 for i in rep)
    seen = get(client, f"/indicators/{url['id']}/sightings")
    assert seen["indicator"]["value"] == URL and seen["total"] == url["sightings"]
    for s in seen["sightings"]:
        assert s["ncrp_ack_no"].startswith("SYNTHETIC") and s["source_field"] and s["extractor"] and s["revision_id"]
        assert "snippet" not in s and s["officer"] is None
    assert client.get(f"{API}/indicators/999999/sightings").status_code == 404
    assert client.get(f"{API}/indicators", params={"type": "Bad Type"}).status_code == 422
    assert client.get(f"{API}/indicators", params={"type": "url,"}).status_code == 422


# ------------------------------------------------------------------ who

@pytest.mark.parametrize("role,code", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_read(queued, client, clock, settings, db, role, code):  # noqa: F811
    some = site_id(db, "refund-helpdesk.test")
    as_role(client, settings, clock, role)
    for path in ("/websites", f"/websites/{some}", f"/websites/{some}/links", "/indicators",
                 f"/indicators/{some}/sightings"):
        assert client.get(f"{API}{path}").status_code == code, path


def test_signed_out_is_refused(client):
    assert client.get(f"{API}/websites").status_code == 401
