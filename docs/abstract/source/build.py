"""Build THADAM_Abstract.docx (fonts embedded) and its PDF with Word. Run render.py first."""
import ctypes, pathlib
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE, WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
import win32com.client

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "THADAM_Abstract.docx"
INK, RUST, TEAL, GREY = (RGBColor.from_string(x) for x in ("22201D", "B4532A", "1F5F5B", "5C574C"))
SERIF, SANS, W, URL = "Source Serif 4", "Segoe UI", 6.77, "http://127.0.0.1:8080"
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

# ---------------- page 1
p = d.add_paragraph(style="Title"); p.add_run("THADAM")
q = para("An officer-controlled AI workbench for cyber patrolling", size=Pt(16), color=RUST); q.paragraph_format.space_after = Pt(4)
q = para("Problem statement: Agentic AI for Cyber Patrolling & Digital Intelligence", name=SANS, size=Pt(9.5), color=GREY); q.paragraph_format.space_after = Pt(0)
q = para("[Team name]  |  [Institution]  |  [Members]  |  [Contact]", name=SANS, size=Pt(9.5), color=GREY); q.paragraph_format.space_after = Pt(12)
p = d.add_paragraph(); p.add_run("Every online scam leaves a ")
t = p.add_run("தடம்"); setfont(t._r.get_or_add_rPr(), "Nirmala UI"); t.font.size = Pt(10.5)
rich(p, " (thadam), a trace: a website, a phone number, a UPI ID. THADAM finds these traces in daily complaint files, connects them across cases and gives officers evidence they can act on.")
para("AI assists. Transparent rules score. Officers decide.", bold=True, size=Pt(14), color=TEAL).paragraph_format.space_after = Pt(4)
d.add_heading("From complaint to action", 1)
picture("flow", "Six steps: Read, Connect, Visit, Assess, Decide, Act. Rules and automation do the repetitive work, local AI only suggests, officers make every final decision, and monitoring returns to Visit.")
para("Figure 1. The journey of one complaint, and who does each step", "Caption")
d.add_heading("What it gives the officer", 1)
feats = [("Tamil, Tanglish and English", "Complaints are read in the language people write them."),
         ("The bigger picture", "Separate complaints are joined into one scam campaign."),
         ("Payment trail", "UPI IDs, QR codes, bank details and 16 payment warning signs."),
         ("Reasons, not just a number", "Every red flag behind a risk score is explained.")]
t = table(2, [W / 2, W / 2], "C9C3B4")
for i, (h, x) in enumerate(feats):
    c = t.cell(i // 2, i % 2); q = c.paragraphs[0]; q.paragraph_format.space_before = Pt(6); q.paragraph_format.space_after = Pt(1)
    rich(q, h, bold=True, color=TEAL); q = c.add_paragraph(x); q.paragraph_format.space_after = Pt(6)
q = para("**THADAM is a working prototype.** The next pages follow one complaint through the application itself. The screens show synthetic data."); q.paragraph_format.space_before = Pt(14)

# ---------------- pages 2-4: the walkthrough
STEPS = [
 ("Read", "THADAM reads the day's complaints and picks out the traces scammers leave behind.",
  "One complaint", f"{URL}/intake", "open a file, then Complaints, then a complaint that names quickprofit-trade.test", f"{URL}/complaints/[number]", "the identifiers in their groups: websites, money, contacts"),
 ("Connect", "One complaint is a clue. Many linked complaints reveal the whole campaign.",
  "Campaigns, link picture", f"{URL}/campaigns", "open the campaign with quickprofit-trade.test, then choose Picture", f"{URL}/campaigns", "the linked websites and what they share"),
 ("Visit", "The officer never opens the site. The proof stays even if the site disappears.",
  "Case view, Website visit tab", f"{URL}/queue?step=all&find=quickprofit-trade.test", "open the case, then Website visit", f"{URL}/case/[number]?tab=visit", "the saved page, its address, date and time"),
 ("Assess", "Fixed rules set the score and explain every red flag. AI only suggests the type.",
  "Case view, Reasons tab", f"{URL}/queue?step=all&find=quickprofit-trade.test", "open the case, then Reasons", f"{URL}/case/[number]", "the risk percentage, level and list of reasons"),
 ("Decide", "No single officer can close a case. One decides, and a different officer approves.",
  "Case view, Review panel (right side)", f"{URL}/queue?step=done&find=quickprofit-trade.test", "open a case that is already decided and approved", f"{URL}/case/[number]", "the decision, the approval and the history"),
 ("Act", "An approved case becomes a draft notice with sealed evidence. The watch continues.",
  "Case view, Evidence and notice tab", f"{URL}/queue?step=done&find=quickprofit-trade.test", "open the same case, then Evidence and notice", f"{URL}/case/[number]?tab=evidence", "the sealed evidence and the draft notice"),
]
for i, (name, line, screen, start, then, final, show) in enumerate(STEPS):
    h = d.add_heading(level=2); rich(h, f"{i+1}  ", color=RUST); h.add_run(name)
    if i % 2 == 0: h.paragraph_format.page_break_before = True
    else: h.paragraph_format.space_before = Pt(16)
    q = para(line); q.paragraph_format.space_after = Pt(5); q.paragraph_format.keep_with_next = True
    t = table(1, [W], "8C8674", "dashed"); t.rows[0].height, t.rows[0].height_rule = Inches(3.2), WD_ROW_HEIGHT_RULE.AT_LEAST
    c = t.cell(0, 0); c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    x = OxmlElement("w:shd"); x.set(qn("w:val"), "clear"); x.set(qn("w:color"), "auto"); x.set(qn("w:fill"), "FAF8F4"); c._tc.get_or_add_tcPr().append(x)
    q = c.paragraphs[0]; q.alignment = AL.CENTER; rich(q, f"SCREENSHOT {i+1}: {screen}", name=SANS, size=Pt(11), bold=True, color=RUST); q.paragraph_format.space_after = Pt(6)
    for l in (f"**Go to:** {start}", f"**Then:** {then}", f"**Final address:** {final}", f"**Show:** {show}", "**Crop:** about twice as wide as it is tall, then delete this text and paste"):
        q = c.add_paragraph(); q.alignment = AL.CENTER; q.paragraph_format.space_after = Pt(3); rich(q, l, name=SANS, size=Pt(9.5), color=GREY)
    q = para("Behind the screen", name=SANS, size=Pt(9), color=GREY, bold=True); q.paragraph_format.space_before = Pt(7); q.paragraph_format.space_after = Pt(3); q.paragraph_format.keep_with_next = True
    picture(f"s{i+1}", f"What happens behind the screen in step {i+1}, {name}")

# ---------------- page 5
newpage("How it works inside")
para("Everything sensitive stays on the local system. Suspicious websites are opened in a separate, isolated browser that cannot see case data.")
picture("architecture", "Officers, THADAM, local AI, records and evidence sit inside one local system. The isolated browser reaches suspicious websites only through a safety gate.")
para("Figure 2. Case data and AI inside, suspicious websites outside", "Caption")
d.add_heading("An AI that investigates, not just answers", 1)
para("When an officer asks, the AI investigator plans its own next check, reads the result and continues until it has enough. It can only look things up. Every step is recorded for the officer to review.")
picture("investigator", "The AI investigator loop: choose a check, use one read-only tool, think, repeat up to 12 steps, then hand notes to the officer.")
para("Figure 3. The AI investigator works step by step and leaves the decision to the officer", "Caption")

# ---------------- page 6
newpage("What makes THADAM different")
t = table(4, [2.45, W - 2.45], "C9C3B4")
for i, (h, x) in enumerate([
    ("AI never sets the risk score", "Weighted rules do. Authorised staff can adjust them, and any past score can be recalculated exactly."),
    ("No one approves their own work", "The second-officer check is enforced by the system itself, not left to habit."),
    ("Ready for scammers who fight back", "Hidden instructions meant to mislead the AI are filtered out and raised as a red flag."),
    ("Unknown never means safe", "A check that could not be completed is clearly shown as Unknown.")]):
    for c, txt, k in ((t.cell(i, 0), h, dict(bold=True, color=TEAL)), (t.cell(i, 1), x, {})):
        q = c.paragraphs[0]; rich(q, txt, **k); q.paragraph_format.space_before = q.paragraph_format.space_after = Pt(8)
d.add_heading("Built to grow with the Wing", 1).paragraph_format.space_before = Pt(24)
picture("growth", "Growth path: one computer, one office, growing volume.")
para("Figure 4. From a single computer to a full office", "Caption")
d.add_heading("The difference it makes", 1).paragraph_format.space_before = Pt(18)
t = table(1, [W / 3] * 3, "C9C3B4")
for c, (h, x) in zip(t.rows[0].cells, [("Officers", "Less repetitive checking, more time to investigate."), ("Cyber Crime Wing", "Linked cases, consistent evidence and decisions that can be explained."), ("Citizens", "A faster path from complaint to action.")]):
    q = c.paragraphs[0]; q.paragraph_format.space_before = Pt(8); q.paragraph_format.space_after = Pt(2); rich(q, h, bold=True, color=TEAL, size=Pt(13))
    q = c.add_paragraph(x); q.paragraph_format.space_after = Pt(8)
q = para("**Built with** Python, FastAPI, React, PostgreSQL, Playwright and a locally run Qwen 4B model fine-tuned for complaint reading.", name=SANS, size=Pt(9.5), color=GREY); q.paragraph_format.space_before = Pt(18)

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
