"""F17: the passive payment analysis (PS (g)) and its 17 rules. Pages are the lab's own SYNTHETIC pages, read as files."""

import os
import sys
from pathlib import Path

import pytest

from app import payments as P
from app import payrules as R
from app import scoring as S

REPO = Path(os.environ.get("THADAM_REPO", Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(REPO / "lab"))
from labkit import catalog, pages  # noqa: E402

AS_OF = "2026-12-15T10:00:00+00:00"
GW = [P.Gateway(1, "Lab OkayPay (SYNTHETIC)", ("okaypay-lab.test",), "rbi_authorised"),
      P.Gateway(2, "Lab ShadowPay (SYNTHETIC)", ("shadowpay-lab.test",), "i4c_illegal_watchlist"),
      P.Gateway(3, "Razorpay", ("razorpay.com",), "unlisted")]
KINDS = {h.kind: h.name for h in catalog.PAYMENT_SITES}


def visible(html: bytes) -> str:
    import lxml.html

    root = lxml.html.document_fromstring(html)
    for bad in root.xpath("//script|//style|//title"):
        bad.drop_tree()
    for br in root.xpath("//br"):
        br.tail = "\n" + (br.tail or "")
    body = root.find("body")
    return "\n".join(" ".join(line.split()) for el in body.iter("p", "h1", "h2", "label", "button", "div", "li")
                     for line in "".join(el.itertext()).split("\n"))


def scan(html=b"", text=None, url="https://shop.test/", requests=(), shot=None, elements=None, gateways=GW, **kw):
    html = html if isinstance(html, bytes) else html.encode()
    kw.setdefault("ocr", lambda d: [])
    return P.analyse(dom=html, text=visible(html) if text is None and html else text or "", screenshot=shot,
                     requests=list(requests), final_url=url, elements=elements, gateways=gateways, **kw)


def lab(kind, **kw):
    host = KINDS[kind]
    return scan(pages.render(host, "/", {}).body, url=f"https://{host}/", **kw)


def modes(s):
    return {f.mode for f in s.findings}


def of(s, mode):
    return [f for f in s.findings if f.mode == mode]


# ------------------------------------------------------------------ every lab pattern

def test_the_14_ps_modes_in_order_with_exact_words():
    assert [m[1] for m in P.MODES] == [
        "UPI", "UPI QR", "Bank account transfer", "IMPS/NEFT/RTGS", "Debit/Credit Card", "Net Banking", "Payment gateway",
        "Wallets", "Cryptocurrency/virtual digital assets", "Gift cards/vouchers", "Payment links", "QR-code based payments",
        "International payment methods", "Other payment mechanisms"]
    assert all(m[2] for m in P.MODES)


def test_bank_account_page():
    s = lab("pay bank account")
    assert {"bank_transfer", "imps_neft_rtgs"} <= modes(s) and "gift_card" not in modes(s)
    acct = next(f for f in s.findings if f.value_type == "bank_account")
    assert acct.value == catalog.BANK_ACCOUNTS[0] and acct.beneficiary.startswith("Kumar Selvam") and acct.quote
    assert any(f.value_type == "ifsc" and f.value == catalog.IFSC_CODES[0] for f in s.findings)


def test_crypto_gift_abroad_and_gateway_pages():
    s = lab("pay crypto only")
    assert modes(s) == {"crypto"} and any(f.value == catalog.PAYMENT_WALLET for f in s.findings)
    assert modes(lab("pay gift cards")) == {"gift_card"}
    assert modes(lab("pay abroad or cash")) == {"international", "other"}
    ok = lab("pay authorised gateway")
    assert {"card", "net_banking", "wallet", "gateway"} == modes(ok)            # and not the gift cards it warns about
    assert [(f.gateway_id, f.gateway_domain) for f in of(ok, "gateway")] == [(1, "checkout.okaypay-lab.test")]


def test_unknown_and_watch_list_gateways():
    s = lab("pay unknown gateway", elements={"card": 1})
    assert [(f.gateway_id, f.gateway_domain) for f in of(s, "gateway")] == [(None, "secure.fastpay-lab.test")]
    assert s.claims["gateways_named"] == ["Lab OkayPay (SYNTHETIC)"] and "card" in modes(s)
    s = lab("pay listed illegal gateway")
    assert [(f.gateway_id, f.gateway_domain) for f in of(s, "gateway")] == [(2, "pay.shadowpay-lab.test")]


def test_payment_link_is_noted_and_gets_one_visit():
    s = lab("pay link hop")
    assert s.links == ["https://go.hoplink-lab.test/p"] and modes(s) == {"payment_link"}


# ------------------------------------------------------------------ QR codes and pictures (real decoder and OCR)

def test_real_qr_gives_every_upi_field():
    s = lab("pay QR", shot=pages.QR_PNG.read_bytes())
    assert {"upi", "upi_qr", "qr"} <= modes(s) and s.qr_seen == 1
    f = of(s, "upi_qr")[0]
    assert f.qr_fields == {"pa": "temple.gifts@labupi", "pn": "SYNTHETIC Lucky Traders", "mc": "5999", "tr": "SYN0001",
                           "tn": "order", "am": "499.00", "cu": "INR"}
    assert f.value == "temple.gifts@labupi" and f.confidence == 1.0 and f.qr_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert P.read_qr(f.qr_png)[0][0].startswith("upi://pay?pa=temple.gifts@labupi")   # the cut-out still decodes


def test_qr_written_into_the_page_is_read_without_a_screenshot():
    s = lab("pay QR without name")
    assert of(s, "upi_qr")[0].qr_fields["pa"] == "booking.desk@labupi" and of(s, "upi_qr")[0].beneficiary is None


def test_real_ocr_reads_the_picture_with_a_confidence():
    s = lab("pay details in a picture", shot=pages.PICTURE_PNG.read_bytes(), ocr=P.read_ocr)
    assert s.ocr_ran and not s.problems
    got = {(f.value_type, f.value): f for f in s.findings if f.extractor == "ocr"}
    assert ("upi_vpa", "prize.claim.desk@labupi") in got or ("bank_account", "60200987654312") in got, got
    for f in got.values():
        assert 0.6 <= f.confidence <= 1 and f.quote
    assert any("Mohan Raj" in (f.beneficiary or "") for f in got.values())


def test_ocr_below_the_limit_or_already_in_the_text_is_not_reported():
    line = "UPI ID: prize.claim.desk@labupi"
    assert not scan(text="x", shot=b"x", qr=lambda d: [], ocr=lambda d: [(line, P.OCR_MIN_CONFIDENCE - 1)]).findings
    f, = scan(text="x", shot=b"x", qr=lambda d: [], ocr=lambda d: [(line, P.OCR_MIN_CONFIDENCE)]).findings
    assert (f.extractor, f.confidence) == ("ocr", 0.6)
    s = scan(text=line, shot=b"x", qr=lambda d: [], ocr=lambda d: [(line, 99)])
    assert {f.extractor for f in s.findings} == {"text"}


def test_ocr_that_cannot_run_is_said_not_hidden():
    s = scan(text="x", shot=b"x", qr=lambda d: [], ocr=lambda d: None)
    assert s.ocr_ran is False and s.problems == ["OCR did not run"]


def test_a_broken_or_huge_picture_never_stops_the_analysis(monkeypatch):
    s = scan(text="Pay by UPI now", shot=b"not a picture", ocr=P.read_ocr)
    assert modes(s) == {"upi"} and len(s.problems) == 2
    png = pages.QR_PNG.read_bytes()
    assert P.read_qr(png)
    monkeypatch.setattr(P, "MAX_PIXELS", int(_pixels(png) * 0.7))  # a little too large is refused, not only a huge one
    with pytest.raises(Exception, match="exceeds limit"):
        P.read_qr(png)


def _pixels(png: bytes) -> int:
    return int.from_bytes(png[16:20], "big") * int.from_bytes(png[20:24], "big")


# ------------------------------------------------------------------ words, links and hostile input

@pytest.mark.parametrize("text,mode,yes", [
    ("Never pay anyone with gift cards.", "gift_card", False), ("Pay the fee with a gift card", "gift_card", True),
    ("Beware of bitcoin scams asking you to pay", "crypto", False), ("Deposit USDT to start", "crypto", True),
    ("We sell gift cards and toys", "gift_card", False), ("UPI கட்டணம் செலுத்தவும்", "upi", True),
    ("Pay by credit card", "card", True), ("business card printing", "card", False)])
def test_words_count_only_as_a_payment_request(text, mode, yes):
    assert (mode in modes(scan(text=text))) is yes


def test_upi_link_fields_and_names():
    s = scan('<a href="upi://pay?pa=Shop.Desk@labupi&pn=Ravi%20Kumar&am=10">Pay</a>', text="Pay")
    f = next(f for f in of(s, "upi"))
    assert (f.value, f.beneficiary, f.extractor) == ("shop.desk@labupi", "Ravi Kumar", "dom") and not s.links


def test_links_visits_are_capped_and_never_javascript_or_the_same_page():
    html = "".join(f'<a href="https://pay{i}.test/x">Pay now</a>' for i in range(9)) + \
        '<a href="javascript:pay()">Pay</a><a href="data:text/html,pay">Pay</a><a href="/#pay">Pay</a>'
    s = scan(html, text="")
    assert len(s.links) == P.MAX_LINKS == 3 and all(u.startswith("https://pay") for u in s.links)


def test_a_known_gateway_link_is_named_and_not_visited():
    s = scan('<a href="https://razorpay.com/pay/abc">Pay</a>', text="")
    assert not s.links and of(s, "gateway")[0].gateway_id == 3
    s = scan('<a href="https://notrazorpay.com.evil.test/pay">Pay</a>', text="")
    assert all(f.gateway_id is None for f in s.findings) and len(s.links) == 1


def test_har_addresses_and_hostile_html():
    assert P.har_urls(b"{broken") == [] and P.har_urls(b'{"log": {"entries": [{"request": {"url": 5}}]}}') == []
    s = scan(text="", requests=["https://pay.shadowpay-lab.test/x.js", "https://cdn.test/app.js", "http://[bad"])
    assert [f.gateway_domain for f in of(s, "gateway")] == ["pay.shadowpay-lab.test"]
    assert scan(b"<a href='http://[bad'>pay</a><img src='data:image/png;base64,@@@'>\x00\xff", text="").findings == []


def test_no_payment_means_no_findings():
    s = scan("<h1>Garden tips</h1><p>Water roses daily.</p>")
    assert s.findings == [] and s.claims["nature"] == []


# ------------------------------------------------------------------ the rules

def facts_of(s: P.Scan, links=(), used=(), history=(), **kw):
    names = {g.id: (g.name, g.status) for g in GW}
    found = [{"mode": f.mode, "extractor": f.extractor, "value_type": f.value_type, "value": f.value,
              "beneficiary": f.beneficiary, "gateway_domain": f.gateway_domain,
              "gateway_name": names.get(f.gateway_id, (None, None))[0], "gateway_status": names.get(f.gateway_id, (None, None))[1],
              "qr_fields": f.qr_fields, "evidence_sha256": "00" * 32, "quote": f.quote,
              "confidence": f.confidence} for f in s.findings]
    return {"capture_id": 1, "at": AS_OF, "site": P._registrable(s.claims["host"]), "modes": [m for m in P.MODE_CODES if m in modes(s)],
            "findings": found, "claims": s.claims, "gateways_named": s.claims["gateways_named"], "links": list(links),
            "used_elsewhere": list(used), "history": list(history), "qr_like_images": 0, **kw}


def flags(pay) -> dict:
    inputs = {**S.example_inputs(AS_OF), "payment": pay}
    return {f["rule_code"]: f for f in S.score(inputs, S.SEED_CONFIG)["flags"]}


def res(pay, code):
    return flags(pay)[code]["result"]


def test_not_analysed_is_unknown_for_every_payment_rule():
    got = flags(None)
    for code in R.BUILT:
        assert got[code]["result"] is None and got[code]["applicable"] and "not analysed" in got[code]["reason_en"], code


def test_analysed_without_payment_makes_the_payment_rules_not_applicable():
    got = flags(facts_of(scan("<p>Garden tips</p>")))
    assert all(got[c]["applicable"] is False and got[c]["result"] is None for c in R.BUILT if c != "I07")


@pytest.mark.parametrize("kind,true,false,unknown", [
    ("pay bank account", ("P02", "P03", "P16"), ("P01", "P05", "P07", "P11", "P12", "P13"), ("P15", "I07")),
    ("pay QR", ("P03", "P16"), ("P04", "P13", "P05"), ()),
    ("pay QR without name", ("P13", "P16"), ("P12",), ("P03",)),
    ("pay authorised gateway", (), ("P01", "P07", "P08", "P09", "P12", "P16"), ()),
    ("pay unknown gateway", ("P07", "P09"), (), ("P08",)),
    ("pay listed illegal gateway", ("P08",), ("P07",), ()),
    ("pay crypto only", ("P01", "P11", "P16"), ("P12",), ()),
    ("pay gift cards", ("P01", "P11", "P12", "P14"), ("P08",), ()),
    ("pay abroad or cash", (), ("P01", "P11"), ()),
])
def test_each_lab_pattern_raises_its_flags(kind, true, false, unknown):
    shot = pages.QR_PNG.read_bytes() if kind == "pay QR" else None
    got = flags(facts_of(lab(kind, shot=shot)))
    assert {c for c in true if got[c]["result"] is not True} == set(), {c: got[c]["reason_en"] for c in true}
    assert {c for c in false if got[c]["result"] is not False} == set(), {c: got[c]["reason_en"] for c in false}
    assert {c for c in unknown if got[c]["result"] is not None} == set()
    for c in true:
        assert got[c]["evidence"] and got[c]["reason_en"] and got[c]["reason_ta"], c


def test_watch_list_gateway_makes_the_level_at_least_high():
    r = S.score({**S.example_inputs(AS_OF), "payment": facts_of(lab("pay listed illegal gateway"))}, S.SEED_CONFIG)
    assert r["level"] in ("high", "critical") and r["hard_rule_code"] == "H2"


def test_unlisted_gateway_requires_verification_never_no():
    pay = facts_of(scan('<script src="https://checkout.razorpay.com/v1.js"></script><p>Pay now</p>'))
    assert R.gateway_verdict(pay) == "requires_verification"
    got = flags(pay)["P08"]
    assert got["result"] is None and "Requires verification" in got["reason_en"] and "Razorpay" in got["reason_en"]
    assert R.gateway_verdict(facts_of(lab("pay authorised gateway"))) == "no"
    assert R.gateway_verdict(facts_of(lab("pay listed illegal gateway"))) == "yes"


LINK = {"url": "https://go.hoplink-lab.test/p", "host": "go.hoplink-lab.test", "capture_id": 2, "outcome": "success",
        "landed_host": "quick-collect.test", "landed_registrable": "quick-collect.test", "gateway": None,
        "landed_suspicious": [], "gateways": []}


def test_payment_link_rules():
    s = lab("pay link hop")
    assert res(facts_of(s, [LINK]), "P06") is True and res(facts_of(s, [LINK]), "P10") is None
    bad = {**LINK, "landed_suspicious": ["confirmed_blacklisted"]}
    f = flags(facts_of(s, [bad]))["P10"]
    assert f["result"] is True and "confirmed_blacklisted" in f["reason_en"] and f["evidence"][0]["landed_on"] == "quick-collect.test"
    not_seen = {**LINK, "landed_host": None, "landed_registrable": None, "outcome": "not_attempted_offline"}
    assert res(facts_of(s, [not_seen]), "P06") is None and res(facts_of(s, [not_seen]), "P10") is None
    own = {**LINK, "landed_host": "pay-link.test", "landed_registrable": "pay-link.test"}
    assert res(facts_of(s, [own]), "P06") is False and res(facts_of(s, [own]), "P10") is False
    known = {**not_seen, "gateway": "Razorpay"}
    assert res(facts_of(s, [known]), "P06") is False


def test_upi_name_against_the_site():
    ok = facts_of(scan("<title>Garden Offers</title><p>Pay to garden.offers@labupi</p>"))
    assert res(ok, "P04") is False
    bad = facts_of(scan("<title>Lab Bank KYC</title><p>Pay to ravi.k77@labupi</p>"))
    assert res(bad, "P04") is True and res(bad, "P14") is True
    phone = facts_of(scan("<p>Pay to 9000010101@labupi</p>"))
    assert res(phone, "P02") is True


def test_several_payees():
    two = facts_of(scan(text="Pay a.one@labupi or b.two@labupi"))
    assert res(two, "P05") is True and len(flags(two)["P05"]["evidence"]) == 2
    assert res(facts_of(scan(text="Pay a.one@labupi")), "P05") is False


def test_identifiers_that_change_and_reuse():
    s = scan(text="Pay a.one@labupi")
    h = lambda n, at, *ids: {"capture_id": n, "at": at, "identifiers": list(ids)}
    assert res(facts_of(s, history=[h(1, AS_OF, "a")]), "P15") is None
    assert res(facts_of(s, history=[h(1, "2026-12-10T00:00:00+00:00", "a"), h(2, AS_OF, "a")]), "P15") is False
    assert res(facts_of(s, history=[h(1, "2026-12-10T00:00:00+00:00", "a"), h(2, AS_OF, "b")]), "P15") is True
    assert res(facts_of(s, history=[h(1, "2026-10-10T00:00:00+00:00", "a"), h(2, AS_OF, "b")]), "P15") is None
    u = lambda n, sites=(): [{"type": "upi_vpa", "value": "a.one@labupi", "complaints": n, "other_websites": list(sites)}]
    assert res(facts_of(s, used=u(1)), "I07") is False and res(facts_of(s, used=u(2)), "I07") is True
    assert res(facts_of(s, used=u(1, ["x.test"])), "I07") is True


@pytest.mark.parametrize("name,person", [
    ("Kumar Selvam (SYNTHETIC)", True), ("Mr. Ravi Kumar", True), ("செல்வம் குமார்", True), ("Lucky Traders", False),
    ("ABC Pvt Ltd", False), ("SBI", None), ("", None), (None, None), ("R2 D2 9", None)])
def test_is_person(name, person):
    assert R.is_person(name) is person


@pytest.mark.parametrize("broken", [{}, {"modes": ["upi"]}, {"modes": ["upi"], "findings": [None, 5, {"mode": "upi"}], "links": [None],
                                    "history": [None], "used_elsewhere": [3], "claims": 7}, [], "x"])
def test_odd_inputs_never_crash(broken):
    got = flags(broken)
    assert len(got) == 44 and all(g["reason_en"] for g in got.values())
