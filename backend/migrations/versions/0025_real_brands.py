"""Real brands often copied in India, with their genuine sites (DECISIONS C53). Still a PLACEHOLDER: the Wing's own list replaces it.

Where the addresses come from (all read on 2026-12-19, none from memory or from a list of popular sites):
- banks: the .bank.in address is the one on RBI's "Websites of Banks in India" (rbi.org.in/Scripts/banklinks.aspx); the older and
  sister addresses are linked from that genuine site or share its security certificate;
- others: the company's or department's own site, and the sites it links to or shares a certificate with.
Not added because their site could not be read: Myntra, Meesho, AJIO, JioMart, BigBasket, Swiggy, Zomato, Parivahan. Not added
because the name is everyday wording: Bank of India, Indian Bank, Central Bank of India, Aadhaar.

- Never list a site where anyone can host a page (google.com, amazonaws.com): a fake form there would count as genuine.
- compare_domains: the main sites a new name is compared with. NULL = all genuine sites. Sister sites and names that are ordinary
  words or very short (axis, yes, jio, groww) are genuine but not compared, or unrelated companies would be flagged.
- A name under gov.in, nic.in, bank.in or fin.in can only be registered by such a body, so it is never a look-alike."""

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

# name | sector | keywords | compared | other genuine sites
BRANDS = """
State Bank of India|bank|sbi,onlinesbi,state bank of india|onlinesbi.sbi,sbi.co.in|sbi.bank.in,bank.sbi,homeloans.sbi,onlinesbi.com,rewardz.sbi,sbiepay.sbi,sbiyono.sbi,sbicaptrustee.in,sbiloansin59minutes.com,sbirealty.in
HDFC Bank|bank|hdfc,hdfcbank|hdfcbank.com|hdfc.bank.in,hdfcgiftcity.bank.in,hdfc.com,hdfcbankapps.com,hdfcbankbahrain.com,hdfcbankdifc.com,hdfcbankhongkong.com,hdfcbanksingapore.com,hdfccapital.com,hdfcergo.com,hdfcfund.com,hdfclife.com,hdfcpension.com,hdfcsales.com,hdfcsec.com,hdfcsky.com
ICICI Bank|bank|icici,icicibank|icicibank.com|icici.bank.in,icicibank.ae,icicibank.bh,icicibank.ca,icicibank.co.uk,icicibank.com.sg,icicibank.de,icicibank.hk,icicibankusa.com,icicicareers.com,icicidirect.com,icicifoundation.org,icicigiftcard.com,icicihfc.com,iciciinvestments.com,icicilife.com,icicilombard.com,icicipruamc.com,icicisecuritiespd.com,iciciventure.com
Axis Bank|bank|axisbank,axis-bank,axis bank|axisbank.com|axis.bank.in,axisbankmail.bank.in,axisbankuk.co.uk,axisbankfoundation.org,axiscapital.co.in,axisdirect.in,axisfinance.in,axismf.com,axispensionfund.com,axistrustee.in
Kotak Mahindra Bank|bank|kotak|kotak.com|kotak.bank.in,kotak811.bank.in,kotakalternateasset.com,kotaklife.com,kotakmf.com,kotakneo.com,kotaksecurities.com,zurichkotak.com
Punjab National Bank|bank|pnb,netpnb,pnbindia,punjab national bank|netpnb.com,pnbindia.in|pnb.bank.in,mypnb.in,pnb.in,pnbbillpay.in,pnbcard.in
Bank of Baroda|bank|bankofbaroda,bobworld,bank of baroda|bankofbaroda.in,bobibanking.com,bobworld.com|bankofbaroda.bank.in,bankofbaroda-fiji.com,bankofbaroda-mu.com,bankofbaroda-usa.com,bankofbaroda.co.bw,bankofbaroda.co.in,bankofbaroda.co.tz,bankofbaroda.com,bankofbaroda.com.au,bankofbaroda.com.sg,bankofbaroda.gy,bankofbaroda.sc,bankofbaroda.ug,bankofbarodakenya.co.ke,bankofbarodaoman.com,bankofbarodauae.ae,bankofbarodauk.com,barodabnpparibasmf.in,barodaetrade.com,barodagurukul.co.in,barodanzltd.co.nz,barodasuntechnologies.com,bobcaps.in,bobcard.co.in,bobcards.com,bobfin.in,bobfinancial.com,bobrewardz.com,bobworldetrade.com
Canara Bank|bank|canarabank,canara bank|canarabank.com|canarabank.bank.in,canarabank.in,canarabank.net.in,canarahsbclife.com,canararewardz.com
Union Bank of India|bank|unionbankofindia,union bank of india|unionbankofindia.co.in,unionbankonline.co.in|unionbankonline.bank.in,unionbankofindia.bank.in,unionbankportal.co.in
Indian Overseas Bank|bank|indian overseas bank||iob.bank.in,iob.in,iobnet.org
IDBI Bank|bank|idbi,idbibank|idbibank.in|idbi.bank.in,idbi.co.in,idbi.com,idbibank.co.in,idbibank.com,idbicreditcards.co.in,idbitc.in
IndusInd Bank|bank|indusind|indusind.com|indusind.bank.in,indusmoments.com
Yes Bank|bank|yes-bank,yes bank||yes.bank.in
IDFC First Bank|bank|idfc,idfcfirst,idfcfirstbank|idfcfirstbank.com|idfcfirst.bank.in,idfcbank.com,idfcfirstacademy.com
Federal Bank|bank|federalbank,federal-bank,federal bank|federalbank.co.in|federal.bank.in,federalrewards.in
Karur Vysya Bank|bank|karur vysya bank||kvb.bank.in
City Union Bank|bank|city union bank||cityunionbank.bank.in
Tamilnad Mercantile Bank|bank|tamilnad mercantile bank||tmb.bank.in,tmbdigital.bank.in,tmbonline.bank.in,tmbank.in,tmbfoundation.in,tmbnet.in
RBL Bank|bank|rbl bank||rbl.bank.in
LIC of India|insurance|licindia,lic-india,life insurance corporation of india||licindia.in,lici.mu
India Post|government|indiapost,india post|indiapost.gov.in|epostoffice.gov.in,postagestamps.gov.in
UIDAI|government|uidai,unique identification authority of india|uidai.gov.in|
Income Tax Department|government|incometaxindia,income tax department|incometax.gov.in,incometaxindia.gov.in|
IRCTC|travel|irctc|irctc.co.in|irctc.com,irctctourism.com,irctctourism.co.in,irctcbuddhisttrain.com
Flipkart|shopping|flipkart|flipkart.com|flipkart.net
Snapdeal|shopping|snapdeal|snapdeal.com|
Nykaa|shopping|nykaa|nykaa.com|
Paytm|payment|paytm|paytm.com|paytm.me,paytmfoundation.org,paytminsurance.co.in,paytmmoney.com,paytmpayments.com,paytmtravel.com
PhonePe|payment|phonepe|phonepe.com|phonepeappstore.com,phonepeethics.com,phonepeinvest.com
Google Pay|payment|googlepay,google pay||pay.google.com
NPCI|payment|npci,bhimupi,bhim upi|npci.org.in,bhimupi.org.in|netc.org.in,rupay.co.in,upichalega.com
Razorpay|payment|razorpay|razorpay.com|
Jio|telecom|jio||jio.com,jiosaavn.com
Airtel|telecom|airtel|airtel.in|airtel.com,airtelbusiness.com,airtelworld.com
Vi (Vodafone Idea)|telecom|myvi,vodafoneidea,vodafone idea|myvi.in,vodafoneidea.com|
BSNL|telecom|bsnl|bsnl.co.in|bsnl.in
Blue Dart|courier|bluedart,blue dart|bluedart.com|bluedartaviation.com
Delhivery|courier|delhivery||delhivery.com
DTDC|courier|dtdc|dtdc.com|dtdc.in,dtdc.co.in,mydtdc.in
Zerodha|investment|zerodha|zerodha.com|zerodha.tech
Groww|investment|groww||groww.in
"""

UPGRADE = """
ALTER TABLE cfg.brand ADD COLUMN compare_domains text[] CHECK (compare_domains <@ legit_domains);
COMMENT ON COLUMN cfg.brand.compare_domains IS 'The main sites a new name is compared with; NULL = all genuine sites.';
UPDATE cfg.brand SET compare_domains = '{amazon.in,amazon.com,amazonpay.in}' WHERE name = 'Amazon';
CREATE OR REPLACE VIEW app.lookalike_current AS
SELECT m.* FROM app.lookalike_match m JOIN app.domain d ON d.indicator_id = m.indicator_id
WHERE d.suffix <> ALL ('{gov.in,nic.in,bank.in,fin.in}'::text[])
  AND NOT EXISTS (SELECT 1 FROM cfg.brand b WHERE b.active AND d.registrable = ANY(b.legit_domains));
"""

VIEW_0024 = """
CREATE OR REPLACE VIEW app.lookalike_current AS
SELECT m.* FROM app.lookalike_match m JOIN app.domain d ON d.indicator_id = m.indicator_id
WHERE NOT EXISTS (SELECT 1 FROM cfg.brand b WHERE b.active AND d.registrable = ANY(b.legit_domains));
ALTER TABLE cfg.brand DROP COLUMN compare_domains;
"""


def rows() -> list[tuple]:
    out = []
    for line in BRANDS.strip().splitlines():
        name, sector, words, compared, others = line.split("|")
        split = lambda s: [x.strip() for x in s.split(",") if x.strip()]  # noqa: E731
        out.append((name, split(words), split(compared) + split(others), split(compared), sector))
    return out


def upgrade() -> None:
    c = op.get_bind().connection.driver_connection
    c.execute(UPGRADE)
    for r in rows():
        c.execute("INSERT INTO cfg.brand (name, keywords, legit_domains, compare_domains, sector, is_synthetic) "
                  "VALUES (%s, %s, %s, %s, %s, false)", r)


def downgrade() -> None:
    c, names = op.get_bind().connection.driver_connection, [r[0] for r in rows()]
    if c.execute("SELECT 1 FROM app.lookalike_match m JOIN cfg.brand b ON b.id = m.brand_id WHERE b.name = ANY(%s) LIMIT 1",
                 (names,)).fetchone():
        raise RuntimeError("refusing to downgrade: look-alikes of these brands exist")
    c.execute("DELETE FROM cfg.brand WHERE name = ANY(%s) AND NOT is_synthetic", (names,))
    c.execute(VIEW_0024)
