"""Builds the SYNTHETIC labelled set for F06 indicator extraction (written and frozen before any rule).

    python -m tools.build_extract_eval            # prints the SHA-256 of the file it would write
    python -m tools.build_extract_eval --write    # writes tools/data/SYNTHETIC_extract_eval_v1.jsonl

Everything here is made up (DECISIONS D24, C21). Domains are under `.test` or carry the word
"synthetic"; phone numbers, UPI IDs, IFSC codes and bank accounts come from the scam-lab catalogue
(lab/labkit/catalog.py, copied below so the test image needs no lab code); wallets are generated from the
text "SYNTHETIC wallet n" and have valid checksums but belong to no one we know of.

Labels: each narrative lists the indicators a careful human would write down, as (type, normalised value)
pairs, following tools/data/README_extract_eval.md. Labels are written here by the same author as the
extraction rules (Claude), so scores on this set are an author-written measurement, not an independent one.
Tamil and Hindi wording is a DRAFT for a native speaker to check.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
from pathlib import Path

OUT = Path(__file__).parent / "data" / "SYNTHETIC_extract_eval_v1.jsonl"
SEED = 20261212

# ---------------------------------------------------------------- SYNTHETIC values (lab catalogue, D24)
PHONES = tuple(f"{p}{n:05d}" for p in ("90000", "80000", "70000", "63000") for n in range(10101, 10101 + 370, 37))
UPI_IDS = ("quickprofit.desk@labupi", "loan.fee.counter@labupi", "subsidy.reg@labupi", "challan.settle@labupi",
           "festival.deals1@labupi", "kyc.verify.desk@labupi", "task.payout@labupi", "refund.helpdesk@labupi",
           "lab.cashback77@okaxis", "lab.reward.desk@ybl")
IFSC = ("LABB0001234", "LABK0004521", "LABS0007788", "LABU0000415")
ACCOUNTS = ("50100123456781", "60200987654312", "31000456789023", "12340056781234", "90876543210011")
HOSTS = ("quickprofit-trade.test", "instaloan-cash.test", "gov-scheme-subsidy.test", "echallan-settle.test",
         "festival-deals-shop.test", "kyc-update-labbank.test", "task-earn-daily.test", "refund-helpdesk.test",
         "secure.kyc-update-labbank.test", "synthetic-kyc-update.top", "synthetic-loanapp.xyz",
         "synthetic-task-earn.online", "synthetic-tn-echallan.in")
PATHS = (("", "/"), ("/login", "/login"), ("/kyc/update.php?id=7", "/kyc/update.php?id=7"),
         ("/offer?utm_source=wa&ref=77", "/offer?ref=77"), ("/r/7Hk2", "/r/7Hk2"))
MAIL_USERS = ("support", "refund.desk", "kyc-team", "hr.recruit", "claims_cell")
MAIL_DOMAINS = ("refund-helpdesk.test", "kyc-update-labbank.test", "task-earn-daily.test", "example.net")
IG = ("lab_quickprofit_signals", "lab.easyloan.offers", "lab_festival_deals")
TG = ("lab_daily_task_jobs", "lab_crypto_tips_group", "labrefundsupport")
TG_INVITES = ("+Lb7xQ2mZk9aW", "+SyN7hT3tiC0d")
FB = ("lab.festival.offers", "labloanhelpline")
FB_IDS = ("100089000000123", "100089000000456")
WA_GROUPS = ("LbX7k2Qw9ZtYh3mN", "SyNtH3t1cGr0uP99")
PAY_CODES = (("rzp.io", "/l/LabFee77"), ("paytm.me", "/Lab-Rfnd9"), ("rzp.io", "/l/SynthPay4"))
FOREIGN = (("+1 202-555-0143", "+12025550143"), ("+1 (415) 555-0199", "+14155550199"))
IPS = ("203.0.113.45", "198.51.100.23", "192.0.2.77")

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58check(version: int, payload: bytes) -> str:
    raw = bytes([version]) + payload
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    n = int.from_bytes(raw, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + out


def _bech32(hrp: str, prog: bytes) -> str:
    charset = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    data, acc, bits = [0], 0, 0  # witness version 0
    for b in prog:
        acc = (acc << 8) | b
        bits += 8
        while bits >= 5:
            bits -= 5
            data.append((acc >> bits) & 31)
    if bits:
        data.append((acc << (5 - bits)) & 31)

    def polymod(values):
        gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
        chk = 1
        for v in values:
            top = chk >> 25
            chk = (chk & 0x1FFFFFF) << 5 ^ v
            for i in range(5):
                chk ^= gen[i] if (top >> i) & 1 else 0
        return chk

    exp = [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]
    pm = polymod(exp + data + [0] * 6) ^ 1
    return hrp + "1" + "".join(charset[d] for d in data + [(pm >> 5 * (5 - i)) & 31 for i in range(6)])


def _seed(n: int) -> bytes:
    return hashlib.sha256(f"SYNTHETIC wallet {n}".encode()).digest()[:20]


# (surface, normalised value)
WALLETS = (
    ("USDT (TRC20) address", _b58check(0x41, _seed(1))),
    ("USDT (TRC20) address", _b58check(0x41, _seed(2))),
    ("BTC wallet", _b58check(0x00, _seed(3))),
    ("BTC wallet", _bech32("bc", _seed(4))),
    ("ETH wallet", "0x" + _seed(5).hex()),
)

DEVANAGARI = str.maketrans("0123456789", "०१२३४५६७८९")


# ---------------------------------------------------------------- slots: (surface, [(type, value), ...])
def e164(num10: str) -> str:
    return "+91" + num10


def slot_site(r: random.Random, k: int):
    host = HOSTS[k % len(HOSTS)]
    path, pnorm = PATHS[(k // 2) % len(PATHS)]
    dom = host.removeprefix("www.")
    v = k % 7
    if v == 0:
        return f"https://{host}{path}", [("url", f"https://{host}{pnorm}"), ("domain", dom)]
    if v == 1:
        return f"http://{host}{path}", [("url", f"http://{host}{pnorm}"), ("domain", dom)]
    if v == 2:
        return f"hxxps://{host.replace('.', '[.]')}{path}", [("url", f"https://{host}{pnorm}"), ("domain", dom)]
    if v == 3:
        return f"www.{host}{path}", [("url", f"http://www.{host}{pnorm}"), ("domain", dom)]
    if v == 4 or (v == 5 and not path):
        return host, [("domain", dom)]
    if v == 5:
        return f"{host}{path}", [("url", f"http://{host}{pnorm}"), ("domain", dom)]
    label, _, tld = host.rpartition(".")
    if "." in label:  # three labels: keep the real dots, spell only the last one
        return f"{label} (dot) {tld}", [("domain", dom)]
    return f"{label} dot {tld}", [("domain", dom)]


def slot_phone(r: random.Random, k: int, lang: str):
    if k % 11 == 10:
        surf, norm = FOREIGN[k % len(FOREIGN)]
        return surf, [("phone", norm)]
    num = PHONES[k % len(PHONES)]
    v = k % 5
    surf = (num, f"{num[:5]} {num[5:]}", f"+91 {num[:5]} {num[5:]}", f"+91-{num}", f"0{num[:5]} {num[5:]}")[v]
    if lang == "hi" and k % 4 == 1:
        surf = surf.translate(DEVANAGARI)
    return surf, [("phone", e164(num))]


def slot_wa(r: random.Random, k: int, lang: str):
    """The frame already says "WhatsApp" in its own language."""
    v = k % 3
    if v == 2:
        code = WA_GROUPS[k % len(WA_GROUPS)]
        return f"https://chat.whatsapp.com/{code}", [("whatsapp", f"chat.whatsapp.com/{code}")]
    num = PHONES[(k * 7 + 3) % len(PHONES)]
    if v == 1:
        return f"wa.me/91{num}", [("whatsapp", e164(num)), ("phone", e164(num))]
    return f"{num[:5]} {num[5:]}", [("whatsapp", e164(num)), ("phone", e164(num))]


def slot_tg(r: random.Random, k: int):
    v = k % 3
    if v == 2:
        code = TG_INVITES[k % len(TG_INVITES)]
        return f"https://t.me/{code}", [("social_profile_url", f"https://t.me/{code}")]
    h = TG[k % len(TG)]
    if v == 1:
        return f"t.me/{h}", [("telegram_handle", h), ("social_profile_url", f"https://t.me/{h}")]
    return f"@{h}", [("telegram_handle", h)]


def slot_ig(r: random.Random, k: int):
    h = IG[k % len(IG)]
    v = k % 3
    if v == 0:
        return f"instagram.com/{h}", [("instagram_handle", h), ("social_profile_url", f"https://instagram.com/{h}")]
    if v == 1:
        return (f"https://www.instagram.com/{h}/",
                [("instagram_handle", h), ("social_profile_url", f"https://instagram.com/{h}")])
    return f"@{h}", [("instagram_handle", h)]


def slot_fb(r: random.Random, k: int):
    if k % 2:
        fid = FB_IDS[k % len(FB_IDS)]
        return (f"https://m.facebook.com/profile.php?id={fid}",
                [("facebook_profile", f"facebook.com/profile.php?id={fid}"),
                 ("social_profile_url", f"https://facebook.com/profile.php?id={fid}")])
    name = FB[k % len(FB)]
    return (f"facebook.com/{name}",
            [("facebook_profile", f"facebook.com/{name}"), ("social_profile_url", f"https://facebook.com/{name}")])


def slot_email(r: random.Random, k: int):
    user, dom = MAIL_USERS[k % len(MAIL_USERS)], MAIL_DOMAINS[k % len(MAIL_DOMAINS)]
    norm = f"{user}@{dom}"
    v = k % 4
    if v == 1:
        surf = f"{user} [at] {dom.replace('.', ' [dot] ')}"
    elif v == 2:
        surf = f"{user}(at){dom}"
    elif v == 3:
        surf = norm.upper() if k % 8 == 3 else norm.title()
    else:
        surf = norm
    return surf, [("email", norm)]


def slot_upi(r: random.Random, k: int):
    vpa = UPI_IDS[k % len(UPI_IDS)]
    surf = vpa if k % 3 else vpa.replace(".", ".", 1).title()
    return surf, [("upi_vpa", vpa)]


def slot_upilink(r: random.Random, k: int):
    vpa = UPI_IDS[(k + 3) % len(UPI_IDS)]
    return (f"upi://pay?pa={vpa}&pn=Refund%20Desk&am={500 + 250 * (k % 5)}",
            [("payment_link", f"upi://pay?pa={vpa}"), ("upi_vpa", vpa)])


def slot_paylink(r: random.Random, k: int):
    host, path = PAY_CODES[k % len(PAY_CODES)]
    surf = f"https://{host}{path}" if k % 2 else f"{host}{path}"
    return surf, [("payment_link", f"https://{host}{path}")]


def slot_bank(r: random.Random, k: int, lang: str):
    acct, ifsc = ACCOUNTS[k % len(ACCOUNTS)], IFSC[k % len(IFSC)]
    kw = {"en": "account number", "ta": "கணக்கு எண்", "hi": "खाता संख्या", "tanglish": "account number"}[lang]
    v = k % 4
    if v == 1:
        acct_s = " ".join(acct[i:i + 4] for i in range(0, len(acct), 4))
        return f"A/c {acct_s} IFSC: {ifsc.lower()}", [("bank_account", acct), ("ifsc", ifsc)]
    if v == 2:
        return f"{kw} {acct}", [("bank_account", acct)]
    if v == 3:
        return f"{kw} {acct[:4]}-{acct[4:8]}-{acct[8:]} (IFSC {ifsc})", [("bank_account", acct), ("ifsc", ifsc)]
    return f"{kw} {acct}, IFSC {ifsc}", [("bank_account", acct), ("ifsc", ifsc)]


def slot_crypto(r: random.Random, k: int):
    label, addr = WALLETS[k % len(WALLETS)]
    return f"{label} {addr}", [("crypto_wallet", addr.lower() if addr.startswith(("0x", "bc1")) else addr)]


def slot_ip(r: random.Random, k: int):
    ip = IPS[k % len(IPS)]
    if k % 2:
        return f"http://{ip}/login", [("url", f"http://{ip}/login"), ("ip", ip)]
    return f"IP {ip}", [("ip", ip)]


# ---------------------------------------------------------------- frames per language
# Each frame: (text with one {slot}, slot name). Negative frames carry no indicator.
FRAMES = {
    "en": (
        ("I saw an advertisement for {s} promising high returns.", "site"),
        ("They asked me to install an app from {s} and enter my card details.", "site"),
        ("A call came from {s} saying my KYC had expired.", "phone"),
        ("He told me to message him on WhatsApp {s}.", "wa"),
        ("I was added to a Telegram group {s} where they posted daily tasks.", "tg"),
        ("The Instagram page {s} showed many fake reviews.", "ig"),
        ("The Facebook page {s} advertised cheap festival offers.", "fb"),
        ("They e-mailed me from {s} with a fake refund letter.", "email"),
        ("I paid Rs 25,000 to UPI ID {s}.", "upi"),
        ("They sent a payment request {s} on my phone.", "upilink"),
        ("I paid the processing fee through {s}.", "paylink"),
        ("I transferred the money to {s}.", "bank"),
        ("They asked me to buy USDT and send it to {s}.", "crypto"),
        ("The fake login page was at {s}.", "ip"),
    ),
    "ta": (
        ("{s} என்ற இணையதளத்தில் அதிக லாபம் தருவதாக விளம்பரம் பார்த்தேன்.", "site"),
        ("{s} தளத்தில் செயலியைப் பதிவிறக்கச் சொன்னார்கள்.", "site"),
        ("{s} என்ற எண்ணிலிருந்து அழைத்து KYC காலாவதி ஆனது என்றார்கள்.", "phone"),
        ("வாட்ஸ்அப் {s} இல் தொடர்பு கொள்ளச் சொன்னார்கள்.", "wa"),
        ("டெலிகிராம் குழு {s} இல் என்னைச் சேர்த்தார்கள்.", "tg"),
        ("இன்ஸ்டாகிராம் பக்கம் {s} இல் போலி விமர்சனங்கள் இருந்தன.", "ig"),
        ("ஃபேஸ்புக் பக்கம் {s} இல் தள்ளுபடி விளம்பரம் வந்தது.", "fb"),
        ("{s} என்ற மின்னஞ்சலில் இருந்து போலி கடிதம் வந்தது.", "email"),
        ("UPI ஐடி {s} க்கு ரூ.25,000 அனுப்பினேன்.", "upi"),
        ("என் கைபேசிக்கு {s} என்ற பணக் கோரிக்கை வந்தது.", "upilink"),
        ("செயலாக்கக் கட்டணத்தை {s} மூலம் செலுத்தினேன்.", "paylink"),
        ("{s} க்கு பணம் அனுப்பினேன்.", "bank"),
        ("USDT வாங்கி {s} க்கு அனுப்பச் சொன்னார்கள்.", "crypto"),
        ("போலி உள்நுழைவு பக்கம் {s} இல் இருந்தது.", "ip"),
    ),
    "hi": (
        ("मैंने {s} पर ज़्यादा मुनाफ़े का विज्ञापन देखा।", "site"),
        ("उन्होंने {s} से ऐप डाउनलोड करने को कहा।", "site"),
        ("{s} से कॉल आया कि मेरा KYC खत्म हो गया है।", "phone"),
        ("उन्होंने व्हाट्सएप {s} पर बात करने को कहा।", "wa"),
        ("मुझे टेलीग्राम ग्रुप {s} में जोड़ दिया गया।", "tg"),
        ("इंस्टाग्राम पेज {s} पर नकली रिव्यू थे।", "ig"),
        ("फेसबुक पेज {s} पर सस्ते ऑफर दिखाए गए।", "fb"),
        ("{s} से नकली रिफंड ईमेल आया।", "email"),
        ("मैंने UPI आईडी {s} पर ₹25,000 भेजे।", "upi"),
        ("मेरे फ़ोन पर {s} भुगतान अनुरोध आया।", "upilink"),
        ("प्रोसेसिंग फीस {s} से भरी।", "paylink"),
        ("मैंने {s} में पैसे जमा कराए।", "bank"),
        ("USDT खरीदकर {s} पर भेजने को कहा।", "crypto"),
        ("नकली लॉगिन पेज {s} पर था।", "ip"),
    ),
    "tanglish": (
        ("{s} la high return nu ad paathen.", "site"),
        ("{s} la irundhu app download panna sonnanga.", "site"),
        ("{s} la irundhu call panni KYC expire aayiduchu nu sonnanga.", "phone"),
        ("Whatsapp {s} ku message panna sonnanga.", "wa"),
        ("Telegram group {s} la ennai add pannanga.", "tg"),
        ("Insta page {s} la fake review irundhuchu.", "ig"),
        ("FB page {s} la offer ad vandhuchu.", "fb"),
        ("{s} la irundhu fake refund mail vandhuchu.", "email"),
        ("UPI id {s} ku Rs 25,000 anuppunen.", "upi"),
        ("Phone ku {s} nu payment request vandhuchu.", "upilink"),
        ("Processing fee {s} la kattinen.", "paylink"),
        ("{s} ku transfer panninen.", "bank"),
        ("USDT vaangi {s} ku anuppa sonnanga.", "crypto"),
        ("Fake login page {s} la irundhuchu.", "ip"),
    ),
}

NEGATIVE = {
    "en": ("This happened on 12/11/2026 around 10:30 AM.", "The UTR number was 4123 5678 9012.",
           "Total loss Rs.1,50,000.", "My earlier complaint number is 2026/TN/00417.",
           "I have attached screenshots S.No 1 to 4.", "Please call me on [COMPLAINANT_MOBILE].",
           "The order ID was ORD-77812 and the amount was 49,999."),
    "ta": ("இது 05-12-2026 அன்று மாலை 6:15 மணிக்கு நடந்தது.", "மொத்த இழப்பு ரூ.1,50,000.",
           "UTR எண் 412345678901.", "என்னை [COMPLAINANT_MOBILE] இல் தொடர்பு கொள்ளவும்.",
           "பின்கோடு 600001."),
    "hi": ("यह 12/11/2026 को सुबह 10:30 बजे हुआ।", "कुल नुकसान ₹1,50,000।", "UTR नंबर 412345678901 था।",
           "मुझसे [COMPLAINANT_MOBILE] पर संपर्क करें।", "पिनकोड 110001।"),
    "tanglish": ("Idhu 12/11/2026 andru kaalai 10:30 ku nadandhuchu.", "Total loss Rs.1,50,000.",
                 "UTR number 4123 5678 9012.", "Ennai [COMPLAINANT_MOBILE] la contact pannunga.",
                 "Order ID ORD-77812."),
}


def fill(slot: str, r: random.Random, k: int, lang: str):
    fn = {"site": slot_site, "phone": slot_phone, "wa": slot_wa, "tg": slot_tg, "ig": slot_ig, "fb": slot_fb,
          "email": slot_email, "upi": slot_upi, "upilink": slot_upilink, "paylink": slot_paylink,
          "bank": slot_bank, "crypto": slot_crypto, "ip": slot_ip}[slot]
    return fn(r, k, lang) if slot in ("phone", "wa", "bank") else fn(r, k)


# ---------------------------------------------------------------- hand-written hard cases
T1, T2 = WALLETS[0][1], WALLETS[3][1]
HAND = {
    "en": (
        ("Check hxxp://quickprofit-trade[.]test/signup?ref=9, it looked real.",
         [("url", "http://quickprofit-trade.test/signup?ref=9"), ("domain", "quickprofit-trade.test")]),
        ("They said: visit (https://refund-helpdesk.test/claim). Then pay to refund.helpdesk@labupi!",
         [("url", "https://refund-helpdesk.test/claim"), ("domain", "refund-helpdesk.test"),
          ("upi_vpa", "refund.helpdesk@labupi")]),
        ("Numbers used: 90000-10101, 9000010138 and again 90000 10101.",
         [("phone", "+919000010101"), ("phone", "+919000010138")]),
        ("The site version 2.3.4 asked for the file invoice.pdf; Mr.Kumar said S.No 7 was pending.", []),
        ("Mail them at kyc-team [at] kyc-update-labbank [dot] test or call +91 63000 10101.",
         [("email", "kyc-team@kyc-update-labbank.test"), ("phone", "+916300010101")]),
        ("Acct no: 5010 0123 4567 81, ifsc labb0001234; amount Rs 2,00,000 sent on 01.12.2026.",
         [("bank_account", "50100123456781"), ("ifsc", "LABB0001234")]),
        ("Join https://t.me/lab_daily_task_jobs or DM insta @lab_festival_deals for the task link.",
         [("telegram_handle", "lab_daily_task_jobs"), ("social_profile_url", "https://t.me/lab_daily_task_jobs"),
          ("instagram_handle", "lab_festival_deals")]),
        (f"Send USDT only to {T1}. Do not use {T2}? They said both work.",
         [("crypto_wallet", T1), ("crypto_wallet", T2)]),
        ("I lost money after a call. I do not remember the number or the website.", []),
        ("Open HTTPS://Festival-Deals-Shop.TEST/Offer and scan the QR; WhatsApp wa.me/918000010175 for help.",
         [("url", "https://festival-deals-shop.test/Offer"), ("domain", "festival-deals-shop.test"),
          ("whatsapp", "+918000010175"), ("phone", "+918000010175")]),
    ),
    "ta": (
        ("challan.settle@labupiக்கு ரூ.5,000 அனுப்பினேன்.", [("upi_vpa", "challan.settle@labupi")]),
        ("echallan-settle.testஇல் அபராதம் கட்டச் சொன்னார்கள்.", [("domain", "echallan-settle.test")]),
        ("90000 10323 என்ற எண்ணிலிருந்தும் 9000010249 என்ற எண்ணிலிருந்தும் அழைப்பு வந்தது.",
         [("phone", "+919000010323"), ("phone", "+919000010249")]),
        ("https://task-earn-daily.test/join என்ற இணைப்பைத் திறந்தேன்; பிறகு t.me/labrefundsupport இல் சேர்ந்தேன்.",
         [("url", "https://task-earn-daily.test/join"), ("domain", "task-earn-daily.test"),
          ("telegram_handle", "labrefundsupport"), ("social_profile_url", "https://t.me/labrefundsupport")]),
        ("யாரோ அழைத்தார்கள், பணம் போனது. எண் நினைவில்லை.", []),
        ("கணக்கு எண் 6020 0987 6543 12, IFSC LABK0004521 க்கு ரூ.40,000 அனுப்பினேன்.",
         [("bank_account", "60200987654312"), ("ifsc", "LABK0004521")]),
        ("support@refund-helpdesk.test இலிருந்து மின்னஞ்சல் வந்தது, 05-12-2026 அன்று.",
         [("email", "support@refund-helpdesk.test")]),
        ("வாட்ஸ்அப் எண் +91 80000 10212 இல் QR அனுப்பினார்கள்.",
         [("whatsapp", "+918000010212"), ("phone", "+918000010212")]),
        ("instaloan-cash dot test என்ற தளம், UPI loan.fee.counter@labupi.",
         [("domain", "instaloan-cash.test"), ("upi_vpa", "loan.fee.counter@labupi")]),
        ("ரூ.1,00,000 இழப்பு; UTR 4123 5678 9012; [COMPLAINANT_MOBILE] என் எண்.", []),
    ),
    "hi": (
        ("मैंने gov-scheme-subsidy.test/apply पर फॉर्म भरा।",
         [("url", "http://gov-scheme-subsidy.test/apply"), ("domain", "gov-scheme-subsidy.test")]),
        ("कॉल ९०००० १०३२३ से आया था।", [("phone", "+919000010323")]),
        ("subsidy.reg@labupi पर ₹10,000 भेजे और फिर subsidy.reg@labupi पर ₹5,000।",
         [("upi_vpa", "subsidy.reg@labupi")]),
        ("खाता संख्या 31000456789023 IFSC LABS0007788 में पैसे जमा किए।",
         [("bank_account", "31000456789023"), ("ifsc", "LABS0007788")]),
        ("फेसबुक पेज facebook.com/labloanhelpline पर विज्ञापन था।",
         [("facebook_profile", "facebook.com/labloanhelpline"),
          ("social_profile_url", "https://facebook.com/labloanhelpline")]),
        ("किसी ने फ़ोन किया और पैसे कट गए, नंबर याद नहीं।", []),
        ("व्हाट्सएप ग्रुप https://chat.whatsapp.com/LbX7k2Qw9ZtYh3mN में जोड़ा गया।",
         [("whatsapp", "chat.whatsapp.com/LbX7k2Qw9ZtYh3mN")]),
        ("hr.recruit@task-earn-daily.test से नौकरी का ईमेल आया, साइट https://task-earn-daily.test थी।",
         [("email", "hr.recruit@task-earn-daily.test"), ("url", "https://task-earn-daily.test/"),
          ("domain", "task-earn-daily.test")]),
        ("upi://pay?pa=kyc.verify.desk@labupi&am=999 लिंक से भुगतान किया।",
         [("payment_link", "upi://pay?pa=kyc.verify.desk@labupi"), ("upi_vpa", "kyc.verify.desk@labupi")]),
        ("कुल नुकसान ₹75,000; पिनकोड 110001; UTR 412345678901।", []),
    ),
    "tanglish": (
        ("quickprofit.desk@labupi ku 3 times Rs 10,000 anuppunen.", [("upi_vpa", "quickprofit.desk@labupi")]),
        ("synthetic-loanapp.xyz la loan apply panninen, apram 70000 10138 la irundhu threat call.",
         [("domain", "synthetic-loanapp.xyz"), ("phone", "+917000010138")]),
        ("Link: hxxps://kyc-update-labbank[.]test/verify?utm_source=sms",
         [("url", "https://kyc-update-labbank.test/verify"), ("domain", "kyc-update-labbank.test")]),
        ("Insta id lab.easyloan.offers la DM pannanga.", [("instagram_handle", "lab.easyloan.offers")]),
        ("Yaaro call panni panam pochu, number theriyala.", []),
        ("Account number 9087-6543-2100-11 IFSC LABU0000415 ku transfer.",
         [("bank_account", "90876543210011"), ("ifsc", "LABU0000415")]),
        ("Mail claims_cell@example.net la irundhu vandhuchu; whatsapp 63000 10175 ku reply panna sonnanga.",
         [("email", "claims_cell@example.net"), ("whatsapp", "+916300010175"), ("phone", "+916300010175")]),
        ("Telegram @lab_crypto_tips_group la USDT tips, address " + WALLETS[2][1] + " ku anuppa sonnanga.",
         [("telegram_handle", "lab_crypto_tips_group"), ("crypto_wallet", WALLETS[2][1])]),
        ("Fee rzp.io/l/LabFee77 la kattinen.", [("payment_link", "https://rzp.io/l/LabFee77")]),
        ("Total loss Rs.80,000, idhu 12/11/2026 andru nadandhuchu. Order ID ORD-77812.", []),
    ),
}

COMPOSED_PER_LANG = 46


def build() -> list[dict]:
    r = random.Random(SEED)
    out: list[dict] = []
    for lang, frames in FRAMES.items():
        for i, (text, gold) in enumerate(HAND[lang], 1):
            out.append({"id": f"{lang}-h{i:02d}", "lang": lang, "kind": "hand", "text": text,
                        "gold": sorted({tuple(g) for g in gold})})
        order = list(range(len(frames)))
        cursor = 0
        for i in range(1, COMPOSED_PER_LANG + 1):
            parts: list[str] = []
            gold: set[tuple[str, str]] = set()
            if i % 12 != 0:  # every 12th narrative has no indicator at all
                for _ in range(r.choice((1, 2, 2, 3))):
                    if cursor % len(order) == 0:
                        r.shuffle(order)
                    frame, slot = frames[order[cursor % len(order)]]
                    surf, g = fill(slot, r, cursor + i, lang)
                    cursor += 1
                    parts.append(frame.format(s=surf))
                    gold |= set(g)
            if i % 12 == 0 or r.random() < 0.5:
                parts.insert(r.randrange(len(parts) + 1), r.choice(NEGATIVE[lang]))
            sep = "\n" if r.random() < 0.15 else " "
            out.append({"id": f"{lang}-c{i:02d}", "lang": lang, "kind": "composed", "text": sep.join(parts),
                        "gold": sorted(gold)})
    return out


def serialise(rows: list[dict]) -> bytes:
    return "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n" for x in rows).encode("utf-8")


if __name__ == "__main__":
    data = serialise(build())
    print(hashlib.sha256(data).hexdigest(), len(data.splitlines()), "narratives")
    if "--write" in sys.argv:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_bytes(data)
        print("wrote", OUT)
