"""F30 report PDF: opens, holds the case in English and Tamil, both Noto fonts inside, no links, watermark on every page of a
SYNTHETIC case, logo or a clean text header, long addresses inside their cells. Everything is SYNTHETIC."""

import io
import re
import shutil
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from app import documents, reportdoc, reportmodel
from tests.reporthelp import SITE, STORY_TA, UPI, load, model_of, rev_of, store, world
from tests.test_intake import row

INFO = {"ref_no": "THADAM-RPT-2026-000001", "generated_at": "2026-12-24T04:15:00+00:00"}
LONG = "https://quickprofit-trade.test/" + "a1b2c3d4e5" * 27


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s)


def logo_png() -> bytes:
    """A plain SYNTHETIC test shape. Not a logo of anybody."""
    im = Image.new("RGB", (400, 600), "white")
    ImageDraw.Draw(im).ellipse((20, 120, 380, 480), fill=(20, 60, 120))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class Pdf:
    def __init__(self, model, lang, settings, logo=None, tmp=None):
        info = {**INFO, "fingerprint": reportmodel.fingerprint(model)}
        read = lambda sha: b"".join(store(settings).read_verified(sha))  # noqa: E731
        self.model = model
        self.docx = reportdoc.build_docx(model, lang, info, read, logo)
        t = time.time()
        self.data = reportdoc.to_pdf(self.docx)
        self.seconds = time.time() - t
        self.reader = PdfReader(io.BytesIO(self.data))
        self.pages = [p.extract_text() for p in self.reader.pages]
        self.text = "\n".join(self.pages)
        self.flat = squash(self.text)
        self.path = tmp / f"{lang}-{len(self.pages)}.pdf"
        self.path.write_bytes(self.data)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("pdf")
    with world(tmp) as w:
        load(w.client, w.settings, [row(Acknowledgement_No="SYNTHETIC-2026122000888", Suspect_Website_URL=LONG,
                                        Crime_Additional_Information=STORY_TA + " " + SITE + " https://labbank-officia1.test/login")], "SYNTHETIC-long.csv")
        load(w.client, w.settings, [row(Acknowledgement_No="SYNTHETIC-2026122000889", Suspect_Website_URL="", Suspect_Mobile_No="",
                                        Suspect_Email="", Suspect_UPI_ID="", Crime_Additional_Information="A man took my money.")], "SYNTHETIC-min.csv")
        yield {"w": w, "tmp": tmp,
               "en": Pdf(w.model(), "en", w.settings, logo_png(), tmp),
               "ta": Pdf(model_of(w.settings, rev_of(w.db, "SYNTHETIC-2026122000888")), "ta", w.settings, None, tmp),
               "min": Pdf(model_of(w.settings, rev_of(w.db, "SYNTHETIC-2026122000889")), "en", w.settings, None, tmp)}


@pytest.fixture(params=["en", "ta", "min"])
def any_pdf(request, made):
    return made[request.param]


def test_it_opens_and_has_a_sensible_number_of_pages(made):
    assert 10 <= len(made["en"].pages) <= 60 and 3 <= len(made["min"].pages) <= 12
    assert reportdoc.page_count(made["en"].data) == len(made["en"].pages)


def test_the_english_report_holds_the_case(made):
    f = made["en"].flat
    for want in ("SYNTHETIC-2026122000001", "THADAM-RPT-2026-000001", "₹1,25,000", UPI, "hxxps://quickprofit-trade[.]test/join", "Confirmedby",
                 "13/12/2026,3:30:00pmIST", "13/12/2026,10:00:00amUTC", "24/12/2026,9:45:00amIST", "ComplaintIntelligenceReport",
                 "TamilNaduPolice·CyberCrimeWing", "Forofficialuseonly", reportmodel.fingerprint(made["en"].model),
                 squash(reportmodel.PLACEHOLDER), "RaviKumar", "AgentPriya", "CMP-2026-0001", "Reviewingofficer"):
        assert want in f, want


def test_every_text_of_the_data_reaches_the_paper(made):
    """Every Latin word of the model is in the PDF: nothing is cut off or dropped by the layout."""
    from tests.reporthelp import text_of

    lost = {w for w in re.findall(r"[A-Za-z0-9@.:/\[\]-]{4,}", text_of(made["en"].model)) if squash(w) not in made["en"].flat}
    assert not lost, sorted(lost)[:20]


def test_no_table_row_is_lost_wherever_the_page_ends(made):
    """LibreOffice once dropped the last rows of a table at some positions. Push the annexes down step by step and look for the last row."""
    m, info = made["en"].model, {**INFO, "fingerprint": "0" * 64}
    read = lambda sha: b"".join(store(made["w"].settings).read_verified(sha))  # noqa: E731

    def missing(n):
        moved = [{**s, "blocks": [{"k": "gap", "pt": n * 24}, *s["blocks"]]} if s["id"] == "record" else s for s in m["sections"]]
        pages = PdfReader(io.BytesIO(reportdoc.to_pdf(reportdoc.build_docx({**m, "sections": moved}, "en", info, read, None)))).pages
        tail = squash("".join(p.extract_text() for p in pages[-3:]))
        return [x for x in ("THADAM0.1.0", "user_agentSYNTHETIC-UA", "fulllinks:No", "Thesamestoreddata") if x not in tail]

    with ThreadPoolExecutor(2) as pool:
        lost = {n: x for n, x in enumerate(pool.map(missing, range(14))) if x}
    assert not lost


def test_the_tamil_report_is_in_tamil(made):
    t = made["ta"].text
    tamil = [c for c in t if "஀" <= c <= "௿"]
    assert len(tamil) > 3000 and "SYNTHETIC-2026122000888" in t
    assert made["ta"].reader.trailer["/Root"]["/Lang"] == "ta-IN" and made["en"].reader.trailer["/Root"]["/Lang"] == "en-IN"


def test_both_noto_fonts_are_inside(any_pdf):
    out = subprocess.run(["pdffonts", str(any_pdf.path)], capture_output=True, text=True, check=True).stdout
    lines = [x for x in out.splitlines()[2:] if x.strip()]
    assert any("NotoSans-" in x for x in lines), out
    assert all(re.search(r"\byes\s+yes\s+(yes|no)\s+\d+\s+\d+$", x) for x in lines), out        # embedded, subset
    if any_pdf is not None and "ta-IN" == any_pdf.reader.trailer["/Root"]["/Lang"]:
        assert any("NotoSansTamil" in x for x in lines), out
    assert not any(re.search("Arial|Times|Liberation", x) for x in lines), out


def test_no_link_can_be_clicked_and_nothing_runs(any_pdf):
    for p in any_pdf.reader.pages:
        for a in p.get("/Annots") or []:
            assert a.get_object().get("/Subtype") != "/Link"
    raw = any_pdf.data
    assert b"/URI" not in raw and b"/JavaScript" not in raw and b"/Launch" not in raw and b"/EmbeddedFile" not in raw
    z = zipfile.ZipFile(io.BytesIO(any_pdf.docx))
    assert not [n for n in z.namelist() if n.endswith(".rels") and b"External" in z.read(n)]


def test_no_programming_word_or_path_is_printed(any_pdf):
    assert not re.search(r"\b(None|null|NaN|undefined)\b", re.sub(r"\bNone\b(?= found|\s*$)", "", any_pdf.text, flags=re.M))
    assert "/data/blobs" not in any_pdf.text and "/srv/" not in any_pdf.text and "{" not in any_pdf.text


def pictures(pdf, dpi=30):
    out = pdf.path.with_suffix("")
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf.path), str(out)], check=True)
    return [Image.open(p).convert("RGB") for p in sorted(out.parent.glob(out.name + "-*.png"))]


def grey(im) -> int:
    return sum(n for n, c in im.getcolors(1 << 24) if c == (0xE6, 0xE6, 0xE9))


def test_the_watermark_is_on_every_page_of_a_synthetic_case(made):
    for pdf in (made["en"], made["min"]):
        seen = [grey(im) for im in pictures(pdf)]
        assert len(seen) == len(pdf.pages) and min(seen) > 100, seen
    header = "".join(z.read(n).decode() for z in [zipfile.ZipFile(io.BytesIO(made["en"].docx))] for n in z.namelist() if "header" in n)
    assert header.count('string="SYNTHETIC - TEST DATA"') == 2         # first page and the others


def test_a_real_case_has_no_watermark_and_no_test_banner(made):
    m = {**made["min"].model, "meta": {**made["min"].model["meta"], "synthetic": False}}
    docx = reportdoc.build_docx(m, "en", {**INFO, "fingerprint": "0" * 64}, None, None)
    whole = "".join(z.read(n).decode("utf-8", "replace") for z in [zipfile.ZipFile(io.BytesIO(docx))] for n in z.namelist() if n.endswith(".xml"))
    assert "TEST DATA" not in whole


def test_every_page_has_its_header_and_footer(any_pdf):
    n = len(any_pdf.pages)
    for i, p in enumerate(any_pdf.pages, 1):
        s = squash(p)
        assert "THADAM(" in s and re.search(rf"{i}(of|/){n}(?!\d)", s), i
        assert INFO["ref_no"] in s, i


def test_the_logo_is_in_the_header_or_the_text_stands_alone(made):
    def size(pdf):
        z = zipfile.ZipFile(io.BytesIO(pdf.docx))
        xml = z.read("word/document.xml").decode()
        heads = "".join(z.read(n).decode() for n in z.namelist() if "header" in n and n.endswith(".xml"))
        return xml, heads

    xml, heads = size(made["en"])
    cx, cy = map(int, re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', xml).groups())
    assert abs(cy / 36000 - 22) < 0.2 and abs(cx / cy - 400 / 600) < 0.01             # 22 mm tall, shape kept
    cx, cy = map(int, re.search(r'<wp:extent cx="(\d+)" cy="(\d+)"', heads).groups())
    assert abs(cy / 36000 - 9) < 0.2 and abs(cx / cy - 400 / 600) < 0.01
    xml, heads = size(made["min"])
    assert "<wp:extent" not in xml and "<wp:extent" not in heads


@pytest.mark.parametrize("lang", ["en", "ta"])
def test_the_header_lines_do_not_wrap_beside_a_round_logo(made, tmp_path, lang):
    out = io.BytesIO()
    Image.new("RGB", (369, 363), (20, 60, 120)).save(out, "PNG")                     # as wide as the Wing's logo
    w = made["w"]
    pdf = Pdf(w.model(language=lang), lang, w.settings, out.getvalue(), tmp_path)
    text = subprocess.run(["pdftotext", "-layout", "-l", "2", str(pdf.path), "-"], capture_output=True, check=True).stdout.decode()
    lines = [x for x in text.splitlines() if reportdoc.CLASSIFICATION[lang] in x]     # whole on one line, once on each page
    assert len(lines) == 2 and INFO["ref_no"] in lines[0] and "SYNTHETIC-2026122000001" in lines[1], lines


def test_the_supplied_logo_is_readable_and_sharp_enough():
    """The file the owner put in assets/branding (C68). Printed 2.2 cm high, so 260 pixels are 300 dpi."""
    data = reportdoc.logo()
    if data is None:
        pytest.skip("no logo file supplied")
    assert Image.open(io.BytesIO(data)).size[1] >= 260


def test_a_missing_or_broken_logo_is_none(tmp_path):
    assert reportdoc.logo(tmp_path) is None
    (tmp_path / reportdoc.LOGO).write_bytes(b"not a picture")
    assert reportdoc.logo(tmp_path) is None
    (tmp_path / reportdoc.LOGO).write_bytes(logo_png())
    assert reportdoc.logo(tmp_path) == logo_png()


def test_a_300_character_address_wraps_inside_the_page(made):
    pdf = made["ta"]
    assert len(LONG) > 300 and squash(LONG.replace("https", "hxxps").replace(".test", "[.]test")) in pdf.flat
    out = subprocess.run(["pdftotext", "-bbox", str(pdf.path), "-"], capture_output=True, text=True, check=True).stdout
    edges = [float(x) for x in re.findall(r'<word [^>]*xMax="([\d.]+)"', out)]
    assert max(edges) <= 595.3 - 50, "text runs over the right margin"


def test_the_first_page_holds_the_whole_summary(made):
    first = squash(made["en"].pages[0])
    for want in ("ActionRecommended", "Block", "Highestrisklevel", "version2of2", "SYNTHETIC-TESTDATA.Thiscomplaintismadeup", "[.]meansadot"):
        assert want in first, want
    assert "1.Whathappened" not in first and "1.Whathappened" in squash(made["en"].pages[1])


def test_the_tamil_first_page_is_one_page_too(made, tmp_path):
    w = made["w"]
    pdf = Pdf(w.model(language="ta"), "ta", w.settings, logo_png(), tmp_path)
    assert "SHA-256" in pdf.pages[0] and reportmodel.fingerprint(pdf.model) in pdf.flat and "1.என்" not in squash(pdf.pages[0])
    assert reportmodel.fingerprint(pdf.model) in squash(pdf.pages[0])


def test_the_worst_first_page_is_still_one_page(tmp_path):
    """Tamil, the logo, and the red banner about a damaged evidence file, all at once."""
    with world(tmp_path) as w:
        sha = w.q("SELECT encode(screenshot_sha256, 'hex') FROM app.capture WHERE screenshot_sha256 IS NOT NULL LIMIT 1")[0][0]
        path = Path(store(w.settings).path(sha))
        path.chmod(0o600)
        path.write_bytes(b"SYNTHETIC damage")
        m = w.model(language="ta")
        docx = reportdoc.build_docx(m, "ta", {**INFO, "fingerprint": "0" * 64}, lambda x: b"", logo_png())
        pages = [p.extract_text() for p in PdfReader(io.BytesIO(reportdoc.to_pdf(docx))).pages]
    assert "INTEGRITY CHECK FAILED" in pages[0] and "0" * 64 in squash(pages[0]) and "1.என்" in squash(pages[1])
    first = squash(pages[0])                                         # the banner takes the room of the third website
    assert "quickprofit-trade" in first and "labbank-official" in first and "refund-helpdesk" not in first


def test_a_note_stays_with_its_table(made):
    from docx import Document

    d = Document(io.BytesIO(made["en"].docx))
    note = next(p for p in d.paragraphs if p.text.startswith("The 16 payment rules are listed"))
    assert note.paragraph_format.keep_with_next


def test_file_details(made):
    m = made["en"].reader.metadata
    assert m.title == "Complaint Intelligence Report - THADAM-RPT-2026-000001" and m.author == "THADAM Cyber Patrol Workbench"
    assert "SYNTHETIC-2026122000001" in m.subject
    assert made["en"].reader.trailer["/Root"]["/MarkInfo"]["/Marked"] == True  # noqa: E712  tagged: a screen reader can follow it


def test_pictures_are_small_jpeg_copies(made):
    z = zipfile.ZipFile(io.BytesIO(made["en"].docx))
    media = [n for n in z.namelist() if n.startswith("word/media/") and n.endswith((".jpg", ".jpeg"))]
    assert media
    for n in media:
        assert Image.open(io.BytesIO(z.read(n))).width <= 1600
    assert "originalSHA-256" in made["en"].flat


def test_a_wide_picture_is_shrunk_and_a_broken_one_says_so():
    big = io.BytesIO()
    Image.new("RGB", (3200, 900), "red").save(big, "PNG")
    data, w, h, cut = reportdoc.shrink(big.getvalue())
    assert Image.open(io.BytesIO(data)).format == "JPEG" and w == 1600 and not cut
    tall = io.BytesIO()
    Image.new("RGB", (800, 9000), "red").save(tall, "PNG")
    data, w, h, cut = reportdoc.shrink(tall.getvalue())
    assert cut and h / w <= reportdoc.TALLEST
    assert reportdoc.shrink(b"junk") is None


def test_direction_marks_and_control_characters_are_shown_not_obeyed():
    assert reportdoc.clean("a\u202eb\x00c\ud800") == "a[U+202E]b[U+0000]c[U+D800]"
    assert reportdoc.clean("க்‌ஷ வணக்கம்\nx\ty") == "க்‌ஷ வணக்கம்\nx y"


def test_the_converter_is_stopped_after_its_time(tmp_path):
    """A fake soffice that starts a child and hangs: both are gone after the limit."""
    fake = tmp_path / "soffice"
    fake.write_text("#!/bin/sh\nsleep 307 &\nsleep 307\n")
    fake.chmod(0o755)
    t = time.time()
    with pytest.raises(documents.ConvertError, match="more than 1 s"):
        documents.to_pdf(b"x", str(fake), seconds=1)
    assert time.time() - t < 10 and reportdoc.CONVERT_SECONDS == 60
    time.sleep(0.3)
    left = [p for p in __import__("pathlib").Path("/proc").glob("[0-9]*/cmdline") if b"sleep\x00307" in _read(p)]
    assert not left


def _read(p):
    try:
        return p.read_bytes()
    except OSError:
        return b""


def test_poppler_is_only_a_test_tool():
    assert shutil.which("pdftoppm")
    for f in Path(reportdoc.__file__).parent.glob("*.py"):
        assert "pdftoppm" not in f.read_text(encoding="utf-8") and "pypdf" not in f.read_text(encoding="utf-8")
