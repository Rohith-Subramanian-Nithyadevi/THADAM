"""Lays out a complaint report (F30): report data -> DOCX -> PDF. Runs in the doc-worker only.

The data comes from app/reportmodel.py and is only arranged here; nothing is read from the database. The tables and paragraphs are
written straight as WordprocessingML: a report has hundreds of rows, and python-docx needs seconds for that. python-docx still makes the
file, its styles and the pictures. Suspect addresses are plain text, never links.
"""

from __future__ import annotations

import io
import logging
import re
import warnings
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from app import documents
from app.reportmodel import ist
from app.reporttext import CLASSIFICATION, OFFICE, words

log = logging.getLogger("thadam.report")

LOGO = "tn-cyber-crime-wing-logo.png"
BRANDING = Path(__file__).resolve().parents[1] / "branding"
CONVERT_SECONDS = 60
MONO = "DejaVu Sans Mono"
WIDTH = 17.0                    # cm between the margins
MAX_WIDTH_PX, TALLEST = 1600, 1.25   # a longer page picture is cut (and says so): shrunk whole, nobody could read it
WATERMARK = "SYNTHETIC - TEST DATA"
INK, INK2, LINE, HEAD, LABEL = "17171A", "52525A", "C9C9CE", "ECECEF", "F6F6F7"
BAD, MID, OK, UNKNOWN = "A01C2C", "8A3C00", "2F5A12", "4A4A52"
NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
# style -> (colour, bold, size change in half-points, highlight behind the word, monospace)
LOOKS = {"normal": (None, 0, 0, None, 0), "strong": (None, 1, 0, None, 0), "muted": (INK2, 0, -1, None, 0), "ta": (INK2, 0, -1, None, 0),
         "mono": (None, 0, -1, None, 1), "bad": (BAD, 1, 0, None, 0), "warn": (MID, 1, 0, None, 0), "good": (OK, 1, 0, None, 0),
         "unknown": (UNKNOWN, 1, 0, None, 0),
         "level-critical": ("FFFFFF", 1, 0, "6E0F1C", 0), "level-high": ("FFFFFF", 1, 0, BAD, 0), "level-medium": (MID, 1, 0, "FBE3CC", 0),
         "level-low": (OK, 1, 0, "E2EFD8", 0), "level-unknown": (UNKNOWN, 1, 0, "E4E4E8", 0)}


def clean(s: str) -> str:
    """Characters a document may not hold, and direction marks that make text read backwards, become visible codes."""
    out = []
    for ch in s.replace("\r\n", "\n").replace("\t", " "):
        n = ord(ch)
        odd = (n < 32 and ch != "\n") or 0x7F <= n <= 0x9F or 0xD800 <= n <= 0xDFFF or 0xFFFE <= n <= 0xFFFF or 0x202A <= n <= 0x202E \
            or 0x2066 <= n <= 0x2069 or n in (0x200E, 0x200F, 0x061C)
        out.append(f"[U+{n:04X}]" if odd else ch)
    return "".join(out)


# ------------------------------------------------------------------ paragraphs and tables as XML

def _run(text: str, look: str = "normal", half: int = 20) -> str:
    colour, bold, change, back, mono = LOOKS.get(look, LOOKS["normal"])
    if change:
        half = max(16, half + change)
    pr = f'<w:rFonts w:ascii="{MONO}" w:hAnsi="{MONO}"/>' if mono else ""
    pr += "<w:b/><w:bCs/>" if bold else ""
    pr += f'<w:color w:val="{colour}"/>' if colour else ""
    pr += f'<w:sz w:val="{half}"/><w:szCs w:val="{half}"/>'
    pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{back}"/>' if back else ""
    if back:
        text = f"\u00a0{text}\u00a0"
    parts = "<w:br/>".join(f'<w:t xml:space="preserve">{escape(x)}</w:t>' for x in clean(text).split("\n"))
    return f"<w:r><w:rPr>{pr}</w:rPr>{parts}</w:r>"


def _par(runs: str, *, style: str = "", keep: bool = False, before: int = 0, after: int = 0, left: int = 0, align: str = "", border: str = "") -> str:
    pr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep else "") + border + \
        f'<w:spacing w:before="{before}" w:after="{after}"/>' + (f'<w:ind w:left="{left}"/>' if left else "") + (f'<w:jc w:val="{align}"/>' if align else "")
    return f"<w:p><w:pPr>{pr}</w:pPr>{runs}</w:p>"


def _lines(v, lang: str, look: str = "normal") -> list[tuple[str, str]]:
    """A value as (text, style) lines. A list is one line per entry; a list inside a list is one line, joined."""
    if isinstance(v, dict) and "v" in v:
        look = v.get("s", look) if v.get("s") != "normal" else look
        return _lines(v["v"], lang, look) if isinstance(v["v"], (dict, list)) and not _joined(v["v"]) else [(words(v["v"], lang), look)]
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            if isinstance(x, dict) and x.get("s") == "ta" and lang != "ta":
                continue                                  # the Tamil meaning under a PS name; an English report needs the name only
            if isinstance(x, (list, tuple)):
                out.append((": ".join(words(y, lang) for y in x), look))
            else:
                out += _lines(x, lang, look)
        return out
    return [(words(v, lang), look)]


def _joined(v) -> bool:
    return isinstance(v, dict) and "v" not in v


def _cell(v, lang: str, width: float, *, half: int = 18, head: bool = False, fill: str | None = None, span: int = 1, look: str = "normal") -> str:
    """No "keep with next" in here: together with rows that may not split, LibreOffice 7.4 then loses the last rows of a table at some
    page positions (tests/test_report_pdf.py moves the text down step by step to watch for that)."""
    pars = "".join(_par(_run(t, "strong" if head else s, half), after=10) for t, s in _lines(v, lang, look)) or _par("")
    pr = f'<w:tcW w:w="{round(width * 567)}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + \
        (f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else "")
    return f"<w:tc><w:tcPr>{pr}</w:tcPr>{pars}</w:tc>"


def _table(rows: list[str], widths: list[float]) -> str:
    edge = "".join(f'<w:{x} w:val="single" w:sz="4" w:space="0" w:color="{LINE}"/>' for x in ("top", "left", "bottom", "right", "insideH", "insideV"))
    widths = [w * (WIDTH - 0.15) / WIDTH for w in widths]     # moved in by the cell margin: the frame lines up with the text
    return (f'<w:tbl {NS}><w:tblPr><w:tblW w:w="{round(sum(widths) * 567)}" w:type="dxa"/><w:tblInd w:w="85" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders>'
            '<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="40" w:type="dxa"/><w:left w:w="85" w:type="dxa"/>'
            '<w:bottom w:w="30" w:type="dxa"/><w:right w:w="85" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
            + "".join(f'<w:gridCol w:w="{round(w * 567)}"/>' for w in widths) + "</w:tblGrid>" + "".join(rows) + "</w:tbl>")


def _row(cells: str, *, head: bool = False, height: int = 0) -> str:
    return "<w:tr><w:trPr><w:cantSplit/>" + (f'<w:trHeight w:val="{height}" w:hRule="atLeast"/>' if height else "") + \
        ("<w:tblHeader/>" if head else "") + f"</w:trPr>{cells}</w:tr>"


def _fit(widths: list[float]) -> list[float]:
    k = WIDTH / sum(widths)
    return [w * k for w in widths]


def data_table(b: dict, lang: str) -> str:
    widths = _fit(b["widths"][lang] if isinstance(b["widths"], dict) else b["widths"])
    rows = [_row("".join(_cell(h, lang, w, head=True, fill=HEAD) for h, w in zip(b["head"], widths)), head=True)]
    for r in b["rows"]:
        if len(r) == 1:                                   # a group line over the whole width
            rows.append(_row(_cell(r[0], lang, WIDTH, look="strong", fill=LABEL, span=len(widths))))
        else:
            rows.append(_row("".join(_cell(v, lang, w) for v, w in zip(r, widths))))
    return _table(rows, widths)


def kv_table(b: dict, lang: str) -> str:
    if b.get("pairs"):                                    # two facts beside each other, to save height on the first page
        widths, rows = [3.1, 5.6, 3.1, 5.2], b["rows"]
        cells = [_cell(k, lang, 3.1, fill=LABEL, look="strong") + _cell(v, lang, 5.4) for k, v in rows]
        cells += [_cell("", lang, 3.1, fill=LABEL) + _cell("", lang, 5.4)] * (len(rows) % 2)
        return _table([_row(a + z) for a, z in zip(cells[::2], cells[1::2])], widths)
    widths = [5.0, WIDTH - 5.0]
    return _table([_row(_cell(k, lang, widths[0], fill=LABEL, look="strong") + _cell(v, lang, widths[1])) for k, v in b["rows"]], widths)


def sign_table(b: dict, lang: str) -> str:
    widths = [5.0, WIDTH - 5.0]
    return _table([_row(_cell(r[0], lang, widths[0], fill=LABEL, look="strong") + _cell("", lang, widths[1]), height=620) for r in b["rows"]], widths)


# ------------------------------------------------------------------ pictures

def _picture(data: bytes):
    from PIL import Image

    from app.payments import MAX_PIXELS

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            return Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP", "BMP")).convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None


def shrink(data: bytes) -> tuple[bytes, int, int, bool] | None:
    """A small JPEG copy for the page: (bytes, width, height, True when only the top part is shown). The stored file is never touched."""
    im = _picture(data)
    if im is None or min(im.size) < 1:
        return None
    if im.width > MAX_WIDTH_PX:
        im = im.resize((MAX_WIDTH_PX, max(1, round(im.height * MAX_WIDTH_PX / im.width))))
    cut = im.height > im.width * TALLEST
    if cut:
        im = im.crop((0, 0, im.width, int(im.width * TALLEST)))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82, optimize=True)
    return out.getvalue(), im.width, im.height, cut


def logo(folder: Path = BRANDING) -> bytes | None:
    """The Wing's logo exactly as the owner supplied it, or None. Nothing is ever drawn in its place."""
    try:
        data = (folder / LOGO).read_bytes()
    except OSError:
        log.warning("report logo not found: %s", LOGO)
        return None
    if _picture(data) is None:
        log.warning("report logo is not a readable picture: %s", LOGO)
        return None
    return data


# ------------------------------------------------------------------ the document

def build_docx(model: dict, lang: str, info: dict, read, logo_png: bytes | None) -> bytes:
    """info = ref_no, generated_at (ISO time), fingerprint. `read(sha)` gives a stored file's bytes."""
    from docx import Document
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    def t(key: str, **p) -> str:
        return words({"t": key, "p": p}, lang)

    meta = model["meta"]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(2)
    sec.header_distance, sec.footer_distance = Cm(0.9), Cm(0.8)
    sec.different_first_page_header_footer = True
    names = ("Normal", "Header", "Footer", "Heading 1", "Heading 2", "Heading 3", "List Bullet", "Caption", "Title")
    documents.set_fonts(doc, names)
    for name, pt, bold in (("Normal", 10, None), ("Header", 8, None), ("Footer", 8, None), ("Heading 1", 14, True), ("Heading 2", 11.5, True),
                           ("Heading 3", 10, True), ("Caption", 8, False), ("Title", 18, True)):
        documents.set_size(doc, name, pt, bold)
    for name, before, after in (("Heading 1", 14, 5), ("Heading 2", 11, 4), ("Heading 3", 8, 3), ("Normal", 0, 4), ("Title", 0, 2)):
        s = doc.styles[name]
        s.paragraph_format.space_before, s.paragraph_format.space_after = Pt(before), Pt(after)
        s.font.color.rgb = RGBColor.from_string(INK)
        if name.startswith("Heading"):
            s.paragraph_format.keep_with_next = True
    for name in ("Header", "Footer"):                     # python-docx's own tab stops would catch the text meant for the right edge
        for el in list(doc.styles[name].element.iter(qn("w:tabs"))):
            el.getparent().remove(el)
    title_pr = doc.styles["Title"].element.get_or_add_pPr()
    for el in title_pr.findall(qn("w:pBdr")):
        title_pr.remove(el)                               # python-docx's own blue line
    doc.styles["Normal"].element.get_or_add_rPr().append(parse_xml(f'<w:lang {NS} w:val="{lang}-IN" w:bidi="{lang}-IN"/>'))
    for el in doc.styles.element.iter(qn("w:lang")):
        el.set(qn("w:val"), f"{lang}-IN")
        el.set(qn("w:bidi"), f"{lang}-IN")
    end = doc.element.body.sectPr

    def add(xml: str):
        el = parse_xml(xml if xml.startswith("<w:tbl ") else xml.replace("<w:p>", f"<w:p {NS}>", 1))
        end.addprevious(el)
        return el

    def gap(pt: float = 4):
        add(_par("", after=0).replace('<w:spacing w:before="0" w:after="0"/>',
                                                                  f'<w:spacing w:before="0" w:after="0" w:line="{round(pt * 20)}" w:lineRule="exact"/>'))

    def picture(run, data: bytes, height: float | None = None, width: float | None = None, alt: str = "") -> None:
        shape = run.add_picture(io.BytesIO(data), height=Cm(height) if height else None, width=Cm(width) if width else None)
        for side in ("distT", "distB", "distL", "distR"):
            shape._inline.set(side, "0")                      # without it LibreOffice adds 3 mm around a picture
        shape._inline.docPr.set("descr", clean(alt)[:500])

    # ---- running header and footer
    generated = t("generated", at=t("ist", at=words(ist(datetime.fromisoformat(info["generated_at"])), lang)))
    wm = documents.watermark(WATERMARK, 560, 62, "#e6e6e9") if meta["synthetic"] else None
    wm2 = documents.watermark(WATERMARK, 560, 62, "#e6e6e9", 2) if meta["synthetic"] else None
    first, head = sec.first_page_header.paragraphs[0], sec.header.paragraphs[0]
    if wm:
        first._p.append(parse_xml(wm))
    head.paragraph_format.tab_stops.clear_all()
    head.paragraph_format.tab_stops.add_tab_stop(Cm(WIDTH), WD_TAB_ALIGNMENT.RIGHT)
    if logo_png:
        picture(head.add_run(), logo_png, height=0.9, alt=OFFICE[lang])
        documents.small(head.add_run("  "), 8)
    r = head.add_run(t("title"))
    r.bold = r.font.cs_bold = True
    documents.small(r, 8)
    ref = f"{info['ref_no']}   " if lang == "en" else ""               # the Tamil words need the room; the footer has the number on every page
    documents.small(head.add_run(f"   {meta['ack']}\t{ref}{CLASSIFICATION[lang]}"), 8)
    head._p.get_or_add_pPr().insert_element_before(parse_xml(
        f'<w:pBdr {NS}><w:bottom w:val="single" w:sz="4" w:space="3" w:color="{LINE}"/></w:pBdr>'), "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")
    if wm2:
        head._p.append(parse_xml(wm2))

    def field(p, code: str) -> None:
        for kind in ("begin", None, "end"):
            run = p.add_run()
            documents.small(run, 8)
            run._r.append(parse_xml(f'<w:fldChar {NS} w:fldCharType="{kind}"/>' if kind else f'<w:instrText {NS} xml:space="preserve"> {code} </w:instrText>'))

    for foot in (sec.first_page_footer, sec.footer):
        p = foot.paragraphs[0]
        p.paragraph_format.tab_stops.clear_all()
        p.paragraph_format.tab_stops.add_tab_stop(Cm(WIDTH), WD_TAB_ALIGNMENT.RIGHT)
        p.paragraph_format.space_after = Pt(0)
        documents.small(p.add_run(f"{t('ui.footer.human')}\t{t('page')} "), 8)
        field(p, "PAGE")
        documents.small(p.add_run(f" {t('of')} "), 8)
        field(p, "NUMPAGES")
        q = foot.add_paragraph()
        q.paragraph_format.space_after = Pt(0)
        documents.small(q.add_run(f"{generated}   {info['ref_no']}"), 8)

    # ---- first page: who, what, which complaint
    block = doc.add_table(rows=1, cols=2 if logo_png else 1)
    block.autofit = False
    if logo_png:
        im = _picture(logo_png)
        wide = 2.2 * im.width / im.height
        left, right = block.rows[0].cells
        left.width, right.width = Cm(wide + 0.5), Cm(WIDTH - wide - 0.5)
        block.columns[0].width, block.columns[1].width = left.width, right.width
        picture(left.paragraphs[0].add_run(), logo_png, height=2.2, alt=OFFICE[lang])
    else:
        right = block.rows[0].cells[0]
        right.width = block.columns[0].width = Cm(WIDTH)
    p = right.paragraphs[0]
    r = p.add_run(OFFICE[lang])
    r.bold = r.font.cs_bold = True
    documents.small(r, 11)
    p = right.add_paragraph(style="Title")
    p.add_run(t("title"))
    half = 19 if lang == "en" else 17                                  # one line beside the logo
    right._tc.append(parse_xml(_par(_run(f"{t('ref')}: {info['ref_no']}   ", "normal", half) + _run(CLASSIFICATION[lang], "bad", half))
                               .replace("<w:p>", f"<w:p {NS}>", 1)))
    end.addprevious(block._tbl)
    line = f'<w:pBdr><w:bottom w:val="single" w:sz="12" w:space="1" w:color="{INK}"/></w:pBdr>'
    add(_par("", border=line).replace('w:after="0"/>', 'w:after="60" w:line="80" w:lineRule="exact"/>'))
    if meta["synthetic"]:
        add(_banner(t("banner.synthetic"), MID, "FBE3CC"))
        gap()

    # ---- blocks
    def block_out(b: dict, then: str = "") -> None:
        """`then` is the kind of the next block: a note above a table stays with it, so that its heading never stands alone."""
        k = b["k"]
        if k == "h":
            text = " ".join(x for x, _ in _lines(b["text"], lang))
            add(_par(f'<w:r><w:t xml:space="preserve">{escape(clean(text))}</w:t></w:r>', style=f"Heading{b['level']}", keep=True,
                     before={2: before_h2, 3: 140}.get(b["level"], 240), after=70))
        elif k == "p":
            look = b["look"]
            runs = [(x, s) for x, s in _lines(b["text"], lang)]
            if look == "bad":
                add(_banner(" ".join(x for x, _ in runs), "FFFFFF", BAD))
                gap()
            elif look == "warn":
                add(_banner(" ".join(x for x, _ in runs), MID, "FBE3CC"))
                gap()
            elif look == "ai":
                add(_banner(" ".join(x for x, _ in runs), INK, HEAD))
                gap()
            elif look == "quote":
                side = f'<w:pBdr><w:left w:val="single" w:sz="18" w:space="8" w:color="{LINE}"/></w:pBdr>'
                for x in "\n".join(x for x, _ in runs).split("\n"):
                    add(_par(_run(x, "normal", 19), border=side, left=200, after=40))
            elif look == "bullet":
                add(_par(_run(" ".join(x for x, _ in runs)), style="ListBullet", after=30))
            else:
                small = look in ("note", "caption")
                add(_par("".join(_run(x + " ", s if s != "normal" else "muted" if small else s, 18 if small else 20) for x, s in runs),
                         after=80, before=40 if small else 0, keep=look == "caption" or small and then in ("table", "kv")))
        elif k == "kv":
            add(kv_table(b, lang))
            gap(6)
        elif k == "table":
            add(data_table(b, lang))
            gap(6)
        elif k == "sign":
            add(_par(_run(words(b["text"], lang), "strong", 21), keep=True, after=60))
            add(sign_table(b, lang))
            gap(6)
        elif k == "img":
            got = shrink(read(b["sha"]))
            caption = words(b["caption"], lang)
            if got is None:
                add(_par(_run(caption, "muted", 18), after=20))
                add(_par(_run(t("na", why={"t": "why.picture_unreadable"}), "bad", 18), after=80))
                return
            data, w, h, cut = got
            wide = 4.0 if b["kind"] == "qr" else 14.5
            tall = 5.0 if b["kind"] == "qr" else 18.0
            wide = min(wide, tall * w / h)
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next, p.paragraph_format.space_after = True, Pt(2)
            picture(p.add_run(), data, width=wide, alt=caption)
            end.addprevious(p._p)
            add(_par(_run(caption + (f" {t('v.shot_cut')}" if cut else ""), "muted", 17), after=120))
        elif k == "gap":
            gap(b["pt"])
        else:
            raise ValueError(f"unknown block {k}")

    before_h2 = 120                                       # the first page has to stand alone: a little tighter
    for b, after in zip(model["front"], [*model["front"][1:], {"k": ""}]):
        block_out(b, after["k"])
    before_h2 = 200
    add(_par(_run(t("fingerprint") + ": ", "muted", 18) + _run(info["fingerprint"], "mono", 17), after=0))

    for s in model["sections"]:
        no, name = s["no"], words(s["title"], lang)
        label = f"{no}. {name}" if no.isdigit() else f"{t('annex', no=no)}. {name}"
        fresh = no in ("1", "8", "A")             # the sign-off stays in one piece on its own page
        add(_par(f"<w:r><w:t>{escape(label)}</w:t></w:r>", style="Heading1", keep=True,
                 before=280, after=90, border=f'<w:pBdr><w:bottom w:val="single" w:sz="8" w:space="2" w:color="FFB21A"/></w:pBdr>')
            .replace("<w:keepNext/>", "<w:keepNext/><w:pageBreakBefore/>" if fresh else "<w:keepNext/>", 1))
        for b, after in zip(s["blocks"], [*s["blocks"][1:], {"k": ""}]):
            block_out(b, after["k"])

    core = doc.core_properties
    core.title = f"{t('title')} - {info['ref_no']}"
    core.subject = t("subject", ack=meta["ack"], n=str(meta["version"]), of=str(meta["versions"]))
    core.author, core.comments, core.language = "THADAM Cyber Patrol Workbench", "", f"{lang}-IN"
    core.keywords = WATERMARK if meta["synthetic"] else ""
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _banner(text: str, ink: str, fill: str) -> str:
    """One coloured line of text over the whole width."""
    run = _run(text, "strong", 18).replace('<w:sz ', f'<w:color w:val="{ink}"/><w:sz ', 1)
    cell = (f'<w:tc><w:tcPr><w:tcW w:w="{round(WIDTH * 567)}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{fill}"/></w:tcPr>'
            f"{_par(run, after=20, before=20)}</w:tc>")
    return _table([_row(cell)], [WIDTH])


def to_pdf(docx: bytes, soffice: str = "soffice") -> bytes:
    return documents.to_pdf(docx, soffice, CONVERT_SECONDS, {"UseTaggedPDF": True, "ExportBookmarks": True, "ExportFormFields": False})


def page_count(pdf: bytes) -> int:
    """LibreOffice writes the page tree uncompressed: its root holds the number of pages."""
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", pdf)] + \
        [int(n) for n in re.findall(rb"/Count\s+(\d+)\s*/Type\s*/Pages\b", pdf)]
    return max(counts, default=0)
