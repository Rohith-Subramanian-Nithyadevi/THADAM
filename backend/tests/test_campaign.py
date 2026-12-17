"""F22: links between websites and campaigns. All data here is SYNTHETIC."""

import pytest

from app import campaign, correlate
from app.blobstore import BlobStore
from tests.authhelp import API
from tools import scratch_db
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_correlate import analyst, batch, jobs  # noqa: F401
from tests.test_intake import q
from tests.test_review_flow import as_role

# Six websites, fourteen complaints. UPI ties 1-2, 2-3 and 4-5; a phone number ties 3-4 and 5-6.
SITES = [f"syn-campaign-{n}.test" for n in range(1, 7)]
UPI = {1: "ring.one@labupi", 2: "ring.one@labupi", 3: "ring.two@labupi", 4: "ring.three@labupi", 5: "ring.three@labupi"}
PHONE = {3: "9000012001", 4: "9000012001", 5: "9000012002", 6: "9000012002"}


def text(site: int, upi: str | None, phone: str | None) -> str:
    out = f"SYNTHETIC complaint. I opened http://{SITES[site - 1]}/offer and lost money."
    if upi:
        out += f" I paid to UPI ID {upi} as asked."
    if phone:
        out += f" The caller used mobile number {phone}."
    return out


def complaints() -> list[str]:
    out = []
    for site, count in zip(range(1, 7), (3, 3, 2, 2, 2, 2)):
        for i in range(count):
            upi = UPI.get(site)
            if site == 2 and i == 2:
                upi = "ring.two@labupi"  # joins site 2 to site 3
            out.append(text(site, upi, PHONE.get(site)))
    return out


def store(settings) -> BlobStore:
    return BlobStore(settings.blob_root, max_bytes=settings.blob_max_bytes)


def run(settings) -> dict:
    return campaign.tick(settings)


@pytest.fixture()
def ring(client, settings, analyst, jobs, db):  # noqa: F811
    bid = batch(client, settings, complaints(), start=2200)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.sighting s SET role = 'payment_destination' FROM app.indicator i "
                  "WHERE i.id = s.indicator_id AND i.type = 'upi_vpa'")
        c.execute("UPDATE app.sighting s SET role = 'scam_contact' FROM app.indicator i "
                  "WHERE i.id = s.indicator_id AND i.type = 'phone'")
    run(settings)
    return analyst


def listed(client):
    r = client.get(f"{API}/campaigns")
    assert r.status_code == 200, r.text
    return r.json()["campaigns"]


def one(client):
    got = listed(client)
    assert len(got) == 1, got
    return client.get(f"{API}/campaigns/{got[0]['id']}").json()


def site_id(db, name):
    return q(db, "SELECT indicator_id FROM app.domain WHERE registrable = %s AND indicator_id IN "
                 "(SELECT id FROM app.indicator WHERE value_norm = %s)", name, name)[0][0]


def test_fourteen_complaints_and_six_websites_form_one_campaign_through_two_strong_link_types(ring, client):
    got = one(client)
    assert got["websites"] == 6 and got["complaints"] == 14
    assert sorted(m["name"] for m in got["members"]) == SITES
    strong = {l["type"] for l in got["links"] if l["strength"] == "strong"}
    assert {"payment_id", "contact"} <= strong
    for link in got["links"]:
        assert link["a"]["proof"]["source"] and link["b"]["proof"]["source"], link
        assert link["a"]["proof"]["value"], link


def test_a_second_run_changes_nothing(ring, client, settings, db):
    before = q(db, "SELECT count(*) FROM app.campaign_event")[0][0]
    out = run(settings)
    assert out["new_links"] == 0 and out["membership_changes"] == 0
    assert q(db, "SELECT count(*) FROM app.campaign_event")[0][0] == before


def test_unlabelled_shared_id_is_a_weak_link_and_merges_nothing(client, settings, analyst, jobs, db):  # noqa: F811
    bid = batch(client, settings, [text(1, "ring.one@labupi", None), text(2, "ring.one@labupi", None)], start=2300)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    run(settings)
    assert listed(client) == []
    assert q(db, "SELECT edge_type FROM app.edge") == [("named_together",)]


def test_a_shared_cdn_address_alone_never_merges(client, settings, analyst, jobs, db):  # noqa: F811
    bid = batch(client, settings, [text(1, None, None), text(2, None, None)], start=2400)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    for name in SITES[:2]:
        q(db, "INSERT INTO app.dns_snapshot (domain_id, status, a, ns) VALUES (%s, 'ok', '{10.9.9.9}', "
              "'{ns1.lab-dns.test}') RETURNING id", site_id(db, name))
    run(settings)
    assert sorted(r[0] for r in q(db, "SELECT edge_type FROM app.edge")) == ["same_ip", "same_nameserver"]
    assert listed(client) == []


def test_split_keeps_the_website_out_and_is_audited(ring, client, settings, db):
    cid = listed(client)[0]["id"]
    six = site_id(db, SITES[5])
    r = client.post(f"{API}/campaigns/{cid}/split", json={"website_id": six, "reason": "not the same people"})
    assert r.status_code == 204, r.text
    assert SITES[5] not in [m["name"] for m in one(client)["members"]]
    run(settings)  # the strong link is still there; the decision wins
    assert one(client)["websites"] == 5
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'campaign.split'")[0][0] == 1
    assert q(db, "SELECT count(*) FROM app.campaign_member WHERE removed_at IS NOT NULL")[0][0] == 1
    assert any(h["kind"] == "split" and h["by"] and h["detail"]["reason"] for h in one(client)["history"])


def test_merge_joins_two_campaigns_and_survives_the_next_run(ring, client, settings, db):
    cid = listed(client)[0]["id"]
    r = client.post(f"{API}/campaigns/{cid}/split",
                    json={"website_id": site_id(db, SITES[2]), "reason": "look at these apart"})
    assert r.status_code == 204, r.text
    two = listed(client)  # website 3 was the only bridge between {1, 2} and {4, 5, 6}
    assert sorted(c["websites"] for c in two) == [2, 3]
    r = client.post(f"{API}/campaigns/merge", json={"campaign_ids": [cid, cid], "reason": "same"})
    assert r.status_code == 422
    r = client.post(f"{API}/campaigns/merge", json={"campaign_ids": [c["id"] for c in two], "reason": "one ring"})
    assert r.status_code == 200, r.text
    run(settings)
    assert [c["websites"] for c in listed(client)] == [5]
    assert SITES[2] not in listed(client)[0]["names"]


def test_status_change(ring, client):
    cid = listed(client)[0]["id"]
    assert client.post(f"{API}/campaigns/{cid}/status", json={"status": "closed", "reason": "action taken"}
                       ).status_code == 204
    assert listed(client)[0]["status"] == "closed"
    assert client.post(f"{API}/campaigns/{cid}/status", json={"status": "closed", "reason": "again"}
                       ).status_code == 409


@pytest.mark.parametrize("role,read,write", [("reviewer", 200, 204), ("auditor", 200, 403), ("admin", 403, 403)])
def test_who_may_read_and_change(ring, client, clock, settings, role, read, write):  # noqa: F811
    cid = listed(client)[0]["id"]
    as_role(client, settings, clock, role)
    assert client.get(f"{API}/campaigns").status_code == read
    r = client.post(f"{API}/campaigns/{cid}/status", json={"status": "actioned", "reason": "test change"})
    assert r.status_code == write, r.text


def test_pages_with_the_same_structure_hash_alike_and_small_pages_do_not_count():
    page = "<div class='b a'>" + "<p>x</p>" * 60 + "</div>"
    assert campaign.template_hash(page) == campaign.template_hash(page.replace(">x<", ">other words<"))
    assert campaign.template_hash(page) != campaign.template_hash(page + "<span></span>")
    assert campaign.template_hash("<html><body><p>Not found</p></body></html>") is None


def test_an_apart_pair_is_never_joined_through_a_third_website():
    assert campaign.group([(1, 2), (2, 3)], {(1, 3): "apart"}) == [{1, 2}]
    assert campaign.group([(1, 2)], {(1, 2): "apart"}) == []
    assert campaign.group([], {(1, 2): "together"}) == [{1, 2}]


# ------------------------------------------------------------------ F24 re-emergence

def label_roles(db):
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE app.sighting s SET role = 'payment_destination' FROM app.indicator i "
                  "WHERE i.id = s.indicator_id AND i.type = 'upi_vpa'")


def test_a_new_mirror_of_a_closed_campaign_is_a_lead_with_reasons_and_the_time_gap(ring, client, settings, db):
    cid = listed(client)[0]["id"]
    assert client.post(f"{API}/campaigns/{cid}/status", json={"status": "closed", "reason": "notice sent"}
                       ).status_code == 204
    mirror = "http://syn-campaign-mirror.test/offer"
    bid = batch(client, settings, [f"SYNTHETIC complaint. New site {mirror} asked me to pay UPI ID ring.three@labupi."],
                start=2500)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    label_roles(db)
    run(settings)
    got = one(client)
    assert "syn-campaign-mirror.test" in [m["name"] for m in got["members"]] and got["status"] == "closed"
    assert got["leads"] and got["leads"][0]["website"] == "syn-campaign-mirror.test"
    lead = got["leads"][0]
    assert lead["campaign_status"] == "closed" and lead["gap_days"] >= 0
    assert lead["reasons"][0]["type"] == "payment_id" and "ring.three@labupi" in lead["reasons"][0]["value"]
    assert listed(client)[0]["leads"] == 1
    run(settings)                                    # a second run adds no second lead
    assert len(one(client)["leads"]) == 1
    assert q(db, "SELECT count(*) FROM audit.event WHERE action = 'campaign.reemerged'")[0][0] == 1


def test_a_new_website_joining_an_open_campaign_is_not_a_lead(ring, client, settings, db):
    bid = batch(client, settings, ["SYNTHETIC complaint. http://syn-campaign-mirror.test/x wanted UPI ID ring.three@labupi."],
                start=2600)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    label_roles(db)
    run(settings)
    assert one(client)["leads"] == []


def test_a_reopened_campaign_gives_no_lead(ring, client, settings, db):
    cid = listed(client)[0]["id"]
    for st in ("actioned", "open"):
        assert client.post(f"{API}/campaigns/{cid}/status", json={"status": st, "reason": "test step"}).status_code == 204
    bid = batch(client, settings, ["SYNTHETIC complaint. http://syn-campaign-mirror.test/x wanted UPI ID ring.three@labupi."],
                start=2700)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    label_roles(db)
    run(settings)
    assert one(client)["leads"] == []


def test_only_strong_links_are_given_as_reasons(ring, client, settings, db):
    cid = listed(client)[0]["id"]
    client.post(f"{API}/campaigns/{cid}/status", json={"status": "closed", "reason": "notice sent"})
    bid = batch(client, settings, ["SYNTHETIC complaint. http://syn-campaign-mirror.test/x wanted UPI ID ring.three@labupi."],
                start=2800)
    assert correlate.process_batch(settings, bid, "w1") == "done"
    label_roles(db)
    for name in ("syn-campaign-mirror.test", SITES[0]):     # the same server address too: a weak link
        q(db, "INSERT INTO app.dns_snapshot (domain_id, status, a, ns) VALUES (%s, 'ok', '{10.9.9.9}', "
              "'{ns1.lab-dns.test}') RETURNING id", site_id(db, name))
    run(settings)
    lead = one(client)["leads"][0]
    assert {r["type"] for r in lead["reasons"]} == {"payment_id"}
