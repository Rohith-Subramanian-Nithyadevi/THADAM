# Frontend upgrade, Stage 7: Today, operations and settings (report)

22 Dec 2026. Design: `STAGE2_DESIGN.md` S2, S14, S16-S20, W1, G14 (approved, DECISIONS C55). Decision record:
DECISIONS C59. Not committed.

## 1 Feature and status

A home page that says what needs a person now (Today), a search box in the header, one Reports page with every
download, a read-only Reference lists page, and Monitoring split into two tabs. Backend B4, B8 and B9, all named in the
approved design. **DONE** for the agreed scope, with one planned item kept small: Rules, Users, Blacklists and Audit
log keep the look they already have (C48 style), with no further restyle (section 5). Journeys J5 (watch), J7 (audit)
and J8 (change rules) work through these screens; J7 and J8 use the existing Audit log and Rules screens unchanged.

## 2 What now works

**Address change (the only one in the whole upgrade):** Today is now `/`. System health moved to `/health`. An unknown
address, or a screen the role may not open, now shows Today instead of System health, and a forbidden address is
corrected to `/`.

**Backend additions (read only and additive; no table, migration, pipeline step or existing answer changed;
`app/dashboard_api.py`):**

| What | Route | Who | Notes |
|---|---|---|---|
| B4 Today counts | `GET /dashboard` | all four roles | Analyst, Reviewer, Auditor: review counts from the **same query as the triage queue** (to decide by shown level, to approve, returned, further, done, all), open alerts by level, active watched sites and the next due check, draft notices waiting for a third person (files written, no approval decision: the same rule as the notice view), the last 5 files, failed visits in the last 24 h by outcome, the AI queue. Admin: files by state, last file's state and time, visits, AI queue. **No case data and no file names for the Admin (C19).** `Cache-Control: no-store`. |
| B8 search | `GET /search?q=` (2-200 characters) | Analyst, Reviewer, Auditor | Text matched as written (`%` and `_` cannot act as wildcards). Five groups: complaints (acknowledgement number), websites, other identifiers, draft notices (reference number), campaigns (by a member website). Each group gives its total and at most 5 hits. `no-store`. |
| B9 reference lists | `GET /config/reference` | Reviewer, Auditor, Admin (as the design) | Website types, fraud categories and types, payment modes, link types (strong first), status order, visit outcomes, change types with levels, brands, allow list. No write route. `no-store`. |

**Screens:**

- **Today (S2, `/`)**:
  - Every number is a link to the list behind it, already filtered: to decide (and per level: Critical, High, Medium,
    Low, Not scored yet; a level with none is left out), to approve, returned, further examination → Triage queue;
    alerts → Monitoring; watched → Monitoring, Watched tab; drafts waiting → Notices; each failed-visit reason →
    Websites filtered by that last-visit outcome.
  - A Reviewer reads "… by a Reviewer who did not make them". An Auditor sees the same cards titled "Waiting for a
    person" and file names without Intake links.
  - "Counts read at …", refreshed every minute and with **Read again**. A failed read shows an error with Try again,
    never zeros.
  - "A site that could not be checked is Unknown, not safe" on the visits card.
  - The Admin sees system counts only: files by state, last file, visits by reason (not linked: the Admin may not open
    Websites), AI queue, and the sentence "Case counts are not shown to the Admin (decision C19)". No search box.
- **Search (G14, header box + `/search?q=`)**: for Analyst, Reviewer, Auditor. Fewer than 2 characters does nothing.
  The text lives in the address. Groups with nothing found are left out; "Showing 5 of N" with **See all** to the
  filtered list (Websites, Identifiers, Triage queue, Notices, Campaigns). Every hit opens a THADAM page; no link leads
  to a website itself.
- **Reports (S16, `/reports`)**: every export in one place, each role sees only its own: review records (all / to
  decide / approved, CSV or Excel; PS section C), alert history (open / all, CSV or Excel), audit log CSV (Auditor,
  Admin), and where the per-item files are (case record, payment risk, evidence bundle and DRAFT certificate, draft
  notice files). Each of these downloads is already written to the audit log (checked in the code: `output.exported`,
  `alerts.exported`, `audit.exported`).
- **Reference lists (S19, `/reference`)**: read only, with contents links. Lists from the PS say so; fraud types,
  change-type levels and brands/allow list carry **PLACEHOLDER - NOT THE OFFICIAL SCHEMA**. SYNTHETIC lab brands are
  marked. No edit buttons.
- **Monitoring (S14)**: two tabs, Alerts and Watched websites (with the count). The tab and the alert state
  (open / acknowledged / all) live in the address. Each website opens its THADAM profile.
- **Menu**: Today first for everyone; Reports under Act; Reference lists under Administration.

## 3 How to try it

1. `scripts/start.ps1 -Lab`, then sign in at http://127.0.0.1:8080 as `demo.reviewer1`. You land on **Today**.
2. Click **High** in "Needs you": the Triage queue opens on To decide, High, with the same number.
3. Type `labbank` in the search box and press Enter: websites, an e-mail identifier and campaign CMP-2026-0001. Open a
   URL hit: its website profile opens.
4. Menu → Monitoring: switch to **Watched websites**; the address shows `?tab=watched`.
5. Menu → Reports: the CSV/Excel links download (each one is written to the audit log).
6. Menu → Reference lists: 21 website types in PS order; three PLACEHOLDER labels.
7. Switch to தமிழ் and narrow the window to 375 px: the cards stack, nothing runs off the side.
8. Sign in as `demo.admin`: Today shows system counts only, no search box; Reports shows only the audit log.

## 4 Test results (real output)

All run on 22 Dec 2026 on the dev laptop, no model loaded (MEASURED).

| Check | Result |
|---|---|
| New backend tests `tests/test_dashboard.py` | 18 passed (85 s) |
| Added: `test_notice.py` (notice waiting count), `test_monitor.py` (alerts by level, watched, stopped watch) | in the affected-file run below |
| Affected files `test_dashboard.py`, `test_monitor.py`, `test_notice.py` (after the last test changes) | 109 passed (496 s) |
| Mutation `tools/mutate_today.sh` | first run 14/16 caught: T5 (stopped watch still counted) and T11 (websites also counted as identifiers) survived, so two assertions were added; second run **16/16 caught** |
| UI type check + `vitest` | 226 passed, 24 files (12 new in `src/test/today.test.tsx`; ten older files updated for the new home page and the Monitoring tabs) |
| Full `scripts/test.ps1` | backend **1877 passed** in 3237 s (1 warning), UI 226 passed, isolation **20 passed, 0 failed** |
| Browser, lab data, Reviewer | Today: 179 to decide = High 17 + Medium 50 + Low 72 + Not scored 40; the High link opens the queue with "To decide (17)"; "Not attempted (offline): 5" opens Websites with 5 websites; search `labbank` → 4 websites, 1 e-mail, campaign CMP-2026-0001, a URL hit opens its website profile; Monitoring `?tab=watched`; Reports; Reference lists (21 / 24 / 14 / 12 / 6 / 15 / 11 / 46 rows, 3 PLACEHOLDER labels); Tamil at 375 px: page width 375, nothing wider, no button under 44 px |
| Browser, Admin | Menu Today, Reports, System health, Rules, Reference lists, Audit log, Users, Blacklists; no search box; one link on Today (System health); no file names |

Fixed during the checks: the Admin's visits card said "each reason opens the websites…" although the Admin gets no
links; it now says only "A site that could not be checked is Unknown, not safe" (UI test added, checked in the
browser after the rebuild). Docker Desktop had stopped this morning (a stale `run\dockerInference` file blocked its
start); the three stale files in `%LOCALAPPDATA%\Docker\run` were removed and it started normally, no reset.

## 5 Not done / not verified

- **Rules, Users, Blacklists, Audit log (S18, S20)**: no further restyle in this stage; they already use the C48 look
  and work as before. If the owner wants the design's DataTable/Badge components there too, that is Stage 8 polish.
- **Visit counts vs the Websites list**: Today counts *visits* that ended in the last 24 h by outcome; the link opens
  websites whose *latest* visit ended that way (the nearest list that exists). The two numbers can differ; the card
  says how the link works.
- **Search results for notices** open the Notices list (there is no per-notice page); campaigns open the Campaigns
  screen with `?id=`.
- **Saved searches, search suggestions while typing**: not built (not in the design).
- The Today page has no chart (design: "no charts that don't lead anywhere").
- Not checked on a real phone; checked at 375 px in the browser pane only.

## 6 Assumptions

- Reports is open to every role, showing only the downloads that role may already use (the server refuses the rest).
- Search is for the roles that read case data (Analyst, Reviewer, Auditor); the Admin has no search (C19).
- Reference lists follow the design's roles (Reviewer, Auditor, Admin); an Analyst is refused, as the design says.
- "Today's files" shows the last 5 files, not only files of today's date, so a quiet day still shows the latest state.
- The Admin's Today shows no file names (they may contain a date or source but are case files under C19).

## 7 Questions

1. Should the Analyst also see Reference lists (read only)? The design says Reviewer, Auditor, Admin; it is one word to
   change on each side.
2. Is "last 24 hours" right for the failed-visits card, or should it be "since midnight"?

## What to test

- [ ] Sign in as `demo.analyst1`: you land on Today; the menu starts with Today and has Reports under Act.
- [ ] Every number on Today opens a list with the same number (try the level chips, Returned, Notices).
- [ ] "Read again" updates the time on the "Counts read at" line.
- [ ] `/health` shows System health; `/` shows Today; `/no-such-page` shows Today; an Analyst typing `/users` lands on Today.
- [ ] Search: 1 letter does nothing; `labbank` shows grouped hits; See all opens the filtered list; Back returns to the results.
- [ ] Monitoring: the two tabs switch, and reload keeps the tab; an alert's website opens its profile.
- [ ] Reports as Analyst (no audit log), as Auditor (all), as Admin (audit log only).
- [ ] Reference lists as Reviewer; as Analyst the address is corrected to Today.
- [ ] Admin's Today: no case counts, no file names, no search box.
- [ ] Tamil at 375 px on Today, Search, Reports, Reference.
