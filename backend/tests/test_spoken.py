"""F06 spoken-identifier scanner (14 Dec 2026, owner: "do all the fixes", step 6). Identifiers read out on a call and
written in words ("nine double zero ...", "quickprofit hyphen trade dot test", Tamil and Tanglish digit words from
app/data/spoken_words_ta.json) are found by code, so the model no longer has to recover them. Every value is
SYNTHETIC (lab catalogue or .test names). Ordinary sentences must not turn into identifiers."""
import json

import pytest

from app import extract
from tools.build_portal_sets import DATA


def found(text):
    return {(f.type, f.value) for f in extract.extract_text(text)}


@pytest.mark.parametrize("text, phone", [
    ("The caller told me to save his number as nine double zero double zero one zero three two three.", "+919000010323"),
    ("He said nine zero zero zero zero one zero one zero one, call back.", "+919000010101"),
    ("Number: plus nine one nine triple zero zero one zero one two three", "+919000010123"),
    ("அவர் எண் ஒன்பது பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம் பூஜ்ஜியம் ஒன்று பூஜ்ஜியம் இரண்டு மூன்று நான்கு என்றார்.", "+919000010234"),
    ("Avan number onbathu poojyam poojyam poojyam poojyam onnu poojyam rendu moonu naalu nu sonnan.", "+919000010234"),
    ("Number onbathu dabul poojyam dabul poojyam onnu poojyam aaru ezhu ettu.", "+919000010678"),
    ("He read it as ninety double zero zero one zero one two three.", "+919000010123"),
    ("Number thonnootru ettu naalu poojyam poojyam onnu rendu moonu naalu anju.", "+919840012345"),
])
def test_spoken_phone_numbers(text, phone):
    assert ("phone", phone) in found(text)


def test_ambiguous_words_count_inside_a_number_but_never_make_one_alone():
    assert ("phone", "+919000010101") in found("Note it: nine oh oh oh oh one oh one oh one.")
    # "aru elu anji one oh ..." would spell a valid mobile, but every word is also an ordinary word
    assert found("aru elu anji one oh oh one one aru elu") == set()


def test_a_spoken_number_after_the_whatsapp_word_is_also_whatsapp():
    got = found("He messaged on WhatsApp nine zero zero zero zero one zero one zero one.")
    assert {("phone", "+919000010101"), ("whatsapp", "+919000010101")} <= got


def test_a_spoken_account_number_needs_the_account_word():
    assert ("bank_account", "123456789012") in found("Account number one two three four five six seven eight nine zero one two.")
    assert not any(t == "bank_account" for t, _ in found("He kept saying one two three four five six seven eight nine."))


@pytest.mark.parametrize("text, item", [
    ("He asked me to type the site name quickprofit hyphen trade dot test in the browser.", ("domain", "quickprofit-trade.test")),
    ("He spelled the UPI ID as quickprofit dot desk at labupi and I paid there.", ("upi_vpa", "quickprofit.desk@labupi")),
    ("He said to mail the documents to kyc hyphen team at kyc hyphen update hyphen labbank dot test.",
     ("email", "kyc-team@kyc-update-labbank.test")),
    ("Send it to lab underscore offers at labupi.", ("upi_vpa", "lab_offers@labupi")),
    ("UPI ID ah refund at labupi nu sonnan.", ("upi_vpa", "refund@labupi")),
    ("Site name refund ஹைபன் helpdesk டாட் test nu sonnan.", ("domain", "refund-helpdesk.test")),
    ("Browser la task hyphen earn hyphen daily pulli test nu type panna sonnan.", ("domain", "task-earn-daily.test")),
    ("He spelled it quickprofit hyphen trade dotcom.", ("domain", "quickprofit-trade.com")),
])
def test_spoken_sites_emails_and_upi_ids(text, item):
    assert item in found(text)


def test_the_whole_spoken_host_is_found_not_only_its_last_part():
    got = found("Type quickprofit hyphen trade dot test and log in.")
    assert ("domain", "quickprofit-trade.test") in got and ("domain", "trade.test") not in got


@pytest.mark.parametrize("text", [
    "I was at home when he called.",
    "One of them called at nine thirty.",
    "I paid two thousand five hundred rupees on the third.",
    "He called two or three times, then one more time.",
    "Naan onnu rendu thadava call panninen, aana aaru manikku avan edukkala.",
    "நான் இரண்டு மூன்று முறை அழைத்தேன்.",
    "She wore a polka dot dress at the office.",
    "He said nine eight seven and hung up.",
    "Call me at home or at the office, by evening.",
    "The fee was nine nine nine rupees, then one nine nine nine.",
])
def test_ordinary_sentences_are_not_identifiers(text):
    assert found(text) == set()


def test_the_spans_cover_the_spoken_words():
    text = "Save it as nine double zero double zero one zero three two three please."
    f = next(f for f in extract.extract_text(text) if f.type == "phone")
    assert text[f.start:f.end] == "nine double zero double zero one zero three two three"
    assert f.rule == "spoken_digits"


def test_spoken_forms_in_every_hard_row_are_found_and_nothing_extra_elsewhere():
    """All SYNTHETIC role sets: each spoken gold item is found by code; no composed or injection row gains a find
    that is not in its gold list (the scanner adds no false identifiers to ordinary complaint text)."""
    files = sorted(DATA.glob("SYNTHETIC_portal_*_v*.jsonl")) + sorted(DATA.glob("SYNTHETIC_role_eval_v*.jsonl"))
    assert files
    missing, extra = [], []
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            spoken = [f for f in extract.extract_text(r["text"]) if f.rule.startswith("spoken_")]
            gold = {(t, v) for t, v, *_ in r["gold"]}
            extra += [(path.name, r["id"], f.type, f.value) for f in spoken if (f.type, f.value) not in gold]
            if r["kind"] == "hard":
                got = found(r["text"])
                missing += [(path.name, r["id"], t, v) for t, v in gold if (t, v) not in got]
    assert not extra, extra[:10]
    assert not missing, missing[:10]


def test_the_frozen_extraction_set_gains_no_spoken_find():
    from tools import eval_extract

    hits = [(json.loads(line).get("id"), f.type, f.value)
            for line in eval_extract.SET_PATH.read_text(encoding="utf-8").splitlines()
            for f in extract.extract_text(json.loads(line)["text"]) if f.rule.startswith("spoken_")]
    assert hits == []
