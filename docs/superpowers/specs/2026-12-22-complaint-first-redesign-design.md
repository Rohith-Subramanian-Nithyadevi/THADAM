# Complaint-first redesign

22 Dec 2026. Status: **waiting for the owner's approval**. Nothing in this document is built yet.
Picture of the look: `docs/frontend/redesign/mockup.html` (example data, not the app).

## 1. Why

The owner cannot follow their own product: the words are the system's, one website shows up as several cases, the home screen says
little, and there is no clear path from a file to a decision. The redesign succeeds when an officer who has never seen THADAM can take
one complaint from upload to decision without asking what a word means, and the owner can show the same path to a jury.

**What the owner decided:** officers work complaint by complaint; the screens are rebuilt around that, on the existing server; a plain
"Dashboard" with no group label above it; a dashboard per role; simple English everywhere; no underlined links; nothing that looks
AI-made; look, colours and fonts are left to the designer.

**Not part of this:** scoring rules, evidence format, approval rules, security, AI models. The Lab/Offline/Online switch is separate and
is finished after the redesign. No official integration is claimed.

**It fails if** a government name or value from the PS changes, Unknown is ever shown as safe, a button does nothing, or a role sees more
than it may see today.

## 2. Approaches considered

| | What | Trade-off |
|---|---|---|
| 1 | Restyle and rename the present screens | Fastest; keeps the flow that causes the confusion |
| **2 (chosen by the owner)** | Rebuild the screens around the complaint, keep the server | Most screens are rewritten; tested parts underneath stay |
| 3 | Start again from zero | Throws away working, tested parts before 29 January |

## 3. The path

```
Upload file  ->  Complaints  ->  one complaint, 4 steps  ->  Approval by a second officer  ->  Notice / Watchlist
```

"Thadam" (தடம்) means a trail. The numbered line that joins the steps is the one visual signature. It appears only where there is a real order: a
file being read, a complaint's four steps, a notice's steps.

## 4. Menu

No group labels. A thin gap separates daily work from records. Each role sees only what it can use.

| Menu item | Replaces | Analyst | Reviewer | Auditor | Admin |
|---|---|---|---|---|---|
| Dashboard | Today | yes | yes | yes | yes |
| Complaints | Intake, Triage queue | yes | yes | read | - |
| Approvals | Triage queue "to approve" | - | yes | - | - |
| Websites | Websites | yes | yes | read | - |
| Scam details | Identifiers | yes | yes | read | - |
| Linked scams | Campaigns | yes | yes | read | - |
| Watchlist | Monitoring | yes | yes | read | - |
| Notices | Notices | yes | yes | read | - |
| Evidence | Evidence, Verify a bundle | yes | yes | read | - |
| Reports | Reports | yes | yes | yes | yes |
| Activity log | Audit log | - | - | yes | yes |
| Users | Users | - | - | - | yes |
| Settings | Rules, Reference lists, Blacklists, System health | health | health, rules, lists | health, rules, lists | all |

Old addresses keep working: they open the new screen.

The top bar is one line: search, a mode label (Lab / Offline / Online), text size, language, and the officer's name with Sign out in it.
Breadcrumbs are replaced by one "Back to ..." button.

## 5. Dashboards

Each one answers "what must I do now?", in this order: one next action, the waiting work, then what changed. A number is always a button to
the list behind it. When nothing is waiting, it says so.

**Analyst (the patrol officer: works through complaints)**
1. *Start here*: the most urgent complaint not yet decided, with its loss, its website and why it is urgent. Button: Open complaint.
2. Four numbers: To decide, Sent back to you, Needs more checking, Rows needing correction.
3. *Next complaints*: up to eight, most urgent first. Urgent = risk level, then money lost, then newest. A tag marks a complaint filed within 24 hours of
   the loss, because money may still be traceable. THADAM does not freeze money and does not say it does.
4. *Today's file*: how far it has been read. *Watchlist*: websites that changed.

**Reviewer (the supervising Inspector: checks others' decisions)**
1. *Start here*: the oldest decision waiting for approval that this Reviewer did not make.
2. Four numbers: Decisions to approve, Notices to approve, Rule changes to approve, High-risk complaints nobody has decided.
3. *Waiting for you*: officer, website, their decision, how long it has waited.
4. *Growing scams*: linked scams with new websites or complaints this week.

**Auditor (checks that the rules were followed; reads only)**
1. *Is the activity log unbroken?* Last check, result, button to check now.
2. Four numbers for the last 7 days: decisions, approvals, times complaint text was opened, refused actions.
3. *Worth a look*: refused access, one person opening complaint text many times, failed sign-ins. (A refused attempt to approve one's own decision is not logged today, so it is not promised here.)
4. Evidence files sealed recently, with a button to verify a file.

**Admin (keeps it running; sees no case data, C19)**
1. *Is everything working?* One line, then only the parts that need attention.
2. Four numbers: accounts locked, accounts not set up, complaints waiting for the AI, files that stopped.
3. Mode and since when. Blacklists and their age.

## 6. Screens

**Complaints.** Upload is one button at the top. Below, one list of all complaints, newest file first, with the filters To decide, Sent back, Waiting for
approval, Needs more checking, Finished, No website, and a file picker. Columns: complaint, what it is about (type, money lost, date), website and risk, status. An uploading file shows one line on a trail:
*Received - Reading - Checking websites - Ready*, with "3 of 4 complaints read". Technical detail opens only on request or when something stopped. *Needs
correction (n)* lists rows not accepted, each with its Excel row number, the reason, and what to fix.

**One complaint.** One page, four steps down the trail, with Previous / Next complaint at the top.
1. *What happened*: type, money lost, when, police station; "Read the full complaint" (still recorded in the log). A short AI summary, marked as AI, is made when the officer asks for it, as today: the one real run took 43 seconds, so making one for every complaint would hold up the AI's other work.
2. *Scam details found*: Websites, Money went to, Contacts. Each has: the value, *Belongs to* (Scammer / Victim / Not sure), who said so (from the form, AI guess, or the officer's name), "Also
   in 3 other complaints". Actions: Correct, Wrong, Add one that was missed.
3. *Website check*: one block per website. Screenshot, risk level, the three strongest reasons in words, whether it was seen before, what could not be checked. "See the full check" opens Reasons, Payments, Site details, Files.
4. *Your decision*: per website: agree with the AI's website type; choose another type; the AI is wrong but the type is not known; needs more checking; not a scam. When the AI has not suggested anything yet, the screen says so and leaves out the choices that need it. Adding only a remark or an evidence file stays possible. These are the eight PS actions the server has today; PS names and values are shown exactly. A remark. Button: Save and open next.
   Afterwards the block becomes: decided by whom, waiting for approval, approved.
A complaint with no website says so and offers "Add one that was missed"; there is nothing to decide.

**Approvals.** Reviewer only: decisions on the left, the case with the officer's reasons on the right, Approve or Send back (a reason is needed). Notices and rule
changes are two more filters. Own decisions are listed as "needs another Reviewer".

**Websites, Scam details, Linked scams, Watchlist, Notices, Evidence, Reports, Activity log, Users, Settings.** Same data as today in the new layout and words: one
sentence saying what the screen is for, one main action, one list. The nine tabs of a website become four: Overview, Checks, Complaints, History.

## 7. One website, once

Today a complaint naming `https://shop.example/offer` makes two records, for the address and for its domain. The PS record stays as it is. On screen, records of one
complaint that share a registrable domain are one website. A decision or approval on it is stored for each of those records in one transaction: all or none, and each is written to the log. If one of them may not be approved by this Reviewer, none is. If they already differ, the screen shows both and asks. Exports are
unchanged, and so is the count of records in them.

## 8. Words

| Now | New |
|---|---|
| Today | Dashboard |
| Intake | Complaints |
| Identifier | Scam detail (or simply: website, phone, UPI ID, bank account) |
| Rows saved | Complaints accepted |
| Set aside | Needs correction |
| Whose (AI) | Belongs to; "AI guess" |
| Seen before | Also in other complaints |
| New or updated | First time / Updated copy |
| Checked by an officer | Checked by (name) |
| Triage queue | To decide |
| Campaign | Linked scam |
| Monitoring, alert | Watchlist, change |
| Seal a bundle, verify a bundle | Create evidence file, check an evidence file |
| Coverage | How much could be checked |
| Domain lookups | Who registered the website |
| Not attempted (offline) | Not visited: THADAM was offline |
| Row 2 | Complaint 1 (Excel row 2) |

Complaints are numbered from 1 in the order of the file; the Excel row is shown beside it, because row 1 holds the column headings and officers need the real row to
correct the file. Names and values fixed by the PS are never reworded. Every Tamil text is written together with the English one; a Tamil speaker must check it (open).

## 9. Look

Reading this as: a daily working tool for police officers, in a calm institutional language. ENERGY 1 / RHYTHM 2 / MOTION 1.

- **Colour:** deep navy menu, white work area on a very light cool grey, one blue for things you can press. Red, orange, amber, green only for risk and status, with a word. Reason: the
  menu anchors the page, and colour then only ever means "press" or "status".
- **Type:** Noto Sans and Noto Sans Tamil, already bundled; the same shapes in both languages. Four sizes: 28 page title, 19 section, 16 text, 14 supporting. No capitals-only labels, no monospace except hashes.
- **Links:** no underline at rest; links are blue, bold and shown with a pointer; underline on hover and keyboard focus. Links inside a sentence keep a faint underline, so colour alone never carries it.
- **Surfaces:** one level of box, never a box in a box. Lists are rows with space, not grids of lines.
- **Motion:** none except 120 ms hover feedback and the reading progress; off when the computer asks for less motion.
- **Never:** gradients, glow, glass, emoji, decorative icons, stripes on cards, pills on everything, invented numbers.
- Contrast 4.5:1 or more; full keyboard use; 44 px targets on touch; 1366x768 first, down to 360 px; text size control kept. On phones and tablets the menu folds behind a button that says Menu.

## 10. Server additions

1. `GET /complaints`: complaints of all files with a status, filters, counts, and websites grouped (section 7).
2. `POST /complaints/{id}/websites/{domain}/decision` and `/approval`: section 7, using the present rules and database checks.
3. `GET /dashboard` gets more fields: it gives each role the facts in section 5. The Admin's answer still holds no case data.
4. The activity numbers for the Auditor, counted from the audit log.

Every existing route keeps its present answer; only the dashboard gains fields. No migration is expected.

## 11. Order of work

1. Look, menu, words, four dashboards.
2. Complaints list, upload, one complaint with its decision (server additions 1 and 2).
3. Approvals, Websites, Scam details, Linked scams.
4. Watchlist, Notices, Evidence, Reports, Activity log, Users, Settings.
5. Tamil, keyboard, contrast and phone checks on every screen; old screens and unused styles removed; guides updated.

Each part is tested, checked in a browser as each role in English and Tamil, shown to the owner, and followed by the git commands. Existing UI tests are changed only where
the design changes what they check; the backend tests stay as they are and must pass.

## 12. My calls, for the owner to check

- An Analyst does not get an Approvals item; the status on each complaint shows where it is.
- "Triage queue" disappears as a screen: it becomes the To decide filter of Complaints.
- The AI summary stays on request.
- Urgent means risk level, then money lost, then newest.
- System health, rules, lists and blacklists sit together under Settings.
- This replaces parts of DECISIONS C48 and C50 (menu and link look) and C55 to C59 (menu and names); a new decision row records it when built.
