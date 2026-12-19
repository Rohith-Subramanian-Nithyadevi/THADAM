"""F08: normalisation, correlation, look-alikes and status labels with precedence.

Every value here is SYNTHETIC (lab catalogue, D24, or .test names). Acceptance (FEATURES F08):
- a domain seen in an earlier batch shows "Previously Reported";
- `sbi-kyc.test` matches `sbi-kyc.top`;
- a homoglyph domain matches by skeleton;
- every look-alike shows which similarity fired and its score;
- a domain both Blacklisted and Under Monitoring shows one primary status plus a secondary tag;
- an allow-list match needs no conflicting intelligence (whitelisted wins only with no active fact ranked 30+).
Owner decisions (13 Dec): the official Public Suffix List and Unicode confusables.txt bundled as data files,
read by our own code; own edit distance and Jaro-Winkler (no RapidFuzz); brand list PLACEHOLDER (SYNTHETIC lab
brands only); thresholds are starting values in settings.
"""

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest

from app import correlate, extract, intake, roles
from tests.authhelp import API, events, login, make_user
from tests.test_intake import csv_bytes, q, row, upload
from tools import scratch_db

DATA = Path(correlate.__file__).parent / "data"


def run(db, sql, *args):
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute(sql, args)
        c.commit()


def methods(new, known, **kw):
    return {m.method: m.score for m in correlate.compare(correlate.domain_parts(new),
                                                         correlate.domain_parts(known), **kw)}


# ------------------------------------------------------------------ the two data files
def test_the_data_files_are_the_ones_downloaded_with_permission():
    # Downloaded 13 Dec 2026 with the owner's permission; never refreshed online.
    assert hashlib.sha256((DATA / "public_suffix_list.dat").read_bytes()).hexdigest() == \
        "d4013c3b181b0b51b7e31f310043a3115677328f538bdce5ebddde4e6374215b"
    assert hashlib.sha256((DATA / "confusables.txt").read_bytes()).hexdigest() == \
        "6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92"
    assert correlate.psl_version() == "2026-12-12_19-33-27_UTC"
    assert correlate.confusables_version() == "18.0.0"


# ------------------------------------------------------------------ domain parts
@pytest.mark.parametrize("host,registrable,label,suffix", [
    ("sbi-kyc.top", "sbi-kyc.top", "sbi-kyc", "top"),
    ("www.sbi-kyc.top", "sbi-kyc.top", "sbi-kyc", "top"),
    ("a.b.co.in", "b.co.in", "b", "co.in"),
    ("x.netlify.app", "x.netlify.app", "x", "netlify.app"),        # private suffix: each site is its own name
    ("foo.github.io", "foo.github.io", "foo", "github.io"),
    ("docs.lab-drive.test", "lab-drive.test", "lab-drive", "test"),  # not in the list: the last label is the suffix
    ("a.b.ck", "a.b.ck", "a", "b.ck"),                              # wildcard rule *.ck
    ("www.ck", "www.ck", "www", "ck"),                              # exception rule !www.ck
])
def test_the_registrable_name_comes_from_the_public_suffix_list(host, registrable, label, suffix):
    p = correlate.domain_parts(host)
    assert (p.registrable, p.label, p.suffix) == (registrable, label, suffix)
    assert p.label_len == len(label)


def test_a_suffix_alone_has_no_registrable_name():
    assert correlate.domain_parts("co.in") is None
    assert correlate.domain_parts("netlify.app") is None


def test_an_international_name_keeps_its_readable_form_and_skeleton():
    p = correlate.domain_parts("xn--ynthetic-bank-ohl.test")   # Cyrillic "ѕ" in place of Latin "s"
    assert p.registrable == "xn--ynthetic-bank-ohl.test"
    assert p.unicode_form == "ѕynthetic-bank.test"
    assert p.skeleton == "synthetic-bank"
    assert p.label_len == len("ѕynthetic-bank")


@pytest.mark.parametrize("a,b", [("ѕbі", "sbi"), ("paypa1", "paypal"), ("g00gle", "google"),
                                 ("rnicrosoft", "microsoft")])
def test_homoglyphs_share_a_skeleton(a, b):
    assert correlate.skeleton(a) == correlate.skeleton(b)


def test_different_names_keep_different_skeletons():
    assert correlate.skeleton("sbi") != correlate.skeleton("sbm")


# ------------------------------------------------------------------ distances
def test_edit_distance():
    assert correlate.levenshtein("kitten", "sitting") == 3
    assert correlate.levenshtein("", "abc") == 3
    assert correlate.levenshtein("same", "same") == 0


def test_jaro_winkler_matches_the_published_examples():
    assert correlate.jaro_winkler("martha", "marhta") == pytest.approx(0.9611, abs=1e-4)
    assert correlate.jaro_winkler("dwayne", "duane") == pytest.approx(0.8400, abs=1e-4)
    assert correlate.jaro_winkler("dixon", "dicksonx") == pytest.approx(0.8133, abs=1e-4)
    assert correlate.jaro_winkler("same", "same") == 1.0
    assert correlate.jaro_winkler("abc", "") == 0.0


# ------------------------------------------------------------------ look-alike rules
def test_same_name_different_ending_is_a_tld_variant():
    assert methods("sbi-kyc.test", "sbi-kyc.top") == {"tld_variant": 1.0}


def test_a_homoglyph_domain_matches_by_skeleton():
    got = methods("xn--ynthetic-bank-ohl.test", "synthetic-bank.test")
    assert got["confusable_skeleton"] == 1.0


def test_a_small_spelling_change_fires_edit_distance_and_jaro_winkler_with_scores():
    got = methods("labbamk-official.test", "labbank-official.test")
    assert got["edit_distance"] == pytest.approx(1 - 1 / 16, abs=1e-4)
    assert got["jaro_winkler"] >= 0.90


def test_two_edits_are_allowed_on_a_long_name_but_not_more():
    assert methods("labbnk-oficial.test", "labbank-official.test")["edit_distance"] == pytest.approx(1 - 2 / 16, abs=1e-4)
    assert "edit_distance" not in methods("lbbnk-ofcal.test", "labbank-official.test")


def test_a_short_name_needs_two_signals():
    # "sbl" vs "sbi": one edit, but Jaro-Winkler 0.82 < 0.90 -> one signal only -> no match (dossier F3 pitfall).
    assert methods("sbl.test", "sbi.test") == {}
    # "sbii" vs "sbi": one edit and Jaro-Winkler 0.94 -> two signals -> both shown.
    got = methods("sbii.test", "sbi.test")
    assert set(got) == {"edit_distance", "jaro_winkler"}
    # "tnpayqr" vs "tnpay": two edits are too many for a 5-letter name, so Jaro-Winkler 0.94 stands alone.
    assert correlate.jaro_winkler("tnpayqr", "tnpay") >= 0.90
    assert methods("tnpayqr.test", "tnpay.test") == {}


def test_unrelated_names_and_the_same_site_do_not_match():
    assert methods("quickprofit-trade.test", "labbank-official.test") == {}
    assert methods("www.sbi-kyc.top", "sbi-kyc.top") == {}
    assert methods("docs.lab-drive.test", "files.lab-drive.test") == {}


def test_thresholds_come_from_the_arguments():
    assert "jaro_winkler" not in methods("labbamk-official.test", "labbank-official.test", min_jw=0.999)
    assert "edit_distance" not in methods("labbnk-oficial.test", "labbank-official.test", max_edit=1)


def test_a_brand_name_inside_another_name_is_a_brand_lure():
    hit = correlate.brand_lure(correlate.domain_parts("labbank-kyc-update.test"), ["labbank"])
    assert hit == pytest.approx(len("labbank") / len("labbank-kyc-update"), abs=1e-4)
    assert correlate.brand_lure(correlate.domain_parts("xlabbankx.test"), ["labbank"]) is None  # not a whole part
    assert correlate.brand_lure(correlate.domain_parts("sb-kyc.test"), ["sb"]) is None          # too short to use


# ------------------------------------------------------------------ the database: grants and precedence
def test_the_app_cannot_rewrite_status_facts_matches_or_configuration(app_conn):
    for sql in ("UPDATE app.indicator_status_fact SET status = 'new'", "DELETE FROM app.indicator_status_fact",
                "DELETE FROM app.lookalike_match", "UPDATE app.lookalike_match SET score = 0",
                "UPDATE app.domain SET label = 'x'", "DELETE FROM app.domain",
                "UPDATE cfg.status_precedence SET rank = 1", "INSERT INTO cfg.allow_list_entry "
                "(kind, value_norm, source, is_synthetic) VALUES ('domain', 'x.test', 'test', true)"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(sql)
        app_conn.rollback()


def _indicator(c, value):
    return c.execute("INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) "
                     "VALUES ('domain', %s, %s, true) RETURNING id", (value, value)).fetchone()[0]


def _fact(c, ind, status, source="test", ended=False):
    c.execute("INSERT INTO app.indicator_status_fact (indicator_id, status, source, reason, valid_to) "
              "VALUES (%s, %s, %s, 'SYNTHETIC test fact', CASE WHEN %s THEN now() END)", (ind, status, source, ended))


def _status(c, ind):
    return c.execute("SELECT app.primary_status(%s)::text, app.status_tags(%s)::text[]", (ind, ind)).fetchone()


def test_one_primary_status_by_precedence_and_the_rest_as_tags(owner_conn):
    c = owner_conn
    a, b, w, wb, wr, e = (_indicator(c, f"{n}.test") for n in ("a", "b", "w", "wb", "wr", "e"))
    assert _status(c, a) == ("new", [])
    _fact(c, a, "previously_reported", "internal_complaints")
    assert _status(c, a) == ("previously_reported", [])
    _fact(c, b, "under_monitoring")
    _fact(c, b, "blacklisted")
    assert _status(c, b) == ("blacklisted", ["under_monitoring"])
    _fact(c, w, "whitelisted_benign", "allow_list")
    assert _status(c, w) == ("whitelisted_benign", [])
    _fact(c, wb, "whitelisted_benign", "allow_list")
    _fact(c, wb, "blacklisted")
    assert _status(c, wb) == ("blacklisted", ["whitelisted_benign"])     # allow-list never hides intelligence
    _fact(c, wr, "whitelisted_benign", "allow_list")
    _fact(c, wr, "previously_reported", "internal_complaints")
    assert _status(c, wr) == ("previously_reported", ["whitelisted_benign"])  # rank 30 is enough (design §7)
    _fact(c, e, "blacklisted", ended=True)                                 # an ended fact no longer counts
    assert _status(c, e) == ("new", [])
    # The order lives in a table, so the Wing can change it.
    c.execute("UPDATE cfg.status_precedence SET rank = 70 WHERE status = 'under_monitoring'")
    assert _status(c, b) == ("under_monitoring", ["blacklisted"])


def test_one_active_fact_per_status_and_source(owner_conn):
    ind = _indicator(owner_conn, "dup.test")
    _fact(owner_conn, ind, "blacklisted", "intel:x")
    with pytest.raises(psycopg.errors.UniqueViolation):
        _fact(owner_conn, ind, "blacklisted", "intel:x")


# ------------------------------------------------------------------ the worker job (database)
@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), correlate_chunk=3)


@pytest.fixture()
def jobs(monkeypatch):
    """Records worker tasks instead of sending them: a real worker must never see a scratch database."""
    calls = {"extract": [], "correlate": []}
    monkeypatch.setattr(intake, "dispatch", lambda s, b: None)
    monkeypatch.setattr(extract, "dispatch", lambda s, b: calls["extract"].append(b))
    monkeypatch.setattr(roles, "dispatch", lambda s, b: None)
    monkeypatch.setattr(correlate, "dispatch", lambda s, b: calls["correlate"].append(b))
    return calls


@pytest.fixture()
def analyst(client, settings, clock):
    user = make_user(settings, "analyst")
    login(client, user, clock)
    return user


QUIET = dict(Suspect_Mobile="", Suspect_Email="", Suspect_Website_URL="", Suspect_UPI_ID="")


def batch(client, settings, texts, start):
    rows = [row(Acknowledgement_No=f"SYNTHETIC-20261213{start + i:05d}", Crime_Additional_Information=t, **QUIET)
            for i, t in enumerate(texts)]
    r = upload(client, csv_bytes(rows), name=f"SYNTHETIC-{start}.csv")
    assert r.status_code == 201, r.text
    batch_id = r.json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "w1") == "done"
    assert extract.process_batch(settings, batch_id, "w1") == "done"
    return batch_id


def ind_id(db, value, type_="domain"):
    return q(db, "SELECT id FROM app.indicator WHERE type = %s AND value_norm = %s", type_, value)[0][0]


def status(db, value, type_="domain"):
    i = ind_id(db, value, type_)
    return q(db, "SELECT app.primary_status(%s)::text, app.status_tags(%s)::text[]", i, i)[0]


def matches(db, value):
    return {(m, d, float(s)) for m, d, s in q(
        db, "SELECT method::text, matched_domain, score FROM app.lookalike_match m JOIN app.indicator i "
            "ON i.id = m.indicator_id WHERE i.value_norm = %s", value)}


FIRST = ["They sent https://sbi-kyc.top/login?utm_source=x and the site synthetic-bank.test. "
         "I checked the real bank site labbank-official.test.",
         "Same link sbi-kyc.top was sent to my friend too."]
SECOND = ["Again the link sbi-kyc.top/pay, then sbi-kyc.test/verify and https://ѕynthetic-bank.test/login.",
          "They used labbamk-official.test and labbank-kyc-update.test. I also checked labbank-official.test."]


def test_extraction_queues_correlation(client, analyst, settings, db, jobs):
    b1 = batch(client, settings, FIRST, 1)
    assert jobs["correlate"] == [b1]
    assert q(db, "SELECT state::text FROM app.work_item WHERE stage = 'correlate' AND subject_id = %s", b1) == \
        [("queued",)]


def test_a_www_link_belongs_to_the_domain_without_www(client, analyst, settings, db, jobs):
    b = batch(client, settings, ["Paid on https://www.sbi-kyc.top/login today."], 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    assert q(db, "SELECT u.host, u.domain_id FROM app.url u") == [("www.sbi-kyc.top", ind_id(db, "sbi-kyc.top"))]


def test_two_batches_end_to_end(client, analyst, settings, db, jobs):
    b1 = batch(client, settings, FIRST, 1)
    assert correlate.process_batch(settings, b1, "w1") == "done"
    # First batch: two complaints mention sbi-kyc.top, but in the same batch -> still New.
    assert status(db, "sbi-kyc.top") == ("new", [])
    assert status(db, "labbank-official.test") == ("whitelisted_benign", [])
    # Domain and URL parts are stored once per indicator.
    assert q(db, "SELECT registrable, label, suffix, skeleton FROM app.domain d JOIN app.indicator i "
                 "ON i.id = d.indicator_id WHERE i.value_norm = 'sbi-kyc.top'") == \
        [("sbi-kyc.top", "sbi-kyc", "top", "sbi-kyc")]
    url = q(db, "SELECT u.scheme, u.host, u.path, u.query_kept, u.domain_id FROM app.url u JOIN app.indicator i "
                "ON i.id = u.indicator_id WHERE i.value_norm = 'https://sbi-kyc.top/login'")
    assert url == [("https", "sbi-kyc.top", "/login", None, ind_id(db, "sbi-kyc.top"))]

    b2 = batch(client, settings, SECOND, 10)
    assert correlate.process_batch(settings, b2, "w1") == "done"
    # A domain seen in an earlier batch shows Previously Reported (FEATURES F08).
    assert status(db, "sbi-kyc.top") == ("previously_reported", [])
    reason = q(db, "SELECT source, reason FROM app.indicator_status_fact f JOIN app.indicator i ON i.id = f.indicator_id "
                   "WHERE i.value_norm = 'sbi-kyc.top'")
    assert reason[0][0] == "internal_complaints" and "earlier batch" in reason[0][1]
    # New in this batch only -> New.
    assert status(db, "sbi-kyc.test")[0] == "new"
    # sbi-kyc.test matches sbi-kyc.top; the homoglyph matches by skeleton; each shows method and score.
    assert ("tld_variant", "sbi-kyc.top", 1.0) in matches(db, "sbi-kyc.test")
    assert ("confusable_skeleton", "synthetic-bank.test", 1.0) in matches(db, "xn--ynthetic-bank-ohl.test")
    # Look-alikes of a SYNTHETIC brand's genuine site point at the brand.
    near = matches(db, "labbamk-official.test")
    assert ("edit_distance", "labbank-official.test", 0.9375) in near
    assert q(db, "SELECT count(*) FROM app.lookalike_match m JOIN app.indicator i ON i.id = m.indicator_id "
                 "WHERE i.value_norm = 'labbamk-official.test' AND m.brand_id IS NOT NULL "
                 "AND m.matched_indicator_id IS NULL") != [(0,)]
    assert {m for m, _, _ in matches(db, "labbank-kyc-update.test")} >= {"brand_lure"}
    # The genuine site itself is never a look-alike of its own brand.
    assert matches(db, "labbank-official.test") == set()
    # An allow-listed site mentioned in two batches: rank 30 beats the allow-list (design §7, question for owner).
    assert status(db, "labbank-official.test") == ("previously_reported", ["whitelisted_benign"])
    ev = events(db, "correlate.")
    assert [e[0] for e in ev] == ["correlate.batch", "correlate.batch"]
    assert ev[1][3]["lookalikes"] >= 4 and ev[1][3]["psl_version"] == correlate.psl_version()


def test_a_genuine_shop_is_no_lookalike_and_its_copies_still_are(client, analyst, settings, db, jobs):
    """C52: amazon.in was flagged as a copy of amazon.com. Names only: nothing is visited or looked up here."""
    b1 = batch(client, settings, ["I bought on amazon.com first."], 1)
    assert correlate.process_batch(settings, b1, "w1") == "done"
    b2 = batch(client, settings, ["Then on amazon.in and amazon.co.uk, then amazon.top and amazom.in and amazon-offers.test."], 10)
    assert correlate.process_batch(settings, b2, "w1") == "done"
    for genuine in ("amazon.com", "amazon.in", "amazon.co.uk"):
        assert matches(db, genuine) == set()
        assert status(db, genuine)[0] != "whitelisted_benign"     # still visited and scored: a seller on it can cheat
    brand = q(db, "SELECT i.value_norm, m.method::text, m.matched_domain FROM app.lookalike_match m JOIN app.indicator i "
                  "ON i.id = m.indicator_id WHERE m.brand_id IS NOT NULL")
    assert ("amazon.top", "tld_variant", "amazon.in") in brand and ("amazom.in", "edit_distance", "amazon.in") in brand
    assert len(brand) == len({(v, m) for v, m, _ in brand})       # once per method, not for each of its 20+ stores
    assert {m for m, _, _ in matches(db, "amazon-offers.test")} >= {"brand_lure"}


def test_a_match_stored_before_the_brand_was_known_no_longer_counts(client, analyst, settings, db, jobs):
    from app import payflow, score
    from tools import scratch_db

    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE cfg.brand SET active = false WHERE name = 'Amazon'")
    b = batch(client, settings, ["First amazon.com, then amazon.in, then amazon.top."], 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    stored = {v: matches(db, v) for v in ("amazon.com", "amazon.in", "amazon.top")}
    later = next(v for v in ("amazon.in", "amazon.com") if stored[v])         # which came first depends on the reading order

    def looks(value):
        with score.connect(settings, "test") as conn:
            got = score.gather(conn, ind_id(db, value), datetime.now(timezone.utc))["lookalikes"], payflow._suspicious(conn, value)
            conn.rollback()
        api = client.get(f"{API}/indicators/{ind_id(db, value)}/correlation").json()["lookalikes"]
        return bool(got[0]), "lookalike" in got[1], any(x["direction"] == "resembles" for x in api)

    assert looks(later) == (True, True, True)
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute("UPDATE cfg.brand SET active = true WHERE name = 'Amazon'")
    assert looks(later) == (False, False, False) and matches(db, later) == stored[later]   # the stored row is untouched
    if stored["amazon.top"]:
        assert looks("amazon.top") == (True, True, True)


def test_running_the_job_again_adds_nothing(client, analyst, settings, db, jobs):
    b1 = batch(client, settings, FIRST, 1)
    correlate.process_batch(settings, b1, "w1")
    b2 = batch(client, settings, SECOND, 10)
    correlate.process_batch(settings, b2, "w1")
    count = ("SELECT (SELECT count(*) FROM app.domain), (SELECT count(*) FROM app.url), "
             "(SELECT count(*) FROM app.indicator_status_fact), (SELECT count(*) FROM app.lookalike_match)")
    before = q(db, count)
    run(db, "UPDATE app.work_item SET state = 'queued', attempts = 0 WHERE stage = 'correlate'")
    assert correlate.process_batch(settings, b2, "w2") == "done"
    assert correlate.process_batch(settings, b1, "w2") == "done"
    assert q(db, count) == before


def test_a_second_worker_waits_while_the_lease_is_held(client, analyst, settings, db, jobs):
    b1 = batch(client, settings, FIRST, 1)
    run(db, "UPDATE app.work_item SET state = 'leased', lease_owner = 'other', lease_until = now() + interval '5 min', "
            "attempts = 1 WHERE stage = 'correlate'")
    assert correlate.process_batch(settings, b1, "w2") == "busy"
    assert q(db, "SELECT count(*) FROM app.domain") == [(0,)]


def test_the_reaper_requeues_an_expired_correlation(client, analyst, settings, db, jobs):
    b1 = batch(client, settings, FIRST, 1)
    jobs["correlate"].clear()
    run(db, "UPDATE app.work_item SET state = 'leased', lease_owner = 'gone', lease_until = now() - interval '1 min', "
            "attempts = 1 WHERE stage = 'correlate'")
    assert b1 in intake.reap(settings)
    assert jobs["correlate"] == [b1]


def test_batches_saved_before_this_feature_are_queued_by_the_migration(empty_db):
    scratch_db.upgrade(empty_db, "0006")
    with scratch_db.connect("thadam_owner", empty_db) as c:
        uid = c.execute("INSERT INTO app.app_user (username, display_name, role, password_hash, is_synthetic) "
                        "VALUES ('SYNTHETIC_old', 'SYNTHETIC old', 'analyst', 'x', true) RETURNING id").fetchone()[0]
        bid = c.execute("INSERT INTO app.batch (file_name, file_sha256, file_size, header_list, state, uploaded_by, "
                        "is_synthetic, ok_count, mapping_profile_id) VALUES ('SYNTHETIC.csv', %s, 10, '{}', "
                        "'completed', %s, true, 1, (SELECT min(id) FROM gov.mapping_profile)) RETURNING id",
                        (bytes(32), uid)).fetchone()[0]
        c.execute("INSERT INTO app.work_item (stage, subject_type, subject_id, state) VALUES ('extract', 'batch', %s, "
                  "'done')", (bid,))
        c.commit()
    scratch_db.upgrade(empty_db)
    assert q(empty_db, "SELECT state::text FROM app.work_item WHERE stage = 'correlate' AND subject_id = %s", bid) == \
        [("queued",)]


# ------------------------------------------------------------------ reading it (API)
def test_officers_read_an_indicators_status_and_lookalikes(client, analyst, settings, db, jobs):
    for b in (batch(client, settings, FIRST, 1), batch(client, settings, SECOND, 10)):
        correlate.process_batch(settings, b, "w1")
    i = ind_id(db, "sbi-kyc.test")
    r = client.get(f"{API}/indicators/{i}/correlation")
    assert r.status_code == 200, r.text
    body = r.json()
    # display = as first written in a complaint; value = normalised.
    assert body["indicator"] == {"id": i, "type": "domain", "value": "sbi-kyc.test", "display": "sbi-kyc.test/verify"}
    assert body["status"]["primary"] == "new" and body["status"]["secondary"] == []
    assert body["domain"]["registrable"] == "sbi-kyc.test" and body["domain"]["skeleton"] == "sbi-kyc"
    look = body["lookalikes"]
    assert {"domain": "sbi-kyc.top", "method": "tld_variant", "score": 1.0, "brand": None,
            "direction": "resembles"} in look
    assert all(set(m) == {"domain", "method", "score", "brand", "direction"} for m in look)
    # The older domain lists the newer one too, marked as the other direction.
    top = client.get(f"{API}/indicators/{ind_id(db, 'sbi-kyc.top')}/correlation").json()
    assert {"domain": "sbi-kyc.test", "method": "tld_variant", "score": 1.0, "brand": None,
            "direction": "resembled_by"} in top["lookalikes"]
    assert top["status"]["primary"] == "previously_reported"
    assert top["reports"]["complaints"] == 3 and top["reports"]["batches"] == 2
    assert [f["source"] for f in top["status"]["facts"]] == ["internal_complaints"]
    assert client.get(f"{API}/indicators/999999/correlation").status_code == 404


@pytest.mark.parametrize("role,status", [("reviewer", 404), ("auditor", 404), ("admin", 403)])
def test_who_may_read_correlation(client, settings, clock, db, role, status):
    user = make_user(settings, role)
    login(client, user, clock)
    assert client.get(f"{API}/indicators/1/correlation").status_code == status
