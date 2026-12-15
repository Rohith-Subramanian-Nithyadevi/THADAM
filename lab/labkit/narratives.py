"""Narrative templates for the SYNTHETIC NCRP generator.

Three languages, as NCRP narratives arrive in Tamil Nadu: English, Tamil (script) and Tanglish (Tamil in
Latin letters). Tamil wording is a DRAFT, to be checked by a native speaker. Placeholders:
{url} {upi} {amount} {suspect_mobile}; {self} is the optional sentence that repeats the complainant's own
mobile number (to test redaction), built from SELF with {mobile}.
"""

TEMPLATES = {
    "en": (
        "I saw an advertisement for {url} promising high returns. I paid Rs {amount} to UPI {upi} and the "
        "person on {suspect_mobile} stopped responding.{self}",
        "Received a call from {suspect_mobile} saying my KYC had expired. They sent the link {url} and I lost "
        "Rs {amount}.{self}",
        "Applied for an instant loan on {url}. Paid a processing fee of Rs {amount} to {upi}. No loan was given "
        "and now they are threatening me.{self}",
        "A part-time job group asked me to complete tasks on {url}. I deposited Rs {amount} to {upi} and could "
        "not withdraw anything.{self}",
    ),
    "ta": (
        "{url} என்ற இணையதளத்தில் அதிக லாபம் தருவதாக விளம்பரம் பார்த்தேன். UPI {upi} க்கு ரூ.{amount} செலுத்தினேன். "
        "பிறகு {suspect_mobile} எண்ணிலிருந்து பதில் இல்லை.{self}",
        "{suspect_mobile} என்ற எண்ணிலிருந்து அழைத்து என் KYC காலாவதி ஆனது என்று சொன்னார்கள். {url} இணைப்பை "
        "அனுப்பினார்கள். ரூ.{amount} இழந்தேன்.{self}",
        "{url} தளத்தில் கடனுக்கு விண்ணப்பித்தேன். செயலாக்கக் கட்டணமாக ரூ.{amount} {upi} க்கு அனுப்பினேன். கடன் "
        "வரவில்லை, இப்போது மிரட்டுகிறார்கள்.{self}",
    ),
    "tanglish": (
        "{url} la high return nu ad paathen. Naan {upi} ku Rs {amount} anuppunen, apram {suspect_mobile} number "
        "la reply varala.{self}",
        "{suspect_mobile} la irundhu call panni KYC expire aayiduchu nu sonnanga. {url} link anupunaanga, enaku "
        "Rs {amount} loss aayiduchu.{self}",
        "Part time job nu {url} la task kuduthaanga. Naan {upi} ku Rs {amount} deposit panna, withdraw panna "
        "mudiyala.{self}",
    ),
}

SELF = {
    "en": " Please contact me on my number {mobile}.",
    "ta": " என் கைபேசி எண் {mobile}.",
    "tanglish": " Enaku contact panna en number {mobile}.",
}
