"""Indicator extraction, tier 1: rules (F06; FEATURES F06, DECISIONS C21).

Finds the PS (b) indicator kinds in complaint text and in the suspect fields: links and domains, IPs,
e-mails, phones, WhatsApp, Instagram/Facebook/Telegram, UPI IDs and upi:// links, payment links, IFSC,
bank accounts near an account word, crypto wallets (checksums verified). Text written to dodge detection
(`hxxp`, `[.]`, `(dot)`, ` dot `, `[at]`, Indian-script digits, spaces inside numbers, punctuation stuck to
the end) is handled. How values are written: tools/data/README_extract_eval.md.

All complaint text is untrusted: patterns are linear (no nested repeats), input is capped, and nothing found
here is ever opened or fetched. The complainant's own name, mobile and e-mail were replaced by tokens at
upload (F05), so they cannot become indicators. Roles (suspect / bank / victim) are left 'unknown' for F07.

Limits (stated in the F06 report): host names in Tamil script are not recognised; a URL path
stops at Tamil (or other Indian-script) letters (they are usually a suffix glued to the link); a site written without
http/www on a one- or two-letter name before a common-word ending (`sl.no`) is skipped; handles are taken
from a platform word only for Telegram and Instagram.

Spoken identifiers (14 Dec 2026, owner): phone and account numbers read out in English, Tamil or Tanglish digit
words ("nine double zero ...", "onbathu poojyam ..."), and sites, e-mails and UPI IDs read out with symbol words
("quickprofit hyphen trade dot test", "x at labupi"), using app/data/spoken_words_ta.json (owner input, not checked by
a second native speaker). A spoken number counts only as a whole valid phone (or 9-18 digits after an account word);
a spoken UPI ID needs a payment word nearby; anything else stays for F07 to recover from the model's quote.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import phonenumbers
import psycopg
from psycopg.rows import dict_row

from app import pii, portal
from app.audit import record_event
from app.config import Settings
from app.db import connect

log = logging.getLogger("thadam.extract")

RULES_VERSION = "tier1-2026.12.14b"  # 14 Dec: portal child rows; 14b: spoken identifiers (digit words, "dot", "at")
MAX_TEXT = 40_000  # characters read per text (a cell is at most 20,000 at intake)
SNIPPET = 60

STRUCTURED_FIELDS = ("suspect_mobile", "suspect_email", "suspect_website_url", "suspect_social_handle",
                     "suspect_bank_account", "suspect_ifsc", "suspect_upi_id", "suspect_wallet_id")


@dataclass(frozen=True)
class Found:
    type: str
    value: str
    display: str
    start: int | None
    end: int | None
    rule: str
    extractor: str = "regex"


# ------------------------------------------------------------------ top-level domains

RESERVED_TLDS = {"test", "example", "invalid"}  # RFC 2606/6761: used by SYNTHETIC data, never on the internet


@lru_cache(maxsize=1)
def tlds() -> frozenset[str]:
    path = Path(__file__).parent / "data" / "iana_tlds.txt"
    names = {line.strip().lower() for line in path.read_text(encoding="ascii").splitlines()
             if line.strip() and not line.startswith("#")}
    return frozenset(names | RESERVED_TLDS)


def tld_list_version() -> str:
    first = (Path(__file__).parent / "data" / "iana_tlds.txt").read_text(encoding="ascii").splitlines()[0]
    return first.lstrip("# ").split(",")[0]


# Two-letter endings that are also ordinary words or numbering ("S.No", "Sl.No", "in", "to"...). A bare
# name with one of these endings and a first label of three letters or fewer is not taken as a site.
WORDLIKE_TLDS = {"no", "in", "at", "to", "is", "it", "me", "my", "us", "be", "do", "go", "so", "am", "pm", "as",
                 "an", "on", "or", "by", "if", "of", "up", "we", "he", "hi", "ok", "la", "nu", "ku", "re", "st"}
FILE_TLDS = {"zip", "mov", "py", "sh", "pl", "md", "rs"}  # also common file extensions

SOCIAL_HOSTS = {"instagram.com": "instagram", "instagr.am": "instagram", "facebook.com": "facebook",
                "fb.com": "facebook", "fb.me": "facebook", "t.me": "telegram", "telegram.me": "telegram",
                "telegram.dog": "telegram", "x.com": "other", "twitter.com": "other", "youtube.com": "other",
                "youtu.be": "other", "linkedin.com": "other"}
WHATSAPP_HOSTS = {"wa.me", "api.whatsapp.com", "chat.whatsapp.com", "whatsapp.com"}
PAYMENT_HOSTS = {"rzp.io", "razorpay.me", "paytm.me", "phon.pe"}
TRACKING_PARAMS = re.compile(r"^(utm_[a-z_]*|fbclid|gclid|igshid|mc_eid|si)$", re.IGNORECASE)
EMAIL_ONLY_HANDLES = {"gmail", "yahoo", "outlook", "hotmail", "rediffmail", "protonmail", "icloud", "live"}

# ------------------------------------------------------------------ step 1: clean text with an offset map

ZERO_WIDTH = {"​", "‌", "‍", "⁠", "﻿", "­"}
OBFUSCATION = re.compile(
    r"(?P<dot>\s?[\[\(\{]\s?(?:\.|dot)\s?[\]\)\}]\s?)"
    r"|(?P<at>\s?[\[\(\{]\s?(?:@|at)\s?[\]\)\}]\s?)"
    r"|(?P<hxxp>(?<![a-z])h[x*]{2}p(?=s?:))"
    r"|(?P<sdot>(?<=[a-z0-9])\s+dot\s+(?=[a-z]{2,24}(?![a-z0-9-])))",
    re.IGNORECASE)


def _clean(text: str) -> tuple[str, list[int], list[int]]:
    """Returns (clean text, start map, end map): clean[i] came from text[start[i]:end[i]]."""
    out: list[str] = []
    st: list[int] = []
    en: list[int] = []
    for i, ch in enumerate(text):
        if ch in ZERO_WIDTH:
            continue
        if ch.isdigit() and not ch.isascii():
            d = unicodedata.decimal(ch, None)
            ch = str(d) if d is not None else " "
        elif unicodedata.category(ch) in ("Cc", "Cf", "Cs") and ch not in "\n\t":
            ch = " "
        out.append(ch)
        st.append(i)
        en.append(i + 1)
    first = "".join(out)

    out2: list[str] = []
    st2: list[int] = []
    en2: list[int] = []
    pos = 0
    for m in OBFUSCATION.finditer(first):
        if m.group("sdot") and m.group(0) and _word_after(first, m.end()) not in tlds():
            continue
        for k in range(pos, m.start()):
            out2.append(first[k]); st2.append(st[k]); en2.append(en[k])
        rep = {"dot": ".", "sdot": ".", "at": "@", "hxxp": "http"}[m.lastgroup]
        for ch in rep:
            out2.append(ch); st2.append(st[m.start()]); en2.append(en[m.end() - 1])
        pos = m.end()
    for k in range(pos, len(first)):
        out2.append(first[k]); st2.append(st[k]); en2.append(en[k])
    return "".join(out2), st2, en2


def _word_after(s: str, i: int) -> str:
    m = re.match(r"[a-z]{2,24}", s[i:i + 25], re.IGNORECASE)
    return m.group(0).lower() if m else ""


# ------------------------------------------------------------------ normalisers

HOST_CHARS = "a-z0-9À-ɏͰ-ϿЀ-ӿ"  # Latin, Greek, Cyrillic: the homoglyph scripts
LABEL = rf"[{HOST_CHARS}](?:[{HOST_CHARS}-]{{0,61}}[{HOST_CHARS}])?"
IPV4 = re.compile(r"^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$")
VPA = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}@[a-z][a-z0-9]{1,30}$")
IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def norm_host(host: str) -> str | None:
    """Lower-case, punycode for non-ASCII labels, no trailing dot. None if it is not a usable host name."""
    host = host.strip().rstrip(".").lower()
    if not host or len(host) > 253:
        return None
    if IPV4.match(host):
        return host
    labels = host.split(".")
    if len(labels) < 2 or any(not lab or len(lab) > 63 for lab in labels):
        return None
    try:
        ascii_labels = [lab if lab.isascii() else lab.encode("idna").decode("ascii") for lab in labels]
    except UnicodeError:
        return None
    if ascii_labels[-1] not in tlds():
        return None
    return ".".join(ascii_labels)


def _strip_query(query: str) -> str:
    kept = [p for p in query.split("&") if p and not TRACKING_PARAMS.match(p.split("=", 1)[0])]
    return "&".join(kept)


def _phone_e164(raw: str) -> str | None:
    try:
        num = phonenumbers.parse(raw, "IN")
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


# ------------------------------------------------------------------ links (with or without scheme)

def _classify_link(scheme: str | None, host: str, port: str, path: str, query: str, display: str,
                   span: tuple[int, int] | tuple[None, None], rule: str) -> list[Found]:
    """Turns one parsed link into indicators. `scheme` None means written without http/www."""
    s, e = span
    hn = norm_host(host)
    if hn is None:
        return []
    bare = hn.removeprefix("www.").removeprefix("m.")
    out: list[Found] = []

    def add(t: str, v: str) -> None:
        out.append(Found(t, v, display, s, e, rule))

    segments = [p for p in path.split("/") if p]
    if bare in WHATSAPP_HOSTS:
        if bare == "chat.whatsapp.com" and segments:
            add("whatsapp", f"chat.whatsapp.com/{segments[0]}")
        else:
            digits = segments[0] if bare == "wa.me" and segments else \
                next((p.split("=", 1)[1] for p in query.split("&") if p.startswith("phone=")), "")
            phone = _phone_e164("+" + re.sub(r"\D", "", digits)) if digits else None
            if phone:
                add("whatsapp", phone)
                add("phone", phone)
        return out
    if bare in PAYMENT_HOSTS:
        if segments:
            add("payment_link", f"https://{bare}{path.rstrip('/')}")
        return out
    platform = SOCIAL_HOSTS.get(bare)
    if platform:
        if not segments:
            return out
        first = segments[0]
        if platform == "telegram":
            invite = first.startswith("+") or first.lower() == "joinchat"
            p = "/" + "/".join(segments) if invite else "/" + "/".join(segments).lower()
            add("social_profile_url", f"https://{bare}{p}")
            name = segments[1] if first.lower() == "s" and len(segments) > 1 else first
            if not invite and re.fullmatch(r"[a-z0-9_]{5,32}", name, re.IGNORECASE):
                add("telegram_handle", name.lower())
        elif platform == "instagram":
            add("social_profile_url", f"https://{bare}/" + "/".join(segments).lower())
            if first.lower() not in {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "direct"} \
                    and re.fullmatch(r"[a-z0-9._]{1,30}", first, re.IGNORECASE):
                add("instagram_handle", first.lower())
        elif platform == "facebook":
            if first.lower() == "profile.php":
                pid = next((p.split("=", 1)[1] for p in query.split("&") if p.startswith("id=")), "")
                if pid.isdigit():
                    add("social_profile_url", f"https://facebook.com/profile.php?id={pid}")
                    add("facebook_profile", f"facebook.com/profile.php?id={pid}")
            else:
                name = "/".join(segments[:2]) if first.lower() in {"groups", "pages"} else first
                add("social_profile_url", "https://facebook.com/" + name.lower())
                add("facebook_profile", "facebook.com/" + name.lower())
        else:
            add("social_profile_url", f"https://{bare}/" + "/".join(segments).lower())
        return out

    is_ip = bool(IPV4.match(hn))
    if scheme is not None or path:
        sch = (scheme or "http").lower()
        default = {"http": "80", "https": "443"}.get(sch)
        hp = hn if not port or port == default else f"{hn}:{port}"
        q = _strip_query(query)
        add("url", f"{sch}://{hp}{path or '/'}" + (f"?{q}" if q else ""))
    if is_ip:
        add("ip", hn)
    else:
        add("domain", hn.removeprefix("www."))
    return out


SCHEME_LINK = re.compile(r"(?<![a-z0-9])(?:(?P<scheme>https?|upi)://|(?P<www>www\.))", re.IGNORECASE)
LINK_BODY = re.compile(r"[^\s<>\"'`ऀ-෿]+")
TRAILING = ".,;:!?'\")]}>…"


def _trim(s: str) -> str:
    while s and s[-1] in TRAILING:
        if s[-1] == ")" and s.count("(") >= s.count(")"):
            break
        s = s[:-1]
    return s


def _split_link(body: str) -> tuple[str, str, str, str]:
    """body = host[:port][/path][?query][#frag] -> (host, port, path, query)."""
    body = body.split("#", 1)[0]
    m = re.match(rf"((?:{LABEL}\.)*{LABEL}\.?)(?::(\d{{1,5}}))?", body, re.IGNORECASE)
    if not m:
        return "", "", "", ""
    rest = body[m.end():]
    if rest and rest[0] not in "/?":
        return "", "", "", ""
    path, _, query = rest.partition("?")
    return m.group(1), m.group(2) or "", path, query


def _upi_link(body: str, display: str, span, rule: str) -> list[Found]:
    _, _, query = body.partition("?")
    pa = next((p.split("=", 1)[1] for p in query.split("&") if p.lower().startswith("pa=")), "")
    vpa = re.sub(r"%40", "@", pa, flags=re.IGNORECASE).lower()
    if not VPA.match(vpa):
        return []
    s, e = span
    return [Found("payment_link", f"upi://pay?pa={vpa}", display, s, e, rule),
            Found("upi_vpa", vpa, display, s, e, rule)]


# ------------------------------------------------------------------ the other patterns (on clean text)

TOKEN = re.compile(r"\[[A-Z_]{3,30}\]")
EMAIL = re.compile(rf"(?<![a-z0-9._%+-])([a-z0-9](?:[a-z0-9._%+-]{{0,62}}[a-z0-9_])?@(?:{LABEL}\.)+[a-z][a-z0-9-]{{1,23}})"
                   r"(?![a-z0-9-])", re.IGNORECASE)
UPI = re.compile(r"(?<![a-z0-9._@-])([a-z0-9][a-z0-9._-]{1,63}@[a-z][a-z0-9]{1,30})(?![a-z0-9@-])(?!\.[a-z0-9])",
                 re.IGNORECASE)
IP = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?!\d)(?!\.\d)")
ETH = re.compile(r"(?<![a-z0-9])(0x[0-9a-f]{40})(?![0-9a-z])", re.IGNORECASE)
BECH32 = re.compile(r"(?<![a-z0-9])(bc1[ac-hj-np-z02-9]{11,71})(?![a-z0-9])", re.IGNORECASE)
BASE58 = re.compile(r"(?<![A-Za-z0-9])([13T][1-9A-HJ-NP-Za-km-z]{25,34})(?![A-Za-z0-9])")
IFSC_TEXT = re.compile(r"(?<![a-z0-9])([a-z]{4}0[a-z0-9]{6})(?![a-z0-9])", re.IGNORECASE)
ACCOUNT_WORD = r"(?:account|a/c|acct|acc|கணக்கு)"
ACCOUNT = re.compile(rf"(?<![a-z]){ACCOUNT_WORD}[^\d\n]{{0,25}}?(\d(?:[ -]?\d){{8,17}})(?!\d)", re.IGNORECASE)
TELEGRAM_WORD = r"(?:telegram|டெலிகிராம்|(?<![a-z])tg(?![a-z]))"
TELEGRAM = re.compile(rf"{TELEGRAM_WORD}[^@\n]{{0,25}}?@([a-z][a-z0-9_]{{4,31}})(?![a-z0-9_])", re.IGNORECASE)
INSTA_WORD = r"(?:instagram|இன்ஸ்டாகிராம்|(?<![a-z])insta(?![a-z])|(?<![a-z])ig(?![a-z]))"
INSTA_AT = re.compile(rf"{INSTA_WORD}[^@\n]{{0,25}}?@([a-z0-9._]{{2,30}})", re.IGNORECASE)
INSTA_ID = re.compile(rf"{INSTA_WORD}\s+(?:id|handle|ஐடி)\s*[:\-]?\s*([a-z0-9._]{{2,30}})", re.IGNORECASE)
WHATSAPP_WORD = re.compile(r"(?:whats\s?app|வாட்ஸ்அப்)", re.IGNORECASE)
BARE = re.compile(rf"(?<![\w@./:-])((?:{LABEL}\.)+(?:[a-z]{{2,24}}|xn--[a-z0-9-]{{1,59}}))(?![a-z0-9-])(?!@)"
                  r"(/[^\s<>\"'`ऀ-෿]*)?", re.IGNORECASE)

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _base58check_ok(s: str) -> bool:
    n = 0
    for ch in s:
        n = n * 58 + B58.index(ch)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    raw = b"\0" * (len(s) - len(s.lstrip("1"))) + raw
    if len(raw) != 25:
        return False
    version, payload, check = raw[0], raw[:21], raw[21:]
    if version not in ({0x00, 0x05} if s[0] in "13" else {0x41}):
        return False
    return hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] == check


def _bech32_ok(s: str) -> bool:
    if s != s.lower() and s != s.upper():
        return False
    s = s.lower()
    charset = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    hrp, _, data = s.rpartition("1")
    values = [charset.index(c) for c in data]
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp] + values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            chk ^= gen[i] if (top >> i) & 1 else 0
    return chk in (1, 0x2BC830A3)  # bech32 (v0) or bech32m (v1+)


# ------------------------------------------------------------------ the extractor

# ------------------------------------------------------------------ spoken identifiers (words for digits and symbols)

@lru_cache(maxsize=1)
def _spoken() -> dict:
    raw = json.loads((Path(__file__).parent / "data" / "spoken_words_ta.json").read_text(encoding="utf-8"))

    def flat(section: dict) -> dict[tuple[str, ...], str]:
        return {tuple(w.lower().split()): k for k, ws in section.items() for w in ws}
    sym = {k: v for k, v in flat(raw["symbols"]).items() if v in "+@._-" and k not in (("by",), ("semicolon",))}
    return {"digit": {w[0]: d for w, d in flat(raw["digits"]).items()},
            "repeat": {w: int(n) for w, n in flat(raw["repeat"]).items()},
            "teen": {w[0]: n for w, n in flat(raw["teens"]).items()},
            "ten": {w[0]: n for w, n in flat(raw["tens"]).items()},
            "ten_unit": {w[0]: n for w, n in flat(raw["tens_before_unit"]).items()},
            "sym": sym, "tld_after_dot": {"kaam": "com", "காம்": "com", "இன்": "in"},
            "joined_tld": {w: k for k, ws in raw["tld_words"].items() for w in ws if " " not in w and w.startswith("dot")},
            "ambiguous": {w.lower() for w in raw["ambiguous"]}}


SPOKEN_TOKEN = re.compile(r"\S+")
TOKEN_LEAD = "\"'([{“‘"
TOKEN_TRAIL = ".,;!?\"')]}”’…"
ID_PIECE = re.compile(r"^[a-z0-9][a-z0-9._@-]*$")
UPI_CONTEXT = re.compile(r"upi|யுபிஐ|g\s?pay|phone\s?pe|paytm|bhim|(?<![a-z])pa(?:y|id|ying|yment)(?![a-z])|transfer|"
                         r"(?<![a-z])sen[dt](?![a-z])|பணம்|செலுத்த|panam|anupp", re.IGNORECASE)
UPI_WORD = re.compile(r"upi|யுபிஐ|g\s?pay|phone\s?pe|paytm|bhim", re.IGNORECASE)
MAIL_CONTEXT = re.compile(r"mail|மின்னஞ்சல்|மெயில்", re.IGNORECASE)
ACCOUNT_NEAR = re.compile(r"(?:account|a/c|acct|(?<![a-z])acc(?![a-z])|கணக்கு)", re.IGNORECASE)


def _spoken_tokens(c: str) -> list[tuple[str, int, int]]:
    out = []
    for m in SPOKEN_TOKEN.finditer(c):
        s, e = m.start(), m.end()
        while s < e and c[s] in TOKEN_LEAD:
            s += 1
        while e > s and c[e - 1] in TOKEN_TRAIL:
            e -= 1
        if s < e:
            out.append((c[s:e].lower(), s, e))
    return out


def _phrase(words: list[str], j: int, table: dict):
    for n in (3, 2, 1):
        key = tuple(words[j:j + n])
        if len(key) == n and key in table:
            return table[key], j + n
    return None


def _digit_run(words: list[str], i: int) -> tuple[str, int, int]:
    """Digits spoken from words[i]: (digits, end index, how many words are clearly number words)."""
    sp, out, j, strong = _spoken(), "", i, 0
    while j < len(words):
        rep = _phrase(words, j, sp["repeat"])
        if rep and rep[1] < len(words) and words[rep[1]] in sp["digit"]:
            out += sp["digit"][words[rep[1]]] * rep[0]
            j, strong = rep[1] + 1, strong + 1
            continue
        w = words[j]
        unit = sp["digit"].get(words[j + 1]) if j + 1 < len(words) else None
        if w in sp["ten"] or w in sp["ten_unit"]:
            tens = (sp["ten"].get(w) or sp["ten_unit"][w])[0]
            if unit and unit != "0":
                out, j = out + tens + unit, j + 2
            elif w in sp["ten"]:
                out, j = out + tens + "0", j + 1
            else:
                break
            strong += 1
            continue
        if w in sp["teen"]:
            out, j, strong = out + sp["teen"][w], j + 1, strong + 1
            continue
        if w in sp["digit"]:
            out, j = out + sp["digit"][w], j + 1
            strong += w not in sp["ambiguous"]
            continue
        break
    return out, j, strong


def _spoken_number(digits: str, plus: bool, before: str) -> tuple[str, str] | None:
    n = len(digits)
    if ACCOUNT_NEAR.search(before) and 9 <= n <= 18 and not plus:
        return "bank_account", digits
    raw = None
    if plus:
        raw = "+" + digits
    elif n == 10 and digits[0] in "6789":
        raw = "+91" + digits
    elif n == 12 and digits.startswith("91") and digits[2] in "6789":
        raw = "+" + digits
    elif n == 11 and digits.startswith("0"):
        raw = digits
    phone = _phone_e164(raw) if raw else None
    return ("phone", phone) if phone else None


def _spoken_part(words: list[str], j: int, after_dot: bool):
    sp = _spoken()
    if j >= len(words):
        return None
    if after_dot and words[j] in sp["tld_after_dot"]:
        return sp["tld_after_dot"][words[j]], j + 1
    digits, k, _ = _digit_run(words, j)
    if k > j and digits:
        return digits, k
    w = words[j]
    if (w,) in sp["sym"] or w in sp["joined_tld"] or not ID_PIECE.match(w):
        return None
    return w, j + 1


def _spoken_chains(words: list[str], i: int) -> list[tuple[str, int]]:
    """Identifier pieces joined by symbol words, from words[i]: every (joined text, end index) that has at least
    one symbol word, longest last."""
    sp = _spoken()
    first = _spoken_part(words, i, False)
    if first is None:
        return []
    s, j = first
    out = []
    while j < len(words):
        if words[j] in sp["joined_tld"]:
            s, j = s + sp["joined_tld"][words[j]], j + 1
            out.append((s, j))
            continue
        sym = _phrase(words, j, sp["sym"])
        if sym is None or sym[0] == "+":
            break
        part = _spoken_part(words, sym[1], sym[0] == ".")
        if part is None:
            break
        s, j = s + sym[0] + part[0], part[1]
        out.append((s, j))
    return out


def _spoken_identifier(s: str, context: str) -> tuple[str, str, str] | None:
    """(kind, value, rule) when the joined text is a whole e-mail, UPI ID or host; None otherwise."""
    if s.count("@") == 1:
        local, dom = s.split("@")
        if "." in dom:
            hn = norm_host(dom)
            # "checked it at axisbank.com" is a sentence: a plain local part needs a mail word or a mail provider
            plain_ok = re.search(r"[._-]|\d{3}", local) or hn.split(".")[0] in EMAIL_ONLY_HANDLES if hn else False
            if hn and EMAIL.fullmatch(s) and hn.rsplit(".", 1)[-1] in tlds() and (plain_ok or MAIL_CONTEXT.search(context)):
                return "email", f"{local}@{hn}", "spoken_email"
            return None
        # A local part with a symbol or digits needs a payment word nearby; a plain word ("was at IP") needs the
        # UPI word itself.
        looks_id = re.search(r"[._-]|\d", local)
        if VPA.match(s) and dom not in EMAIL_ONLY_HANDLES and (UPI_WORD.search(context)
                                                              or (looks_id and UPI_CONTEXT.search(context))):
            return "upi_vpa", s, "spoken_upi"
        return None
    if "@" in s or "." not in s:
        return None
    labels = s.split(".")
    if labels[-1] not in tlds() or IPV4.match(s):
        return None
    if len(labels) == 2 and (len(labels[0]) == 1 or labels[-1] in FILE_TLDS
                             or (labels[-1] in WORDLIKE_TLDS and len(labels[0]) <= 3)):
        return None
    return "host", s, "spoken_host"


class _Claims:
    """Character ranges of the clean text already taken by an earlier, more specific rule."""

    def __init__(self, n: int) -> None:
        self.taken = bytearray(n)

    def free(self, s: int, e: int) -> bool:
        return not any(self.taken[s:e])

    def take(self, s: int, e: int) -> None:
        self.taken[s:e] = b"\1" * (e - s)


def extract_text(text: str) -> list[Found]:
    """Every indicator mention in one text, in order of appearance. Spans refer to `text` as given."""
    if not text:
        return []
    text = text[:MAX_TEXT]
    c, st, en = _clean(text)
    claims = _Claims(len(c))
    found: list[tuple[int, Found]] = []

    def orig(s: int, e: int) -> tuple[int, int]:
        return st[s], en[e - 1]

    def keep(cs: int, ce: int, items: list[Found]) -> None:
        if items:
            claims.take(cs, ce)
            found.extend((cs, f) for f in items)

    def disp(s: int, e: int) -> tuple[str, tuple[int, int]]:
        o = orig(s, e)
        return text[o[0]:o[1]], o

    for m in TOKEN.finditer(c):
        claims.take(m.start(), m.end())

    # Links written with a scheme or www.
    for m in SCHEME_LINK.finditer(c):
        if not claims.free(m.start(), m.end()):
            continue
        body_m = LINK_BODY.match(c, m.end())
        if not body_m:
            continue
        body = _trim(body_m.group(0))
        if not body:
            continue
        ce = m.end() + len(body)
        display, span = disp(m.start(), ce)
        scheme = (m.group("scheme") or "").lower() or None
        if scheme == "upi":
            keep(m.start(), ce, _upi_link(body, display, span, "upi_link"))
            continue
        host, port, path, query = _split_link(("www." if m.group("www") else "") + body)
        if not host:
            continue
        rule = "link" if scheme else "www_link"
        # A www. link is a web address even without http:// (labelling rules): read it as http.
        keep(m.start(), ce, _classify_link(scheme or "http", host, port, path, query, display, span, rule))

    # Sites, e-mails and UPI IDs read out with symbol words, before the plain rules can take only a piece of them.
    toks = _spoken_tokens(c)
    words = [w for w, _, _ in toks]
    i = 0
    while i < len(toks):
        hit = None
        for s, j in reversed(_spoken_chains(words, i)):
            cs, ce = toks[i][1], toks[j - 1][2]
            line_start = c.rfind("\n", 0, cs) + 1
            ident = _spoken_identifier(s, c[max(line_start, cs - 80):cs] + " " + c[ce:ce + 30].split("\n")[0])
            if ident and claims.free(cs, ce):
                hit = (ident, cs, ce, j)
                break
        if hit is None:
            i += 1
            continue
        (kind, value, rule), cs, ce, j = hit
        display, span = disp(cs, ce)
        items = (_classify_link(None, value, "", "", "", display, span, rule) if kind == "host"
                 else [Found(kind, value, display, *span, rule)])
        keep(cs, ce, items)
        i = j

    for m in EMAIL.finditer(c):
        if claims.free(m.start(1), m.end(1)):
            local, _, dom = m.group(1).rpartition("@")
            hn = norm_host(dom)
            if hn and not IPV4.match(hn):
                display, span = disp(m.start(1), m.end(1))
                keep(m.start(1), m.end(1), [Found("email", f"{local.lower()}@{hn}", display, *span, "email")])

    for m in UPI.finditer(c):
        vpa = m.group(1).lower()
        if claims.free(m.start(1), m.end(1)) and vpa.split("@")[1] not in EMAIL_ONLY_HANDLES:
            display, span = disp(m.start(1), m.end(1))
            keep(m.start(1), m.end(1), [Found("upi_vpa", vpa, display, *span, "upi_id")])

    for m in IP.finditer(c):
        if claims.free(m.start(1), m.end(1)) and IPV4.match(m.group(1)):
            display, span = disp(m.start(1), m.end(1))
            keep(m.start(1), m.end(1), [Found("ip", m.group(1), display, *span, "ipv4")])

    for rx, ok, rule in ((ETH, lambda s: True, "eth"), (BECH32, _bech32_ok, "bech32"),
                         (BASE58, _base58check_ok, "base58check")):
        for m in rx.finditer(c):
            w = m.group(1)
            if claims.free(m.start(1), m.end(1)) and ok(w):
                value = w.lower() if rule in ("eth", "bech32") else w
                display, span = disp(m.start(1), m.end(1))
                keep(m.start(1), m.end(1), [Found("crypto_wallet", value, display, *span, rule)])

    for rx, kind, rule in ((TELEGRAM, "telegram_handle", "telegram_word"), (INSTA_AT, "instagram_handle", "insta_word"),
                           (INSTA_ID, "instagram_handle", "insta_id")):
        for m in rx.finditer(c):
            h = m.group(1).rstrip(".")
            s1 = m.start(1) - (1 if c[m.start(1) - 1:m.start(1)] == "@" else 0)
            e1 = m.start(1) + len(h)
            if claims.free(s1, e1) and re.search(r"[a-z]", h, re.IGNORECASE):
                display, span = disp(s1, e1)
                keep(s1, e1, [Found(kind, h.lower(), display, *span, rule)])

    for m in ACCOUNT.finditer(c):
        digits = re.sub(r"\D", "", m.group(1))
        if claims.free(m.start(1), m.end(1)) and 9 <= len(digits) <= 18:
            display, span = disp(m.start(1), m.end(1))
            keep(m.start(1), m.end(1), [Found("bank_account", digits, display, *span, "account_word")])

    for m in IFSC_TEXT.finditer(c):
        if claims.free(m.start(1), m.end(1)):
            display, span = disp(m.start(1), m.end(1))
            keep(m.start(1), m.end(1), [Found("ifsc", m.group(1).upper(), display, *span, "ifsc")])

    # Hosts written without http/www, alone or followed by a path.
    for m in BARE.finditer(c):
        host, path = m.group(1), m.group(2) or ""
        path = _trim(path)
        ce = m.start(1) + len(host) + len(path)
        if not claims.free(m.start(1), ce):
            continue
        labels = host.lower().split(".")
        if not path:
            if c[m.end(1):m.end(1) + 2][:1] == "." and c[m.end(1) + 1:m.end(1) + 2].isdigit():
                continue  # "Sl.No.7": numbering, not a site
            if len(labels) == 2 and (len(labels[0]) == 1 or labels[-1] in FILE_TLDS
                                     or (labels[-1] in WORDLIKE_TLDS and len(labels[0]) <= 3)):
                continue
        p, _, query = path.partition("?")
        display, span = disp(m.start(1), ce)
        keep(m.start(1), ce, _classify_link(None, host, "", p, query.split("#", 1)[0], display, span, "bare_host"))

    # Phone numbers last: every span claimed above is blanked so its digits cannot be read as a phone.
    blanked = "".join(" " if claims.taken[i] else ch for i, ch in enumerate(c))
    for pm in phonenumbers.PhoneNumberMatcher(blanked, "IN", leniency=phonenumbers.Leniency.VALID):
        e164 = phonenumbers.format_number(pm.number, phonenumbers.PhoneNumberFormat.E164)
        display, span = disp(pm.start, pm.end)
        items = [Found("phone", e164, display, *span, "phone")]
        before = c[max(0, pm.start - 40):pm.start]
        if WHATSAPP_WORD.search(before.split("\n")[-1]) and not re.search(r"\d{4}", before.split("\n")[-1]):
            items.append(Found("whatsapp", e164, display, *span, "whatsapp_word"))
        keep(pm.start, pm.end, items)

    # Phone and account numbers read out in digit words (a whole valid number only).
    i = 0
    while i < len(toks):
        plus = _phrase(words, i, _spoken()["sym"])
        start = plus[1] if plus and plus[0] == "+" else i
        digits, j, strong = _digit_run(words, start)
        if j == start:
            i += 1
            continue
        cs, ce = toks[i][1], toks[j - 1][2]
        line = c[c.rfind("\n", 0, cs) + 1:cs]
        got = _spoken_number(digits, start > i, line[-40:]) if strong >= 1 and claims.free(cs, ce) else None
        if got:
            display, span = disp(cs, ce)
            items = [Found(got[0], got[1], display, *span, "spoken_digits")]
            if got[0] == "phone" and WHATSAPP_WORD.search(line[-40:]) and not re.search(r"\d{4}", line[-40:]):
                items.append(Found("whatsapp", got[1], display, *span, "spoken_digits"))
            keep(cs, ce, items)
        i = j

    found.sort(key=lambda x: x[0])
    return [f for _, f in found]


# ------------------------------------------------------------------ structured suspect fields

EMPTY_VALUES = {"", "na", "n/a", "n.a", "nil", "-", "--", "unknown", "0", "none", "null", "not available", "nill"}


def _parts(value: str, splitter: str) -> list[str]:
    return [p.strip() for p in re.split(splitter, value) if p.strip()]


def extract_field(name: str, value: str | None) -> list[Found]:
    """Indicators from one suspect field. The field says what the value is, so checks are lighter."""
    if name not in STRUCTURED_FIELDS:
        raise ValueError(name)
    value = (value or "").strip()[:2048]
    if value.casefold() in EMPTY_VALUES:
        return []
    rule = f"field.{name.removeprefix('suspect_')}"[:40]
    out: list[Found] = []

    def add(t: str, v: str, disp: str) -> None:
        out.append(Found(t, v, disp, None, None, rule, "structured_field"))

    def other(p: str) -> None:
        add("other_identifier", p.lstrip("@").casefold(), p)

    splitter = r"[,;/|\n]+" if name in ("suspect_mobile", "suspect_bank_account", "suspect_ifsc") else r"[,;|\n]+"
    for p in _parts(value, splitter):
        if p.casefold() in EMPTY_VALUES:
            continue
        if name == "suspect_mobile":
            e164 = _phone_e164(p)
            add("phone", e164, p) if e164 else other(p)
        elif name == "suspect_email":
            m = EMAIL.fullmatch(p)
            hn = norm_host(p.rpartition("@")[2]) if m else None
            add("email", f"{p.rpartition('@')[0].lower()}@{hn}", p) if hn else other(p)
        elif name == "suspect_bank_account":
            digits = re.sub(r"[\s-]", "", p)
            add("bank_account", digits, p) if digits.isdigit() and 6 <= len(digits) <= 20 else other(p)
        elif name == "suspect_ifsc":
            add("ifsc", p.upper(), p) if IFSC.match(p.upper()) else other(p)
        elif name == "suspect_upi_id":
            if VPA.match(p.lower()):
                add("upi_vpa", p.lower(), p)
            else:
                got = [f for f in extract_text(p) if f.type in ("upi_vpa", "payment_link")]
                out.extend(Found(f.type, f.value, p, None, None, rule, "structured_field") for f in got) if got \
                    else other(p)
        elif name == "suspect_wallet_id":
            if re.fullmatch(r"[A-Za-z0-9]{20,100}", p):
                add("crypto_wallet", p.lower() if p.lower().startswith(("0x", "bc1")) else p, p)
            else:
                other(p)
        else:  # website, social handle: read like text, keep what fits the field
            got = [f for f in extract_text(p) if f.type not in ("phone", "email", "upi_vpa", "bank_account", "ifsc")]
            if got:
                out.extend(Found(f.type, f.value, p, None, None, rule, "structured_field") for f in got)
            else:
                other(p)
    return out


# ------------------------------------------------------------------ the worker job

def dispatch(settings: Settings, batch_id: int) -> None:
    """Send the extraction task. If the queue is down, the work item stays queued and the reaper sends it later."""
    try:
        from app.worker import celery_app

        celery_app.send_task("thadam.extract_batch", args=[batch_id, settings.postgres_db])
    except Exception as exc:  # pragma: no cover - depends on Redis being down
        log.warning("could not queue extraction of batch %s now (%s); the reaper will retry", batch_id,
                    exc.__class__.__name__)


def after_chunk_commit(settings: Settings, batch_id: int) -> None:
    """Test hook (crash between chunks). Does nothing in normal running."""


def _lease(conn: psycopg.Connection, settings: Settings, batch_id: int, worker_id: str):
    return conn.execute(
        "UPDATE app.work_item SET state = 'leased', lease_owner = %s, lease_until = now() + make_interval(secs => %s), "
        "attempts = attempts + 1, updated_at = now() "
        "WHERE stage = 'extract' AND subject_type = 'batch' AND subject_id = %s AND attempts < max_attempts "
        "AND (state = 'queued' OR (state = 'leased' AND lease_until < now())) RETURNING id",
        (worker_id[:100], settings.lease_seconds, batch_id)).fetchone()


# ------------------------------------------------------------------ portal child rows (optional, owner 14 Dec 2026)

DOC_FIELD = {"Mobile Number": "suspect_mobile", "WhatsApp Call": "suspect_mobile", "Landline Call": "suspect_mobile",
             "International Call": "suspect_mobile", "Email": "suspect_email", "URL": "suspect_website_url",
             "Social Media Profile URL": "suspect_social_handle", "Bank Account Number": "suspect_bank_account"}
BARE_HANDLE = re.compile(r"@?([A-Za-z0-9_.]{2,64})")
COUNTRY_DIGITS = re.compile(r"\+\s?(\d{1,4})")


def _from_portal(src: str, display: str, found: list[Found]) -> list[tuple[str, Found]]:
    return [(src, replace(f, display=display[:2048], start=None, end=None, rule=f"portal.{src}"[:40],
                          extractor="structured_field")) for f in found]


def extract_portal(platforms=(), suspects=(), crypto=()) -> list[tuple[str, Found]]:
    """Indicators from portal child rows, each with its source field (portal.SOURCE_LABEL). PAN, voter, driving
    licence and other identity documents are not cyber indicators and are not read."""
    out: list[tuple[str, Found]] = []
    for p in platforms:
        ident = (p.get("identifier") or "").strip()[:2048]
        kind = p.get("platform") or ""
        if not ident or ident.casefold() in EMPTY_VALUES or kind not in portal.PLATFORMS:
            continue
        handle = BARE_HANDLE.fullmatch(ident)
        if kind == "Website Url":
            got = extract_field("suspect_website_url", ident)
        elif kind == "Email":
            got = extract_field("suspect_email", ident)
        elif kind == "WhatsApp":
            got = [f for f in extract_text("WhatsApp " + ident) if f.type in ("whatsapp", "phone")] \
                or extract_field("suspect_mobile", ident)
        elif kind == "Telegram" and handle:
            got = [f for f in extract_text(f"telegram @{handle.group(1)}") if f.type == "telegram_handle"] \
                or extract_field("suspect_social_handle", ident)
        elif kind == "Instagram" and handle:
            got = [f for f in extract_text(f"instagram id {handle.group(1)}") if f.type == "instagram_handle"] \
                or extract_field("suspect_social_handle", ident)
        else:
            got = extract_field("suspect_social_handle", ident)
        out += _from_portal(portal.platform_source(kind), ident, got)
    for s in suspects:
        ident = (s.get("id_number") or "").strip()[:2048]
        field = DOC_FIELD.get(s.get("document_type") or "")
        if not ident or field is None:
            continue
        cc = COUNTRY_DIGITS.search(s.get("country_code") or "")
        if field == "suspect_mobile" and cc and not ident.startswith("+"):
            ident = f"+{cc.group(1)} {ident}"
        out += _from_portal(portal.suspect_source(s["document_type"]), ident, extract_field(field, ident))
    for c in crypto:
        wallet = (c.get("receiver_wallet") or "").strip()
        if wallet:
            out += _from_portal("crypto_receiver", wallet, extract_field("suspect_wallet_id", wallet))
    return out


def _portal_rows(conn: psycopg.Connection, rev_ids: list[int]) -> dict[int, dict[str, list[dict]]]:
    out: dict[int, dict[str, list[dict]]] = {}
    cur = conn.cursor(row_factory=dict_row)
    for key, sql in (("platforms", "SELECT complaint_revision_id AS rev, platform, identifier FROM app.revision_platform"),
                     ("suspects", "SELECT complaint_revision_id AS rev, document_type, country_code, id_number "
                                  "FROM app.revision_suspect"),
                     ("crypto", "SELECT complaint_revision_id AS rev, receiver_wallet FROM app.revision_crypto")):
        for r in cur.execute(sql + " WHERE complaint_revision_id = ANY(%s) ORDER BY complaint_revision_id, n",
                             (rev_ids,)).fetchall():
            out.setdefault(r["rev"], {}).setdefault(key, []).append(r)
    return out


CHUNK_SQL = (
    "SELECT DISTINCT ON (cr.id) cr.id, cr.narrative_enc, " + ", ".join(f"cr.{f}" for f in STRUCTURED_FIELDS) + " "
    "FROM app.batch_row br JOIN app.complaint_revision cr ON cr.id = br.complaint_revision_id "
    "WHERE br.batch_id = %s AND br.state = 'done' AND NOT EXISTS (SELECT 1 FROM app.extraction e "
    "WHERE e.complaint_revision_id = cr.id AND e.rules_version = %s) ORDER BY cr.id LIMIT %s")

UPSERT_SQL = (
    "INSERT INTO app.indicator (type, value_norm, value_display, is_synthetic) "
    "SELECT t::app.indicator_type, v, d, %s FROM unnest(%s::text[], %s::text[], %s::text[]) AS x(t, v, d) "
    "ON CONFLICT (type, value_norm) DO UPDATE SET last_seen_at = now(), "
    "is_synthetic = app.indicator.is_synthetic AND EXCLUDED.is_synthetic RETURNING id, type::text, value_norm")


def _chunk(conn: psycopg.Connection, settings: Settings, rows: list[dict], is_synthetic: bool) -> None:
    per_rev: list[tuple[int, str | None, list[tuple[str, Found]]]] = []
    children = _portal_rows(conn, [r["id"] for r in rows])
    for r in rows:
        text = pii.decrypt_narrative(settings, r["narrative_enc"]) if r["narrative_enc"] else None
        items = [("narrative", f) for f in extract_text(text or "")]
        for name in STRUCTURED_FIELDS:
            items += [(name, f) for f in extract_field(name, r[name])]
        items += extract_portal(**children.get(r["id"], {}))
        items = [(src, f) for src, f in items if len(f.value) <= 2048 and 0 < len(f.display) <= 2048]
        per_rev.append((r["id"], text, items))
    first: dict[tuple[str, str], str] = {}
    for _, _, items in per_rev:
        for _, f in items:
            first.setdefault((f.type, f.value), f.display)
    ids: dict[tuple[str, str], int] = {}
    if first:
        keys = sorted(first)  # a fixed order keeps two workers from locking rows in opposite orders
        res = conn.execute(UPSERT_SQL, (is_synthetic, [k[0] for k in keys], [k[1] for k in keys],
                                        [first[k] for k in keys])).fetchall()
        ids = {(t, v): i for i, t, v in res}
    sightings = []
    marks = []
    for rev_id, text, items in per_rev:
        n = 0
        for src, f in items:
            snippet = None
            if f.start is not None and text is not None:
                snippet = pii.encrypt_narrative(settings, text[max(0, f.start - SNIPPET):f.end + SNIPPET])
            sightings.append((ids[(f.type, f.value)], rev_id, src, f.start, f.end, snippet, f.extractor, f.rule,
                              RULES_VERSION))
            n += 1
        marks.append((rev_id, RULES_VERSION, n))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO app.sighting (indicator_id, complaint_revision_id, source_field, span_start, span_end, "
            "snippet_enc, extractor, rule, rules_version) VALUES (%s, %s, %s, %s, %s, %s, %s::app.extractor_kind, "
            "%s, %s) ON CONFLICT DO NOTHING", sightings)
        cur.executemany("INSERT INTO app.extraction (complaint_revision_id, rules_version, sighting_count) "
                        "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", marks)


def process_batch(settings: Settings, batch_id: int, worker_id: str) -> str:
    """Returns 'done', 'busy' (another worker holds the lease) or 'nothing' (no open extraction for this batch)."""
    with connect(settings, "thadam-worker") as conn:
        item = _lease(conn, settings, batch_id, worker_id)
        conn.commit()
        if item is None:
            state = conn.execute("SELECT state FROM app.work_item WHERE stage = 'extract' AND subject_type = 'batch' "
                                 "AND subject_id = %s", (batch_id,)).fetchone()
            return "busy" if state and state[0] == "leased" else ("done" if state and state[0] == "done" else "nothing")
        item_id = item[0]
        try:
            is_synthetic = conn.execute("SELECT is_synthetic FROM app.batch WHERE id = %s", (batch_id,)).fetchone()[0]
            while True:
                rows = conn.cursor(row_factory=dict_row).execute(
                    CHUNK_SQL, (batch_id, RULES_VERSION, settings.extract_chunk_rows)).fetchall()
                if not rows:
                    break
                _chunk(conn, settings, rows, is_synthetic)
                conn.execute("UPDATE app.work_item SET lease_until = now() + make_interval(secs => %s), "
                             "updated_at = now() WHERE id = %s", (settings.lease_seconds, item_id))
                conn.commit()
                after_chunk_commit(settings, batch_id)
            revs = [r[0] for r in conn.execute(
                "SELECT DISTINCT e.complaint_revision_id FROM app.extraction e JOIN app.batch_row br "
                "ON br.complaint_revision_id = e.complaint_revision_id WHERE br.batch_id = %s AND e.rules_version = %s "
                "ORDER BY 1", (batch_id, RULES_VERSION)).fetchall()]
            sightings = conn.execute(
                "SELECT count(*) FROM app.sighting WHERE rules_version = %s AND complaint_revision_id = ANY(%s)",
                (RULES_VERSION, revs)).fetchone()[0]
            conn.execute("UPDATE app.work_item SET state = 'done', lease_owner = NULL, lease_until = NULL, "
                         "last_error = NULL, updated_at = now() WHERE id = %s", (item_id,))
            # F07: the complaints go on to role labelling, on the model's own queue.
            conn.execute("INSERT INTO app.work_item (stage, subject_type, subject_id) VALUES ('llm_label', 'batch', %s) "
                         "ON CONFLICT (stage, subject_type, subject_id) DO NOTHING", (batch_id,))
            # F08: and to correlation (domain parts, Previously Reported, allow-list, look-alikes) on the main queue.
            conn.execute("INSERT INTO app.work_item (stage, subject_type, subject_id) VALUES ('correlate', 'batch', %s) "
                         "ON CONFLICT (stage, subject_type, subject_id) DO NOTHING", (batch_id,))
            record_event(conn, action="extract.batch", entity_type="batch", entity_id=batch_id, payload={
                "rules_version": RULES_VERSION, "revisions": len(revs), "sightings": sightings,
                "revisions_sha256": hashlib.sha256(",".join(map(str, revs)).encode()).hexdigest()})
            conn.commit()
            from app import correlate, roles

            roles.dispatch(settings, batch_id)
            correlate.dispatch(settings, batch_id)
            return "done"
        except BaseException as exc:
            conn.rollback()
            # Keep the lease: the reaper re-queues the work when it expires. No complaint text in the error.
            conn.execute("UPDATE app.work_item SET last_error = %s, updated_at = now() WHERE id = %s",
                         (f"{exc.__class__.__name__}: {str(exc)[:200]}"[:300], item_id))
            conn.commit()
            raise
