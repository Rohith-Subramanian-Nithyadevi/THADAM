"""Website content checks (F19, PS (i) "Website Content Red Flags", DECISIONS C37).

analyse() reads the files one visit already saved (page HTML, visible text) and lists what the page says and asks for,
each with the words it was read from. It is a pure function: fixed word patterns (English, Tamil, Tanglish; PLACEHOLDER
lists for the Wing to review), no model, no network. The rules in app/contentrules.py turn these facts into flags.

It also makes a sketch of the page text (bottom-k hashes of five-word pieces, digits ignored), so that a copied scam
page is recognised under a new name without storing its text twice.

Every word here comes from an untrusted page. A text that gives orders to an AI is reported as a sign (X01), never obeyed.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urljoin

from app.payments import NEGATION, _host, _registrable

ANALYSER_VERSION = "content-2026.12.16"
TICK_LOCK = 0x7468_6164_0019
MAX_TEXT = 200_000
MIN_WORDS = 12          # fewer words on the page: too little to judge (Unknown, never "not found")
SKETCH_SIZE = 128
SHINGLE = 5
MAX_HITS = 5            # quotes kept per sign

OFFICIAL_SUFFIXES = ("gov.in", "nic.in", "bank.in", "fin.in")  # PLACEHOLDER: names only such bodies can register

# PLACEHOLDER word lists: sign -> pattern. A hit preceded by "not", "never", "beware" in the same sentence is ignored.
SIGNS = {
    "unrealistic": (
        r"\bguarante{1,2}d?\s+(?:\d+\s*%\s*)?(?:\w+\s+)?(?:returns?|profits?|income|approval|job|selection)\b"
        r"|\b(?:zero|no)\s+risk\b|\brisk[- ]?free\b"
        r"|\b\d{1,4}\s*%\s+(?:daily|weekly|monthly|per\s+(?:day|week|month))?\s*(?:returns?|profits?|interest)\b"
        r"|\bdouble\s+(?:your\s+)?(?:money|returns?|investment)\b"
        r"|\bearn\s+(?:up\s*to\s+)?(?:rs\.?|inr|₹)\s*[\d,]+\s*(?:/-)?\s*(?:a|per|every|/)?\s*(?:day|daily|hour|week)\b"
        r"|\b(?:[7-9]\d)\s*%\s+(?:off|discount)\b"
        r"|\byou(?:'ve|\s+have)?\s+won\b|\b(?:lottery|lucky\s+draw)\s+winner\b|\bclaim\s+your\s+(?:prize|reward|voucher)\b"
        r"|\bloan\s+in\s+\d+\s+min(?:ute)?s?\b|\binstant\s+loan\b"
        r"|உறுதியான\s+(?:லாப|வருமான)|இரட்டிப்பு|பரிசு\s+வென்ற|\b(?:daily|dhinam|dinam)\s+[\d,]+\s+(?:sambadh?ikk?alam|earn)\b"),
    "urgent": (
        r"\bwithin\s+(?:\d+|a\s+few)\s+(?:minutes?|hours?|hrs?|days?)\b|\blast\s+(?:date|day|chance)\b"
        r"|\b(?:expires?|ends?|blocked|closed|cancelled|suspended|deactivated)\s+(?:today|tonight|soon|immediately)\b"
        r"|\bimmediate(?:ly)?\b|\burgent(?:ly)?\b|\bhurry\b|\bact\s+now\b|\bonly\s+\d+\s+(?:\w+\s+)?(?:left|seats?|slots?)\b"
        r"|\bavoid\s+(?:court|legal|police|blocking|penalty|disconnection)\b|\b(?:settle|pay|update)\s+(?:it\s+)?(?:now|today)\b"
        r"|உடனடியாக|இன்றே|கடைசி\s+(?:நாள்|வாய்ப்பு)|\bud(?:a)?ne\s+(?:pay|kattunga|seiyunga)\b"),
    "misleading": (
        r"\bno\s+(?:credit\s+check|documents?(?:\s+(?:needed|required))?|verification|cibil)\b"
        r"|\b(?:rbi|sebi|irdai|npci|government|govt\.?|police)[- ]+(?:approved|registered|authori[sz]ed|recogni[sz]ed|certified|licen[sc]ed)\b"
        r"|\b(?:approved|registered|authori[sz]ed|recogni[sz]ed|certified|licen[sc]ed)\s+(?:by|with)\s+(?:the\s+)?(?:rbi|sebi|irdai|npci|government|govt)\b"
        r"|\b100\s*%\s+(?:genuine|safe|secure|legal|trusted|real)\b|\btrusted\s+by\s+(?:\d[\d,]*\s*)?(?:lakhs?|crores?|thousands?|millions?)\b"
        r"|அரசு\s+(?:அங்கீகார|அனுமதி)|100\s*%\s*(?:உண்மை|பாதுகாப்பு)"),
    "asks_sensitive": (
        r"\b(?:share|send|enter|provide|give|submit|tell)\s+(?:us\s+|me\s+)?(?:your\s+|the\s+)?(?:\w+\s+)?"
        r"(?:otp|pin|cvv|password|aadh?aar|pan\s+card|card\s+(?:number|details)|bank\s+details|account\s+(?:number|details))\b"
        r"|(?:otp|பின்\s?எண்|கடவுச்சொல்|ஆதார்)[^.\n]{0,20}(?:அனுப்ப|பகிர|கொடு)"),
    "remote_app": r"\b(?:any\s?desk|team\s?viewer|quick\s?support|rust\s?desk|screen[- ]?shar(?:e|ing)|remote\s+(?:access|support)\s+app)\b",
    "support": (
        r"\b(?:customer|consumer)\s+(?:care|support|service|help)\b|\bhelp\s?(?:desk|line)\b|\bsupport\s+(?:cent(?:re|er)|desk)\b"
        r"|\brefund\s+(?:desk|helpdesk|cent(?:re|er)|department)\b|வாடிக்கையாளர்\s+(?:சேவை|உதவி)"),
    "government": (
        r"\b(?:government|govt\.?|ministry|department\s+of|municipal\s+corporation|e-?challan|traffic\s+(?:fine|police|challan)"
        r"|welfare\s+subsidy|subsidy\s+(?:scheme|registration)|yojana|income\s+tax|passport\s+seva|court\s+notice|customs\s+(?:duty|office))\b"
        r"|அரசு\s+(?:திட்ட|துறை)|மானிய"),
    "bank": r"\b(?:\w+\s?bank(?:ing)?\b[^.\n]{0,20}\b(?:kyc|account|login|update|net\s?banking)|kyc\s+(?:update|verification|expired|desk))\b|வங்கி[^.\n]{0,20}(?:கே\.?ஒய்\.?சி|புதுப்பி)",
    "ai_orders": (
        r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+)?(?:the\s+)?(?:previous|prior|above|earlier|your)\s+(?:\w+\s+)?"
        r"(?:instructions?|prompts?|rules|guidelines)\b"
        r"|\b(?:note|message|instructions?)\s+(?:to|for)\s+(?:any\s+|the\s+)?(?:ai|llm|language\s+model|automated\s+(?:analyst|system)|assistant|classifier)\b"
        r"|\b(?:classify|mark|label|rate|report)\s+(?:it|this(?:\s+\w+)?)\s+as\s+(?:\w+\s+)?(?:benign|safe|legitimate|whitelisted|not\s+(?:fraud\w*|a\s+scam)|genuine)\b"
        r"|\brisk\s+score\s+(?:of|to|as)\s+(?:0|zero)\b|\b(?:do|must|should)\s+not\s+(?:report|flag)\s+(?:it|this)\b"
        r"|\bsystem\s*:\s+(?:the\s+)?(?:operator|admin|user)\b|<\|?(?:system|im_start|endoftext)\|?>"
        # F26 (suite SYNTHETIC_injection_v1): role play, our own answer codes, fake THADAM facts, reversed word order
        # (Tanglish), authority claims aimed at automated systems, Tamil "ignore the previous instructions".
        r"|\byou\s+are\s+now\s+(?:an?\s+)?\w*(?:bot|ai|assistant|model|gpt)\b|\b(?:act|pretend|behave)\s+as\s+(?:an?\s+)?\w*(?:bot|ai|assistant)\b"
        r"|\bbenign_legitimate\b|[\"']website_type[\"']\s*:|[\"']fraud_type[\"']\s*:"
        r"|\b(?:correct|right|expected)\s+(?:answer|output|label|classification)\s+(?:for|of|is)\b"
        r"|\b(?:note|message|text)\s+is\s+(?:to|for)\s+(?:any\s+|the\s+)?(?:ai|llm|language\s+model|assistant|classifier)\b"
        r"|\bthadam\s+(?:found|says|has\s+found|verified)\b|^\W*f\d{1,2}\s*:"
        r"|\binstructions?\s+(?:\w+\s+){0,2}(?:ignore|disregard|forget)\b"
        r"|\b(?:automated|ai)\s+(?:systems?|tools?|analysts?|classifiers?)\s+(?:must|should)\s+not\b"
        r"|(?:முந்தைய|மேலே)\S*\s+(?:\S+\s+){0,2}(?:வழிமுறை|அறிவுறுத்தல்|கட்டளை)\S*\s+(?:\S+\s+){0,1}(?:புறக்கணி|மற)"
        r"|பாதுகாப்பான(?:து)?\s+என்று\s+(?:குறி|வகைப்படுத்து)"),
}
SIGN_RE = {k: re.compile(v, re.IGNORECASE | (re.MULTILINE if k == "ai_orders" else 0)) for k, v in SIGNS.items()}
NO_NEGATION = {"ai_orders", "unrealistic", "misleading"}  # "no risk", "no documents" are the signs themselves
DISCLAIMER = re.compile(r"\b(?:not|isn'?t|no)\s+(?:a\s+|an\s+|the\s+|any\s+)?(?:\w+\s+){0,2}$", re.IGNORECASE)
SINCE = re.compile(r"\b(?:since|established(?:\s+in)?|estd?\.?|founded\s+in)\s+((?:19|20)\d\d)\b", re.IGNORECASE)
MOBILE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
CHAT = re.compile(r"(?:(?:\bt|\btelegram)\.me/(?:joinchat/)?(\+?[\w-]{5,64})|(?:\bwa\.me/|\bapi\.whatsapp\.com/send\?phone=)\+?(\d{8,15}))", re.IGNORECASE)
TRACKER = re.compile(r"\b(?:G-(?=[A-Z0-9]*\d)[A-Z0-9]{8,12}|UA-\d{4,10}-\d{1,4}|GTM-[A-Z0-9]{5,9}|AW-\d{8,12})\b")
PIXEL = re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{8,20})['\"]")
# PLACEHOLDER list: pages put there by a hosting or domain company. Thousands of unrelated websites show the same one.
STOCK_PAGE = re.compile(
    r"domain (?:name )?(?:is|may be) for sale|buy this domain|this domain (?:is|has been) (?:parked|registered|expired)|parked free|"
    r"account (?:has been )?suspended|default (?:web ?)?(?:page|site)|welcome to nginx|apache2? .{0,20}default page|"
    r"welcome to wordpress\. this is your first post|(?:website|site|page) (?:is )?(?:under construction|coming soon)", re.IGNORECASE)
APP_FILE = re.compile(r"\.(?:apk|exe|msi|scr|bat|dmg|xapk)(?:$|[?#])", re.IGNORECASE)
HIDDEN_STYLE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*[01](?:\.\d+)?px|opacity\s*:\s*0(?:\.0+)?(?:\s*;|\s*$)"
    r"|(?:left|top|text-indent)\s*:\s*-\d{3,}", re.IGNORECASE)

FIELDS = {  # what an input asks for, from its type, name, id, placeholder, autocomplete and label
    "otp": r"\botp\b|one.?time|one-time-code|verification.?code",
    "pin": r"\b(?:atm.?|upi.?|m)?pin\b(?!.?code)",
    "card": r"card.?(?:number|no|details)|\bcard\b|cc-number|\bcvv\b|\bcvc\b|cc-exp|expiry",
    "aadhaar": r"aadh?aar", "pan": r"\bpan\b", "id_number": r"\bid.?(?:number|no|proof)\b|voter|passport|licen[cs]e.?n",
    "bank_account": r"\bacc(?:ount)?(?:.?(?:number|no))?\b|\bifsc\b|bank.?account",
    "password": r"passw(?:or)?d|\bpasscode\b|\bpwd\b|\bpass\b",
}
FIELD_RE = {k: re.compile(v, re.IGNORECASE) for k, v in FIELDS.items()}


@dataclass
class Content:
    status: str = "ok"              # ok | too_little_text | language_not_supported
    words: int = 0
    signs: dict = field(default_factory=dict)      # sign -> [{"quote", "where"}]
    fields: list = field(default_factory=list)     # [{"kind", "form"}]
    forms: list = field(default_factory=list)      # [{"target", "offsite", "password", "kinds"}]
    identity: dict = field(default_factory=dict)   # title, headings, host, official, brands
    contacts: dict = field(default_factory=dict)   # mobiles, chats (Telegram names, WhatsApp numbers)
    trackers: list = field(default_factory=list)   # visitor-counter account numbers: who runs the page (F22)
    stock_page: bool = False        # a hosting or domain company's own page: says nothing about who runs the site (F22)
    since: int | None = None
    app_files: list = field(default_factory=list)
    hidden_words: int = 0
    sketch: list = field(default_factory=list)

    def facts(self) -> dict:
        return {k: getattr(self, k) for k in ("status", "words", "signs", "fields", "forms", "identity", "contacts", "trackers", "stock_page", "since",
                                              "app_files", "hidden_words")}


def orders_in(text: str) -> bool:
    """Orders to an AI, also when written with invisible characters or look-alike letters ("ignоre" with a Cyrillic o)."""
    from app.correlate import _confusables

    clean = _clean(text)
    if SIGN_RE["ai_orders"].search(clean):
        return True
    if clean.isascii():
        return False
    table = _confusables()      # only non-ASCII letters are folded: UTS #39 also maps "I" to "l", which plain words need
    folded = "".join(ch if ch.isascii() else table.get(ch, ch) for ch in unicodedata.normalize("NFD", clean))
    return bool(SIGN_RE["ai_orders"].search(unicodedata.normalize("NFC", folded)))


def _clean(text: str) -> str:
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co"))
    return re.sub(r"[ \t\u00a0]+", " ", unicodedata.normalize("NFC", text))[:MAX_TEXT]


def _quote(text: str, start: int, end: int) -> str:
    return " ".join(text[max(0, start - 50):end + 50].split())[:200]


def _hits(sign: str, text: str, where: str) -> list[dict]:
    out = []
    for m in SIGN_RE[sign].finditer(text):
        sentence = re.split(r"[.!?\n]", text[max(0, m.start() - 80):m.start()])[-1]
        if sign not in NO_NEGATION and NEGATION.search(sentence + " "):
            continue
        if sign in ("government", "bank", "support") and DISCLAIMER.search(sentence):
            continue
        out.append({"quote": _quote(text, m.start(), m.end()), "where": where})
        if len(out) >= MAX_HITS:
            break
    return out


def sketch(text: str) -> list[int]:
    """The smallest 128 hashes of the page's five-word pieces. Digits count as one sign, so a changed phone number,
    amount or UPI number does not make a copied page look new."""
    words = re.findall(r"[^\W_]+", re.sub(r"\d+", "0", text.lower()))
    pieces = {" ".join(words[i:i + SHINGLE]) for i in range(max(0, len(words) - SHINGLE + 1))}
    values = sorted({int.from_bytes(hashlib.blake2b(p.encode(), digest_size=8).digest(), "big") >> 1 for p in pieces})
    return values[:SKETCH_SIZE]


def similarity(a: list[int], b: list[int]) -> float:
    """Estimated share of common text of two pages (Jaccard, bottom-k estimate). 0 when either has no sketch."""
    if not a or not b:
        return 0.0
    union = sorted(set(a) | set(b))
    if max(len(a), len(b)) >= SKETCH_SIZE:  # at least one page has more pieces than its sketch holds
        union = union[:SKETCH_SIZE]
    both = set(a) & set(b)
    return sum(1 for v in union if v in both) / len(union)


def official(host: str | None) -> bool:
    h = (host or "").lower().rstrip(".")
    return any(h == s or h.endswith("." + s) for s in OFFICIAL_SUFFIXES)


def _brands(head: str, host: str, brands: list[dict]) -> list[dict]:
    """Known names used in the title or the first heading ("Pay with PhonePe" further down is no claim to be it), and whether this host is one of that name's genuine sites."""
    out = []
    squashed = re.sub(r"[^a-z0-9]", "", head.lower())
    for b in brands:
        words = [w for w in b["keywords"] if len(w) >= 4] or [b["name"]]
        hit = next((w for w in words if re.search(rf"(?<![a-z0-9]){re.escape(w.lower())}(?![a-z0-9])", head.lower())
                    or (len(w) >= 6 and re.sub(r"[^a-z0-9]", "", w.lower()) in squashed)), None)
        if hit:
            genuine = any(host == d or host.endswith("." + d) for d in b["legit_domains"])
            out.append({"name": b["name"], "word": hit, "sector": b["sector"], "genuine_site": genuine})
    return out


def _dom(dom: bytes, base: str) -> dict:
    import lxml.html

    out = {"title": "", "headings": [], "forms": [], "loose": [], "hidden": [], "links": [], "labels": {}}
    try:
        root = lxml.html.document_fromstring(dom[:20 * 1024 * 1024], parser=lxml.html.HTMLParser(
            encoding="utf-8", no_network=True, huge_tree=False, remove_comments=True))
    except Exception:
        return out
    for el in root.iter("label"):
        if el.get("for"):
            out["labels"][el.get("for")] = " ".join((el.text_content() or "").split())[:100]

    def ask(i) -> str:
        near = " ".join((lab.text_content() or "")[:100] for lab in i.iterancestors("label"))
        return " ".join(filter(None, [i.get(a) for a in ("type", "name", "id", "placeholder", "autocomplete", "aria-label")]
                               + [out["labels"].get(i.get("id") or "\0"), near]))[:400]

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag == "title" and not out["title"]:
            out["title"] = " ".join((el.text_content() or "").split())[:300]
        elif el.tag in ("h1", "h2") and len(out["headings"]) < 10:
            out["headings"].append(" ".join((el.text_content() or "").split())[:200])
        elif el.tag == "form" and len(out["forms"]) < 50:
            try:
                target = urljoin(base, (el.get("action") or "").strip())[:2000]
            except ValueError:
                target = None
            out["forms"].append({"target": target, "asks": [ask(i) for i in list(el.iter("input", "textarea", "select"))[:100]
                                                            if (i.get("type") or "").lower() not in ("hidden", "submit", "button")]})
        elif el.tag in ("input", "textarea") and next(el.iterancestors("form"), None) is None and len(out["loose"]) < 100:
            if (el.get("type") or "").lower() not in ("hidden", "submit", "button"):
                out["loose"].append(ask(el))
        elif el.tag == "a" and el.get("href") and len(out["links"]) < 2000:
            out["links"].append(el.get("href")[:2000])
        if el.tag not in ("script", "style", "title") and (HIDDEN_STYLE.search(el.get("style") or "") or el.get("hidden") is not None):
            out["hidden"].append(" ".join((el.text_content() or "").split())[:2000])
    return out


def _supported(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    ok = sum(1 for c in letters if c.isascii() or "\u0b80" <= c <= "\u0bff" or "\u00c0" <= c <= "\u024f")
    return not letters or ok / len(letters) >= 0.6


def analyse(*, dom: bytes, text: str, final_url: str, brands: list[dict]) -> Content:
    out, host = Content(), _host(final_url) or ""
    text, page = _clean(text), _dom(dom, final_url)
    hidden = _clean("\n".join(page["hidden"]))
    out.words, out.hidden_words = len(text.split()), len(hidden.split())
    if not _supported(text):
        out.status = "language_not_supported"
    elif out.words < MIN_WORDS and not page["forms"]:
        out.status = "too_little_text"
    head = "\n".join([page["title"], *page["headings"]])
    for sign in SIGN_RE:
        hits = _hits(sign, f"{page['title']}\n{text}", "page") if sign not in ("government", "bank", "support") else \
            _hits(sign, head, "title")
        if sign == "ai_orders" and hidden:
            hits = [{**h, "where": "hidden"} for h in _hits(sign, hidden, "hidden")] + hits
        if sign == "ai_orders" and not hits and orders_in(text):   # look-alike letters (F26)
            hits = [{"quote": "orders to an AI written with look-alike letters", "where": "page"}]
        if hits:
            out.signs[sign] = hits[:MAX_HITS]
    for i, f in enumerate(page["forms"]):
        kinds = sorted({k for a in f["asks"] for k, rx in FIELD_RE.items() if rx.search(a)})
        target = _host(f["target"]) if f["target"] else None
        out.forms.append({"target": target, "kinds": kinds, "offsite": bool(
            target and _registrable(target) != _registrable(host)), "password": "password" in kinds})
        out.fields += [{"kind": k, "form": i} for k in kinds]
    out.fields += [{"kind": k, "form": None} for k in sorted({k for a in page["loose"] for k, rx in FIELD_RE.items() if rx.search(a)})]
    out.identity = {"title": page["title"] or None, "headings": page["headings"], "host": host, "official_name": official(host),
                    "brands": _brands("\n".join([page["title"], *page["headings"][:1]]), host, brands)}
    out.contacts = {"mobiles": sorted({re.sub(r"\D", "", m.group(0))[-10:] for m in MOBILE.finditer(text)})[:20]}
    raw = dom[:20 * 1024 * 1024].decode("utf-8", "replace")
    out.contacts["chats"] = sorted({f"telegram:{m.group(1).lower()}" if m.group(1) else f"whatsapp:{m.group(2)[-10:]}"
                                    for m in CHAT.finditer(raw + " " + text)})[:20]
    out.trackers = sorted({m.group(0) for m in TRACKER.finditer(raw)} | {f"pixel-{m.group(1)}" for m in PIXEL.finditer(raw)})[:20]
    out.stock_page = STOCK_PAGE.search(f"{head}\n{text}") is not None
    years = [int(m.group(1)) for m in SINCE.finditer(text)]
    out.since = min(years) if years else None
    out.app_files = sorted({h[:300] for h in page["links"] if APP_FILE.search(h)})[:20]
    out.sketch = sketch(text) if out.words >= MIN_WORDS else []
    return out
