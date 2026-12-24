# F30b: reports from the Complaints list, one per complaint (design, approved by the owner 24 Dec 2026)

**Why.** An officer works from the list. One press per row, or one for the whole list, must give one separate PDF per complaint.

**Goals.** Button per row; *Generate all reports (N)* for the current filters; one ZIP; survives a restarted worker.
**Not in it.** Choosing rows, scheduled runs, one merged PDF, e-mail, any change to what a report says or how it looks.

## Approaches
1. **Rows of the existing `app.report` plus a parent `app.report_batch`, work tracked in `app.work_item`** (chosen). Every report keeps
   its own number, key, hash, audit events and rules; the batch only counts them.
2. One job that writes all PDFs into one ZIP: less code, but one failure loses everything and there is no report per complaint.
3. The browser asks for N reports one after the other: stops when the tab is closed.

## How it works
- `POST /report-batches` with the list's filters, the number the officer saw, and the options. The server counts again; another number =
  `list_changed`, nothing is opened. Over 100 = `too_many_reports`. The search words are not stored (they can be personal data).
- Every report (single or in a batch) has one `app.work_item` row (`stage` and `subject_type` = `report`). `thadam.report_tick` leases the
  next one only while fewer than `report_processes` (1, at most 2) are leased; a single report goes before a waiting batch. The reaper
  gives an expired lease one more try, then the report fails as `stopped`. `attempts` / `lease_until` leave `app.report`.
- LibreOffice runs only while the document worker holds one of `report_processes` database locks.
- When a report ends, the batch counts its reports again under a row lock; with none open it is `done` (or `cancelled`).
- ZIP: Python `zipfile`, written while it is sent, one PDF in memory at a time, `INDEX.csv` last so that it can also name a stored file that
  turned out damaged.
- List rows carry `latest_report`: the newest report **made by the person looking**, of the **latest version**, cancelled ones left out. So one
  press never opens a colleague's report. The list answer also carries that person's newest batch: one request every 2 s covers the page.

## Changes to F30 rules
- One running report per person -> one per person **and complaint** (single reports), and one running batch per person.
- The complaint page has no report button; an older version can no longer be printed from the screens.

## Look
- `GlowButton`: `variant` glow / quiet, `size` default / compact. Quiet: neutral border, no idle glow. While making or ready: the amber ring
  only; the soft glow only on hover or keyboard focus. So at rest exactly one element on the page glows: *Generate all reports*.
