# Frontend upgrade, Stage 4: intake, file progress, Complaint Intelligence layer (report)

21-22 Dec 2026. Design: `STAGE2_DESIGN.md` W2-W4 (approved, DECISIONS C55). Decision record: DECISIONS C56. Not committed.

## 1 Feature and status

The Complaint Intelligence (CI) layer, a page per daily file with live progress, and the approved backend additions
B1-B3 (read), B10 (officer review of extraction) and B11 (AI reading of a complaint). **DONE** for the agreed scope, with
two PARTIAL points (section 5): an officer's reject or role change is not yet read by the later steps, and the AI
reading has no measured quality yet.

## 2 What now works

**Backend additions (all additive; no existing route, table or pipeline step changed):**

| What | Route / table | Who | Notes |
|---|---|---|---|
| B1 complaint facts | `GET /revisions/{id}/details` | Analyst, Reviewer, Auditor | No suspect fields, no text. Revisions, first seen, file, websites opened as cases |
| B1 suspect details | `GET /revisions/{id}/suspect-details` | Analyst, Reviewer | Audited (`suspect.view`), committed before the answer leaves. Masked portal values only; hashes never sent |
| Identifiers | `GET /revisions/{id}/identifiers` | Analyst, Reviewer, Auditor | F06 list plus officer-added ones, the newest officer mark, how many other complaints named each |
| B2 complaints of a file | `GET /batches/{id}/complaints` | Analyst, Reviewer | Counts per complaint; filters all / nothing found / AI unsure / waiting / new / updated / checked; find; 50 a page |
| B3 progress | `GET /batches/{id}/progress` | Analyst, Reviewer | Eight steps, built on read; `active` says whether anything waits |
| B10 marks | `POST /revisions/{id}/identifier-marks`, table `app.sighting_review` (migration 0027) | Analyst, Reviewer | Insert-only (also for the database owner role); confirm, reject (reason required), set role; audited |
| B10 add | `POST /revisions/{id}/identifiers` | Analyst, Reviewer | Same F06 readers check the value (422 if it is not of that kind); an ordinary sighting (extractor `analyst`); the file's correlation is queued again, so the new website is visited, looked up, scored and opened as a case like the others; a corrected value rejects the wrong one with the reason |
| B11 AI reading | `GET/POST /revisions/{id}/reading`, tables `app.reading_request`, `app.complaint_reading` | Analyst, Reviewer | Only on an officer's button; llm queue (`thadam.reading_tick`); summary, up to 3 fraud types, up to 5 quoted points; quotes checked against the complaint, the summary dropped if it adds an identifier or a number; stored encrypted; audited when shown; never changes a score, role or record |

**Screens:**

- **Intake** list: "Open" now goes to the file's own page `/intake/{id}` (a real address: Back, bookmarks, new tab work).
- **File page** `/intake/{id}`, three tabs:
  - *Progress*: eight steps (rows, identifiers, whose (AI), compared, visits, lookups, scored, website type (AI)) with a
    word badge and a plain sentence each. Updates every 5 s only while something waits; says so. Offline mode says
    visits are not attempted, never safe. "An empty count never means … safe" is on the page.
  - *Complaints*: one row per complaint: what was found (in words: "2 websites · 3 payment details · 1 contact"),
    "Nothing found" and "AI unsure" badges, seen before, new/updated, checked by an officer. Filter chips with counts,
    find, pages. The filter is in the address.
  - *Rows and set aside*: the F05 rows screen, unchanged, plus an "Open complaint" link per row.
- **Complaint page** `/complaints/{revision}` (the CI layer):
  - Facts (category, times, place, amount, masked mobile, NCRP status, first seen, websites opened as cases, linking
    to their case). SYNTHETIC and "older copy" badges. Previous / Next within the list it was opened from.
  - Complaint text on request (audited, as before): identifiers highlighted where the rules found them, one style per
    group (website, money, contact, complainant's own; never red/amber/green); "Show in text" from the list.
  - Suspect and payment details on request (audited), with the warning.
  - Identifiers in four groups (Websites, Money went to, Contacts, The complainant's own). One row per identifier
    with every way it was found ("Text, rules · Form field"), whose it is (an AI role carries the AI marker), seen
    before. Officers: Confirm, Reject (reason), Change whose, Add a missed identifier. The officer's mark shows name,
    time and reason; a rejected value is struck through.
  - AI box (grey, dashed, "AI · Suggestion: check before use"): ask, waiting, summary, quoted points, fraud type with
    the model's own estimate, model + prompt version + time, what was dropped and why, "It changes no score, role or
    decision."
  - Auditor: facts and identifiers only; no text, suspect details, AI reading or buttons (server refuses too).
- English and Tamil for every new string; refusal codes in plain words.

## 3 How to try it

- Start: `.\scripts\start.ps1 -Lab` (runs migration 0027). Sign in as the SYNTHETIC demo analyst.
- Intake → Open a file → Progress, Complaints (try "Nothing found", "AI unsure"), Rows and set aside.
- Open a complaint → Show complaint text (highlights) → Reject one identifier with a reason → Add a missed identifier
  (try a wrong value first: it is refused) → Ask the AI to read this complaint (needs Ollama running; about 45 s on
  the dev laptop).
- Sign in as the SYNTHETIC auditor and open `/complaints/1`.
- Tests: `.\scripts\test.ps1`; UI only: see the Stage 3 report command.

## 4 Test results (MEASURED)

- Backend, new files: `tests/test_complaint_api.py` + `tests/test_reading.py` 22 passed (90 s); migration tests at
  head 0027 pass on scratch databases.
- UI: typecheck clean; 21 files, 186 tests passed (was 20 files, 175). New: `src/test/complaint.test.tsx` (11 tests);
  intake tests updated for the file page; router role table extended (no screen opened to a new role except the
  complaint facts page for Auditors, whose server routes already allowed it).
- Full `scripts/test.ps1` (21-22 Dec, after all Stage 4 changes): backend **1831 passed**, 1 warning, 51 min; capture isolation 20/20; exit 0.
- Browser check (lab mode, SYNTHETIC analyst, 21-22 Dec): file 1 progress (8 steps, real counts), complaints tab,
  complaint 1 (facts, text with 3 highlights on the right words, 6 merged identifier rows instead of 10 sightings,
  reject with reason shown and struck through, a wrong value refused with the plain sentence), AI reading with the
  real model `thadam-roles`: one SYNTHETIC complaint, 42.6 s, 182 tokens out, schema valid first time, 3 of 3 quoted
  points kept, summary kept, fraud type "UPI Related Frauds" (MEASURED, n = 1: no quality claim). 375 px: no sideways
  scroll, Tamil fits; only the inline breadcrumb link is under 44 px (inline links are exempt).
- Fixed during the browser check: breadcrumb picked up the side-menu style; badges split short words ("Labelle d");
  visits counted domains that need no visit ("44 of 61"); the same identifier showed once per sighting; new inputs
  lacked the house field style.

## 5 Not done / not verified

- **PARTIAL (B10):** an officer's reject or role change is stored, shown and audited, but scoring, campaigns, notices
  and the triage queue do not read it yet. A case already opened for a rejected website stays open until an officer
  decides it with the normal decision. Making later steps follow officer marks would change pipeline behaviour, so it
  needs the owner's decision (question 1).
- **B11 quality not measured.** One real run only. A frozen SYNTHETIC set and a scorer (as for F07/F20) are needed
  before any claim; never run it together with the full tests.
- (Solved 22 Dec, C62.) Previous / Next works within the current page of 50 complaints, not across pages.
- The "Column layout" tab from the design was not added: column matching still happens on upload as before.
- (Solved 22 Dec, C62: a case an officer decided first is no longer counted as waiting.) Progress: the AI website-type step can stay "waiting" for a case whose website was never visited (C51: no page, no
  question), so the page keeps polling every 5 s while it is open. Seen on file 1 (137 of 138).
- Dev database: the browser check left one SYNTHETIC reject mark (complaint 1, domain) and one AI reading. Both
  insert-only by design; they cannot be removed without breaking that rule.
- (Solved 22 Dec, C62: `tools/mutate_complaint.sh`.) No mutation check (`tools/mutate_*.sh`) was written for the new backend modules, unlike F06-F29.
- Not checked by eye: Reviewer role, 1366 x 768 two-column layout of the complaint page (the pane was narrower, so it
  showed one column), keyboard-only walk of the mark forms.

## 6 Assumptions

- Auditors may open a complaint's facts and identifiers (their server routes allowed it since F06); text, suspect
  details and the AI reading stay with Analysts and Reviewers, like the complaint text.
- The AI reading is quoted from the complaint, so it is treated like the complaint text (audited, not for Auditors).
- One row per identifier: roles are set per identifier in F07, so a mark goes to every sighting of it in the complaint.
- An added identifier re-runs the file's correlation; that step only inserts what is missing (F08), so nothing else
  changes. While the file is still being compared, adding is refused with a plain message.
- Highlight styles use neutral fills and underline patterns, because red/amber/green are kept for risk and status.

## 7 Questions

1. Should later steps follow an officer's marks? For example: a rejected website is no longer visited or scored, and
   its case closes; a role set by an officer replaces the AI's in scoring. This changes pipeline behaviour, so it is
   your decision (it would be a separate, small backend change with its own tests).
2. May I build a small frozen SYNTHETIC set (about 60 complaints) to measure the AI reading, run only when the full
   tests are not running?
