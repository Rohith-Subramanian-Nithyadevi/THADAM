# F30 Complaint report (PDF): plan

Status: APPROVED by the owner 24 Dec 2026 (button look A; poppler-utils in the test image only)
The owner's F30 specification is the source. This page says how it will be built here, and where the real code differs from it.

## What it is for

One button on a complaint gives a print-ready PDF with everything THADAM holds about that complaint, for the case file (PS section A,
"capture online evidence and prepare reports/notices"). It uses stored data only: no AI call, no internet.

## What the officer sees

1. **Generate report** in the page header, beside Previous / Next. The two stay together on the right, also when the line wraps.
2. A dialog: language, include complaint text, include screenshots and QR images, print suspect links in full, earlier reports.
3. Progress text with Cancel. Then Download PDF, Open in new tab, size and short SHA-256. Or a plain reason and Retry.
4. The Reports screen gets one more short list: complaint reports already made.

## Approaches considered

| Way | For | Against |
|---|---|---|
| **A. python-docx, then LibreOffice, in `doc-worker` (chosen)** | Already installed and tested for notices (F14); Tamil works; no new package in the app | Layout needs care; a few seconds per report |
| B. HTML printed by Chromium | Easy layout | Chromium is only in the capture sidecar, which the specification rules out |
| C. ReportLab or similar | Fast | New package, weak Tamil shaping; ruled out by the specification |

## How it works

1. `api` checks the role and options, stores one row in `app.report`, writes the audit event and answers at once.
2. `worker` runs `build_report_model(revision_id, options)`: plain data from the database, one small builder per section in a registry.
   It re-checks the SHA-256 of every evidence file and makes the data fingerprint.
3. `doc-worker` runs `render_pdf(model, lang)`: DOCX, then PDF. Private temp folder and LibreOffice profile, stopped after 60 s.
4. The PDF goes into the file store. The screen asks for the state and offers the download.

New files: `app/documents.py` (fonts, tables, watermark and PDF conversion, moved out of `noticedoc.py` so notices and reports share them),
`app/report.py`, `app/reportmodel.py`, `app/reportdoc.py`, `app/report_api.py`, migration `0030`, `GlowButton`, `ReportDialog`.
Notices keep their look and their 120 s limit; their tests must stay green.

## Two conflicts found, and the answer to each

**1. Complaint text must not lie on disk unprotected.** Today the text is stored only encrypted, `doc-worker` is not allowed any key
(a test enforces it), and an Auditor may read any stored file but not complaint text. A plain PDF with the text would break all three.
- Such a report gets its own one-time key. `doc-worker` receives only that key, never the main one, and the PDF is stored encrypted.
- Only Analyst and Reviewer can download a report with the text. An Auditor sees it in the list, marked, and can make one without the text.
- Known limit: the one-time key passes through the local job queue (Redis), which keeps its log on this laptop. Disk encryption, already
  a condition before real data, covers that.

**2. The house style says "no gradients/glow" (CLAUDE.md).** The specification asks for a glowing button. It becomes one written exception,
for this button only.

## Where the specification and the code differ

| Specification | Code today | What I will do |
|---|---|---|
| Navy, "matches the sidebar" | The sidebar is graphite since C63 | Graphite and amber |
| `/complaints/{id}` is a complaint | The number is a version (revision) id | Report covers that version and says "version 2 of 2" |
| D4: docxtpl | Replaced by C32 | Own builder |
| `gov.v_output_record` | Never built (C39) | Annex A uses `app/output.py`, the same source as the screen |
| 60 s conversion limit | 120 s for notices | 60 s for reports |
| Track in `app.work_item` "if tracked" | Later features keep their own state | State kept in `app.report` |
| Same data, same fingerprint | Making a report writes audit events | Audit extract, check times and report reference are printed but not fingerprinted |
| Page step "Your decision" | Reads oddly on paper | "Officer's decision" |

## Button previews (throwaway pictures, not app code)

`docs/samples/f30-button/compare-A-left-B-right.png`: every state, A then B, each in English and Tamil. The other pictures there show each
one at text size A and A++, alone and on the real page at 1366x768. No label was cut off in any of them (MEASURED).
- **A (recommended):** graphite with an amber ring. It stands apart from the amber "current page" mark in the menu.
- **B:** solid amber. Louder, and the same colour as that menu mark.

## Needed from the owner

- **The logo**, at `assets/branding/tn-cyber-crime-wing-logo.png`, and where it came from. The folder does not exist yet. Until then reports
  have a text header and the screen says so.
- **`poppler-utils`** (Debian package, GPL-2.0-or-later) in the test image only: `pdftoppm` and `pdffonts`, which the specification names, are not installed. It never
  goes into the app.

## Order of work

1. Tests, migration 0030 and the data model. 2. PDF layout. 3. API, roles, audit, one-time key. 4. Button, dialog and Reports list.
5. Three SYNTHETIC samples (English full, Tamil full, minimal); every page looked at and fixed. 6. Full tests, isolation, mutation check.
7. FEATURES, DECISIONS, DATABASE_DESIGN, ARCHITECTURE and the F30 report with measured time and size.

The stored complaints have no decisions, notices or evidence bundles yet, so the full samples come from test fixtures in a throwaway database.
Nothing is committed or pushed.
