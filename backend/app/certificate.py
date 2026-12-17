"""F25: a DRAFT of the certificate that goes with electronic evidence under Section 63(4)(c) of the Bharatiya Sakshya
Adhiniyam, 2023, built from one sealed evidence bundle (F13).

Part A (the party producing the record) is filled from the bundle: every file and its SHA-256, the manifest hash and its
place in the audit chain, the software and the visit. Part B (the expert) is left blank. Every page carries
"DRAFT - for counsel review". All wording is PLACEHOLDER - NOT THE OFFICIAL SCHEMA: the official Schedule form, and
whether this draft is fit to use, are for counsel. THADAM signs nothing and fills no name of a person who certifies.
"""

from __future__ import annotations

import hashlib
import io
from datetime import datetime, timedelta, timezone

from app import evidence

WATERMARK = "DRAFT - for counsel review"
PLACEHOLDER = "PLACEHOLDER - NOT THE OFFICIAL SCHEMA"
IST = timezone(timedelta(hours=5, minutes=30))
BLANK = "_" * 60


def content(conn, settings, bundle_id: int) -> dict:
    """What goes into Part A, read from the stored manifest (hashed again) and the seal in the audit log."""
    m = evidence.manifest_of(conn, settings, bundle_id)
    seal = evidence.seal_of(conn, bundle_id)
    return {"bundle_id": bundle_id, "manifest": m, "seal": seal,
            "files": [(f["path"], f["size"], f["sha256"]) for f in m["files"]]}


def build_docx(c: dict, now: datetime | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    now = now or datetime.now(timezone.utc)
    m, seal = c["manifest"], c["seal"]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(2)
    doc.styles["Normal"].font.size = Pt(10)

    for part in (sec.header, sec.footer):           # on every page
        p = part.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(f"{WATERMARK}  |  {PLACEHOLDER}")
        r.bold = True
        r.font.size = Pt(11)
        r.font.color.rgb = RGBColor(0x8A, 0x1C, 0x1C)

    doc.add_heading("Certificate under Section 63(4)(c), Bharatiya Sakshya Adhiniyam, 2023", level=1)
    doc.add_paragraph(f"{WATERMARK}. {PLACEHOLDER}. This draft was prepared by THADAM from evidence bundle "
                      f"{c['bundle_id']} on {now.astimezone(IST):%d-%m-%Y %H:%M} IST. The wording below is a "
                      "placeholder; counsel must check it against the official form before anyone signs.")
    if m.get("label"):
        doc.add_paragraph(f"This bundle is {m['label']}. It must not be produced as evidence.").runs[0].bold = True

    doc.add_heading("Part A (to be completed by the party producing the electronic record)", level=2)
    rec = m["record"]
    cap = m.get("capture") or {}
    rows = [("NCRP acknowledgement number", rec.get("ncrp_ack_no") or ""),
            ("Website", rec.get("website") or ""),
            ("Evidence bundle", str(c["bundle_id"])),
            ("Bundle made at", f"{m['created_at']['ist']} ({m['created_at']['utc']} UTC)"),
            ("Visit (capture) used", f"{cap.get('capture_id')}: {cap.get('outcome')}" if cap else "No visit in this bundle"),
            ("Software", str(m.get("software"))),
            ("SHA-256 of manifest.json", seal["manifest_sha256"] if seal else "not sealed"),
            ("Audit log entry that seals it", f"seq {seal['event']['seq']}, hash {seal['event']['event_hash']}"
             if seal else "not sealed")]
    t = doc.add_table(rows=0, cols=2)
    t.style = "Table Grid"
    for k, v in rows:
        cells = t.add_row().cells
        cells[0].text, cells[1].text = k, v

    doc.add_paragraph()
    doc.add_paragraph("Files in the electronic record (each file's SHA-256 as listed in the sealed manifest):")
    ft = doc.add_table(rows=1, cols=3)
    ft.style = "Table Grid"
    for cell, text in zip(ft.rows[0].cells, ("File", "Bytes", "SHA-256")):
        cell.text = text
    for path, size, sha in c["files"]:
        cells = ft.add_row().cells
        cells[0].text, cells[1].text, cells[2].text = path, str(size), sha
        cells[2].paragraphs[0].runs[0].font.size = Pt(7)

    doc.add_paragraph()
    for line in ("Computer or device that produced the record (make, model, serial): " + BLANK,
                 "Whether it was operating properly during the period: " + BLANK,
                 "Name and designation of the person in charge: " + BLANK,
                 "Place: " + BLANK, "Date: " + BLANK, "Signature: " + BLANK):
        doc.add_paragraph(line)

    doc.add_heading("Part B (to be completed by the expert)", level=2)
    doc.add_paragraph("Left blank by THADAM. An expert must examine the record and complete this part.")
    for _ in range(8):
        doc.add_paragraph(BLANK + BLANK[:20])

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()
