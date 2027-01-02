"""Build THADAM_Abstract_Demo.docx (fonts embedded) and its PDF with Word. Diagrams: render.py. Screens: shots/*.png."""
import ctypes, io, pathlib
from PIL import Image, ImageOps
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
import win32com.client

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "THADAM_Abstract_Demo.docx"
INK, RUST, TEAL, GREY = (RGBColor.from_string(x) for x in ("22201D", "B4532A", "1F5F5B", "5C574C"))
SERIF, SANS, W = "Source Serif 4", "Segoe UI", 6.77
d = Document(); s = d.sections[0]
s.page_width, s.page_height = Inches(8.27), Inches(11.69)
s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Inches(0.75); s.footer_distance = Inches(0.35)
d.core_properties.title, d.core_properties.author = "THADAM: abstract, TN Police Hackathon 2026", ""

def setfont(rpr, name):
    rf = rpr.get_or_add_rFonts()
    for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        rf.attrib.pop(qn("w:" + a), None)
    for a in ("ascii", "hAnsi", "cs", "eastAsia"):
        rf.set(qn("w:" + a), name)
def style(n, name, size, color=INK, bold=False, before=0, after=0, line=1.0):
    st = d.styles[n]; st.font.size, st.font.bold, st.font.color.rgb = Pt(size), bold, color
    setfont(st.element.get_or_add_rPr(), name)
    f = st.paragraph_format; f.space_before, f.space_after, f.line_spacing = Pt(before), Pt(after), line
style("Normal", SERIF, 11.5, after=7, line=1.08)
style("Title", SERIF, 40, INK, True)
style("Heading 1", SERIF, 20, INK, True, 16, 6)
style("Heading 2", SERIF, 17, INK, True, 0, 1)
style("Caption", SANS, 9, GREY, False, 4, 8)
b = d.styles["Title"].element.pPr.find(qn("w:pBdr"))
if b is not None: d.styles["Title"].element.pPr.remove(b)

def rich(p, text, **k):
    for i, part in enumerate(text.split("**")):
        if part:
            r = p.add_run(part); r.bold = bool(i % 2) or None
            for a, v in k.items():
                if a == "name": setfont(r._r.get_or_add_rPr(), v)
                elif a == "color": r.font.color.rgb = v
                else: setattr(r.font, a, v)
    return p
def para(text, st="Normal", **k):
    return rich(d.add_paragraph(style=st), text, **k)
def picture(name, alt, after=0):
    p = d.add_paragraph(); p.paragraph_format.space_after = Pt(after); p.paragraph_format.line_spacing = 1.0
    p.add_run().add_picture(str(HERE / "img" / (name + ".png")), width=Inches(W))._inline.docPr.set("descr", alt)
    return p
def table(rows, widths, line=None, val="single"):
    t = d.add_table(rows=rows, cols=len(widths)); t.autofit = False; t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r in t.rows:
        for c, w in zip(r.cells, widths): c.width = Inches(w)
    for g, w in zip(t._tbl.tblGrid.findall(qn("w:gridCol")), widths): g.set(qn("w:w"), str(int(w * 1440)))
    e = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        x = OxmlElement("w:" + side)
        on = line and (val == "dashed" or side in ("top", "bottom", "insideH"))
        x.set(qn("w:val"), val if on else "nil")
        if on: x.set(qn("w:sz"), "8" if val == "dashed" else "6"); x.set(qn("w:color"), line); x.set(qn("w:space"), "0")
        e.append(x)
    t._tbl.tblPr.append(e); return t
def newpage(text):
    h = d.add_heading(text, 1); h.paragraph_format.page_break_before = True; h.paragraph_format.space_before = Pt(0); return h


def shot(name, alt, caption, width=W, crop=None):
    """A real screen of the running application, with a thin frame. crop = (left, top, right, bottom) as fractions."""
    src = HERE / "shots" / (name + ".png")
    im = Image.open(src).convert("RGB")
    if crop: im = im.crop(tuple(int(v * (im.width if i % 2 == 0 else im.height)) for i, v in enumerate(crop)))
    if im.width > 2000: im = im.resize((2000, im.height * 2000 // im.width), Image.LANCZOS)
    im = ImageOps.expand(im, 3, "#8C8674"); buf = io.BytesIO(); im.save(buf, "PNG", optimize=True); buf.seek(0)
    p = d.add_paragraph(); p.alignment = AL.CENTER; p.paragraph_format.space_before = Pt(2); p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.0; p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(buf, width=Inches(width))._inline.docPr.set("descr", alt)
    q = para(caption, "Caption"); q.alignment = AL.CENTER
def step(n, name, tag, text, new=False):
    h = d.add_heading(level=2); rich(h, f"{n}  ", color=RUST); h.add_run(name)
    r = h.add_run("    problem statement: " + tag); setfont(r._r.get_or_add_rPr(), SANS); r.font.size, r.font.bold, r.font.color.rgb = Pt(9.5), False, GREY
    h.paragraph_format.page_break_before = new; h.paragraph_format.space_before = Pt(0 if new else 12)
    q = para(text); q.paragraph_format.space_after = Pt(5); q.paragraph_format.keep_with_next = True
def cellpad(q, a, b): q.paragraph_format.space_before, q.paragraph_format.space_after = Pt(a), Pt(b); q.paragraph_format.line_spacing = 1.0

exec(compile((HERE / "content_demo.py").read_text(encoding="utf-8"), "content_demo.py", "exec"))

f = s.footer.paragraphs[0]; f.alignment = AL.CENTER; rich(f, "THADAM  |  TN Police Hackathon 2026  |  ", name=SANS, size=Pt(8.5), color=GREY)
r = f.add_run(); setfont(r._r.get_or_add_rPr(), SANS); r.font.size, r.font.color.rgb = Pt(8.5), GREY
for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
    x = OxmlElement("w:fldChar" if kind else "w:instrText")
    if kind: x.set(qn("w:fldCharType"), kind)
    else: x.text = txt
    r._r.append(x)
d.save(OUT)

fonts = [str(x) for x in (HERE / "fonts").glob("*.ttf")]      # for this Word run only; nothing is installed
for x in fonts: ctypes.windll.gdi32.AddFontResourceW(x)
w = win32com.client.DispatchEx("Word.Application")
try:
    x = w.Documents.Open(str(OUT)); x.EmbedTrueTypeFonts = True; x.SaveSubsetFonts = False; x.Save()
    x.ExportAsFixedFormat(str(OUT.with_suffix(".pdf")), 17)
    print("pages", x.ComputeStatistics(2), "words", x.ComputeStatistics(0)); x.Close(False)
finally:
    w.Quit()
    for x in fonts: ctypes.windll.gdi32.RemoveFontResourceW(x)
