# Frontend upgrade, Stage 6: human verification, notices and evidence (report)

22 Dec 2026. Design: `STAGE2_DESIGN.md` S10-S13, S15, W7/W9/W10 (approved, DECISIONS C55). Decision record:
DECISIONS C58. Not committed.

## 1 Feature and status

The officer's review work in one place: a review queue with six lists, a review workspace you can drive from the
keyboard, supporting evidence attached to a decision, remarks on flag checks, an Act panel that says what is still
missing, notice steps with a check before anything is written, an Evidence list of every sealed bundle and a
filterable Notices list. Backend B13 and B14 (both named in the approved design). **DONE** for the agreed scope.
Journeys J2-J4 work in the tests; each step was also checked by eye on the dev data, except saving a decision, an
upload and writing a notice (section 5).

## 2 What now works

**Backend additions (read only and additive; no table, migration, pipeline step or existing answer changed):**

| What | Route | Who | Notes |
|---|---|---|---|
| B14 two more lists | `GET /records?step=returned` and `?step=further` | Analyst, Reviewer, Auditor | Both are parts of "To decide". Returned = the Reviewer returned the latest decision. Further = the latest decision is "Requires further examination". The answer gets two more counts, `returned` and `further`; the older four keys are unchanged. The list export (`/output-records.csv/.xlsx`) takes the same values. One SQL condition (`STEP_WHERE`) serves both. |
| B13 evidence list | `GET /evidence-bundles?find=&offset=&limit=` | Analyst, Reviewer, Auditor (not Admin, C19) | Every sealed bundle, newest first: record, acknowledgement number, website (text), manifest SHA-256, WACZ yes/no, who sealed it and when, SYNTHETIC mark, and the draft notice it was sealed for. Pages of at most 200. `Cache-Control: no-store`. Downloads and seal checks still go through the existing per-bundle routes, which write to the audit log. |

**Screens:**

- **Review queue (S10, `/queue`)**:
  - Six lists, each with its count: To decide · To approve · Returned · Further examination · Approved · All.
  - New filter: daily file number (digits only).
  - The list and every filter live in the address bar, so Back, reload and a shared link show the same list.
  - Clear filters button.
  - J / K move down and up the rows; Enter opens the case.
  - A row shows "acknowledgement · file N · time".
  - The CSV/Excel links export exactly the list on screen.
  - The filter row now wraps at narrow widths (it was squeezed at 1024 px).
- **Review workspace (S11, `/case/{id}`)**:
  - "Case n of m in 'To decide'" with Previous (K) / Next (J), in the list the officer came from.
  - G then R/P/V/D/C/E/O opens a tab; the tab is kept in the address (`?tab=`).
  - Keys 1-7 pick a decision in the design's order. A key does nothing for an action the server does not offer (e.g. Accept without an AI proposal).
  - Ctrl+Enter, or "Save and open next", saves and opens the next case.
  - ? shows or hides the list of keys. No single key fires while the officer types in a box.
  - Supporting evidence (PNG, JPEG or PDF, at most 20 files of 20 MB):
    - Each file is stored first (existing `POST /evidence-files`).
    - It is shown with its SHA-256 and can be removed before saving.
    - The decision names it by hash.
    - "Add the attached files only" (`record_evidence`) is offered once a file is attached.
    - A refused file says why, in words, with its name.
  - Flag checks: an optional remark goes with Confirm/Reject; a saved remark is shown under the flag.
  - Act panel:
    - Before approval: says in words what is missing (no decision, waiting for a different Reviewer, or returned).
    - After a second person approved: offers "Notice steps".
    - Seal evidence and Watch work at any time, as before.
  - After a decision or approval the queue counts refresh, so "Case n of m" stays right.
- **Notice steps (S12, Evidence and notice tab)**:
  - Six steps, each with its state in words: (1) decision approved by a second person, (2) evidence sealed, (3) details, (4) check, (5) approval by a third person, (6) files.
  - Step 2 says the server seals a new bundle when the draft is written (as built in F14).
  - Step 4 shows everything that will go into the draft before anything is written: template + version (PLACEHOLDER), category, case, addressee, officer and rank, order, provisions, evidence rule.
  - "Back to the details" keeps what was typed. Only "Write the draft" calls the server.
  - The notice list says when a draft waits for a third person, and who that may be.
- **Evidence (S13, `/evidence`, new menu item under Act)**:
  - Every sealed bundle with its case (link), the website as text, who sealed it, its draft notice, a seal check with the result in words (naming any changed file), the ZIP and the DRAFT certificate.
  - Search and page are in the address bar.
  - Link to `/verify`, which is kept.
- **Notices (S15, `/notices`)**:
  - "N drafts wait for approval by a third person".
  - A state filter kept in the address (`?state=`) and the template name.
  - Status badges with words; DOCX/PDF only when they exist.
- English and Tamil for every new text.

**Files created:** `backend/tools/mutate_review_lists.sh`, `frontend/src/pages/EvidencePage.tsx`,
`frontend/src/test/review.test.tsx`, this report.
**Files changed:**
- Backend: `backend/app/triage_api.py`, `backend/app/output_api.py`, `backend/app/evidence_api.py`.
- Backend tests: `backend/tests/test_triage.py`, `test_evidence.py`, `test_notice.py`.
- Frontend code: `frontend/src/cases.ts`, `App.tsx`, `app/routes.ts`.
- Frontend pages: `pages/QueuePage.tsx`, `CasePage.tsx`, `FlagTable.tsx`, `EvidenceTab.tsx`, `NoticesPage.tsx`.
- Frontend text and styles: `locales/en.json`, `locales/ta.json`, `styles/shell.css`, `styles/legacy.css`.
- Frontend tests: `test/cases.test.tsx`, `router.test.tsx`, `auth.test.tsx`.
- Docs: `docs/DECISIONS.md` (C58), `docs/ARCHITECTURE.md` (API rows), `docs/APP_GUIDE.md` (Evidence), `CLAUDE.md`.

## 3 How to try it

1. `scripts/start.ps1 -Lab` (or, if it runs already, rebuild the UI: `NETWORK_MODE=lab docker compose up -d --build --wait api`).
2. Sign in at http://127.0.0.1:8080 as `demo.analyst1` (accounts in the git-ignored `demo-accounts.txt`).
3. Then:
   - Queue: Triage queue → click the six lists; type a daily file number. Press J J K, then Enter.
   - Case: Previous/Next, J/K, G then P, "Keyboard keys (?)"; press 5, then Ctrl+Enter.
   - Notice: Evidence and notice tab → steps → Prepare a draft notice → Next: check what goes in → Back / Write the draft (only on an approved case; a second account is needed for the approval).
   - Evidence: Act → Evidence → Check the seal.
   - Notices: Act → Notices → Show.
4. Tests:
   - UI: `MSYS_NO_PATHCONV=1 docker run --rm -v E:/THADAM/frontend:/fe -v thadam_fe_nm:/fe/node_modules -w /fe node:22.24.0-bookworm-slim sh -c "npm run typecheck && npx vitest run"`
   - Backend: `docker compose --profile test --profile lab run --rm tests pytest -q tests/test_triage.py tests/test_evidence.py tests/test_notice.py tests/test_output.py`
   - Mutation: `docker compose --profile test --profile lab run --rm -v "E:/THADAM/backend/tools:/scratch:ro" tests sh /scratch/mutate_review_lists.sh`
   - Everything: `scripts/test.ps1`

**What to test (checklist for the owner):**
- [ ] The queue shows six lists with counts; Returned and Further examination open their lists (empty lists say so).
- [ ] A daily file number narrows the list; Clear filters empties it; reload keeps the list.
- [ ] J/K move the focus in the queue; Enter opens the case; Back returns to the same list.
- [ ] The case shows "Case n of m"; Previous/Next and J/K step through; the last case has Next turned off.
- [ ] G then P opens Payment; reload stays on Payment.
- [ ] Number keys pick a decision; typing in Remarks does not trigger keys.
- [ ] Attach a PNG: it shows a SHA-256 and a Remove button; a .txt is refused with words.
- [ ] Confirm or Reject a flag with a remark; the remark is shown afterwards.
- [ ] Before approval the Act panel says why no notice is possible; after a different Reviewer approves, "Notice steps" appears.
- [ ] Notice: the check step lists everything; nothing is written until "Write the draft".
- [ ] Evidence lists bundles with their notice; Check the seal says "Unchanged: N files match the seal."
- [ ] Notices: the state filter works and says how many drafts wait.
- [ ] Switch to தமிழ் and check the same screens; a phone width (375 px) shows no sideways scroll.
- [ ] As Admin, `/evidence` is not offered and shows System health.

## 4 Test results (real output)

- UI: typecheck clean; `vitest`: **Test Files 23 passed (23), Tests 214 passed (214)** (was 197; 17 new in `review.test.tsx`; the existing notice-form test now clicks through the check step).
- Backend, affected files (test_triage, test_evidence, test_notice, test_output): **130 passed** in 749 s (MEASURED). New tests:
  - `test_returned_and_further_examination_lists`
  - `test_every_bundle_in_one_list_newest_first`
  - `test_the_bundle_list_names_the_notice_it_was_sealed_for`
  - the role table covers `GET /evidence-bundles`
- Mutation `tools/mutate_review_lists.sh`: **10 of 10 caught** (MEASURED): returned list, further list, returned count, export, newest first, search, total, Admin refused, no-store, notice named.
- Full `scripts/test.ps1`: **backend 1857 passed** in 3253 s (54 min, MEASURED; was 1854), UI 214 passed, capture isolation **20 passed, 0 failed**. The model was not loaded during the run.
- Browser, dev data (lab, `demo.analyst1`, 1024 px):
  - Queue: 179 to decide, 180 in all. J J moved the focus to the second row; Enter opened `/case/10`.
  - Case: "Case 2 of 179 in 'To decide'"; J went to case 134 and K back to case 10. G P set `?tab=payment`; key 5 picked "Requires further examination". The keys list opened from its button.
  - Act panel and steps on an undecided case said why no notice is possible.
  - Evidence: 2 bundles; bundle 2 named THADAM-DRAFT-2026-000001; "Unchanged: 13 files match the seal."
  - Notices: "1 draft waits for approval by a third person."
  - Tamil at 375 px (queue, case, Evidence): no sideways page scroll, no control under 44 px in the queue.

## 5 Not done / not verified

- **Not done by eye on the dev data, to leave it unchanged:** saving a decision, uploading a file, approving, and writing a notice. These are covered by the UI tests (with server answers set by the test) and by the backend tests (real database). They are not yet covered end to end in a browser.
- The "?" key could not be sent by the browser tool (it sends an empty key name). The key works in the UI test; the button was checked by eye.
- (Solved 22 Dec, C62.) "Case n of m" and Previous/Next only cover the page of 50 the queue shows; they do not jump to the next page.
- Notice steps have no template choice and no rendered preview of the draft. Both would need a backend change that the design did not plan for. The check step lists the contents instead.
- The queue row has no AI type (the list route does not send it).
- The screen keeps the name "Triage queue" (the design said "Review queue").

## 6 Assumptions

- J = next, K = previous (the design's keyboard note, Gmail order). The W7 drawing had them the other way round.
- Returned and Further examination are parts of "To decide", so their cases are also counted there.
- Sealing and Watch stay possible before approval; only the notice needs it (as built in F13/F14).
- Evidence is under Act in the menu, next to Notices and Verify a bundle.

## 7 Questions

None blocking. If the owner wants a different J/K order, or the name "Review queue", it is a one-line change.
