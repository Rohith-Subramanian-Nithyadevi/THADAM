"""Rules on what a website says and asks for (F19): C01 to C08, C10, C11, X01, I06, and on known bad infrastructure: D04, I05.

Same contract as app/scoring.py: (inputs, params) -> Outcome, pure. `inputs["content"]` is what app/contentflow.facts gives:
the content analysis of the latest analysed visit, or None when no visit was analysed (= Unknown).

A rule says TRUE only with the words it read. FALSE means "looked, not found". A page with too little text, or mostly in a
language the word lists do not cover, stays Unknown. Tamil reasons are DRAFTS.
"""

from __future__ import annotations


def Outcome(*args):  # noqa: N802 (scoring.py imports this module, so its names are looked up when a rule runs)
    from app import scoring

    return scoring.Outcome(*args)


def _unknown(en: str, ta: str):
    from app import scoring

    return scoring._unknown(en, ta)


def _int(v, default: int) -> int:
    from app import scoring

    return scoring._int(v, default)


SENSITIVE = {"otp": "an OTP", "pin": "a PIN", "card": "card details", "aadhaar": "an Aadhaar number", "pan": "a PAN",
             "id_number": "an ID number", "bank_account": "a bank account number", "password": "a password"}
KNOWN_BAD = {"blacklisted", "previously_actioned", "confirmed_fraud"}


def _content(inputs) -> tuple:
    c = inputs.get("content")
    if not isinstance(c, dict) or not isinstance(c.get("signs"), dict):
        return None, _unknown("The website's pages were not analysed yet.", "இணையதளத்தின் பக்கங்கள் இன்னும் ஆராயப்படவில்லை.")
    return c, None


def _readable(c):
    """A text rule may say "not found" only when the page could be read."""
    if c.get("status") == "language_not_supported":
        return _unknown("Most of the page is in a language the word lists do not cover.",
                        "பக்கத்தின் பெரும்பகுதி சொற்பட்டியல் இல்லாத மொழியில் உள்ளது.")
    if c.get("status") == "too_little_text":
        return _unknown("The page has too little text to judge.", "மதிப்பிடப் பக்கத்தில் போதிய உரை இல்லை.")
    return None


def _sign(c, *names) -> list[dict]:
    return [{"sign": n, **h} for n in names for h in c["signs"].get(n) or [] if isinstance(h, dict)]


def _text_rule(names, yes_en, yes_ta, no_en, no_ta):
    def run(inputs, params):
        c, out = _content(inputs)
        if out:
            return out
        hits = _sign(c, *names)
        if hits:
            return Outcome(True, f'{yes_en}: "{hits[0]["quote"]}".', f'{yes_ta}: "{hits[0]["quote"]}".', hits)
        return _readable(c) or Outcome(False, no_en, no_ta)

    return run


def _day_year(inputs) -> int | None:
    from app.scoring import _when

    reg = inputs.get("registration")
    at = _when(f"{reg['created_on']}T00:00:00+00:00") if isinstance(reg, dict) and isinstance(reg.get("created_on"), str) else None
    return at.year if at else None


def misleading_claims(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    since, created = c.get("since"), _day_year(inputs)
    if isinstance(since, int) and created and created - since >= 2:
        return Outcome(True, f"The page says it exists since {since}, but the domain was registered in {created}.",
                       f"பக்கம் {since} முதல் உள்ளதாகக் கூறுகிறது; டொமைன் {created} இல் பதிவானது.",
                       [{"claimed_since": since, "domain_registered": created}])
    if not (c.get("identity") or {}).get("official_name"):
        hits = _sign(c, "misleading")
        if hits:
            return Outcome(True, f'Uses a claim typical of fraud pages: "{hits[0]["quote"]}".',
                           f'மோசடிப் பக்கங்களில் வழக்கமான கூற்று: "{hits[0]["quote"]}".', hits)
    return _readable(c) or Outcome(False, "No claim on the list of typical false claims was found.",
                                   "வழக்கமான பொய்க் கூற்றுகள் எதுவும் இல்லை.")


def fake_identity(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    who = c.get("identity") or {}
    if who.get("official_name"):
        return Outcome(False, f"{who.get('host')} is a name only official bodies can register.",
                       f"{who.get('host')} அதிகாரப்பூர்வ அமைப்புகள் மட்டுமே பதியக்கூடிய பெயர்.")
    known = [b for b in who.get("brands") or [] if isinstance(b, dict)]
    brands = [b for b in known if b.get("sector") in ("bank", "government", "insurance", "police")]
    if any(b.get("genuine_site") for b in known):   # also a genuine shop whose title names a bank offer
        return Outcome(False, "This is one of the known genuine sites of the name it uses.",
                       "அது பயன்படுத்தும் பெயரின் அறியப்பட்ட உண்மையான தளங்களில் இதுவும் ஒன்று.")
    if brands:
        return Outcome(True, f"Presents itself as {brands[0]['name']}, but {who.get('host')} is not one of its known sites.",
                       f"தன்னை {brands[0]['name']} என்று காட்டுகிறது; ஆனால் {who.get('host')} அதன் அறியப்பட்ட தளம் அல்ல.", brands)
    hits = _sign(c, "government", "bank")
    if hits:
        kind_en, kind_ta = ("a government service", "அரசு சேவை") if hits[0]["sign"] == "government" else ("a bank", "வங்கி")
        return Outcome(True, f"The title presents it as {kind_en}, but {who.get('host')} is not an official name: \"{hits[0]['quote']}\".",
                       f"தலைப்பு இதை {kind_ta} என்கிறது; {who.get('host')} அதிகாரப்பூர்வ பெயர் அல்ல: \"{hits[0]['quote']}\".", hits)
    return _readable(c) or Outcome(False, "The title does not claim to be a government service, a bank or a known institution.",
                                   "தலைப்பு அரசு சேவை, வங்கி அல்லது அறியப்பட்ட நிறுவனம் என்று கூறவில்லை.")


def urgent_payment(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    hits = _sign(c, "urgent")
    if not hits:
        return _readable(c) or Outcome(False, "No hurry words were found.", "அவசரப்படுத்தும் சொற்கள் இல்லை.")
    pay = inputs.get("payment")
    if not isinstance(pay, dict) or not isinstance(pay.get("modes"), list):
        return _unknown("The page hurries the visitor, but it was not analysed for payments yet.",
                        "பக்கம் அவசரப்படுத்துகிறது; ஆனால் கட்டணத்திற்காக இன்னும் ஆராயப்படவில்லை.")
    if pay["modes"]:
        return Outcome(True, f'Asks for money and hurries the visitor: "{hits[0]["quote"]}".',
                       f'பணம் கேட்டு அவசரப்படுத்துகிறது: "{hits[0]["quote"]}".', hits)
    return Outcome(False, "The page hurries the visitor but asks for no payment.", "பக்கம் அவசரப்படுத்துகிறது; ஆனால் கட்டணம் கேட்கவில்லை.")


def asks_sensitive(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    kinds = sorted({f["kind"] for f in c.get("fields") or [] if isinstance(f, dict) and f.get("kind") in SENSITIVE
                    and f["kind"] != "password"})  # a plain password box is looked at by "fake login"
    if kinds:
        return Outcome(True, f"A form asks for {', '.join(SENSITIVE[k] for k in kinds)}.",
                       f"ஒரு படிவம் முக்கியத் தகவல் கேட்கிறது: {', '.join(kinds)}.", [{"form_asks_for": k} for k in kinds])
    hits = _sign(c, "asks_sensitive")
    if hits:
        return Outcome(True, f'The text asks for private details: "{hits[0]["quote"]}".',
                       f'உரை தனிப்பட்ட விவரம் கேட்கிறது: "{hits[0]["quote"]}".', hits)
    return _readable(c) or Outcome(False, "No form or text asks for an OTP, PIN, card, account or ID number.",
                                   "OTP, PIN, அட்டை, கணக்கு அல்லது அடையாள எண் கேட்கப்படவில்லை.")


def fake_support(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    remote, support = _sign(c, "remote_app"), _sign(c, "support")
    if remote:
        return Outcome(True, f'Asks the visitor to use a remote-control app: "{remote[0]["quote"]}".',
                       f'தொலை-கட்டுப்பாட்டு செயலியைப் பயன்படுத்தச் சொல்கிறது: "{remote[0]["quote"]}".', remote)
    mobiles = (c.get("contacts") or {}).get("mobiles") or []
    who = c.get("identity") or {}
    genuine = who.get("official_name") or any(b.get("genuine_site") for b in who.get("brands") or [])
    if support and mobiles and not genuine:
        return Outcome(True, f"Calls itself customer support but gives an ordinary mobile number ({mobiles[0]}).",
                       f"வாடிக்கையாளர் சேவை என்கிறது; ஆனால் சாதாரண கைபேசி எண் ({mobiles[0]}) தருகிறது.",
                       support + [{"mobile": m} for m in mobiles[:5]])
    if support:
        return _unknown("Calls itself customer support; whose support it is could not be checked.",
                        "வாடிக்கையாளர் சேவை என்கிறது; யாருடையது என்று சரிபார்க்க முடியவில்லை.")
    return _readable(c) or Outcome(False, "It does not present itself as customer support.", "வாடிக்கையாளர் சேவை என்று கூறவில்லை.")


def fake_login(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    secret = {"password", "otp", "pin", "card"}
    forms = [f for f in c.get("forms") or [] if isinstance(f, dict) and secret & set(f.get("kinds") or [])]
    if not forms:
        return Outcome(False, "No form asks for a password, OTP, PIN or card.", "கடவுச்சொல், OTP, PIN அல்லது அட்டை கேட்கும் படிவம் இல்லை.")
    away = [f for f in forms if f.get("offsite")]
    if away:
        return Outcome(True, f"A form that asks for {', '.join(away[0]['kinds'])} sends it to another site: {away[0]['target']}.",
                       f"{', '.join(away[0]['kinds'])} கேட்கும் படிவம் வேறு தளத்திற்கு அனுப்புகிறது: {away[0]['target']}.", away)
    if fake_identity(inputs, params).result is True:
        return Outcome(True, f"Asks for {', '.join(forms[0]['kinds'])} while presenting itself as an institution it is not shown to be.",
                       f"தான் அல்லாத நிறுவனமாகக் காட்டிக்கொண்டு {', '.join(forms[0]['kinds'])} கேட்கிறது.", forms)
    return _unknown("There is a sign-in or code form; nothing on the page shows whether it is genuine.",
                    "உள்நுழைவு / குறியீட்டுப் படிவம் உள்ளது; உண்மையானதா என்று பக்கம் காட்டவில்லை.")


def brand_mismatch(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    brands = [b for b in (c.get("identity") or {}).get("brands") or [] if isinstance(b, dict)]
    host = (c.get("identity") or {}).get("host")
    wrong = [b for b in brands if not b.get("genuine_site")]
    if wrong and len(wrong) == len(brands):
        return Outcome(True, f"Uses the name {wrong[0]['name']} on {host}, which is not one of its known sites.",
                       f"{host} இல் {wrong[0]['name']} பெயரைப் பயன்படுத்துகிறது; அது அறியப்பட்ட தளம் அல்ல.", wrong)
    if brands:
        return Outcome(False, f"The name used on the page belongs to this site ({host}).", f"பக்கத்தில் உள்ள பெயர் இந்தத் தளத்துடையது ({host}).")
    return _unknown("No name from the brand list is used on the page (the list is a PLACEHOLDER).",
                    "பிராண்டு பட்டியலில் உள்ள எந்தப் பெயரும் பக்கத்தில் இல்லை (பட்டியல் தற்காலிகமானது).")


def new_and_risky(inputs, params):
    from app.scoring import recent_registration

    c, out = _content(inputs)
    if out:
        return out
    new = recent_registration(inputs, params)
    if new.result is None:
        return _unknown(f"The age of the website is not known. {new.reason_en}", f"இணையதளத்தின் வயது தெரியவில்லை. {new.reason_ta}")
    if new.result is False:
        return Outcome(False, f"The website is not new. {new.reason_en}", f"இணையதளம் புதியதல்ல. {new.reason_ta}")
    risky = [name for name, fn in (("a fake identity", fake_identity), ("unrealistic offers", CHECKS["unrealistic_offers"]),
                                   ("sensitive information requests", asks_sensitive), ("fake support", fake_support),
                                   ("hurried payment demands", urgent_payment)) if fn(inputs, params).result is True]
    if c.get("app_files"):
        risky.append("an app file to install")
    if risky:
        return Outcome(True, f"A new website with {', '.join(risky)}. {new.reason_en}",
                       f"அதிக ஆபத்துள்ள உள்ளடக்கம் கொண்ட புதிய இணையதளம். {new.reason_ta}", [{"found": r} for r in risky])
    return _readable(c) or Outcome(False, "A new website, but no high-risk content was found.", "புதிய இணையதளம்; அதிக ஆபத்துள்ள உள்ளடக்கம் இல்லை.")


def _similar(c, params, key: str, default: int, known: set[str]) -> tuple[list, int]:
    need = _int(params.get(key), default)
    return [s for s in c.get("similar") or [] if isinstance(s, dict) and isinstance(s.get("percent"), int)
            and s["percent"] >= need and known & set(s.get("why") or [])], need


def content_matches(inputs, params):
    c, out = _content(inputs)
    if out:
        return out
    if c.get("similar") is None:
        return _readable(c) or _unknown("The page text could not be compared.", "பக்க உரையை ஒப்பிட முடியவில்லை.")
    hit, need = _similar(c, params, "same_content_pct", 80, {"confirmed_fraud", "blacklisted", "previously_actioned", "previously_reported"})
    if hit:
        return Outcome(True, f"{hit[0]['percent']}% of the text is the same as {hit[0]['website']}, reported before.",
                       f"உரையில் {hit[0]['percent']}% முன்பு புகாரளிக்கப்பட்ட {hit[0]['website']} உடன் ஒன்றே.", hit)
    return Outcome(False, f"No reported website with the same text ({need}% or more) is known.",
                   f"ஒரே உரை ({need}% அல்லது மேல்) கொண்ட புகாரளிக்கப்பட்ட தளம் இல்லை.")


def similar_to_fraud(inputs, params):
    c, out = _content(inputs)
    looks = [m for m in inputs.get("lookalikes") or [] if isinstance(m, dict) and m.get("known_bad")]
    if looks:
        return Outcome(True, f"The name looks like {looks[0]['matched_domain']}, a known fraudulent website.",
                       f"பெயர் அறியப்பட்ட மோசடித் தளமான {looks[0]['matched_domain']} போல் உள்ளது.", looks)
    if out:
        return out
    if c.get("similar") is None:
        return _readable(c) or _unknown("The page text could not be compared.", "பக்க உரையை ஒப்பிட முடியவில்லை.")
    hit, need = _similar(c, params, "similar_content_pct", 50, {"confirmed_fraud", "blacklisted", "previously_actioned"})
    if hit:
        return Outcome(True, f"{hit[0]['percent']}% of the text is the same as {hit[0]['website']}, a known fraudulent website.",
                       f"உரையில் {hit[0]['percent']}% அறியப்பட்ட மோசடித் தளமான {hit[0]['website']} உடன் ஒன்றே.", hit)
    return Outcome(False, "Neither the name nor the text is like a website known to be fraudulent.",
                   "பெயரோ உரையோ அறியப்பட்ட மோசடித் தளம் போல் இல்லை.")


def bad_hosting(inputs, params):
    """D04: the address itself is known malicious = several different blacklisted or blocked websites use it."""
    near, need = inputs.get("neighbours"), _int(params.get("min_malicious_on_address"), 2)
    if not isinstance(near, list):
        return _unknown("The website's address is not known yet.", "இணையதளத்தின் முகவரி இன்னும் தெரியவில்லை.")
    if inputs.get("cdn") == "yes":
        return _unknown("The website is behind a CDN: the shared address says nothing about the website.",
                        "இணையதளம் CDN பின்னால் உள்ளது: பகிரப்பட்ட முகவரி எதையும் காட்டாது.")
    bad = [n for n in near if isinstance(n, dict) and KNOWN_BAD & set(n.get("statuses") or [])]
    if len(bad) >= need:
        return Outcome(True, f"{len(bad)} other blacklisted or blocked websites use the same address.",
                       f"அதே முகவரியை {len(bad)} பிற தடைப்பட்டியல் / முடக்கப்பட்ட தளங்கள் பயன்படுத்துகின்றன.", bad[:20])
    return Outcome(False, f"The address is not known as malicious ({len(bad)} known bad websites on it, {need} needed).",
                   f"முகவரி தீங்கானதாக அறியப்படவில்லை (அதில் {len(bad)} மோசமான தளங்கள்; தேவை {need}).")


def leads_to_bad(inputs, params):
    """I05: the website sends its visitors to a known bad website: a redirect, a form target or a payment link."""
    leads = inputs.get("leads_to")
    if not isinstance(leads, list):
        return _unknown("Where the website sends its visitors is not known yet.", "இணையதளம் எங்கு அனுப்புகிறது என்று இன்னும் தெரியவில்லை.")
    bad = [x for x in leads if isinstance(x, dict) and KNOWN_BAD & set(x.get("statuses") or [])]
    if bad:
        return Outcome(True, f"Sends visitors to {bad[0]['domain']} ({bad[0]['how']}), which is blacklisted or was blocked.",
                       f"பார்வையாளர்களை {bad[0]['domain']} க்கு அனுப்புகிறது; அது தடைப்பட்டியலில் உள்ளது / முடக்கப்பட்டது.", bad)
    return Outcome(False, "No redirect, form or payment link leads to a known bad website.",
                   "திசைதிருப்பல், படிவம், கட்டண இணைப்பு எதுவும் அறியப்பட்ட மோசமான தளத்திற்குச் செல்லவில்லை.")


CHECKS = {
    "misleading_claims": misleading_claims, "fake_identity": fake_identity,
    "unrealistic_offers": _text_rule(("unrealistic",), "Makes an unrealistic offer", "நம்பமுடியாத சலுகை",
                                     "No unrealistic offer or return was found.", "நம்பமுடியாத சலுகை / வருமானம் இல்லை."),
    "urgent_payment": urgent_payment, "asks_sensitive": asks_sensitive, "fake_support": fake_support,
    "fake_login": fake_login, "brand_mismatch": brand_mismatch, "new_and_risky": new_and_risky,
    "content_matches": content_matches, "similar_to_fraud": similar_to_fraud, "bad_hosting": bad_hosting,
    "leads_to_bad": leads_to_bad,
    "ai_orders": _text_rule(("ai_orders",), "The page gives orders to an AI", "பக்கம் AI க்குக் கட்டளையிடுகிறது",
                            "No text that gives orders to an AI was found.", "AI க்குக் கட்டளையிடும் உரை இல்லை."),
}
BUILT = {"C01": "misleading_claims", "C02": "fake_identity", "C03": "unrealistic_offers", "C04": "urgent_payment",
         "C05": "asks_sensitive", "C06": "fake_support", "C07": "fake_login", "C08": "brand_mismatch",
         "C10": "new_and_risky", "C11": "content_matches", "X01": "ai_orders", "I06": "similar_to_fraud",
         "D04": "bad_hosting", "I05": "leads_to_bad"}
