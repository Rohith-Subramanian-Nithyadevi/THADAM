"""Review sheets and the hand-written natural test set converter (14 Dec 2026, steps 3 and 7). SYNTHETIC values
only; the converter must refuse anything that looks like a real identifier."""
import csv
import io

from tools import eval_roles, frame_review, natural_set

HEAD = "id,language,writer,complaint_text,items,notes\r\n"


def sheet(*rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    return ("﻿" + HEAD + buf.getvalue()).encode("utf-8")


def test_a_good_row_converts_into_the_scorers_format():
    data = sheet(["n1", "tanglish", "A",
                  "Oruthan +91 90000 10101 la irundhu call panni KYC update pannanum nu sonnan, "
                  "aprom quickprofit hyphen trade dot test site la login panna sonnan.",
                  "phone | +919000010101 | scam_contact\ndomain | quickprofit-trade.test | scam_site", ""],
                 ["EXAMPLE-1", "en", "x", "skipped", "", ""])
    rows, errors = natural_set.convert(natural_set.read_csv(data))
    assert errors == [] and len(rows) == 1
    r = rows[0]
    assert r["id"] == "natural-n1" and r["lang"] == "tanglish" and r["kind"] == "composed"
    assert r["gold"] == [["domain", "quickprofit-trade.test", "scam_site"], ["phone", "+919000010101", "scam_contact"]]
    assert r["written"]["domain quickprofit-trade.test"] == "quickprofit hyphen trade dot test"
    cands, _ = eval_roles.candidates_for(r["text"], eval_roles.form_of(r))
    assert {(c.type, c.value) for c in cands} >= {("phone", "+919000010101"), ("domain", "quickprofit-trade.test")}


def test_real_looking_identifiers_are_refused():
    data = sheet(["n2", "en", "A", "He called from +91 98400 12345 and sent me to https://some-real-shop.in/pay now.",
                  "phone | +919840012345 | scam_contact\nurl | https://some-real-shop.in/pay | scam_site", ""])
    _, errors = natural_set.convert(natural_set.read_csv(data))
    assert sum("not a SYNTHETIC lab value" in e for e in errors) == 2


def test_an_official_site_is_allowed_only_as_a_legitimate_reference():
    assert natural_set.synthetic_ok("domain", "onlinesbi.sbi", "legitimate_reference")
    assert not natural_set.synthetic_ok("domain", "onlinesbi.sbi", "scam_site")


def test_items_the_rules_cannot_find_need_their_written_form_and_bad_rows_are_reported():
    data = sheet(["n3", "en", "A", "He told me to save his number as nine oh oh oh oh one oh one oh one, then cut the call.",
                  "phone | +919000010101 | scam_contact", ""],
                 ["n4", "fr", "A", "short", "phone | +919000010101 | boss", ""])
    rows, errors = natural_set.convert(natural_set.read_csv(data))
    assert rows[0]["gold"] == [["phone", "+919000010101", "scam_contact"]]  # the spoken scanner finds it
    assert any("language" in e for e in errors) and any("too short" in e for e in errors)
    assert any("unknown role" in e for e in errors)


def test_the_review_sheets_list_every_frame_and_word():
    frames, words = frame_review.frame_rows(), frame_review.word_rows()
    assert {r[1] for r in frames} >= {"v1", "v2", "v3"} and {r[2] for r in frames} >= {"en", "ta", "tanglish"}
    assert len(frames) > 150 and len(words) > 200
    data = frame_review.to_csv(frame_review.FRAME_COLS, frames)
    assert data.startswith("﻿".encode()) and "மோசடிக்காரர்கள்".encode() in data
