"""The 16 PS (g) payment red flags and "repeated use of the same payment identifiers" (F17), for the F11 scorer.

Pure functions of inputs["payment"] (app/payflow.facts). Each gives TRUE, FALSE or UNKNOWN with the reason and what it
rests on. UNKNOWN whenever the page was not analysed or the fact could not be seen: never a guess.
The meaning of each flag is our reading of the PS words (DECISIONS C35), for the Wing to confirm.
"""

from __future__ import annotations

import re
from datetime import timedelta

MAX_EVIDENCE = 20
GENERIC = {"www", "test", "com", "org", "net", "shop", "store", "online", "official", "india", "pay", "payment", "payments",
           "bank", "synthetic", "services", "service", "private", "limited", "enterprises", "traders", "home", "page",
           "website", "site", "welcome", "http", "https", "upi", "deals", "sale"}

COMPANY = re.compile(r"\b(?:pvt|private|ltd|limited|llp|llc|inc|corp|co|company|enterprises?|traders?|trading|stores?|shop|"
                     r"services?|solutions?|technologies|tech|industries|agency|agencies|associates|finance|capital|bank|"
                     r"foundation|trust|society|hospital|school|college|department|board|authority|payments?)\b", re.IGNORECASE)
_W = r"(?:[^\W\d_]|[\u0B80-\u0BFF])"  # a letter, or a Tamil vowel sign (not a "letter" for re)
PERSON = re.compile(rf"^(?:(?:mr|mrs|ms|shri|smt|dr)\.?\s+)?{_W}(?:{_W}|[.'-])*(?:\s+{_W}(?:{_W}|[.'-])*){{1,3}}$", re.IGNORECASE)
TAGS = re.compile(r"\(?\s*SYNTHETIC\s*\)?", re.IGNORECASE)


def is_person(name: str | None) -> bool | None:
    """True = reads like a person's name, False = like a business, None = cannot tell."""
    if not name:
        return None
    bare = TAGS.sub(" ", name).strip(" .-")
    if COMPANY.search(bare):
        return False
    return True if PERSON.match(bare) else None


def _pay(inputs) -> dict | None:
    p = inputs.get("payment")
    return p if isinstance(p, dict) and isinstance(p.get("modes"), list) and isinstance(p.get("findings"), list) else None


def _rule(fn):
    def run(inputs, params):
        from app.scoring import _unknown

        pay = _pay(inputs)
        if pay is None:
            return _unknown("The website's pages were not analysed for payments yet.",
                            "இணையதளத்தின் பக்கங்கள் கட்டணத்திற்காக இன்னும் ஆராயப்படவில்லை.")
        return fn(pay, inputs, params if isinstance(params, dict) else {})

    run.__name__, run.__doc__ = fn.__name__, fn.__doc__
    return run


def _out(result, en, ta, evidence=()):
    from app.scoring import Outcome

    return Outcome(result, en, ta, list(evidence)[:MAX_EVIDENCE])


def _f(pay, *modes):
    return [f for f in pay["findings"] if isinstance(f, dict) and f.get("mode") in modes]


def _ids(pay, *types):
    seen, out = set(), []
    for f in pay["findings"]:
        if isinstance(f, dict) and f.get("value_type") in types and f.get("value") and f["value"] not in seen:
            seen.add(f["value"])
            out.append(f)
    return out


def _ev(f) -> dict:
    """Evidence pointer: the value, where it was read, and the saved file."""
    return {k: f.get(k) for k in ("mode", "value", "beneficiary", "gateway_domain", "extractor", "confidence", "quote",
                                  "evidence_sha256") if f.get(k) not in (None, "")}


def _names(pay) -> list[dict]:
    """Findings that name who gets the money."""
    seen, out = set(), []
    for f in pay["findings"]:
        if isinstance(f, dict) and isinstance(f.get("beneficiary"), str) and f["beneficiary"].lower() not in seen:
            seen.add(f["beneficiary"].lower())
            out.append(f)
    return out


def _words(text) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]{3,}", str(text or "").lower()) if w not in GENERIC}


def _site_words(pay) -> set[str]:
    c = pay.get("claims") if isinstance(pay.get("claims"), dict) else {}
    return _words(c.get("title")) | _words(c.get("site_name")) | _words((pay.get("site") or "").replace(".", " "))


def _related(name: str, pay) -> bool:
    """Does this name or UPI ID share a word (4+ letters, also inside a joined word) with what the site calls itself?"""
    squashed = re.sub(r"[^a-z0-9஀-௿]", "", name.lower())
    site = re.sub(r"[^a-z0-9஀-௿]", "", str(pay.get("site") or "").rsplit(".", 1)[0].lower())
    return any(len(w) >= 4 and w in squashed for w in _site_words(pay)) or \
        any(len(w) >= 4 and w in site for w in _words(name))


def _phone_vpa(value: str) -> bool:
    return bool(re.match(r"^(?:91)?[6-9]\d{9}(?:-\d+)?@", value))


@_rule
def anonymous_transfer(pay, inputs, params):
    hit = _f(pay, "crypto", "gift_card")
    if hit:
        return _out(True, "Asks for crypto or gift cards: whoever receives the money cannot be seen.",
                    "கிரிப்டோ / பரிசு அட்டை கேட்கிறது: பணம் பெறுபவர் யார் என்று தெரியாது.", map(_ev, hit))
    return _out(False, "No crypto or gift-card payment was found on the page.",
                "பக்கத்தில் கிரிப்டோ அல்லது பரிசு அட்டைக் கட்டணம் இல்லை.")


@_rule
def personal_account(pay, inputs, params):
    ids = _ids(pay, "upi_vpa", "bank_account")
    if not ids:
        return _out(False, "No bank account or UPI ID is shown.", "வங்கிக் கணக்கு அல்லது UPI ID காட்டப்படவில்லை.")
    people = [f for f in _names(pay) if is_person(f["beneficiary"]) is True]
    phones = [f for f in ids if f["value_type"] == "upi_vpa" and _phone_vpa(f["value"])]
    if people:
        return _out(True, f"The account holder shown is a person: {people[0]['beneficiary']}.",
                    f"காட்டப்படும் கணக்கு உரிமையாளர் ஒரு தனிநபர்: {people[0]['beneficiary']}.", map(_ev, people))
    if phones:
        return _out(True, f"The UPI ID is a mobile number ({phones[0]['value']}), as personal accounts use.",
                    f"UPI ID ஒரு கைபேசி எண் ({phones[0]['value']}); தனிநபர் கணக்கு போன்றது.", map(_ev, phones))
    if any(is_person(f["beneficiary"]) is False for f in _names(pay)):
        return _out(False, "The account holder shown is a business name.", "காட்டப்படும் கணக்கு உரிமையாளர் ஒரு நிறுவனம்.")
    return _out(None, "The page does not show whose account it is.", "கணக்கு யாருடையது என்று பக்கம் காட்டவில்லை.")


@_rule
def third_party(pay, inputs, params):
    names = _names(pay)
    if not names:
        if not _ids(pay, "upi_vpa", "bank_account", "crypto_wallet"):
            return _out(False, "No account or payment ID is shown.", "கணக்கு அல்லது கட்டண அடையாளம் காட்டப்படவில்லை.")
        return _out(None, "The page does not show who receives the money.", "பணம் பெறுபவர் யார் என்று பக்கம் காட்டவில்லை.")
    other = [f for f in names if not _related(f["beneficiary"], pay)]
    if other:
        return _out(True, f"The money goes to {other[0]['beneficiary']}, a name the website does not use for itself.",
                    f"பணம் {other[0]['beneficiary']} க்குச் செல்கிறது; இணையதளம் தன்னை அப்படி அழைக்கவில்லை.", map(_ev, other))
    return _out(False, "The receiver's name matches the website's own name.", "பெறுநர் பெயர் இணையதளத்தின் பெயருடன் பொருந்துகிறது.")


@_rule
def upi_mismatch(pay, inputs, params):
    ids = _ids(pay, "upi_vpa")
    if not ids:
        return _out(False, "No UPI ID is shown.", "UPI ID காட்டப்படவில்லை.")
    if not _site_words(pay):
        return _out(None, "The website gives no name to compare with.", "ஒப்பிட இணையதளம் எந்தப் பெயரையும் தரவில்லை.")
    bad = [f for f in ids if not _related(f["value"].split("@")[0], pay)]
    if bad:
        return _out(True, f"UPI ID {bad[0]['value']} has nothing of the website's name.",
                    f"UPI ID {bad[0]['value']} இல் இணையதளத்தின் பெயர் இல்லை.", map(_ev, bad))
    return _out(False, "The UPI ID carries the website's name.", "UPI ID இணையதளத்தின் பெயரைக் கொண்டுள்ளது.")


@_rule
def several_payees(pay, inputs, params):
    ids = _ids(pay, "upi_vpa", "bank_account")
    if len(ids) >= 2:
        names = {f["beneficiary"].lower() for f in ids if f.get("beneficiary")}
        if len(names) == 1 and all(f.get("beneficiary") for f in ids):
            return _out(False, f"{len(ids)} payment IDs, all in one name.", f"{len(ids)} கட்டண அடையாளங்கள், ஒரே பெயரில்.")
        return _out(True, f"{len(ids)} different UPI IDs or accounts on one website.",
                    f"ஒரே இணையதளத்தில் {len(ids)} வெவ்வேறு UPI ID / கணக்குகள்.", map(_ev, ids))
    return _out(False, f"{len(ids)} UPI ID or account shown.", f"{len(ids)} UPI ID / கணக்கு காட்டப்படுகிறது.")


def _links(pay) -> list[dict]:
    return [x for x in pay.get("links") or [] if isinstance(x, dict)]


@_rule
def link_unknown_domain(pay, inputs, params):
    links, site = _links(pay), pay.get("site")
    if not links:
        return _out(False, "No payment link was found.", "கட்டண இணைப்பு இல்லை.")
    bad = [x for x in links if x.get("landed_registrable") and x["landed_registrable"] != site and not x.get("gateway")]
    if bad:
        return _out(True, f"The payment link goes to {bad[0]['landed_host']}, not this website and no known gateway.",
                    f"கட்டண இணைப்பு {bad[0]['landed_host']} க்குச் செல்கிறது; அது இந்தத் தளமோ அறியப்பட்ட நுழைவாயிலோ அல்ல.",
                    [{"link": x["url"], "landed_on": x["landed_host"], "known_as": x.get("landed_suspicious")} for x in bad])
    if any(not x.get("landed_registrable") and not x.get("gateway") for x in links):
        return _out(None, "A payment link was found but where it leads could not be checked.",
                    "கட்டண இணைப்பு உள்ளது; அது எங்கு செல்கிறது என்று சரிபார்க்க முடியவில்லை.", [{"link": x["url"]} for x in links])
    return _out(False, "Payment links stay on this website or go to a known gateway.",
                "கட்டண இணைப்புகள் இந்தத் தளத்தில் அல்லது அறியப்பட்ட நுழைவாயிலில் உள்ளன.")


def _gateways(pay) -> list[dict]:
    out = {f["gateway_domain"]: {"domain": f["gateway_domain"], "name": f.get("gateway_name"), "status": f.get("gateway_status"),
                                 "evidence": _ev(f)} for f in _f(pay, "gateway") if f.get("gateway_domain")}
    for x in _links(pay):
        for g in x.get("gateways") or []:
            if isinstance(g, list) and len(g) == 3 and g[0]:
                out.setdefault(g[0], {"domain": g[0], "name": g[1], "status": g[2], "evidence": {"link": x["url"]}})
    return [out[k] for k in sorted(out)]


@_rule
def gateway_unidentified(pay, inputs, params):
    g = _gateways(pay)
    if not g:
        return _out(False, "No payment gateway was found.", "கட்டண நுழைவாயில் இல்லை.")
    bad = [x for x in g if not x["name"]]
    if bad:
        return _out(True, f"{bad[0]['domain']} takes payments but is not a gateway THADAM knows.",
                    f"{bad[0]['domain']} கட்டணம் பெறுகிறது; THADAM அறிந்த நுழைவாயில் அல்ல.", [x["evidence"] for x in bad])
    return _out(False, f"The gateway is known: {', '.join(x['name'] for x in g)}.",
                f"நுழைவாயில் அறியப்பட்டது: {', '.join(x['name'] for x in g)}.")


def gateway_verdict(pay) -> str:
    """PS (h) "Illegal/Unauthorised Gateway Indicator": yes, no or requires_verification."""
    g = _gateways(pay)
    if any(x["status"] == "i4c_illegal_watchlist" for x in g):
        return "yes"
    return "requires_verification" if any(x["status"] != "rbi_authorised" for x in g) else "no"


@_rule
def gateway_illegal(pay, inputs, params):
    g, v = _gateways(pay), gateway_verdict(pay)
    if v == "yes":
        bad = [x for x in g if x["status"] == "i4c_illegal_watchlist"]
        return _out(True, f"{bad[0]['name']} ({bad[0]['domain']}) is on the list of illegal gateways.",
                    f"{bad[0]['name']} ({bad[0]['domain']}) சட்டவிரோத நுழைவாயில் பட்டியலில் உள்ளது.", [x["evidence"] for x in bad])
    if v == "requires_verification":
        names = ", ".join(x["name"] or x["domain"] for x in g if x["status"] != "rbi_authorised")
        return _out(None, f"Requires verification: no official list says whether {names} is authorised.",
                    f"சரிபார்ப்பு தேவை: {names} அனுமதி பெற்றதா என்று எந்த அதிகாரப்பூர்வ பட்டியலும் கூறவில்லை.", [x["evidence"] for x in g])
    if not g:
        return _out(False, "No payment gateway was found.", "கட்டண நுழைவாயில் இல்லை.")
    return _out(False, "Every gateway found is on the authorised list.", "காணப்பட்ட ஒவ்வொரு நுழைவாயிலும் அனுமதிப் பட்டியலில் உள்ளது.")


@_rule
def gateway_mismatch(pay, inputs, params):
    g = _gateways(pay)
    if not g:
        return _out(False, "No payment gateway was found.", "கட்டண நுழைவாயில் இல்லை.")
    named = pay.get("gateways_named")
    if not isinstance(named, list):
        return _out(None, "The gateway names on the page were not read.", "பக்கத்தில் உள்ள நுழைவாயில் பெயர்கள் படிக்கப்படவில்லை.")
    used = {x["name"] for x in g if x["name"]}
    wrong = [n for n in named if n not in used]
    if wrong and any(not x["name"] for x in g):
        dom = next(x["domain"] for x in g if not x["name"])
        return _out(True, f"The page says it uses {wrong[0]} but the payment goes to {dom}.",
                    f"பக்கம் {wrong[0]} என்கிறது; ஆனால் கட்டணம் {dom} க்குச் செல்கிறது.", [x["evidence"] for x in g if not x["name"]])
    if named:
        return _out(False, "The gateway named on the page is the one it uses.", "பக்கம் கூறும் நுழைவாயிலே பயன்படுத்தப்படுகிறது.")
    return _out(None, "The page does not say which gateway it uses.", "எந்த நுழைவாயில் என்று பக்கம் கூறவில்லை.")


@_rule
def payment_page_elsewhere(pay, inputs, params):
    away = [x for x in _links(pay) if x.get("landed_registrable") and x["landed_registrable"] != pay.get("site")]
    bad = [x for x in away if x.get("landed_suspicious")]
    if bad:
        return _out(True, f"The payment page is on {bad[0]['landed_host']}, which THADAM already marks: "
                          f"{', '.join(bad[0]['landed_suspicious'])}.",
                    f"கட்டணப் பக்கம் {bad[0]['landed_host']} இல் உள்ளது; THADAM குறித்தது: {', '.join(bad[0]['landed_suspicious'])}.",
                    [{"link": x["url"], "landed_on": x["landed_host"], "known_as": x["landed_suspicious"]} for x in bad])
    if any(not x.get("gateway") for x in away):
        return _out(None, "The payment page is on another domain; nothing is known about that domain yet.",
                    "கட்டணப் பக்கம் வேறு டொமைனில் உள்ளது; அதைப் பற்றி இன்னும் எதுவும் தெரியாது.",
                    [{"link": x["url"], "landed_on": x["landed_host"]} for x in away])
    if any(not x.get("landed_registrable") and not x.get("gateway") for x in _links(pay)):
        return _out(None, "Where the payment link leads could not be checked.", "கட்டண இணைப்பு எங்கு செல்கிறது என்று சரிபார்க்க முடியவில்லை.")
    return _out(False, "No payment page on another domain was found.", "வேறு டொமைனில் கட்டணப் பக்கம் இல்லை.")


@_rule
def crypto_only(pay, inputs, params):
    modes = set(pay["modes"]) - {"qr", "payment_link"}
    if modes and modes <= {"crypto", "gift_card"}:
        return _out(True, "Crypto or gift cards are the only ways to pay.", "கிரிப்டோ அல்லது பரிசு அட்டை மட்டுமே கட்டண வழி.",
                    map(_ev, _f(pay, "crypto", "gift_card")))
    if "crypto" in modes:
        return _out(False, "Crypto is offered together with other ways to pay.", "கிரிப்டோவுடன் வேறு கட்டண வழிகளும் உள்ளன.")
    return _out(False, "No crypto-only payment request.", "கிரிப்டோ மட்டுமே என்ற கோரிக்கை இல்லை.")


@_rule
def gift_cards(pay, inputs, params):
    hit = _f(pay, "gift_card")
    if hit:
        return _out(True, "Asks for payment by gift card or voucher.", "பரிசு அட்டை / வவுச்சர் மூலம் கட்டணம் கேட்கிறது.", map(_ev, hit))
    return _out(False, "No gift-card payment request.", "பரிசு அட்டைக் கோரிக்கை இல்லை.")


@_rule
def qr_no_name(pay, inputs, params):
    codes = [f for f in _f(pay, "qr", "upi_qr") if isinstance(f.get("qr_fields"), dict)]
    blind = [f for f in codes if not f.get("beneficiary")]
    if blind:
        return _out(True, "A payment QR code does not say who receives the money.",
                    "கட்டண QR குறியீடு பணம் பெறுபவர் யார் என்று கூறவில்லை.", map(_ev, blind))
    if codes:
        return _out(False, f"The QR code names the receiver: {codes[0]['beneficiary']}.",
                    f"QR குறியீடு பெறுநரைக் கூறுகிறது: {codes[0]['beneficiary']}.")
    if (pay.get("qr_like_images") or 0) > 0:
        return _out(None, "The page seems to show a QR code but it could not be read.", "QR குறியீடு உள்ளது போல் தெரிகிறது; படிக்க முடியவில்லை.")
    return _out(False, "No payment QR code was found.", "கட்டண QR குறியீடு இல்லை.")


@_rule
def method_does_not_fit(pay, inputs, params):
    c = pay.get("claims") if isinstance(pay.get("claims"), dict) else {}
    nature = [n for n in c.get("nature") or [] if isinstance(n, str)]
    if not nature:
        return _out(None, "What kind of business the website claims to be could not be told.", "இணையதளம் எந்த வகை வணிகம் என்று தெரியவில்லை.")
    modes = set(pay["modes"])
    odd = modes & {"crypto", "gift_card"}
    if set(nature) & {"government", "bank"}:
        if odd:
            return _out(True, f"Claims to be a {_nat(nature)} site but asks for crypto or gift cards.",
                        "அரசு / வங்கித் தளம் என்கிறது; ஆனால் கிரிப்டோ / பரிசு அட்டை கேட்கிறது.", map(_ev, _f(pay, *odd)))
        person = [f for f in _names(pay) if is_person(f["beneficiary"])] or \
            [f for f in _ids(pay, "upi_vpa") if not _related(f["value"].split("@")[0], pay)]
        if person:
            return _out(True, f"Claims to be a {_nat(nature)} site but takes money on a private UPI ID or account.",
                        "அரசு / வங்கித் தளம் என்கிறது; ஆனால் தனிப்பட்ட UPI ID / கணக்கில் பணம் பெறுகிறது.", map(_ev, person))
    elif "gift_card" in odd:
        return _out(True, "A business that asks to be paid in gift cards.", "பரிசு அட்டையில் கட்டணம் கேட்கும் வணிகம்.",
                    map(_ev, _f(pay, "gift_card")))
    return _out(False, "The ways to pay fit what the website says it is.", "கட்டண முறைகள் இணையதளம் கூறும் வணிகத்துடன் பொருந்துகின்றன.")


def _nat(nature) -> str:
    return "government" if "government" in nature else "bank"


@_rule
def identifiers_change(pay, inputs, params):
    from app.scoring import _int, _when

    days = _int(params.get("change_window_days"), 30)
    as_of = _when(inputs.get("as_of"))
    seen = [h for h in pay.get("history") or [] if isinstance(h, dict) and isinstance(h.get("identifiers"), list)
            and (at := _when(h.get("at"))) and as_of and as_of - timedelta(days=days) <= at <= as_of]
    if len(seen) < 2:
        return _out(None, f"Needs two analysed visits within {days} days to see a change; have {len(seen)}.",
                    f"மாற்றத்தைக் காண {days} நாளுக்குள் இரண்டு ஆய்வுகள் தேவை; உள்ளவை {len(seen)}.")
    sets = []
    for h in seen:
        if sorted(h["identifiers"]) not in sets:
            sets.append(sorted(h["identifiers"]))
    if len(sets) >= 2:
        return _out(True, f"The payment IDs changed {len(sets) - 1} time(s) in {len(seen)} visits within {days} days.",
                    f"{days} நாளில் {len(seen)} வருகைகளில் கட்டண அடையாளங்கள் {len(sets) - 1} முறை மாறின.",
                    [{"visit": h.get("capture_id"), "at": h.get("at"), "identifiers": h["identifiers"]} for h in seen])
    return _out(False, f"The payment IDs stayed the same in {len(seen)} visits.", f"{len(seen)} வருகைகளில் கட்டண அடையாளங்கள் மாறவில்லை.")


@_rule
def details_in_text(pay, inputs, params):
    shown = [f for f in _ids(pay, "upi_vpa", "bank_account", "crypto_wallet") if f.get("extractor") in ("text", "ocr", "qr")]
    if not shown:
        return _out(False, "No payment ID is written on the page.", "பக்கத்தில் கட்டண அடையாளம் எழுதப்படவில்லை.")
    if any(x["status"] == "rbi_authorised" for x in _gateways(pay)):
        return _out(False, "Payment IDs are shown next to a recognised gateway.", "அங்கீகரிக்கப்பட்ட நுழைவாயிலுடன் கட்டண அடையாளங்கள் உள்ளன.")
    pic = any(f.get("extractor") in ("ocr", "qr") for f in shown)
    return _out(True, "Payment details are written " + ("in a picture" if pic else "in the page text")
                + " instead of using a recognised payment service.",
                "அங்கீகரிக்கப்பட்ட கட்டணச் சேவைக்குப் பதிலாக " + ("படத்தில்" if pic else "பக்க உரையில்") + " கட்டண விவரங்கள் உள்ளன.",
                map(_ev, shown))


@_rule
def identifiers_reused(pay, inputs, params):
    from app.scoring import _int

    need = _int(params.get("min_complaints"), 2)
    used = [u for u in pay.get("used_elsewhere") or [] if isinstance(u, dict)]
    if not used:
        return _out(None, "No payment ID was found to compare.", "ஒப்பிடக் கட்டண அடையாளம் எதுவும் இல்லை.")
    hit = [u for u in used if u.get("other_websites") or (u.get("complaints") or 0) >= need]
    if hit:
        u = hit[0]
        return _out(True, f"{u['value']} is also in {u.get('complaints') or 0} complaint(s) and on "
                          f"{len(u.get('other_websites') or [])} other website(s).",
                    f"{u['value']}: {u.get('complaints') or 0} புகார்களிலும் {len(u.get('other_websites') or [])} பிற தளங்களிலும் உள்ளது.", hit)
    return _out(False, "The payment IDs were not seen anywhere else.", "கட்டண அடையாளங்கள் வேறு எங்கும் காணப்படவில்லை.")


DETECTORS = {f.__name__: f for f in (
    anonymous_transfer, personal_account, third_party, upi_mismatch, several_payees, link_unknown_domain,
    gateway_unidentified, gateway_illegal, gateway_mismatch, payment_page_elsewhere, crypto_only, gift_cards, qr_no_name,
    method_does_not_fit, identifiers_change, details_in_text, identifiers_reused)}

# rule code -> detector, for the shipped rule set v2 (app/data/rule_config_v2.json)
BUILT = dict(zip([f"P{n:02d}" for n in range(1, 17)] + ["I07"], DETECTORS))
