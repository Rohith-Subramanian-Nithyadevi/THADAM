"""C53: the real brand list. Names only: no test visits or looks up any of these sites."""

import pytest

from app import correlate
from tests.test_correlate import analyst, batch, jobs, matches  # noqa: F401
from tests.test_capture_flow import settings  # noqa: F401
from tests.test_intake import q
from tools import scratch_db

# Genuine sites that are NOT in the list: naming a brand must not make them look like a fake.
OTHERS = """google.co.in google.com amazon.com.be youtube.com microsoft.com apple.com facebook.com whatsapp.com zoho.com tcs.com infosys.com ndtv.com thehindu.com
moneycontrol.com myntra.com meesho.com ajio.com jiomart.com bigbasket.com swiggy.com zomato.com croma.com lenskart.com makemytrip.com
airindia.com goindigo.in policybazaar.com cleartax.in upstox.com angelone.in mobikwik.com cashfree.com stripe.com paypal.com sbicard.com
sbilife.co.in iciciprulife.com pnbhousing.com karnatakabank.com bandhanbank.com ucobank.com bankofmaharashtra.in bankofindia.co.in
indianbank.in fedex.com dhl.com ekartlogistics.com naukri.com linkedin.com indiamart.com justdial.com olx.in practo.com 1mg.com axis.com
yes.com delivery.com grow.com vi.com tanishq.co.in samsung.com bluestone.com""".split()
# SYNTHETIC fakes, written for this test.
FAKES = """sbi-kyc-update.in onlinesbi-login.com sbi.xyz hdfcbamk.com hdfc-netbanking.in icicibnk.com axisbank-kyc.com kotak-bank.top
pnb-one.in canarabamk.com unionbankofindla.com idbibank.top indusindbank.com federalbank-kyc.in licindia.com lic-india.in indiapost-track.top
indlapost.in uidai-update.com incometax-refund.in irctc-booking.in flipkart-sale.in flipkrat.com paytm-kyc.in phonepay.in
googlepay-reward.in jio-recharge.in airtel-5g.in bluedart-courier.com delhivery-track.in zerodha-trade.com groww-invest.in amazom.in""".split()


@pytest.fixture()
def looks(db):
    with scratch_db.connect("thadam_owner", db) as c:
        brands = correlate._brands(c)
    genuine = {g for b in brands for g in b[3]}

    def check(name: str) -> bool:
        p = correlate.domain_parts(name)
        if p.registrable in genuine or p.suffix in correlate.OFFICIAL_SUFFIXES:
            return False
        return any(correlate.brand_lure(p, kw) or any(correlate.compare(p, s) for s in sites) for _, kw, sites, _ in brands)
    return check


def test_the_list_is_written_so_that_every_site_can_match(db):
    rows = q(db, "SELECT name, legit_domains, compare_domains, keywords FROM cfg.brand WHERE NOT is_synthetic")
    assert len(rows) == 42   # Amazon and 41 more
    for name, sites, compared, words in rows:
        assert len(sites) == len(set(sites)) and set(compared) <= set(sites), name
        for s in sites:   # a host below the registrable name, or a typing slip, would never match
            # pay.google.com: only that host is Google Pay. amazon.com.be: "com.be" is no public suffix, so its name is "com".
            assert correlate.domain_parts(s).registrable == s or s in ("pay.google.com", "amazon.com.be"), (name, s)
        assert all(w == w.lower() for w in words), name


def test_genuine_sites_pass_and_fakes_are_found(looks):
    assert [d for d in OTHERS if looks(d)] == []
    assert [d for d in FAKES if not looks(d)] == []


def test_official_names_and_listed_sites_have_no_match_stored(client, analyst, settings, db, jobs):  # noqa: F811
    sites = ["sbi.bank.in", "hdfc.bank.in", "hdfcbank.com", "new-scheme.gov.in", "hdfcbank.gov.in", "paytm.com"]
    b = batch(client, settings, ["Links: " + " and ".join(sites) + " and hdfcbamk.com."], 1)
    assert correlate.process_batch(settings, b, "w1") == "done"
    assert {s: matches(db, s) for s in sites} == {s: set() for s in sites}
    assert ("edit_distance", "hdfcbank.com", 0.875) in matches(db, "hdfcbamk.com")
