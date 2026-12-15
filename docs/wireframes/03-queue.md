# Screen 03: Triage queue

Status: **built 15 Dec 2026** (`frontend/src/pages/QueuePage.tsx`, `GET /api/v1/records`). The owner gave general permission on 15 Dec to finish F13-F22 without a stop, so this screen was built straight from the DECISIONS D13 rules; the images are screenshots of the real app (SYNTHETIC lab data, 1366x768), not drawings. Change requests are welcome at any time.

Images: `03-queue-en.png`, `03-queue-ta.png` (Tamil is a DRAFT translation).

- Who: Analyst, Reviewer, Auditor. Admin has no access to case data (C19).
- One line = one complaint x one website. Columns: risk (level in words, score %, how much was checked), website and acknowledgement number, "known before" status, review state, *Open case*.
- The four buttons say who acts next: **To decide**, **To approve** (a different Reviewer), **Approved**, **All**, each with its count.
- Highest risk first. Websites not scored yet come last and say "Not scored yet"; the note under the list says that this does not mean safe.
- Website addresses are text. They are never links, so nobody opens a scam page by mistake.
- Going back from a case returns to the same list, filter and page.
- Loading, empty (one sentence per button), no match, and error with *Try again* are all shown in words.
