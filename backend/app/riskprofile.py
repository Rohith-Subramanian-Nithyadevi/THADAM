"""Website Risk Profile (F19, PS (i)): the 37 red-flag parameters of the PS, in four families, exact words and order.

Each parameter is answered by one or more rules of the score (F11). Built on read from the latest score; no new numbers.
  found        at least one of its rules is TRUE
  not_found    every one of its rules that applies was checked and is FALSE
  unknown      at least one could not be checked, and none is TRUE
  not_applicable  none of its rules applies (no way to pay on the page)
"""

from __future__ import annotations

import psycopg

from app import score

PROFILE = (  # family code, exact PS heading, Tamil (DRAFT), ((exact PS words, Tamil (DRAFT), rules), ...)
    ("domain_infrastructure", "Domain & Infrastructure Red Flags", "டொமைன் மற்றும் உள்கட்டமைப்பு எச்சரிக்கைகள்", (
        ("Domain recently registered", "டொமைன் அண்மையில் பதிவானது", ("D01",)),
        ("Domain registration information unavailable/privacy protected", "பதிவு விவரம் இல்லை / மறைக்கப்பட்டுள்ளது", ("D02",)),
        ("Suspicious or frequently changing infrastructure", "சந்தேகமான / அடிக்கடி மாறும் உள்கட்டமைப்பு", ("D03",)),
        ("Hosting/IP associated with known malicious infrastructure", "ஹோஸ்டிங்/IP அறியப்பட்ட தீங்கான உள்கட்டமைப்புடன் தொடர்பு", ("D04",)),
        ("Multiple suspicious domains on common infrastructure", "பொது உள்கட்டமைப்பில் பல சந்தேக டொமைன்கள்", ("D05",)),
        ("Look-alike/typosquatting characteristics", "ஒத்த தோற்றப் பெயர்", ("D06",)),
        ("Blacklist/threat-intelligence match", "தடைப்பட்டியல் பொருத்தம்", ("D07",)),
        ("Suspicious SSL/certificate characteristics", "சந்தேகமான SSL/சான்றிதழ்", ("D08",)),
        ("Frequent DNS/IP changes", "அடிக்கடி DNS/IP மாற்றம்", ("D09",)),
    )),
    ("website_content", "Website Content Red Flags", "இணையதள உள்ளடக்க எச்சரிக்கைகள்", (
        ("False or misleading claims", "பொய்யான / தவறாக வழிநடத்தும் கூற்றுகள்", ("C01",)),
        ("Fake government/financial/institutional identity", "போலி அரசு/நிதி/நிறுவன அடையாளம்", ("C02",)),
        ("Unrealistic offers or returns", "நம்பமுடியாத சலுகை / வருமானம்", ("C03",)),
        ("Urgent payment demands", "அவசரக் கட்டணக் கோரிக்கை", ("C04",)),
        ("Requests for sensitive information", "முக்கியத் தகவல் கோரிக்கை", ("C05",)),
        ("Fake customer-support/contact information", "போலி வாடிக்கையாளர் சேவை / தொடர்பு", ("C06",)),
        ("Fake login or credential collection pages", "போலி உள்நுழைவுப் பக்கம்", ("C07",)),
        ("Inconsistent branding/domain identity", "பிராண்டும் டொமைனும் பொருந்தவில்லை", ("C08",)),
        ("Suspicious redirects", "சந்தேகமான திசைதிருப்பல்", ("C09",)),
        ("Newly created website with high-risk content", "அதிக ஆபத்து உள்ளடக்கம் கொண்ட புதிய தளம்", ("C10",)),
        ("Content matching previously reported fraudulent websites", "முன்பு புகாரளிக்கப்பட்ட மோசடித் தளத்தின் உள்ளடக்கம்", ("C11",)),
    )),
    ("payment", "Payment Red Flags", "கட்டண எச்சரிக்கைகள்", (
        ("Anonymous fund transfer", "அநாமதேயப் பணப் பரிமாற்றம்", ("P01",)),
        ("Personal account/UPI used for commercial claims", "வணிகத்திற்குத் தனிநபர் கணக்கு/UPI", ("P02",)),
        ("Unrelated beneficiary", "தொடர்பில்லாத பெறுநர்", ("P03", "P04")),
        ("Suspicious payment gateway", "சந்தேகமான கட்டண நுழைவாயில்", ("P07",)),
        ("Illegal/unauthorised gateway integration", "சட்டவிரோத/அனுமதியற்ற நுழைவாயில்", ("P08",)),
        ("Payment-domain mismatch", "கட்டணமும் டொமைனும் பொருந்தவில்லை", ("P09", "P10")),
        ("Cryptocurrency-only payment", "கிரிப்டோ மட்டுமே கட்டணம்", ("P11",)),
        ("Gift-card payment request", "பரிசு அட்டைக் கட்டணக் கோரிக்கை", ("P12",)),
        ("Suspicious QR/payment link", "சந்தேகமான QR/கட்டண இணைப்பு", ("P06", "P13")),
        ("Multiple unexplained payment identifiers", "விளக்கமில்லாத பல கட்டண அடையாளங்கள்", ("P05", "P15")),
    )),
    ("intelligence_correlation", "Intelligence Correlation Red Flags", "தகவல் தொடர்பு எச்சரிக்கைகள்", (
        ("Previous NCRP complaints", "முந்தைய NCRP புகார்கள்", ("I01",)),
        ("Previous internal reports", "முந்தைய உள் அறிக்கைகள்", ("I02",)),
        ("Previous blocking/takedown action", "முந்தைய முடக்கம் / நீக்கம்", ("I03",)),
        ("Association with blacklisted domains", "தடைப்பட்டியல் டொமைன்களுடன் தொடர்பு", ("I04",)),
        ("Association with known malicious infrastructure", "அறியப்பட்ட தீங்கான உள்கட்டமைப்புடன் தொடர்பு", ("I05",)),
        ("Similarity to known fraudulent websites", "அறியப்பட்ட மோசடித் தளங்களுடன் ஒற்றுமை", ("I06",)),
        ("Repeated use of the same payment identifiers", "அதே கட்டண அடையாளங்கள் மீண்டும் பயன்பாடு", ("I07",)),
    )),
)


def state_of(flags: list[dict]) -> str:
    live = [f for f in flags if f["applicable"]]
    if not flags or (live and any(f["result"] is None for f in live) and not any(f["result"] is True for f in live)):
        return "unknown"
    if not live:
        return "not_applicable"
    return "found" if any(f["result"] is True for f in live) else "not_found"


def build(flags: list[dict]) -> list[dict]:
    """The four families from the score's rule outcomes. A rule the active rule set does not have counts as unknown."""
    by = {f["rule_code"]: f for f in flags}
    out = []
    for code, name, name_ta, params in PROFILE:
        rows = []
        for en, ta, rules in params:
            mine = [by[r] for r in rules if r in by]
            state = state_of(mine)
            tell = [f for f in mine if f["result"] is True] if state == "found" else mine
            rows.append({"name": en, "name_ta": ta, "rules": list(rules), "state": state,
                         "reasons": [{"rule_code": f["rule_code"], "en": f["reason_en"], "ta": f["reason_ta"]} for f in tell]
                         or [{"rule_code": rules[0], "en": "No rule of the active rule set checks this.",
                              "ta": "செயலில் உள்ள விதித் தொகுப்பில் இதற்கான விதி இல்லை."}]})
        out.append({"family": code, "name": name, "name_ta": name_ta, "parameters": rows,
                    "found": sum(r["state"] == "found" for r in rows)})
    return out


def view(conn: psycopg.Connection, ind_id: int) -> dict:
    run = score.latest(conn, ind_id)
    families = build(run["flags"] if run else [])
    states = [p["state"] for f in families for p in f["parameters"]]
    return {"scored": run is not None, "run_id": run["run_id"] if run else None,
            "computed_at": run["computed_at"] if run else None, "families": families,
            "counts": {s: states.count(s) for s in ("found", "not_found", "unknown", "not_applicable")}}
