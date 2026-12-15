"""F06 on the optional portal child rows (owner 14 Dec 2026). Every value is SYNTHETIC."""

import pytest

from app import extract, intake, portal
from tests.test_intake import analyst, dispatched, q, settings, upload  # noqa: F401 (fixtures)
from tests.test_portal_intake import ACK1, CRYPTO, PAYMENT, PLATFORM, SUSPECT, complaint, workbook


def found(**children):
    return {(src, f.type, f.value) for src, f in extract.extract_portal(**children)}


@pytest.mark.parametrize("platform,identifier,expected", [
    ("Website Url", "https://task-earn-daily.test/join",
     {("platform_website_url", "url", "https://task-earn-daily.test/join"),
      ("platform_website_url", "domain", "task-earn-daily.test")}),
    ("WhatsApp", "+91 90000 10101", {("platform_whatsapp", "whatsapp", "+919000010101"),
                                     ("platform_whatsapp", "phone", "+919000010101")}),
    ("Telegram", "lab_crypto_tips", {("platform_telegram", "telegram_handle", "lab_crypto_tips")}),
    ("Telegram", "@lab_crypto_tips", {("platform_telegram", "telegram_handle", "lab_crypto_tips")}),
    ("Instagram", "lab.easyloan.offers", {("platform_instagram", "instagram_handle", "lab.easyloan.offers")}),
    ("Email", "desk@quickprofit-trade.test", {("platform_email", "email", "desk@quickprofit-trade.test")}),
    ("Facebook", "facebook.com/LabLoanHelpline",
     {("platform_facebook", "facebook_profile", "facebook.com/labloanhelpline"),
      ("platform_facebook", "social_profile_url", "https://facebook.com/labloanhelpline")}),
    ("WhatsApp", "NA", set()),
])
def test_platform_identifiers_are_read_with_the_platform_as_context(platform, identifier, expected):
    assert found(platforms=[{"platform": platform, "identifier": identifier}]) == expected


@pytest.mark.parametrize("doc,ident,cc,expected", [
    ("Mobile Number", "9000010101", "", {("suspect_doc_mobile_number", "phone", "+919000010101")}),
    ("International Call", "501234567", "United Arab Emirates (+971)",
     {("suspect_doc_international_call", "phone", "+971501234567")}),
    ("URL", "task-earn-daily.test/join", "", {("suspect_doc_url", "url", "http://task-earn-daily.test/join"),
                                               ("suspect_doc_url", "domain", "task-earn-daily.test")}),
    ("Bank Account Number", "6020 0987 6543 12", "", {("suspect_doc_bank_account_number", "bank_account",
                                                       "60200987654312")}),
    ("PAN Card", "ABCDE1234F", "", set()),  # identity documents are not cyber indicators
    ("Voter Card", "XYZ1234567", "", set()),
])
def test_suspect_rows_are_read_by_document_type(doc, ident, cc, expected):
    assert found(suspects=[{"document_type": doc, "id_number": ident, "country_code": cc}]) == expected


def test_only_the_receiving_crypto_wallet_is_read():
    wallet = "0x" + "cd" * 20
    assert found(crypto=[{"receiver_wallet": wallet}]) == {("crypto_receiver", "crypto_wallet", wallet)}


def test_every_source_field_has_a_portal_label_and_fits_the_database_check():
    import re

    for src in list(portal.SOURCE_LABEL):
        assert re.fullmatch(r"[a-z_]{2,40}", src), src
    for d in portal.DOCUMENT_TYPES:
        assert portal.suspect_source(d) in portal.SOURCE_LABEL
    for p in portal.PLATFORMS:
        assert portal.platform_source(p) in portal.SOURCE_LABEL


def test_the_job_stores_portal_sightings_with_their_source(client, analyst, settings, db):
    data = workbook([complaint()], {"Payments": [PAYMENT], "Incident_Platforms": [PLATFORM], "Suspects": [SUSPECT],
                                    "Crypto": [CRYPTO]})
    batch_id = upload(client, data, "SYNTHETIC-portal.xlsx").json()["batch"]["id"]
    assert intake.process_batch(settings, batch_id, "w1") == "done"
    assert extract.process_batch(settings, batch_id, "w1") == "done"
    rows = set(q(db, "SELECT s.source_field, i.type::text, i.value_norm, s.extractor::text FROM app.sighting s "
                     "JOIN app.indicator i ON i.id = s.indicator_id WHERE s.source_field <> 'narrative'"))
    assert ("platform_whatsapp", "phone", "+919000010101", "structured_field") in rows
    assert ("suspect_doc_url", "url", "https://task-earn-daily.test/join", "structured_field") in rows
    assert ("crypto_receiver", "crypto_wallet", "0x" + "cd" * 20, "structured_field") in rows
    # The victim's own account and UPI ID were replaced in the narrative, so they are not indicators at all.
    values = {r[0] for r in q(db, "SELECT value_norm FROM app.indicator")}
    assert "50100123456781" not in values and "kavitha.own@labupi" not in values
    assert "0x" + "ab" * 20 not in values
    assert q(db, "SELECT DISTINCT rules_version FROM app.sighting") == [(extract.RULES_VERSION,)]
