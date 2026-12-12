"""F06: indicator extraction, tier 1 (rules). Every value here is SYNTHETIC (lab catalogue, D24, or .test names).

Acceptance (FEATURES F06): on the frozen hand-labelled SYNTHETIC set (>= 200 narratives, 4 languages),
precision, recall and F1 per indicator type are measured; trailing punctuation, `dot`-spelled URLs and spaces
inside numbers are handled. Complaint text is untrusted. Owner decisions (12 Dec): own rules + phonenumbers;
a text-only key for the worker; the set written by Claude and frozen before the rules.
"""

import hashlib
import time

import pytest

from app import extract, intake, pii, roles
from tests.authhelp import API, events, login, make_user
from tests.test_intake import BASE, csv_bytes, numbered, q, row, upload
from tools import eval_extract, scratch_db

TARGET_F1 = 0.90  # declared before any rule was written (12 Dec); a type below it is reported, not hidden


def run(db, sql):
    with scratch_db.connect("thadam_owner", db) as c:
        c.execute(sql)
        c.commit()


def found(text):
    return {(f.type, f.value) for f in extract.extract_text(text)}


def field(name, value):
    return {(f.type, f.value) for f in extract.extract_field(name, value)}


# ------------------------------------------------------------------ the frozen labelled set

def test_labelled_set_is_frozen_and_big_enough():
    data = eval_extract.SET_PATH.read_bytes()
    assert hashlib.sha256(data).hexdigest() == "16bb46633e56908d214c6a6a8aa95bbe2a6b2dad8b0b1127fe2df5c87679c2bd"
    rows = eval_extract.load()
    assert len(rows) >= 200
    by_lang = {lang: sum(1 for r in rows if r["lang"] == lang) for lang in ("en", "ta", "hi", "tanglish")}
    assert min(by_lang.values()) >= 50, by_lang


def test_every_indicator_type_reaches_the_declared_target_on_the_frozen_set():
    result = eval_extract.score(eval_extract.load())
    low = {t: round(c.f1, 3) for t, c in result.by_type.items() if c.f1 < TARGET_F1}
    assert not low, f"types below F1 {TARGET_F1}: {low}"


def test_scoring_counts_a_repeated_value_once_and_penalises_extras():
    rows = [{"id": "x", "lang": "en", "text": "pay a.b@labupi then a.b@labupi", "gold": [["upi_vpa", "a.b@labupi"]]},
            {"id": "y", "lang": "en", "text": "nothing here", "gold": [["phone", "+919000010101"]]}]
    res = eval_extract.score(rows)
    assert (res.by_type["upi_vpa"].tp, res.by_type["upi_vpa"].fp, res.by_type["upi_vpa"].fn) == (1, 0, 0)
    assert res.by_type["phone"].fn == 1 and res.by_type["phone"].recall == 0.0


# ------------------------------------------------------------------ web links and domains

@pytest.mark.parametrize("text,url,domain", [
    ("see https://task-earn-daily.test/join.", "https://task-earn-daily.test/join", "task-earn-daily.test"),
    ("(link: https://task-earn-daily.test/join)", "https://task-earn-daily.test/join", "task-earn-daily.test"),
    ("open hxxps://task-earn-daily[.]test/join!", "https://task-earn-daily.test/join", "task-earn-daily.test"),
    ("open hxxp://task-earn-daily(.)test/a/b?x=1,", "http://task-earn-daily.test/a/b?x=1", "task-earn-daily.test"),
    ("www.task-earn-daily.test/join", "http://www.task-earn-daily.test/join", "task-earn-daily.test"),
    ("www.task-earn-daily.test से", "http://www.task-earn-daily.test/", "task-earn-daily.test"),
    ("task-earn-daily.test/join பார்த்தேன்", "http://task-earn-daily.test/join", "task-earn-daily.test"),
    ("HTTPS://Task-Earn-Daily.TEST/Join", "https://task-earn-daily.test/Join", "task-earn-daily.test"),
    ("https://task-earn-daily.test", "https://task-earn-daily.test/", "task-earn-daily.test"),
    ("https://task-earn-daily.test:443/a#frag", "https://task-earn-daily.test/a", "task-earn-daily.test"),
    ("https://synthetic-offer.top/x?utm_source=sms&fbclid=abc&id=7",
     "https://synthetic-offer.top/x?id=7", "synthetic-offer.top"),
])
def test_links_are_found_and_written_one_way(text, url, domain):
    assert found(text) == {("url", url), ("domain", domain)}


@pytest.mark.parametrize("text,domain", [
    ("visit synthetic-offer.top now", "synthetic-offer.top"),
    ("synthetic-offer dot top", "synthetic-offer.top"),
    ("synthetic-offer (dot) top", "synthetic-offer.top"),
    ("synthetic-offer[.]top", "synthetic-offer.top"),
    ("secure.synthetic-offer[dot]top.", "secure.synthetic-offer.top"),
    ("echallan-settle.testஇல் கட்டச் சொன்னார்கள்", "echallan-settle.test"),
    ("साइट gov-scheme-subsidy.test। थी", "gov-scheme-subsidy.test"),
])
def test_bare_and_spelled_out_domains(text, domain):
    assert found(text) == {("domain", domain)}


@pytest.mark.parametrize("text", [
    "Total loss Rs.1,50,000 on 01.12.2026 at 10.30",
    "S.No 4, Mr.Kumar, version 2.3.4, file invoice.pdf, e.g. this",
    "I paid. Next day they called again",
    "Sl.No.7 dt.12-11-2026",
])
def test_ordinary_text_is_not_a_domain(text):
    assert not {t for t, _ in found(text)} & {"url", "domain", "ip"}


def test_a_lookalike_unicode_host_is_kept_in_punycode():
    # Cyrillic "ѕ" in place of Latin "s": the stored value must not look identical to the real name.
    got = extract.extract_text("https://ѕynthetic-bank.test/login")
    urls = [f for f in got if f.type == "url"]
    assert [f.value for f in urls] == ["https://xn--ynthetic-bank-ohl.test/login"]
    assert {f.value for f in got if f.type == "domain"} == {"xn--ynthetic-bank-ohl.test"}
    assert urls[0].display == "https://ѕynthetic-bank.test/login"


def test_an_ip_host_is_an_ip_not_a_domain():
    assert found("login at http://203.0.113.45/login") == {("url", "http://203.0.113.45/login"), ("ip", "203.0.113.45")}
    assert found("server IP 198.51.100.23.") == {("ip", "198.51.100.23")}
    assert found("not an ip 999.1.2.3 or 1.2.3") == set()


# ------------------------------------------------------------------ e-mail, UPI, payment links

@pytest.mark.parametrize("text,email", [
    ("write to Support@Refund-Helpdesk.TEST.", "support@refund-helpdesk.test"),
    ("kyc-team [at] kyc-update-labbank [dot] test", "kyc-team@kyc-update-labbank.test"),
    ("claims_cell(at)example.net இலிருந்து", "claims_cell@example.net"),
])
def test_emails_including_spelled_out_ones(text, email):
    assert found(text) == {("email", email)}  # the mail domain is not a separate domain indicator


@pytest.mark.parametrize("text,vpa", [
    ("pay to challan.settle@labupi.", "challan.settle@labupi"),
    ("challan.settle@labupiக்கு ரூ.5,000", "challan.settle@labupi"),
    ("UPI ID: Lab.Cashback77@OKAXIS", "lab.cashback77@okaxis"),
])
def test_upi_ids(text, vpa):
    assert found(text) == {("upi_vpa", vpa)}


def test_upi_and_email_are_told_apart():
    assert found("a.b@labupi and a.b@labupi.test") == {("upi_vpa", "a.b@labupi"), ("email", "a.b@labupi.test")}


def test_payment_links():
    assert found("pay upi://pay?pa=task.payout@labupi&pn=Desk%20One&am=500 now") == {
        ("payment_link", "upi://pay?pa=task.payout@labupi"), ("upi_vpa", "task.payout@labupi")}
    assert found("fee via rzp.io/l/LabFee77.") == {("payment_link", "https://rzp.io/l/LabFee77")}
    assert found("https://paytm.me/Lab-Rfnd9") == {("payment_link", "https://paytm.me/Lab-Rfnd9")}


# ------------------------------------------------------------------ phones, WhatsApp, bank details

@pytest.mark.parametrize("text,phone", [
    ("call 9000010101", "+919000010101"),
    ("call 90000 10101.", "+919000010101"),
    ("call +91-90000-10101", "+919000010101"),
    ("call 090000 10101", "+919000010101"),
    ("कॉल ९०००० १०१०१ से आया", "+919000010101"),
    ("call +1 (202) 555-0143", "+12025550143"),
])
def test_phone_numbers(text, phone):
    assert found(text) == {("phone", phone)}


@pytest.mark.parametrize("text", [
    "UTR 412345678901 and UTR 4123 5678 9012", "amount 1,50,000 on 12/11/2026 10:30",
    "pin 600001", "ticket 2026/TN/00417", "order ORD-77812",
])
def test_numbers_that_are_not_phones(text):
    assert found(text) == set()


@pytest.mark.parametrize("text,expected", [
    ("WhatsApp 80000 10175 ku message", {("whatsapp", "+918000010175"), ("phone", "+918000010175")}),
    ("வாட்ஸ்அப் எண் +91 80000 10175 இல்", {("whatsapp", "+918000010175"), ("phone", "+918000010175")}),
    ("व्हाट्सएप 8000010175 पर", {("whatsapp", "+918000010175"), ("phone", "+918000010175")}),
    ("wa.me/918000010175", {("whatsapp", "+918000010175"), ("phone", "+918000010175")}),
    ("https://chat.whatsapp.com/LbX7k2Qw9ZtYh3mN", {("whatsapp", "chat.whatsapp.com/LbX7k2Qw9ZtYh3mN")}),
])
def test_whatsapp(text, expected):
    assert found(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("A/c 5010 0123 4567 81 IFSC: labb0001234", {("bank_account", "50100123456781"), ("ifsc", "LABB0001234")}),
    ("account number 6020-0987-6543-12", {("bank_account", "60200987654312")}),
    ("கணக்கு எண் 31000456789023", {("bank_account", "31000456789023")}),
    ("खाता संख्या 12340056781234", {("bank_account", "12340056781234")}),
    ("IFSC LABK0004521 only", {("ifsc", "LABK0004521")}),
])
def test_bank_details(text, expected):
    assert found(text) == expected


def test_digits_inside_an_account_or_a_link_are_not_also_phones():
    assert found("account number 9000010101 IFSC LABB0001234") == {("bank_account", "9000010101"),
                                                                    ("ifsc", "LABB0001234")}
    assert found("https://refund-helpdesk.test/c/9000010101") == {
        ("url", "https://refund-helpdesk.test/c/9000010101"), ("domain", "refund-helpdesk.test")}


def test_long_digit_runs_without_an_account_word_are_not_accounts():
    assert found("reference 50100123456781 was given") == set()


# ------------------------------------------------------------------ social handles

@pytest.mark.parametrize("text,expected", [
    ("t.me/Lab_Daily_Task_Jobs", {("telegram_handle", "lab_daily_task_jobs"),
                                  ("social_profile_url", "https://t.me/lab_daily_task_jobs")}),
    ("Telegram group @lab_crypto_tips_group la", {("telegram_handle", "lab_crypto_tips_group")}),
    ("டெலிகிராம் குழு @labrefundsupport இல்", {("telegram_handle", "labrefundsupport")}),
    ("https://t.me/+Lb7xQ2mZk9aW", {("social_profile_url", "https://t.me/+Lb7xQ2mZk9aW")}),
    ("https://www.instagram.com/Lab_Festival_Deals/", {("instagram_handle", "lab_festival_deals"),
                                                     ("social_profile_url", "https://instagram.com/lab_festival_deals")}),
    ("insta id lab.easyloan.offers la", {("instagram_handle", "lab.easyloan.offers")}),
    ("इंस्टाग्राम पेज @lab_quickprofit_signals पर", {("instagram_handle", "lab_quickprofit_signals")}),
    ("facebook.com/LabLoanHelpline.", {("facebook_profile", "facebook.com/labloanhelpline"),
                                      ("social_profile_url", "https://facebook.com/labloanhelpline")}),
    ("https://m.facebook.com/profile.php?id=100089000000123&ref=x",
     {("facebook_profile", "facebook.com/profile.php?id=100089000000123"),
      ("social_profile_url", "https://facebook.com/profile.php?id=100089000000123")}),
])
def test_social_handles_and_profile_links(text, expected):
    assert found(text) == expected


def test_a_bare_at_name_without_a_platform_word_is_not_guessed():
    assert found("he said contact @lab_someone later") == set()


# ------------------------------------------------------------------ crypto wallets

def test_wallets_need_a_valid_checksum():
    rows = eval_extract.load()
    tron = next(v for r in rows for t, v in r["gold"] if t == "crypto_wallet" and v.startswith("T"))
    assert found(f"send USDT to {tron}") == {("crypto_wallet", tron)}
    broken = tron[:-1] + ("A" if tron[-1] != "A" else "B")
    assert found(f"send USDT to {broken}") == set()
    # BIP-173 test vector (public specification), written in upper case.
    assert found("BTC BC1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KV8F3T4") == {
        ("crypto_wallet", "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")}
    assert found("ETH 0x84F5012127eab9b33be03bbb3147bea76f0e250c") == {
        ("crypto_wallet", "0x84f5012127eab9b33be03bbb3147bea76f0e250c")}


# ------------------------------------------------------------------ untrusted text

def test_redaction_tokens_are_never_indicators():
    assert found("call me on [COMPLAINANT_MOBILE] or [COMPLAINANT_EMAIL], I am [COMPLAINANT_NAME]") == set()


def test_spans_point_at_the_text_as_written():
    text = "pay hxxps://task-earn-daily[.]test/join. then 90000 10101"
    for f in extract.extract_text(text):
        assert text[f.start:f.end] == f.display
    url = next(f for f in extract.extract_text(text) if f.type == "url")
    assert url.display == "hxxps://task-earn-daily[.]test/join"


def test_hostile_input_finishes_quickly():
    nasty = ["a." * 10000, "@" * 20000, "1 " * 10000, "http://" + "a" * 20000, "x@" * 10000, "[.]" * 7000,
             "9" * 20000, ("aa-" * 5000) + ".test"]
    for text in nasty:
        t0 = time.perf_counter()
        extract.extract_text(text)
        assert time.perf_counter() - t0 < 1.0, text[:20]


def test_text_with_control_characters_and_mixed_scripts_does_not_crash():
    extract.extract_text("\x00‮ https://a-b.test/​ x ퟿ ௧௨ ९")


# ------------------------------------------------------------------ structured suspect fields

def test_structured_suspect_fields():
    assert field("suspect_upi_id", " Quickprofit.Desk@LabUPI ") == {("upi_vpa", "quickprofit.desk@labupi")}
    assert field("suspect_mobile", "9000010101, +91 80000 10175") == {("phone", "+919000010101"),
                                                                       ("phone", "+918000010175")}
    assert field("suspect_bank_account", "5010-0123-4567-81") == {("bank_account", "50100123456781")}
    assert field("suspect_ifsc", "labb0001234") == {("ifsc", "LABB0001234")}
    assert field("suspect_ifsc", "XYZ") == {("other_identifier", "xyz")}
    assert field("suspect_email", "Desk@QuickProfit-Trade.test") == {("email", "desk@quickprofit-trade.test")}
    assert field("suspect_website_url", "quickprofit-trade.test") == {("domain", "quickprofit-trade.test")}
    assert field("suspect_website_url", "https://quickprofit-trade.test/a") == {
        ("url", "https://quickprofit-trade.test/a"), ("domain", "quickprofit-trade.test")}
    assert field("suspect_social_handle", "instagram.com/lab_x") == {
        ("instagram_handle", "lab_x"), ("social_profile_url", "https://instagram.com/lab_x")}
    assert field("suspect_social_handle", "@Lab_X") == {("other_identifier", "lab_x")}
    # Lab wallets are not real addresses; a field says what it is, so it is kept as given.
    assert field("suspect_wallet_id", "TLABsyntheticWa11etAddre55000001") == {
        ("crypto_wallet", "TLABsyntheticWa11etAddre55000001")}
    for empty in ("", " ", "NA", "N/A", "nil", "-", "unknown", "0", "none"):
        assert field("suspect_mobile", empty) == set()
    assert all(f.extractor == "structured_field" for f in extract.extract_field("suspect_mobile", "9000010101"))


def test_only_suspect_fields_are_read():
    assert extract.STRUCTURED_FIELDS == ("suspect_mobile", "suspect_email", "suspect_website_url",
                                         "suspect_social_handle", "suspect_bank_account", "suspect_ifsc",
                                         "suspect_upi_id", "suspect_wallet_id")


# ------------------------------------------------------------------ the text-only key

def test_the_worker_key_reads_and_writes_complaint_text_but_cannot_make_fingerprints(settings):
    from app.config import Settings

    token = pii.encrypt_narrative(settings, "SYNTHETIC உரை")
    worker = Settings(postgres_db=settings.postgres_db, thadam_app_key=None,
                      thadam_text_key=settings.thadam_text_key)
    assert pii.decrypt_narrative(worker, token) == "SYNTHETIC உரை"
    assert pii.decrypt_narrative(settings, pii.encrypt_narrative(worker, "x")) == "x"
    with pytest.raises(RuntimeError):
        pii.hmac_value(worker, "mobile", "9000010101")


def test_the_text_key_must_match_the_app_key(settings):
    from pydantic import SecretStr

    from app.config import Settings

    pii.check_text_key(settings)  # the configured pair is consistent
    wrong = Settings(postgres_db=settings.postgres_db, thadam_text_key=SecretStr(pii.new_text_key()))
    with pytest.raises(RuntimeError, match="THADAM_TEXT_KEY"):
        pii.check_text_key(wrong)


# ------------------------------------------------------------------ the worker job (database)

@pytest.fixture()
def settings(db, tmp_path):
    from app.config import Settings

    root = tmp_path / "blobs"
    root.mkdir()
    return Settings(postgres_db=db, blob_root=str(root), ingest_chunk_rows=25, extract_chunk_rows=25)


@pytest.fixture()
def jobs(monkeypatch):
    """Records worker tasks instead of sending them: a real worker must never see a scratch database."""
    calls = {"ingest": [], "extract": []}
    monkeypatch.setattr(intake, "dispatch", lambda s, b: calls["ingest"].append(b))
    monkeypatch.setattr(extract, "dispatch", lambda s, b: calls["extract"].append(b))
    monkeypatch.setattr(roles, "dispatch", lambda s, b: None)
    return calls


@pytest.fixture()
def analyst(client, settings, clock):
    user = make_user(settings, "analyst")
    login(client, user, clock)
    return user


def ingest(client, settings, rows):
    r = upload(client, csv_bytes(rows))
    assert r.status_code == 201, r.text
    batch_id = r.json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "w1") == "done"
    return batch_id


TWO = [row(Acknowledgement_No="SYNTHETIC-2026120100001"),
       row(Acknowledgement_No="SYNTHETIC-2026120100002", Suspect_UPI_ID="", Suspect_Website_URL="",
           Crime_Additional_Information="Again https://quickprofit-trade.test/ and WhatsApp 90000 10138.")]


def test_ingest_queues_extraction_and_the_job_stores_indicators_once(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO)
    assert jobs["extract"] == [batch_id]
    assert extract.process_batch(settings, batch_id, "w1") == "done"

    ind = set(q(db, "SELECT type::text, value_norm FROM app.indicator"))
    assert {("domain", "quickprofit-trade.test"), ("url", "https://quickprofit-trade.test/"),
            ("upi_vpa", "quickprofit.desk@labupi"), ("phone", "+919000010101"), ("phone", "+919000010138"),
            ("whatsapp", "+919000010138"), ("email", "desk@quickprofit-trade.test")} <= ind
    # The complainant's own mobile, name and e-mail never become indicators.
    values = {v for _, v in ind}
    assert "+918000010101" not in values and not [v for v in values if "kavitha" in v]
    # One indicator row, two complaints -> two sightings of the domain.
    assert q(db, "SELECT count(DISTINCT s.complaint_revision_id) FROM app.sighting s JOIN app.indicator i "
                 "ON i.id = s.indicator_id WHERE i.value_norm = 'quickprofit-trade.test'") == [(2,)]
    assert q(db, "SELECT DISTINCT role::text FROM app.sighting") == [("unknown",)]
    assert q(db, "SELECT DISTINCT extractor::text FROM app.sighting ORDER BY 1") == [("regex",), ("structured_field",)]
    assert q(db, "SELECT count(*), bool_and(is_synthetic) FROM app.indicator")[0][1] is True
    assert q(db, "SELECT count(*) FROM app.extraction WHERE rules_version = %s", extract.RULES_VERSION) == [(2,)]
    ev = events(db, "extract.")
    assert [e[0] for e in ev] == ["extract.batch"]


def test_spans_and_encrypted_snippets_match_the_stored_text(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO[:1])
    extract.process_batch(settings, batch_id, "w1")
    rev_id, token = q(db, "SELECT id, narrative_enc FROM app.complaint_revision")[0]
    text = pii.decrypt_narrative(settings, token)
    rows = q(db, "SELECT i.value_display, s.span_start, s.span_end, s.snippet_enc FROM app.sighting s "
                 "JOIN app.indicator i ON i.id = s.indicator_id WHERE s.source_field = 'narrative'")
    assert rows
    for display, start, end, snippet in rows:
        assert text[start:end] == display
        assert pii.decrypt_narrative(settings, snippet) == text[max(0, start - 60):end + 60]
        assert display.encode() not in bytes(snippet)


def test_running_the_job_again_adds_nothing(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO)
    extract.process_batch(settings, batch_id, "w1")
    before = q(db, "SELECT (SELECT count(*) FROM app.indicator), (SELECT count(*) FROM app.sighting)")
    run(db, "UPDATE app.work_item SET state = 'queued', attempts = 0 WHERE stage = 'extract'")
    assert extract.process_batch(settings, batch_id, "w2") == "done"
    assert q(db, "SELECT (SELECT count(*) FROM app.indicator), (SELECT count(*) FROM app.sighting)") == before


def test_a_crash_between_chunks_resumes_without_duplicates(client, analyst, settings, db, jobs, monkeypatch):
    rows = numbered(60, Crime_Additional_Information="Paid via https://quickprofit-trade.test/x and 90000 10101.")
    batch_id = ingest(client, settings, rows)
    calls = []

    def crash_once(s, b):
        calls.append(b)
        if len(calls) == 1:
            raise RuntimeError("SYNTHETIC crash after the first chunk")

    monkeypatch.setattr(extract, "after_chunk_commit", crash_once)
    with pytest.raises(RuntimeError):
        extract.process_batch(settings, batch_id, "w1")
    assert q(db, "SELECT count(*) FROM app.extraction") == [(settings.extract_chunk_rows,)]
    run(db, "UPDATE app.work_item SET lease_until = now() - interval '1 second' WHERE stage = 'extract'")
    assert extract.process_batch(settings, batch_id, "w2") == "done"
    assert q(db, "SELECT count(*) FROM app.extraction") == [(60,)]
    assert q(db, "SELECT count(*) FROM app.sighting s JOIN app.indicator i ON i.id = s.indicator_id "
                 "WHERE i.value_norm = 'https://quickprofit-trade.test/x'") == [(60,)]
    assert q(db, "SELECT count(*) FROM app.indicator WHERE value_norm = 'https://quickprofit-trade.test/x'") == [(1,)]


def test_a_dead_extraction_does_not_fail_the_ingested_batch(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO[:1])
    run(db, "UPDATE app.work_item SET state = 'leased', attempts = max_attempts, "
          "lease_until = now() - interval '1 second' WHERE stage = 'extract'")
    intake.reap(settings)
    assert q(db, "SELECT state::text FROM app.work_item WHERE stage = 'extract'") == [("dead",)]
    assert q(db, "SELECT state::text FROM app.batch WHERE id = %s", batch_id) == [("completed",)]
    assert [e[0] for e in events(db, "extract.")] == ["extract.failed"]


def test_the_reaper_sends_an_expired_extraction_back_to_the_extract_task(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO[:1])
    jobs["extract"].clear()
    jobs["ingest"].clear()
    run(db, "UPDATE app.work_item SET state = 'leased', attempts = 1, "
          "lease_until = now() - interval '1 second' WHERE stage = 'extract'")
    intake.reap(settings)
    assert jobs["extract"] == [batch_id] and jobs["ingest"] == []


def test_files_saved_before_f06_are_queued_for_extraction_by_the_migration(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO[:1])
    run(db, "DELETE FROM app.work_item WHERE stage = 'extract'")  # as a file saved before F06 would be
    scratch_db.downgrade(db, "0004")
    scratch_db.upgrade(db)
    assert q(db, "SELECT subject_id, state::text FROM app.work_item WHERE stage = 'extract'") == [(batch_id, "queued")]


def test_the_app_role_cannot_change_or_delete_sightings(client, analyst, settings, db, jobs, app_conn):
    batch_id = ingest(client, settings, TWO[:1])
    extract.process_batch(settings, batch_id, "w1")
    import psycopg

    for sql in ("UPDATE app.sighting SET source_field = 'x'", "DELETE FROM app.sighting",
                "DELETE FROM app.indicator", "UPDATE app.indicator SET value_norm = 'x'",
                "DELETE FROM app.extraction"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            app_conn.execute(sql)
        app_conn.rollback()


# ------------------------------------------------------------------ reading the indicators (API)

def test_officers_read_a_complaints_indicators_without_complaint_text(client, analyst, settings, db, jobs):
    batch_id = ingest(client, settings, TWO[:1])
    rev = q(db, "SELECT id FROM app.complaint_revision")[0][0]
    r = client.get(f"{API}/revisions/{rev}/indicators")
    assert r.status_code == 200 and r.json()["extracted"] is False and r.json()["indicators"] == []
    extract.process_batch(settings, batch_id, "w1")
    body = client.get(f"{API}/revisions/{rev}/indicators").json()
    assert body["extracted"] is True and body["rules_version"] == extract.RULES_VERSION
    got = {(i["type"], i["value"], i["source_field"]) for i in body["indicators"]}
    assert ("upi_vpa", "quickprofit.desk@labupi", "suspect_upi_id") in got
    assert ("upi_vpa", "quickprofit.desk@labupi", "narrative") in got
    assert all(set(i) == {"indicator_id", "type", "value", "display", "source_field", "span", "extractor", "role",
                          "role_source"}
               for i in body["indicators"])
    assert "snippet" not in r.text and "Kavitha" not in r.text
    assert client.get(f"{API}/revisions/999999/indicators").status_code == 404


@pytest.mark.parametrize("role,status", [("reviewer", 200), ("auditor", 200), ("admin", 403)])
def test_who_may_read_indicators(client, settings, clock, db, role, status):
    user = make_user(settings, role)
    login(client, user, clock)
    assert client.get(f"{API}/revisions/1/indicators").status_code in ((404,) if status == 200 else (status,))
