"""Writes a draft notice as DOCX (python-docx) and converts that same DOCX to PDF (LibreOffice, no network) (F14).

Both files come from one JSON content file, so they hold the same words. Runs in the doc-worker only: that container
is on the internal network alone, so a document can never fetch anything. Every page carries a DRAFT watermark and a
"DRAFT - NOT ISSUED" line. Addresses are plain text, never links.
"""

from __future__ import annotations

import io

from app import documents
from app.documents import TAMIL, ConvertError, small, tool_versions  # noqa: F401  (notice.py and the tests use them from here)

CONVERT_SECONDS = 120
WATERMARK = documents.watermark("DRAFT", 430, 140)


def build_docx(c: dict) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import parse_xml
    from docx.shared import Cm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    documents.set_fonts(doc, ("Normal", "Header", "Footer", "Heading 1", "Heading 2"))

    def size(style, pt, bold=None):
        documents.set_size(doc, style, pt, bold)

    size("Normal", 10)
    size("Heading 1", 13, True)
    size("Heading 2", 11, True)
    for h in ("Heading 1", "Heading 2"):
        doc.styles[h].font.color.rgb = RGBColor(0x1A, 0x2B, 0x4A)
    doc.styles["Normal"].paragraph_format.space_after = Pt(4)

    def para(text, bold=False, align=None, style=None):
        p = doc.add_paragraph(style=style)
        r = p.add_run(text)
        r.bold = bold or None
        if align:
            p.alignment = align
        return p

    def both(v):
        para(v["en"])
        para(v["ta"])

    def table(rows, widths):
        t = doc.add_table(rows=0, cols=len(widths))
        t.style = "Table Grid"
        t.autofit = False
        for col, w in zip(t.columns, widths):
            col.width = Cm(w)
        for n, row in enumerate(rows):
            cells = t.add_row().cells
            for cell, text, w in zip(cells, row, widths):
                cell.width = Cm(w)
                run = cell.paragraphs[0].add_run(str(text))
                run.bold = n == 0 or None
                small(run, 8.5)
        doc.add_paragraph()

    centre = WD_ALIGN_PARAGRAPH.CENTER
    head = sec.header.paragraphs[0]
    head.alignment = centre
    run = head.add_run(c["banner"])
    run.bold = True
    small(run, 8.5)
    run.font.color.rgb = RGBColor(0xA0, 0x1C, 0x1C)
    head._p.append(parse_xml(WATERMARK))
    foot = sec.footer.paragraphs[0]
    foot.alignment = centre
    foot.add_run(f"{c['ref_no']}  -  {c['footer']}").font.size = Pt(8)

    para(c["issuing_office"]["en"], True, centre)
    para(c["issuing_office"]["ta"], True, centre)
    para(c["citation"]["en"], align=centre)
    para(c["citation"]["ta"], align=centre)
    doc.add_paragraph()
    para(f"Reference / குறிப்பு எண்: {c['ref_no']}")
    para(f"Date / தேதி: {c['date']}")
    para("To / பெறுநர்:", True)
    para(c["addressee"]["name"])
    para(c["addressee"]["email"])
    doc.add_heading("1. Subject / பொருள்", 2)
    both(c["subject"])
    doc.add_heading("2. Case and reasons / வழக்கு மற்றும் காரணங்கள்", 2)
    para("NCRP complaint numbers / NCRP புகார் எண்கள்: " + ", ".join(c["complaints"]))
    both(c["justification"])
    if c["findings"]:
        para("Findings confirmed by an officer / அதிகாரி உறுதி செய்த கண்டறிதல்கள்:", True)
        for f in c["findings"]:
            para(f"{f['en']} / {f['ta']}", style="List Bullet")
    doc.add_heading("3. Legal provisions / சட்டப் பிரிவுகள்", 2)
    para(c["provisions_label"], True)
    para(c["provisions"])
    doc.add_heading("4. Direction / உத்தரவு", 2)
    both(c["direction"])
    para("Response period / பதிலளிக்கும் கால அளவு:", True)
    both(c["response_period"])
    doc.add_heading("5. Officer authorisation / அதிகாரி அங்கீகாரம்", 2)
    o = c["officer"]
    table([["Field / புலம்", "Value / விவரம்"], ["Name / பெயர்", o["name"]], ["Rank / பதவி", o["rank"]],
           ["Authorisation order no. / அங்கீகார ஆணை எண்", o["order_no"]],
           ["Authorisation order date / அங்கீகார ஆணை தேதி", o["order_date"]],
           ["Signature / கையொப்பம்", "(not signed - draft / கையொப்பமிடப்படவில்லை - வரைவு)"]], (6.5, 10.5))
    doc.add_page_break()
    doc.add_heading("Annex A: Addresses / இணைப்பு அ: முகவரிகள்", 1)
    for u in c["urls"]:
        table([[f"No. {u['no']}", u["url"]], ["Final address / இறுதி முகவரி", u["final_url"]],
               ["Category / வகை", f"{u['category']['en']} / {u['category']['ta']}"],
               ["NCRP number / NCRP எண்", u["complaint"]], ["Captured / பதிவு நேரம்", u["captured"]],
               ["IP address / IP முகவரி", u["ip"]]], (5, 12))
    doc.add_heading("Annex B: Evidence / இணைப்பு ஆ: ஆதாரங்கள்", 1)
    para("SHA-256 of each file in the evidence bundle. / ஆதாரத் தொகுப்பில் உள்ள ஒவ்வொரு கோப்பின் SHA-256.")
    for e in c["evidence"]:
        table([[f"Address no. {e['no']}", f"Evidence bundle {e['bundle_id']}"], ["manifest.json", e["manifest_sha256"]]]
              + [[f["path"], f["sha256"]] for f in e["files"]], (5, 12))
    for note in c["notes"]:
        para(note)
    doc.core_properties.title = c["ref_no"]
    doc.core_properties.author = "THADAM"
    doc.core_properties.comments = c["banner"]
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_pdf(docx: bytes, soffice: str = "soffice") -> bytes:
    return documents.to_pdf(docx, soffice, CONVERT_SECONDS)
