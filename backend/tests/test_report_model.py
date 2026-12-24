"""F30 report data: every section holds what the database holds, absent things say why, the fingerprint is stable, and
nothing protected, invented or missing slips in. Everything is SYNTHETIC."""

import json
import os
import re
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import output, reportmodel, reporttext
from tests.authhelp import API
from tests.reporthelp import (OLD_UPI, SITE, STORY, STORY_TA, SUSPECT, UPI, drain, load, model_of, rev_of, section, store, text_of, visit_all, world)
from tests.test_correlate import analyst, jobs  # noqa: F401
from tests.test_intake import q, row
from tests.test_monitor import settings  # noqa: F401

DEFANGED = "hxxps://quickprofit-trade[.]test/join"
ORDER = ["happened", "found", "check", "decide", "linked", "watch", "notices", "sign", "record", "files", "audit", "method"]


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    """Shared: for tests that change nothing."""
    with world(tmp_path_factory.mktemp("report")) as got:
        yield got


@pytest.fixture()
def fresh(tmp_path):
    with world(tmp_path) as got:
        yield got


def one(client, settings, db, **changes):  # noqa: F811
    load(client, settings, [row(Acknowledgement_No="SYNTHETIC-2026122000777", **changes)], "SYNTHETIC-solo.csv")
    return rev_of(db, "SYNTHETIC-2026122000777")


def score_of(w) -> dict:
    """The stored score of the visited website, straight from the table."""
    pct, cov = w.q("SELECT red_flag_pct, coverage_pct FROM app.score_run WHERE indicator_id = %s ORDER BY id DESC LIMIT 1", w.case["indicator"])[0]
    return {"pct": f"{pct:.2f}%", "coverage": f"{cov:.2f}%"}


QUIET = {k: "" for k in SUSPECT}


# ------------------------------------------------------------------ the words

def test_the_shared_labels_are_the_words_on_the_screens():
    repo = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
    import importlib.util

    spec = importlib.util.spec_from_file_location("report_labels", repo / "backend" / "tools" / "report_labels.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    assert reporttext.labels() == tool.build(repo / "frontend" / "src" / "locales"), "run: python tools/report_labels.py"


def test_every_word_exists_in_both_languages_with_the_same_blanks():
    for key, (en, ta) in reporttext.TEXT.items():
        assert en.strip() and ta.strip(), key
        assert set(re.findall(r"\{(\w+)\}", en)) == set(re.findall(r"\{(\w+)\}", ta)), key


# ------------------------------------------------------------------ a full case

def test_sections_come_in_the_pages_order_and_are_all_there(w):
    m = w.model()
    assert [s["id"] for s in m["sections"]] == ORDER
    assert [s["no"] for s in m["sections"]] == ["1", "2", "3", "4", "5", "6", "7", "8", "A", "B", "C", "D"]
    titles = [reporttext.words(s["title"], "en") for s in m["sections"]]
    assert titles[:4] == ["What happened", "Scam details found", "Website check", "Officer's decision"]
    json.dumps(m)                                                    # plain data: it travels between two workers


def test_the_first_page_stands_alone(w):
    m = w.model()
    page = text_of(m["front"])
    for want in ("SYNTHETIC-2026122000001", "version 2 of 2", "Online Financial Fraud", "₹ 1,25,000", "Under investigation",
                 "Cyber Crime Police Station, Chennai", "High", score_of(w)["pct"], "Fake investment/trading website",
                 "Confirmed by an officer", "Block", "3 website(s) found; 1 captured; 1 could not be captured (Timeout); 1 not visited (Skipped (allow-listed))."):
        assert want in page, want
    assert m["meta"]["version"] == 2 and m["meta"]["versions"] == 2 and m["meta"]["synthetic"] is True


def test_what_happened_holds_the_details_text_reading_versions_and_suspects(w):
    s = text_of(section(w.model(), "happened"))
    for want in ("******0101", "UPI Related Frauds", "01/12/2026, 10:00:00 am", "SYNTHETIC-one.csv", "SYNTHETIC-two.csv", "2 (this report)",
                 "Agent Priya", "9000010101", "desk@quickprofit-trade.test", UPI, "SYNTXN100000000001",
                 "The victim was sent a link and paid.", "I paid Rs 1,25,000"):
        assert want in s, want
    assert "AI-generated" in s and "Kavitha" not in s and "80000 10101" not in s


def test_indicators_show_kind_source_status_and_first_seen(w):
    s = text_of(section(w.model(), "found"))
    for value, status in w.q("SELECT DISTINCT i.value_norm, app.primary_status(i.id)::text FROM app.sighting s JOIN app.indicator i "
                               "ON i.id = s.indicator_id WHERE s.complaint_revision_id = %s", w.rev):
        shown = value if "@" in value or value.startswith("+") else value.replace("https://", "hxxps://").replace(".test", "[.]test")
        assert shown in s, value
        assert reporttext.labels()[f"status_label.{status}"][0] in s
    assert "Also in 2 other complaint(s)" in s and "complaint text" in s and "First seen" in s


def test_the_website_check_covers_visit_domain_blacklist_payment_risk_and_ai(w):
    m = w.model()
    s = text_of(section(m, "check"))
    shot = w.q("SELECT encode(screenshot_sha256, 'hex') FROM app.capture WHERE screenshot_sha256 IS NOT NULL LIMIT 1")[0][0]
    for want in ("Success", "Timeout", shot, "Quick Profit (SYNTHETIC)", "Guaranteed 30% weekly returns", "13/12/2026, 3:30:00 pm IST",
                 "13/12/2026, 10:00:00 am UTC", "Lab Registrar One (SYNTHETIC)", "Certificate validity", "AS64512",
                 "Confirmed Blacklisted", "0.90", "not, by itself, a final determination", "UPI QR", "Ravi Kumar", "₹ 1,25,000",
                 "Not Identified", "D01", "P16", "X01", score_of(w)["pct"], score_of(w)["coverage"], "H1",
                 "Fake investment/trading website", "84%", "AI-generated", "NCRP complaint narrative", reportmodel.PLACEHOLDER):
        assert want in s, want
    config = w.q("SELECT encode(sha256, 'hex') FROM cfg.rule_config WHERE state = 'active'")[0][0]
    assert config in s
    images = [b for b in section(m, "check")["blocks"] if b["k"] == "img"]
    assert {b["kind"] for b in images} == {"shot", "qr"} and all(re.fullmatch("[0-9a-f]{64}", b["sha"]) for b in images)


def test_all_44_rules_and_37_profile_lines_are_printed_for_the_shown_website(w):
    blocks = section(w.model(), "check")["blocks"]
    codes = [r[0].split(" ")[0] for b in blocks if b["k"] == "table" and b.get("id") == "flags" for r in
             [[reporttext.words(c, "en") for c in r] for r in b["rows"]]]
    per_site = codes.index("P01", codes.index("P01") + 1)
    assert len(set(codes[:per_site])) == 44
    families = next(b for b in blocks if b.get("id") == "families")
    assert len([r for r in families["rows"] if len(r) > 1]) == 37


def test_decisions_approvals_and_flag_checks_are_in_the_timeline(w):
    s = text_of(section(w.model(), "decide"))
    for want in (w.case["analyst"]["username"], w.case["reviewer"]["username"], "Accept the AI classification", "Approved",
                 "SYNTHETIC remark: matches the page.", "SYNTHETIC approval"):
        assert want in s, want


def test_campaign_watchlist_notice_and_evidence(w):
    m = w.model()
    assert "CMP-2026-0001" in text_of(section(m, "linked")) and "Same payment ID" in text_of(section(m, "linked"))
    assert "strong" in text_of(section(m, "linked")) and "weak" in text_of(section(m, "linked"))
    assert "Being watched" in text_of(section(m, "watch")) and "Every day" in text_of(section(m, "watch"))
    s = text_of(section(m, "notices"))
    ref = w.q("SELECT ref_no FROM app.notice")[0][0]
    assert ref in s and "DRAFT - NOT ISSUED" in s and "SYNTHETIC provision text" not in s     # no legal provisions here
    for (sha,) in w.q("SELECT encode(manifest_sha256, 'hex') FROM app.evidence_bundle"):
        assert sha in s
    assert "Checked now: unchanged" in s


def test_annex_a_is_the_24_fields_exactly(w):
    s = section(w.model(full_links=True), "record")
    tables = [b for b in s["blocks"] if b["k"] == "table"]
    assert len(tables) == w.q("SELECT count(*) FROM app.record r JOIN app.complaint_revision c ON c.complaint_id = r.complaint_id "
                                "WHERE c.id = %s", w.rev)[0][0] == 4
    from app import score

    with score.connect(w.settings, "t") as conn:
        for t in tables:
            assert [reporttext.words(r[1], "en") for r in t["rows"]] == list(output.FIELDS)
        want = output.record(conn, w.settings, w.rid)["fields"]
    shown = {tuple(reporttext.words(r[2], "en") for r in t["rows"]) for t in tables}
    assert tuple(want.values()) in shown


def test_annex_b_lists_every_file_with_its_hash_checked(w):
    s = text_of(section(w.model(), "files"))
    for (sha,) in w.q("SELECT DISTINCT encode(sha256, 'hex') FROM app.bundle_file"):
        assert sha in s
    assert "OK" in s and "FAILED" not in s


def test_annex_c_says_who_did_what_without_personal_data(w):
    s = text_of(section(w.model(), "audit"))
    for action in ("review.decision", "review.approval", "evidence.sealed", "notice.drafted", "capture.collected", "score.run"):
        assert action in s, action
    assert "auth.login" not in s and "I paid" not in s and UPI not in s


# ------------------------------------------------------------------ never blank, never invented

def test_nothing_is_ever_missing_or_a_programming_word(w):
    for lang in ("en", "ta"):
        s = text_of(w.model(language=lang), lang)
        assert not re.search(r"\b(None|null|NaN|undefined|nan)\b", s.replace("None found", "").replace("\nNone\n", "\n")), lang
        assert not re.search(r"\{\w+\}", s), lang
        assert not any(line.strip() == "" for line in s.split("\n")), lang


def test_offline_everything_not_checked_is_unknown_with_a_reason(client, analyst, settings, db, jobs):  # noqa: F811
    off = settings.model_copy(update={"network_mode": "offline"})
    rev = one(client, off, db, Crime_Additional_Information=f"They sent {SITE}.", **QUIET)
    drain(off)
    s = text_of(section(model_of(off, rev), "check"))
    assert "Not attempted (offline)" in s and "Unknown" in s and "Not available:" in s
    flags = [r for b in section(model_of(off, rev), "check")["blocks"] if b.get("id") == "flags" for r in b["rows"]]
    results = [reporttext.words(r[2], "en") for r in flags]
    assert results.count("Unknown") > 20                              # and never "Clear" because nobody looked
    for r in flags:
        if "not" in reporttext.words(r[3], "en").lower() and "visited" in reporttext.words(r[3], "en"):
            assert reporttext.words(r[2], "en") == "Unknown"


def test_a_complaint_without_a_website_says_so_everywhere(client, analyst, settings, db, jobs):  # noqa: F811
    rev = one(client, settings, db, Crime_Additional_Information="A man on the phone took my money.", **QUIET)
    m = model_of(settings, rev)
    assert [s["id"] for s in m["sections"]] == ORDER
    assert "No website was found in this complaint." in text_of(m["front"])
    for sid in ("check", "decide", "record"):
        assert "names no website" in text_of(section(m, sid)), sid
    assert "No scam detail was found" in text_of(section(m, "found"))


def test_a_failed_visit_is_a_normal_result_without_a_picture(client, analyst, settings, db, jobs):  # noqa: F811
    rev = one(client, settings, db, Crime_Additional_Information=f"They sent {SITE}.", **QUIET)
    visit_all(settings, fail=("quickprofit-trade.test",))
    drain(settings)
    m = model_of(settings, rev)
    s = section(m, "check")
    assert "Timeout" in text_of(s) and "does not mean the website is safe" in text_of(s)
    assert not [b for b in s["blocks"] if b["k"] == "img"]
    assert "1 could not be captured (Timeout)" in text_of(m["front"])


def test_tamil_text_and_labels(client, analyst, settings, db, jobs):  # noqa: F811
    rev = one(client, settings, db, Crime_Additional_Information=STORY_TA, **QUIET)
    s = text_of(model_of(settings, rev, language="ta"), "ta")
    assert "வாட்ஸ்அப் குழுவில் சேர்த்தார்கள்" in s and "என்ன நடந்தது" in s and "கண்டறிந்த மோசடி விவரங்கள்" in s


# ------------------------------------------------------------------ options, roles and secrets

def test_links_are_defanged_unless_asked_for_and_ids_stay_exact(w):
    s = text_of(w.model())
    assert DEFANGED in s and "https://quickprofit" not in s and not re.search(r"(?<!@)\bquickprofit-trade\.test", s)
    assert "refund-helpdesk[.]test" in s and UPI in s and "desk@quickprofit-trade.test" in s and "9000010101" in s
    assert "[.] means a dot" in text_of(w.model()["front"])
    whole = text_of(w.model(full_links=True))
    assert SITE in whole and "[.]" not in whole and "hxxp" not in whole and "Do not open them" in whole


@pytest.mark.parametrize("raw,safe", [
    ("see https://a-b.test/x.y?q=c.test now", "see hxxps://a-b[.]test/x.y?q=c.test now"),
    ("HTTP://Bad.Example/", "hxxp://Bad[.]Example/"), ("go to pay.a.test.", "go to pay[.]a[.]test."),
    ("mail me@site.test or id@labupi", "mail me@site.test or id@labupi"), ("Rs.2000 at 9.30 e.g. Mr.Kumar", "Rs.2000 at 9.30 e.g. Mr.Kumar"),
    ("10.231.203.80", "10.231.203.80")])
def test_defang(raw, safe):
    assert reportmodel.defang(raw) == safe


def test_without_the_text_nothing_from_it_is_printed(w):
    m = w.model(include_narrative=False)
    s = text_of(m)
    assert "added to a WhatsApp group" not in s and "The victim was sent a link" not in s
    assert "left out by the person who made this report" in text_of(section(m, "happened"))
    assert "Agent Priya" in s                                          # suspect details are not the complaint text


def test_an_auditors_report_has_no_text_no_suspects_and_no_ai_reading(w):
    m = w.model(officer=False)                # even when the text was asked for
    s = text_of(m)
    for secret in ("added to a WhatsApp group", "The victim was sent a link", "Agent Priya", "SYNTXN100000000001"):
        assert secret not in s
    assert "an Auditor may not open it" in text_of(section(m, "happened"))


def test_without_pictures_no_image_is_asked_for(w):
    m = w.model(include_screenshots=False)
    assert not [b for s in m["sections"] for b in s["blocks"] if b["k"] == "img"]
    assert "left out by the person who made this report" in text_of(section(m, "check"))


def test_no_hash_of_the_complainant_no_key_and_no_path_is_ever_in_the_data(w):
    raw = json.dumps(w.model(), ensure_ascii=False)
    hidden = w.q("SELECT encode(complainant_name_hmac, 'hex'), encode(complainant_mobile_hmac, 'hex'), encode(complainant_email_hmac, "
                   "'hex'), encode(row_sha256, 'hex') FROM app.complaint_revision WHERE id = %s", w.rev)[0]
    for x in (*hidden, w.settings.blob_root, os.environ["THADAM_TEXT_KEY"], os.environ["THADAM_APP_KEY"], "kavitha"):
        assert x and x.lower() not in raw.lower()


def test_a_change_seen_by_the_watch_is_printed_with_before_and_after(w):
    s = text_of(section(w.model(), "watch"))
    assert w.q("SELECT count(*) FROM app.alert")[0][0] >= 1
    for want in ("Payment identifier change", OLD_UPI, UPI, "High"):
        assert want in s, want


def test_an_officers_flag_check_is_printed_with_the_rule_and_the_name(w):
    m = w.model()
    code = w.q("SELECT rule_code FROM app.flag_result WHERE id = %s", w.case["flag"])[0][0]
    for sid in ("check", "decide"):
        s = text_of(section(m, sid))
        assert f"{code} " in s and f"Confirmed by {w.case['analyst']['username']}" in s, sid
    assert "SYNTHETIC flag check" in text_of(section(m, "decide"))


def test_a_look_alike_name_is_shown_with_what_it_imitates(client, analyst, settings, db, jobs):  # noqa: F811
    rev = one(client, settings, db, Crime_Additional_Information="They sent https://labbank-officia1.test/login.", **QUIET)
    s = text_of(section(model_of(settings, rev), "found"))
    assert "labbank-officia1[.]test\nlabbank-official[.]test" in s


def test_a_long_page_text_is_cut_and_says_where_the_rest_is(client, analyst, settings, db, jobs):  # noqa: F811
    rev = one(client, settings, db, Crime_Additional_Information=f"They sent {SITE}.", **QUIET)
    visit_all(settings, text="SYNTHETIC words " * 400)
    s = section(model_of(settings, rev), "check")
    page = max((text_of(b) for b in s["blocks"] if b["k"] == "p"), key=len)
    assert len(page) == reportmodel.MAX_PAGE_TEXT == 3000
    sha = q(db, "SELECT encode(a.sha256, 'hex') FROM app.capture_artifact a WHERE a.kind = 'visible_text' LIMIT 1")[0][0]
    assert f"Only the first 3,000 characters are printed. Full text: stored file, SHA-256 {sha}" in text_of(s)


# ------------------------------------------------------------------ fingerprint and integrity

def test_the_same_data_gives_the_same_fingerprint_hours_later(w):
    now = datetime.now(timezone.utc)
    a, b = w.model(now=now), w.model(now=now + timedelta(hours=5))
    assert reportmodel.fingerprint(a) == reportmodel.fingerprint(b)
    assert re.fullmatch("[0-9a-f]{64}", reportmodel.fingerprint(a))
    ages = [r[2] for b_ in section(a, "record")["blocks"] if b_["k"] == "table" for r in b_["rows"] if r[1] == "Domain Age"]
    assert ages and all(x["volatile"] for x in ages)                   # "36 days" grows by itself


def test_a_blacklist_copy_that_got_too_old_changes_what_the_report_says(w):
    now = datetime.now(timezone.utc)
    fresh, old = w.model(now=now), w.model(now=now + timedelta(days=3))
    assert "Unknown: no current copy" in text_of(section(old, "check")) and "Unknown: no current copy" not in text_of(section(fresh, "check"))
    assert reportmodel.fingerprint(fresh) != reportmodel.fingerprint(old)


def test_new_audit_events_do_not_change_it_but_a_new_decision_does(fresh):
    before = reportmodel.fingerprint(fresh.model())
    fresh.client.get(f"{API}/revisions/{fresh.rev}/narrative")             # only an audit event
    assert reportmodel.fingerprint(fresh.model()) == before
    fresh.client.post(f"{API}/records/{fresh.rid}/decisions", json={"action": "add_remark", "remarks": "SYNTHETIC later remark"})
    assert reportmodel.fingerprint(fresh.model()) != before


def test_a_changed_evidence_file_is_named_and_never_dropped(fresh):
    sha = fresh.q("SELECT encode(screenshot_sha256, 'hex') FROM app.capture WHERE screenshot_sha256 IS NOT NULL LIMIT 1")[0][0]
    path = store(fresh.settings).path(sha)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    with open(path, "r+b") as f:
        f.write(b"\x00changed")
    m = fresh.model()
    assert m["integrity_failed"] == [sha]
    assert "INTEGRITY CHECK FAILED" in text_of(m["front"])
    line = next(r for b in section(m, "files")["blocks"] if b["k"] == "table" for r in b["rows"] if sha in text_of(r))
    assert "INTEGRITY CHECK FAILED" in text_of(line)
    assert sha in text_of(section(m, "check")) and not [b for b in section(m, "check")["blocks"] if b["k"] == "img" and b["sha"] == sha]


def test_the_model_and_the_network_are_never_used(w, monkeypatch):
    import socket

    from app import llm

    def refuse(*a, **k):
        raise AssertionError("the report must not call the AI")

    for name in ("chat", "complete", "ask"):
        if hasattr(llm.LlmClient, name):
            monkeypatch.setattr(llm.LlmClient, name, refuse)
    monkeypatch.setattr(llm, "client_for", refuse)
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: real(host, *a, **k) if host == w.settings.postgres_host else refuse())
    assert w.model()["sections"]


def test_an_unknown_revision_gives_nothing(db, settings):  # noqa: F811
    assert model_of(settings, 999999) is None


def test_every_table_is_as_wide_as_the_page_in_both_languages(w):
    def tables(x):
        if isinstance(x, dict):
            if x.get("k") == "table":
                yield x
            for v in x.values():
                yield from tables(v)
        elif isinstance(x, list):
            for v in x:
                yield from tables(v)
    found = list(tables(model_of(w.settings, w.rev)))
    assert len(found) > 20
    for t in found:
        for widths in (t["widths"].values() if isinstance(t["widths"], dict) else [t["widths"]]):
            assert len(widths) == len(t["head"]) and sum(widths) == pytest.approx(17), t["head"]
