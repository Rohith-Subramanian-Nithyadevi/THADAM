"""Payment intelligence (F17, PS (g), DECISIONS C35).

Passive: reads only the files one website visit already saved (page HTML, visible text, screenshot, request list).
Nothing is clicked, submitted or paid. A payment link found on the page may get one ordinary visit of its own landing
page (capture job, reason `payment_link`, GET only); links on that page are not followed further.

analyse() is a pure function of those files plus the gateway list. It finds the 14 PS payment modes, UPI IDs, bank
accounts, wallets and QR codes, each with where it was seen:
  text     in the page's visible text
  dom      in the page's HTML (a link, a form, a script address)
  request  an address the page loaded from
  qr       inside a QR code (exact: a QR carries its own error check)
  ocr      read from a picture with Tesseract; best effort, always with a confidence, never treated as certain
Every value here comes from an untrusted page: it is data, never an instruction, and is shown as text only.
"""

from __future__ import annotations

import base64
import binascii
import csv
import io
import logging
import re
import subprocess
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

log = logging.getLogger("thadam.payments")

ANALYSER_VERSION = "payments-2026.12.15"
TICK_LOCK = 0x7468_6164_0017
MAX_TEXT = 200_000
MAX_LINKS = 3  # payment links of one page that get a visit of their landing page
MAX_QR = 20
MAX_PIXELS = 60_000_000
OCR_TIMEOUT = 90
OCR_MIN_CONFIDENCE = 60  # percent, the weakest word of the value (PLACEHOLDER)

MODES = (  # code, exact PS (g) words, Tamil (DRAFT)
    ("upi", "UPI", "UPI"),
    ("upi_qr", "UPI QR", "UPI QR"),
    ("bank_transfer", "Bank account transfer", "வங்கிக் கணக்குப் பரிமாற்றம்"),
    ("imps_neft_rtgs", "IMPS/NEFT/RTGS", "IMPS/NEFT/RTGS"),
    ("card", "Debit/Credit Card", "டெபிட்/கிரெடிட் அட்டை"),
    ("net_banking", "Net Banking", "இணைய வங்கிச் சேவை"),
    ("gateway", "Payment gateway", "கட்டண நுழைவாயில்"),
    ("wallet", "Wallets", "மின்-பணப்பைகள்"),
    ("crypto", "Cryptocurrency/virtual digital assets", "கிரிப்டோ/மெய்நிகர் டிஜிட்டல் சொத்துகள்"),
    ("gift_card", "Gift cards/vouchers", "பரிசு அட்டைகள்/வவுச்சர்கள்"),
    ("payment_link", "Payment links", "கட்டண இணைப்புகள்"),
    ("qr", "QR-code based payments", "QR குறியீட்டுக் கட்டணங்கள்"),
    ("international", "International payment methods", "சர்வதேசக் கட்டண முறைகள்"),
    ("other", "Other payment mechanisms", "பிற கட்டண முறைகள்"),
)
MODE_CODES = tuple(m[0] for m in MODES)

# A word counts only when the page asks for money near it or it names a payment method by itself.
WORDS = {
    "upi": r"\b(?:upi|bhim|google\s?pay|g\s?pay|phone\s?pe)\b|யுபிஐ",
    "bank_transfer": r"\b(?:bank\s+(?:account\s+)?transfer|account\s+transfer|direct\s+deposit\s+to\s+(?:our\s+)?(?:bank\s+)?account)\b"
                     r"|வங்கிக்?\s?கணக்கு",
    "imps_neft_rtgs": r"\b(?:imps|neft|rtgs)\b",
    "card": r"\b(?:debit|credit)(?:\s*/\s*(?:debit|credit))?\s+cards?\b|\bvisa\s*/\s*mastercard\b|\brupay\b",
    "net_banking": r"\b(?:net|internet)\s?banking\b",
    "wallet": r"\b(?:e-?wallets?|mobile\s+wallets?|paytm\s+wallet|amazon\s?pay|mobikwik|freecharge)\b",
    "crypto": r"\b(?:bitcoin|btc|usdt|tether|ethereum|eth|trc-?20|erc-?20|crypto(?:currency)?|binance)\b|கிரிப்டோ",
    "gift_card": r"\b(?:gift\s?cards?|(?:play|itunes|steam|amazon|gift)\s+(?:vouchers?|cards?|codes?)|voucher\s+codes?)\b"
                 r"|பரிசு\s?அட்டை",
    "international": r"\b(?:paypal|western\s+union|moneygram|swift(?:\s+code)?|sepa|wise\s+transfer|skrill|neteller|"
                     r"international\s+(?:cards?|payments?))\b",
    "other": r"\b(?:cash\s+deposit|cash\s+on\s+delivery|money\s+order|pay\s?later|cheque|demand\s+draft)\b",
}
WORDS_RE = {k: re.compile(v, re.IGNORECASE) for k, v in WORDS.items()}
MONEY = re.compile(r"\b(?:pay(?:ment|able|ing|s)?|paid|deposit|transfer|send|remit|recharge|fees?|charges?|checkout|"
                   r"buy|order|unlock|rs\.?|inr|accept(?:ed|s)?)\b|₹|கட்டண|செலுத்த|பணம்", re.IGNORECASE)
NEGATION = re.compile(r"\b(?:never|not|don'?t|do\s+not|no|without|beware|avoid|won'?t|scams?|fraud(?:sters?)?)\b[^.!?\n]{0,60}$",
                      re.IGNORECASE)
STRONG = {"imps_neft_rtgs", "net_banking", "bank_transfer"}  # payment words in themselves: no money word needed nearby
LINK_WORDS = re.compile(r"\b(?:pay|payment|checkout|deposit|recharge|donate|paynow|buy\s?now|complete\s+(?:the\s+)?order)\b|கட்டண|செலுத்த",
                        re.IGNORECASE)
PAY_PATH = re.compile(r"(?:^|[/_.-])(?:pay|payment|payments|checkout|paynow|pg|gateway|deposit)(?:[/_.?-]|$)", re.IGNORECASE)
PAY_HOST = re.compile(r"(?:^|[.-])(?:[a-z0-9]*pay[a-z0-9]*|checkout|pg|gateway)(?:[.-]|$)", re.IGNORECASE)
NAME_LABEL = re.compile(
    r"(?:account\s*(?:holder(?:'?s)?)?\s*name|a/c\s*name|beneficiary(?:\s*name)?|payee(?:\s*name)?|in\s+(?:the\s+)?name\s+of|"
    r"கணக்கு\s*பெயர்|பெயர்)\s*[:\-–]?\s*(?P<n>[^\n\r,;|()]{2,80})", re.IGNORECASE)
TAGS = re.compile(r"\(?\s*SYNTHETIC\s*\)?", re.IGNORECASE)


@dataclass(frozen=True)
class Gateway:
    id: int
    name: str
    domains: tuple[str, ...]
    status: str  # rbi_authorised, i4c_illegal_watchlist, unlisted


@dataclass
class Finding:
    mode: str
    extractor: str
    value_type: str | None = None  # upi_vpa, bank_account, ifsc, crypto_wallet, payment_link
    value: str | None = None
    beneficiary: str | None = None
    gateway_id: int | None = None
    gateway_domain: str | None = None
    qr_fields: dict | None = None
    qr_png: bytes | None = None
    confidence: float | None = None
    quote: str | None = None


@dataclass
class Scan:
    findings: list[Finding] = field(default_factory=list)
    claims: dict = field(default_factory=dict)
    links: list[str] = field(default_factory=list)  # payment links worth one visit of their landing page
    problems: list[str] = field(default_factory=list)
    ocr_ran: bool = False
    qr_seen: int = 0


# ------------------------------------------------------------------ small helpers

def _registrable(host: str | None) -> str | None:
    from app.correlate import domain_parts

    if not host:
        return None
    try:
        p = domain_parts(host)
    except Exception:
        p = None
    return p.registrable if p else host.lower()


def _host(url: str | None) -> str | None:
    try:
        return (urlsplit(url or "").hostname or "").lower() or None
    except ValueError:
        return None


def _quote(text: str, start: int, end: int) -> str:
    return " ".join(text[max(0, start - 60):end + 60].split())[:200]


def gateway_of(host: str | None, gateways: list[Gateway]) -> Gateway | None:
    if not host:
        return None
    for g in gateways:
        if any(host == d or host.endswith("." + d) for d in g.domains):
            return g
    return None


def upi_fields(text: str) -> dict | None:
    """The fields of a upi://pay link. Only the known parameter names, each at most 200 characters."""
    if not re.match(r"^\s*upi://", text, re.IGNORECASE):
        return None
    _, _, query = text.strip().partition("?")
    out = {}
    for k, v in parse_qsl(query, keep_blank_values=False)[:40]:
        k = k.lower()
        if k in ("pa", "pn", "mc", "tr", "tid", "tn", "am", "mam", "cu", "url", "mode", "orgid") and k not in out:
            out[k] = v.strip()[:200]
    if "pa" in out:
        out["pa"] = out["pa"].lower()
    return out


# ------------------------------------------------------------------ the page's HTML

def read_dom(dom: bytes, base: str) -> dict:
    """Links, forms, frames, scripts and inline pictures. Broken HTML gives what could be read."""
    import lxml.html

    out = {"links": [], "targets": [], "images": [], "title": "", "site_name": ""}
    try:
        root = lxml.html.document_fromstring(dom[:20 * 1024 * 1024], parser=lxml.html.HTMLParser(
            encoding="utf-8", no_network=True, huge_tree=False, remove_comments=True))
    except Exception:
        return out

    def full(v):
        try:
            return urljoin(base, v.strip())[:4000]
        except ValueError:
            return None

    for el in root.iter("a", "form", "iframe", "script", "img", "title", "meta", "button"):
        if el.tag == "a" and el.get("href"):
            url = full(el.get("href"))
            if url:
                out["links"].append((url, " ".join((el.text_content() or "").split())[:200]))
        elif el.tag == "form" and el.get("action"):
            out["targets"].append(("form", full(el.get("action"))))
        elif el.tag in ("iframe", "script") and el.get("src"):
            out["targets"].append((el.tag, full(el.get("src"))))
        elif el.tag == "img" and (el.get("src") or "").startswith("data:image/"):
            _, _, b64 = el.get("src").partition(",")
            try:
                out["images"].append(base64.b64decode(b64[:4_000_000], validate=False))
            except (binascii.Error, ValueError):
                pass
        elif el.tag == "title" and not out["title"]:
            out["title"] = " ".join((el.text_content() or "").split())[:300]
        elif el.tag == "meta" and (el.get("property") or el.get("name") or "").lower() == "og:site_name":
            out["site_name"] = (el.get("content") or "").strip()[:200]
    out["links"] = out["links"][:2000]
    out["images"] = out["images"][:50]
    return out


# ------------------------------------------------------------------ pictures: QR codes and OCR

def _image(data: bytes):
    import warnings

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        # Pillow itself warns above MAX_IMAGE_PIXELS, before it decodes anything; the filter turns that into an error.
        return Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP", "BMP")).convert("RGB")


def read_qr(data: bytes) -> list[tuple[str, bytes]]:
    """(text, PNG cut-out) of every QR code in one picture."""
    import zxingcpp

    img = _image(data)
    out = []
    for b in zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.QRCode)[:MAX_QR]:
        if not b.valid:
            continue
        p = b.position
        xs = [q.x for q in (p.top_left, p.top_right, p.bottom_left, p.bottom_right)]
        ys = [q.y for q in (p.top_left, p.top_right, p.bottom_left, p.bottom_right)]
        pad = 12
        box = (max(0, min(xs) - pad), max(0, min(ys) - pad), min(img.width, max(xs) + pad), min(img.height, max(ys) + pad))
        buf = io.BytesIO()
        img.crop(box).save(buf, "PNG")
        out.append((b.text[:4000], buf.getvalue()))
    return out


def read_ocr(data: bytes) -> list[tuple[str, int]] | None:
    """Lines of text in a picture: (line, lowest word confidence 0-100). None when Tesseract could not run."""
    buf = io.BytesIO()
    _image(data).save(buf, "PNG")
    try:
        done = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng+tam", "--psm", "11", "tsv"],
                              input=buf.getvalue(), capture_output=True, timeout=OCR_TIMEOUT, check=True)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("OCR did not run (%s)", exc.__class__.__name__)
        return None
    lines: dict[tuple, list[tuple[str, int]]] = {}
    for r in csv.DictReader(io.StringIO(done.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        word = (r.get("text") or "").strip()
        try:
            conf = int(float(r.get("conf") or -1))
        except ValueError:
            continue
        if word and conf >= 0:
            lines.setdefault((r.get("block_num"), r.get("par_num"), r.get("line_num")), []).append((word, conf))
    return [(" ".join(w for w, _ in ws), min(c for _, c in ws)) for ws in lines.values()]


# ------------------------------------------------------------------ what the site says it is

NATURES = {
    "government": r"\b(?:government|govt|ministry|department|subsidy|yojana|scheme|challan|aadhaar|municipal)\b|அரசு",
    "bank": r"\b(?:bank|kyc|net\s?banking|loans?|nbfc|credit\s+score)\b|வங்கி",
    "shop": r"\b(?:shop|store|sale|% off|discount|order|cart|delivery|buy)\b",
    "investment": r"\b(?:trading|invest(?:ment)?|returns?|profit|stocks?|forex)\b|முதலீடு",
    "job": r"\b(?:jobs?|work\s+from\s+home|recruit(?:ment)?|salary|tasks?)\b|வேலை",
}
NATURE_RE = {k: re.compile(v, re.IGNORECASE) for k, v in NATURES.items()}


def claims(title: str, site_name: str, text: str, host: str) -> dict:
    head = f"{title}\n{site_name}\n{text[:600]}"
    return {"title": title[:200] or None, "site_name": site_name[:200] or None, "host": host,
            "nature": [k for k, rx in NATURE_RE.items() if rx.search(head)]}


# ------------------------------------------------------------------ the analysis

def analyse(*, dom: bytes, text: str, screenshot: bytes | None, requests: list[str], final_url: str,
            elements: dict | None, gateways: list[Gateway], qr=read_qr, ocr=read_ocr) -> Scan:
    from app.extract import extract_text

    scan = Scan()
    text = text[:MAX_TEXT]
    site_host = _host(final_url) or ""
    site = _registrable(site_host)
    page = read_dom(dom, final_url)
    scan.claims = claims(page["title"], page["site_name"], text, site_host)
    low = text.lower()
    scan.claims["gateways_named"] = [g.name for g in gateways if TAGS.sub("", g.name).strip().lower() in low]
    elements = elements if isinstance(elements, dict) else {}
    seen: set[tuple] = set()

    def add(f: Finding) -> None:
        key = (f.mode, f.value_type, f.value, f.gateway_domain, (f.qr_fields or {}).get("pa"), f.extractor == "qr")
        if key not in seen and len(scan.findings) < 500:
            seen.add(key)
            scan.findings.append(f)

    # 1. Payment identifiers in the visible text, with the name written next to them.
    names = [(m.start(), m["n"].strip(" .:-")) for m in NAME_LABEL.finditer(text)]

    def near_name(pos: int | None) -> str | None:
        if pos is None:
            return None
        close = [(abs(p - pos), n) for p, n in names if abs(p - pos) <= 250]
        return min(close)[1][:200] if close else None

    modes = {"upi_vpa": "upi", "bank_account": "bank_transfer", "ifsc": "bank_transfer", "crypto_wallet": "crypto",
             "payment_link": "payment_link"}
    known: set[tuple[str, str]] = set()
    for f in extract_text(text[:40_000]):
        if f.type in modes:
            known.add((f.type, f.value))
            at = f.start
            add(Finding(modes[f.type], "text", f.type, f.value,
                        beneficiary=near_name(at) if f.type in ("upi_vpa", "bank_account") else None,
                        quote=_quote(text, at, f.end) if at is not None else f.display[:200]))

    # 2. Payment words, unless the sentence warns against them.
    for mode, rx in WORDS_RE.items():
        for m in rx.finditer(text):
            before, after = text[max(0, m.start() - 80):m.start()], text[m.end():m.end() + 80]
            if NEGATION.search(before):
                continue
            if mode in STRONG or MONEY.search(before + m.group() + after):
                add(Finding(mode, "text", quote=_quote(text, m.start(), m.end())))
                break
    if elements.get("card"):
        add(Finding("card", "dom", quote=f"{elements['card']} card number field(s) on the page"))

    # 3. Gateways: payment addresses the page loads, frames or sends its form to.
    def gateway(url: str | None, how: str) -> bool:
        host = _host(url)
        if not host or _registrable(host) == site:
            return False
        g = gateway_of(host, gateways)
        if g is None and not (PAY_HOST.search(host) or (how != "request" and PAY_PATH.search(urlsplit(url).path or ""))):
            return False
        add(Finding("gateway", "request" if how == "request" else "dom", gateway_id=g.id if g else None,
                    gateway_domain=host, quote=f"{how}: {url}"[:200]))
        return True

    for how, url in page["targets"]:
        gateway(url, how)
    for url in requests[:5000]:
        gateway(url, "request")

    # 4. Payment links.
    for url, label in page["links"]:
        fields = upi_fields(url)
        if fields is not None:
            if fields.get("pa"):
                known.add(("upi_vpa", fields["pa"]))
                add(Finding("upi", "dom", "upi_vpa", fields["pa"], beneficiary=fields.get("pn"), qr_fields=None,
                            quote=f"link: {label}"[:200]))
                add(Finding("payment_link", "dom", "payment_link", f"upi://pay?pa={fields['pa']}", quote=label or None))
            continue
        host = _host(url)
        if urlsplit(url).scheme not in ("http", "https") or not host or url.split("#")[0] == final_url.split("#")[0]:
            continue
        g = gateway_of(host, gateways)
        if g or LINK_WORDS.search(label) or PAY_PATH.search(urlsplit(url).path or "") or \
                (_registrable(host) != site and PAY_HOST.search(host)):
            url = url.split("#")[0][:2048]
            add(Finding("payment_link", "dom", "payment_link", url, gateway_id=g.id if g else None, gateway_domain=host,
                        quote=f"link: {label}"[:200]))
            if g:
                gateway(url, "link")  # a gateway we can name needs no visit
            elif url not in scan.links and len(scan.links) < MAX_LINKS:
                scan.links.append(url)

    # 5. QR codes: in the screenshot and in pictures written into the page.
    pictures = ([screenshot] if screenshot else []) + page["images"]
    for data in pictures:
        try:
            codes = qr(data)
        except Exception as exc:  # a broken or hostile picture: noted, never a crash
            scan.problems.append(f"QR reading: {exc.__class__.__name__}"[:200])
            continue
        for value, png in codes:
            scan.qr_seen += 1
            fields = upi_fields(value)
            if fields is not None:
                pa = fields.get("pa")
                if pa:
                    known.add(("upi_vpa", pa))
                add(Finding("upi_qr", "qr", "upi_vpa" if pa else None, pa, beneficiary=fields.get("pn"), qr_fields=fields,
                            qr_png=png, confidence=1.0, quote=value[:200]))
                add(Finding("qr", "qr", "upi_vpa" if pa else None, pa, beneficiary=fields.get("pn"), qr_fields=fields,
                            qr_png=png, confidence=1.0))
                if pa:
                    add(Finding("upi", "qr", "upi_vpa", pa, beneficiary=fields.get("pn"), confidence=1.0))
                continue
            wallet = next((f for f in extract_text(value[:400]) if f.type == "crypto_wallet"), None)
            link = value if re.match(r"^https?://", value, re.IGNORECASE) else None
            if wallet:
                known.add(("crypto_wallet", wallet.value))
                add(Finding("crypto", "qr", "crypto_wallet", wallet.value, confidence=1.0, quote=value[:200]))
            if wallet or (link and (PAY_PATH.search(urlsplit(link).path or "") or gateway_of(_host(link), gateways))):
                add(Finding("qr", "qr", "crypto_wallet" if wallet else "payment_link", wallet.value if wallet else link[:2048],
                            qr_fields={"text": value[:400]}, qr_png=png, confidence=1.0, quote=value[:200]))

    # 6. Pictures of text: identifiers the page shows only as an image.
    if screenshot:
        try:
            lines = ocr(screenshot)
        except Exception as exc:
            lines = None
            scan.problems.append(f"OCR: {exc.__class__.__name__}"[:200])
        scan.ocr_ran = lines is not None
        if lines is None and not scan.problems:
            scan.problems.append("OCR did not run")
        plain = re.sub(r"\W+", "", text).lower()
        for i, (line, conf) in enumerate(lines or []):
            for f in extract_text(line[:2000]):
                if f.type not in modes or (f.type, f.value) in known or conf < OCR_MIN_CONFIDENCE \
                        or re.sub(r"\W+", "", f.value).lower() in plain:
                    continue
                known.add((f.type, f.value))
                around = "\n".join(x for x, _ in lines[max(0, i - 3):i + 4])
                name = NAME_LABEL.search(around)
                add(Finding(modes[f.type], "ocr", f.type, f.value, beneficiary=name["n"].strip(" .:-")[:200] if name else None,
                            confidence=round(conf / 100, 3), quote=line[:200]))
    return scan


def har_urls(raw: bytes) -> list[str]:
    import json

    try:
        entries = json.loads(raw)["log"]["entries"]
        return [e["request"]["url"][:4000] for e in entries if isinstance(e["request"]["url"], str)][:5000]
    except Exception:
        return []
