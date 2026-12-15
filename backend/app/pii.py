"""Complainant personal data at intake (F05; DECISIONS C5, DATABASE_DESIGN §13).

- Complainant name, mobile and e-mail become keyed HMAC-SHA256 values (so repeat complainants can be linked
  without storing who they are) plus, for the mobile only, a mask like ******4321.
- The narrative has *that complainant's own* name, mobile and e-mail replaced by tokens, then is encrypted.
  It can still contain other people's personal data; nothing here claims full anonymisation.
Keys are derived from THADAM_APP_KEY with HKDF, one per purpose, so the TOTP key, the HMAC key and the
narrative key are all different. The narrative (complaint-text) key also travels on its own as THADAM_TEXT_KEY
(F06): the worker gets only that one, so it can read and write complaint text but cannot make fingerprints.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import unicodedata
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import Settings

TOKENS = {"name": "[COMPLAINANT_NAME]", "mobile": "[COMPLAINANT_MOBILE]", "email": "[COMPLAINANT_EMAIL]",
          # the victim's own payment details from the portal payment and crypto rows (owner, 14 Dec 2026)
          "account": "[COMPLAINANT_ACCOUNT]", "upi": "[COMPLAINANT_UPI]", "wallet": "[COMPLAINANT_WALLET]"}


@lru_cache(maxsize=8)
def _derive(app_key: str, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=purpose).derive(app_key.encode("utf-8"))


def _key(settings: Settings, purpose: bytes) -> bytes:
    if settings.thadam_app_key is None:
        raise RuntimeError("THADAM_APP_KEY is not set: run scripts/init-env.ps1, then restart THADAM.")
    return _derive(settings.thadam_app_key.get_secret_value(), purpose)


# ------------------------------------------------------------------ normalising and hashing

def mobile_digits(value: str) -> str:
    """Last 10 digits of an Indian mobile number, whatever the formatting (+91, 0, spaces, dashes)."""
    digits = re.sub(r"\D", "", value or "")
    return digits[-10:] if len(digits) >= 10 else digits


def normalise(kind: str, value: str) -> str:
    value = (value or "").strip()
    if kind == "mobile":
        return mobile_digits(value)
    if kind == "email":
        return value.casefold()
    if kind == "name":
        return " ".join(value.casefold().split())
    if kind == "account":
        return re.sub(r"[\s-]", "", value).upper()
    if kind == "upi":
        return value.casefold()
    if kind == "wallet":
        return value.lower() if value.lower().startswith(("0x", "bc1")) else value
    raise ValueError(kind)


def hmac_value(settings: Settings, kind: str, value: str) -> bytes | None:
    norm = normalise(kind, value)
    if not norm:
        return None
    return hmac.new(_key(settings, b"thadam pii-hmac v1"), f"{kind}:{norm}".encode("utf-8"), hashlib.sha256).digest()


def row_hmac(settings: Settings, canonical_json: str) -> bytes:
    return hmac.new(_key(settings, b"thadam pii-hmac v1"), b"row:" + canonical_json.encode("utf-8"),
                    hashlib.sha256).digest()


def last4(kind: str, value: str) -> str | None:
    """The last four letters or digits of an account or wallet, for display next to its hash."""
    alnum = re.sub(r"[^0-9A-Za-z]", "", normalise(kind, value))
    return alnum[-4:] or None


def mask_mobile(value: str) -> str | None:
    digits = mobile_digits(value)
    return f"******{digits[-4:]}" if len(digits) >= 4 else None


# ------------------------------------------------------------------ narrative

def _mobile_pattern(digits: str) -> re.Pattern | None:
    if len(digits) != 10:
        return None
    sep = r"[\s\-.()]*"
    body = sep.join(re.escape(d) for d in digits)
    # Optional +91 / 91 / 0 in front; no digit directly before or after.
    return re.compile(rf"(?<!\d)(?:(?:\+?91|0){sep})?{body}(?!\d)")


def _own_pattern(kind: str, value: str) -> re.Pattern | None:
    norm = normalise(kind, value)
    if kind == "account":
        if not re.fullmatch(r"[0-9A-Z]{6,34}", norm):
            return None
        body = r"[\s-]*".join(re.escape(ch) for ch in norm)
        return re.compile(rf"(?<![0-9A-Za-z]){body}(?![0-9A-Za-z])", re.IGNORECASE)
    if len(norm) < 3:
        return None
    return re.compile(rf"(?<![\w.\-]){re.escape(norm)}(?![\w\-]|\.\w)", re.IGNORECASE)


def redact(text: str, *, name: str, mobile: str, email: str, accounts=(), upis=(), wallets=()
           ) -> tuple[str, dict[str, int]]:
    """Replace this complainant's own e-mail, mobile, full name and (from the portal payment and crypto rows) own
    accounts, UPI IDs and sender wallets. Returns (text, counts by token)."""
    counts: dict[str, int] = {}
    for kind, values in (("upi", upis), ("wallet", wallets), ("account", accounts)):
        for value in values:
            pattern = _own_pattern(kind, value or "")
            if pattern:
                text, n = pattern.subn(TOKENS[kind], text)
                if n:
                    key = "COMPLAINANT_" + kind.upper()
                    counts[key] = counts.get(key, 0) + n
    email = (email or "").strip()
    if email:
        text, n = re.subn(re.escape(email), TOKENS["email"], text, flags=re.IGNORECASE)
        if n:
            counts["COMPLAINANT_EMAIL"] = n
    pattern = _mobile_pattern(mobile_digits(mobile))
    if pattern:
        text, n = pattern.subn(TOKENS["mobile"], text)
        if n:
            counts["COMPLAINANT_MOBILE"] = n
    parts = (name or "").split()
    if parts:
        # Full name only, any spacing and case. A single first name is not replaced: it could be the
        # suspect's or a relative's name too (limit, stated in DECISIONS C20).
        name_re = re.compile(r"(?<!\w)" + r"\s+".join(re.escape(p) for p in parts) + r"(?!\w)", re.IGNORECASE)
        text, n = name_re.subn(TOKENS["name"], text)
        if n:
            counts["COMPLAINANT_NAME"] = n
    return text, counts


TEXT_KEY_PURPOSE = b"thadam narrative v1"


def _derived_text_key(settings: Settings) -> str:
    return base64.urlsafe_b64encode(_key(settings, TEXT_KEY_PURPOSE)).decode("ascii")


def new_text_key() -> str:
    """A random key in the same format (for tests: a key that does not match the app key)."""
    return Fernet.generate_key().decode("ascii")


def check_text_key(settings: Settings) -> None:
    """The api holds both keys: THADAM_TEXT_KEY must be the one derived from THADAM_APP_KEY, or text written
    by the api and the worker would not be readable by the other. Raises RuntimeError on a mismatch."""
    if settings.thadam_app_key is None or settings.thadam_text_key is None:
        return
    if not hmac.compare_digest(settings.thadam_text_key.get_secret_value(), _derived_text_key(settings)):
        raise RuntimeError("THADAM_TEXT_KEY does not belong to THADAM_APP_KEY: delete the THADAM_TEXT_KEY line "
                           "from .env, run scripts/init-env.ps1 again, then restart THADAM.")


def _fernet(settings: Settings) -> Fernet:
    if settings.thadam_text_key is not None:
        return Fernet(settings.thadam_text_key.get_secret_value().encode("ascii"))
    return Fernet(_derived_text_key(settings).encode("ascii"))


def encrypt_narrative(settings: Settings, text: str) -> bytes:
    return _fernet(settings).encrypt(text.encode("utf-8"))


def decrypt_narrative(settings: Settings, token: bytes) -> str:
    return _fernet(settings).decrypt(bytes(token)).decode("utf-8")


# ------------------------------------------------------------------ language guess

TANGLISH = re.compile(r"\b(naan|enaku|enakku|panna|pannen|sonnanga|anuppunen|anupunaanga|varala|irundhu|"
                      r"aayiduchu|kuduthaanga|mudiyala|paathen|apram|nu)\b", re.IGNORECASE)


def guess_lang(text: str) -> str:
    """en, ta, tanglish, mixed or unknown, from the script used (no model). THADAM supports English, Tamil and
    Tanglish only (owner decision, 14 Dec 2026); text in any other script is 'unknown'."""
    # E-mails and UPI IDs (x@y), URLs, dotted names (site.test) and our tokens are not language.
    text = re.sub(r"\S+@\S+|\S*://\S*|[\w-]+(?:\.[\w-]+)+|\[[A-Z_]+\]", " ", text)
    tamil = len(re.findall("[஀-௿]", text))
    other = sum(1 for ch in text if ch.isalpha() and not ch.isascii() and not "஀" <= ch <= "௿"
                and not unicodedata.name(ch, "").startswith("LATIN"))
    latin_words = re.findall(r"[A-Za-z]{2,}", text)
    if other > tamil:
        return "unknown"
    if not tamil and not latin_words:
        return "unknown"
    if tamil:
        # Latin words that are only identifiers (UPI, KYC, Rs) do not make a text mixed.
        prose = [w for w in latin_words if not w.isupper() and w.lower() not in {"rs", "upi", "kyc"}]
        if prose:
            return "mixed"
        return "ta"
    if len(TANGLISH.findall(text)) >= 2:
        return "tanglish"
    return "en"
