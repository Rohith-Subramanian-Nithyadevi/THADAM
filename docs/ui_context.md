# UI context: the complete THADAM interface

Written 25 Dec 2026, read from the code at commit `76442b7`; section 7 and the parts it names brought up to the deck theme (C70) the same day. For anyone (person or AI assistant) who works on the interface.

**What THADAM is:** a local workbench where police officers read cyber crime complaints, see what was found about the websites named in
them, and decide. It runs on one computer. The AI and the risk score only advise; people decide, and a second person approves.

**Where to look first**

| You want to | Go to |
|---|---|
| Know who sees which screen | [2. Roles and menu](#2-roles-and-menu) |
| Follow a complaint from upload to notice | [3. The main path](#3-the-main-path-through-the-app) |
| Understand one screen | [5. Screen by screen](#5-screen-by-screen) |
| Change or add something | [6. Shared parts](#6-shared-parts), [7. Look](#7-look), [12. How to add or change a screen](#12-how-to-add-or-change-a-screen) |
| See what Jai Pranav's laptop sessions added | [10. Our own part](#10-our-own-part-19-to-25-dec) |
| Know what is unfinished | [13. Still open](#13-still-open) |

Other documents: [APP_GUIDE.md](APP_GUIDE.md) (how to use each screen), [ANALYST_GUIDE.md](ANALYST_GUIDE.md) (for officers),
[DECISIONS.md](DECISIONS.md) (reasons; the C numbers below), [ARCHITECTURE.md](ARCHITECTURE.md) (server side).

## 1. At a glance

| Topic | Fact |
|---|---|
| Built with | React 19, TypeScript 7, Vite 8. Exact versions in [package.json](../frontend/package.json) |
| Server data | `@tanstack/react-query`; older screens use an own small loader (section 8) |
| Languages | English and Tamil (`i18next`), 2,041 texts in each |
| Styles | CSS Modules plus three global sheets. No Tailwind, no component library |
| Routing | Own small router, no package |
| Fonts | Noto Sans and Noto Sans Tamil, bundled. Nothing is loaded from the internet |
| Size | About 15,900 lines in [frontend/src](../frontend/src/), tests included |
| Address | http://127.0.0.1:8080, served by the `api` container |
| Last full UI test run | 289 passed (24 Dec 2026) |

**Old and new screen names.** Code, routes and older documents often use the old name.

| On screen now | Name in the code |
|---|---|
| Dashboard | `today`, `DashboardPage` |
| Complaints, Upload a file | `complaints`, `intake` |
| Scam details | `identifiers`, `ids` |
| Linked scams | `campaigns` |
| Watchlist | `monitoring` |
| Activity log | `audit` |
| Full website check (one website in one complaint) | `case`, `record` |
| Settings > System health | `health` |

## 2. Roles and menu

Four roles. The menu shows only what a role may open, but **the server checks every request again**; hiding a button is not the protection.
The table lives in one place, [routes.ts](../frontend/src/app/routes.ts), and feeds the router, the menu and the screens.

| Menu item | Address | Analyst | Reviewer | Auditor | Admin |
|---|---|:-:|:-:|:-:|:-:|
| Dashboard | `/` | yes | yes | yes | yes |
| Complaints | `/complaints`, `/complaints/{id}` | yes | yes | read | no |
| (under Complaints) Upload a file | `/intake`, `/intake/{id}` | yes | yes | no | no |
| (under Complaints) Full website check | `/case/{id}` | yes | yes | read | no |
| Approvals | `/approvals` | no | yes | no | no |
| Websites | `/websites`, `/websites/{id}` | yes | yes | read | no |
| Scam details | `/identifiers`, `/identifiers/{id}` | yes | yes | read | no |
| Linked scams | `/campaigns` | yes | yes | read | no |
| Watchlist | `/monitoring` | yes | yes | read | no |
| Notices | `/notices` | yes | yes | read | no |
| Evidence | `/evidence` | yes | yes | yes | no |
| (under Evidence) Check an evidence file | `/verify` | yes | yes | yes | no |
| Reports | `/reports` | yes | yes | yes | yes |
| Activity log | `/audit` | no | no | yes | yes |
| Users | `/users` | no | no | no | yes |
| Settings > System health | `/health` | yes | yes | yes | yes |
| Settings > Rules, Reference lists | `/rules`, `/reference` | no | yes | yes | yes |
| Settings > Blacklists | `/blacklists` | no | no | no | yes |
| Search results (from the search box) | `/search?q=` | yes | yes | yes | no |

- **Admin sees no case data at all** (C19): no complaints, websites or evidence files.
- **Auditor** reads and checks, but does not decide and cannot open complaint text or suspect details.
- **Maker is not checker:** nobody approves their own decision. The screen says so beforehand; the server and the database refuse it.
- An unknown or forbidden address shows the Dashboard.

## 3. The main path through the app

1. **Upload a file** (`/intake`). If the columns are not known, the officer matches them once.
2. **The file is read** (`/intake/{id}`): rows saved, scam details found, websites visited, looked up and scored. Progress is live.
3. **Dashboard** says which complaint to open first.
4. **One complaint** (`/complaints/{id}`) in four steps: what happened, scam details found, website check, your decision.
5. **Approvals:** a Reviewer who did not decide approves or sends it back.
6. **Evidence and notice** (`/case/{id}?tab=evidence`): create a sealed evidence file, then a draft notice. A third person approves the notice.
7. **Watchlist** reports later changes of the website. **Reports** gives out PDFs, lists and ZIPs.

THADAM never sends a notice and never blocks a website itself.

## 4. The frame around every screen

| Part | What it does | File |
|---|---|---|
| Start | Loads fonts, the three style sheets, languages, then the app | [main.tsx](../frontend/src/main.tsx) |
| App | Sign-in state, one data store, loads each screen when first opened | [App.tsx](../frontend/src/App.tsx) |
| Frame | Menu, top bar, footer | [app/Shell.tsx](../frontend/src/app/Shell.tsx) |
| Router | Address = state. `Link`, `navigate`, `setSearch`, `useLocation` | [router.ts](../frontend/src/app/router.ts) |
| Error screen | A broken screen shows one sentence and *Reload*, never a blank page | [ScreenBoundary.tsx](../frontend/src/app/ScreenBoundary.tsx) |
| Previous / Next | Steps through a list, also over page borders | [neighbours.ts](../frontend/src/app/neighbours.ts) |

- **Left menu** (236 px, navy): the items of the role, and at the foot the account box with name, role and *Sign out*. Below 900 px it folds
  behind a *Menu* button.
- **Top bar:** search box (not for Admin; nothing is searched while typing), internet mode (links to System health), text size A / A+ / A++,
  English | தமிழ்.
- **Lab mode** shows a plum strip on every screen: SYNTHETIC practice data is visible and only practice websites are visited (C64).
- **Footer:** "Runs on this computer only", the internet mode, and "Decision support only: an officer verifies every result".
- **Filters, tabs and page numbers live in the address** on most screens, so Back, reload and bookmarks work.
- **Signed in elsewhere:** on a refused request, and on returning to the browser tab, the app asks again who is signed in. If another account took
  over, it clears the stored answers and says so (C61).
- **Kept in the browser** (`localStorage`): language, text size, and saved Websites views (name, filters and the search words in them).
  Complaint text is never kept there.

## 5. Screen by screen

All page files are in [frontend/src/pages](../frontend/src/pages/).

### 5.1 Sign in: [SignIn.tsx](../frontend/src/pages/SignIn.tsx)
Three steps: name and password, then the 6-digit code. On the first sign-in the setup key for the authenticator app is shown instead (as text, no
QR picture). Wrong password, locked account and wrong code each have their own sentence. After the code, the Dashboard always opens.

### 5.2 Dashboard `/`: [DashboardPage.tsx](../frontend/src/pages/DashboardPage.tsx)
One layout, four contents: **what to do first, four numbers, then the list**. Refreshes every 60 seconds and with a button. If the server does not
answer, an error shows, never a zero.

| Role | First | Four numbers | Below |
|---|---|---|---|
| Analyst | The complaint to open, with money lost, website and risk | To decide, sent back, needs more checking, rows to correct | Next complaints, newest file, watchlist |
| Reviewer | The decision to approve, or waiting notices | Decisions, notices, rule changes, high risk undecided | Waiting decisions, growing linked scams, watchlist |
| Auditor | Is the activity log unbroken? With a check button | This week: decisions, approvals, texts opened, refused requests | Newest evidence files, failed sign-ins, who opened most texts |
| Admin | Does the system work? | Locked accounts, accounts without code, AI queue, stopped files | Internet mode, link to the blacklists |

### 5.3 Complaints `/complaints`: [FileTable.tsx](../frontend/src/pages/FileTable.tsx), [ComplaintTable.tsx](../frontend/src/pages/ComplaintTable.tsx)
- `/complaints`: one line per Excel file, newest first, after the line *All complaints*; *Work left* / *All files*, search by name, month, 25 at a time, *Upload Excel file* (officers). Title and controls on one line: [TopBar.module.css](../frontend/src/pages/TopBar.module.css) (C74).
- `/complaints?file=<id>`: the table of one file. `/complaints?file=all`, or a filter without a file: every file, newest first. 25 per page.
- **Columns:** complaint, Excel file (only for every file), what it is about, money lost, website with the highest risk, status, report.
- **Search** with its text inside the box, and a **Filter** capsule: [ComplaintFilter.tsx](../frontend/src/pages/ComplaintFilter.tsx), a window with order, risk, money lost, type and dates; filters in use as removable words (C73).
- **Tabs with counts:** All, To decide, Sent back, Waiting for approval, Needs more
  checking, Finished, No website (a tab that holds nothing is not shown).
- *Generate all reports (N)*, and a report button on each row (section 10).

### 5.4 Upload a file `/intake`: [IntakePage.tsx](../frontend/src/pages/IntakePage.tsx)
- CSV or XLSX, 50 MB and 200,000 rows at most by default. While real data is not allowed, the page says SYNTHETIC test files only.
- **Match the columns:** for an unknown layout. Known names are chosen already; the acknowledgement number is required; no field twice.
- After an upload the files table of Complaints opens with the file marked. The list of files that was here is gone (C71).

### 5.5 One file `/intake/{id}`: [BatchPage.tsx](../frontend/src/pages/BatchPage.tsx)

| Tab | Content |
|---|---|
| Progress | Eight steps: rows, extraction, roles by the AI, comparing, visits, lookups, scores, suggestions. A step with nothing done is "waiting", never "clean" |
| Complaints | What was found in each complaint. Filters such as *Nothing found* and *AI unsure* |
| Rows and corrections | The rows as saved, those set aside with the reason, and the complaint text on request |

### 5.6 One complaint `/complaints/{id}`: [ComplaintPage.tsx](../frontend/src/pages/ComplaintPage.tsx)
The heart of the app. The number in the address is a *version* of the complaint. An older version is marked. Officers have Previous / Next.

| Step | What it shows | What an officer can do |
|---|---|---|
| 1 What happened | Facts without personal data; masked mobile number | Open the complaint text or suspect details (**every opening is written to the activity log**); ask for an AI reading |
| 2 Scam details found | Websites, money, contacts, and the victim's own details, each with how it was found | Confirm, reject with a reason, change whose it is, add one |
| 3 Website check | Picture, risk level, three strongest reasons, how many checks could not be done | Choose the website if there are several; open the full check |
| 4 Your decision | State, AI suggestion, decision form, history | Decide; a Reviewer who did not decide approves or returns |

- An address and its domain are **one website with one decision** (C66, C67). Steps 3 and 4 are in [WebsiteDecision.tsx](../frontend/src/pages/WebsiteDecision.tsx),
  the numbered frame of each step in [ComplaintStep.tsx](../frontend/src/pages/ComplaintStep.tsx).
- **Choices:** accept, reject or modify the AI classification (only if there is one), select another category, needs further examination, benign / false
  positive, add a remark only. Files can be attached (PNG, JPG, PDF; 20 files, 20 MB each).

### 5.7 Full website check `/case/{id}`: [CasePage.tsx](../frontend/src/pages/CasePage.tsx)
One website in one complaint. Tabs on the left; the human decision always stays on the right.

| Tab | Content | File |
|---|---|---|
| Reasons | Rule results: found, unknown, not found, does not apply; or all 37 PS parameters. An officer can confirm or reject each reason | [FlagTable](../frontend/src/pages/FlagTable.tsx), [RiskProfileTable](../frontend/src/pages/RiskProfileTable.tsx) |
| Payment | 11 payment parameters, what was read on the page, where payment links led, CSV | [PaymentTab](../frontend/src/pages/PaymentTab.tsx) |
| Website visit | Screenshot, result, redirects, blocked requests, files; *visit again* | in CasePage |
| Domain | Blacklists, watch box, AI investigator, look-alikes, registration and DNS fields | [BlacklistBox](../frontend/src/pages/BlacklistBox.tsx), [WatchBox](../frontend/src/pages/WatchBox.tsx), [InvestigatorBox](../frontend/src/pages/InvestigatorBox.tsx) |
| Complaint | Scam details of this complaint, text on request | in CasePage |
| Evidence and notice | Create, check and download evidence files; the six steps of a draft notice | [EvidenceTab](../frontend/src/pages/EvidenceTab.tsx) |
| Record | The 24 PS fields as exported, with the recommended action | [OutputTab](../frontend/src/pages/OutputTab.tsx) |

- **Right side:** state, AI suggestion ([SuggestionBox](../frontend/src/pages/SuggestionBox.tsx)), approval, decision form, next actions, history.
- **Keys:** `G` then `R P V D C E O` opens a tab, `1`-`7` picks a decision, `Ctrl+Enter` saves, `?` shows the list. Never while typing.
- **Notice steps:** approved decision, evidence file, details, check, approval by a third person, files. Every draft says DRAFT, and the template is a
  PLACEHOLDER until the Wing gives the official one.

### 5.8 Approvals `/approvals`: [ApprovalsPage.tsx](../frontend/src/pages/ApprovalsPage.tsx)
Tabs *Decisions*, *Notices*, *Rule changes*. Left the waiting list, right the officer's reason, the website check and Approve / Return. A Reviewer's own
decisions are listed as needing someone else. Notices and rule changes are only linked from here.

### 5.9 Websites `/websites`: [WebsitesPage.tsx](../frontend/src/pages/WebsitesPage.tsx)
- One row per website, with its addresses grouped under it; 50 per page.
- Filters for risk and status; under *More*: blacklist, visit, review, watched. Sorting, and saved views.

**One website** `/websites/{id}` ([WebsitePage.tsx](../frontend/src/pages/WebsitePage.tsx)) has four parts:
- **Overview:** story at a glance (the strongest rule results, *not* written by AI), screenshot, AI suggestion, decisions, watch box.
- **Checks:** reasons, visits, who registered it, blacklists, payments, linked websites (table or picture).
- **Complaints** that name it, and **History**.

There are no decision controls here; decisions belong to a complaint. Scores and visits are per address, so there is an address picker.

### 5.10 Scam details `/identifiers`: [IdentifiersPage.tsx](../frontend/src/pages/IdentifiersPage.tsx)
Every phone number, UPI ID, account, link and so on, with the number of complaints that name it. Search by words, show only repeated ones, or press *Filter* and tick one or more kinds in the card (`type=url,phone` in the address). Opening
one lists every place it was found.

### 5.11 Linked scams `/campaigns`: [CampaignsPage.tsx](../frontend/src/pages/CampaignsPage.tsx)
Groups of websites that share something strong. A group shows its totals, what is shared with the proof, a drawing (up to 8 websites) and scams that came
back. Officers can take a website out, join groups or set the status, always with a reason.

### 5.12 Watchlist `/monitoring`: [MonitoringPage.tsx](../frontend/src/pages/MonitoringPage.tsx)
*Alerts* (what changed, before and after, level, mark as seen with a note, CSV / Excel) and *Watched websites* (hourly, daily or weekly; check now; stop).

### 5.13 Notices, Evidence, Reports

| Screen | Content |
|---|---|
| Notices `/notices` ([file](../frontend/src/pages/NoticesPage.tsx)) | All draft notices with state, cases, Word and PDF. Written on the full website check, not here |
| Evidence `/evidence` ([file](../frontend/src/pages/EvidencePage.tsx)) | All sealed evidence files: check the seal, ZIP, DRAFT certificate |
| Check an evidence file `/verify` ([file](../frontend/src/pages/VerifyPage.tsx)) | Upload a ZIP that came back from elsewhere; names each changed file |
| Reports `/reports` ([file](../frontend/src/pages/ReportsPage.tsx)) | Records (at most 2,000 per file) and alerts as CSV / Excel, finished complaint PDFs and ZIPs. Activity log as CSV for Auditor and Admin |

### 5.14 Administration and settings

| Screen | Content |
|---|---|
| Activity log ([file](../frontend/src/pages/AuditPage.tsx)) | Every action, newest first; filters, check that the log is unbroken, CSV |
| Users ([file](../frontend/src/pages/UsersPage.tsx)) | Add, rename, change role, switch off, unlock, reset the code. The one-time password is shown once |
| System health ([file](../frontend/src/pages/HealthPage.tsx)) | State of each part with its meaning, and the Offline / Lab / Online switch |
| Rules ([file](../frontend/src/pages/RulesPage.tsx)) | Weights and level limits. Admin writes a draft, a try-out shows what would change, a Reviewer who did not write it activates it |
| Reference lists ([file](../frontend/src/pages/ReferencePage.tsx)) | The eight lists THADAM works from, read only; own lists are marked PLACEHOLDER |
| Blacklists ([file](../frontend/src/pages/BlacklistsPage.tsx)) | Sources with age and size, switch on or off, load a CSV |

### 5.15 Search `/search?q=`: [SearchPage.tsx](../frontend/src/pages/SearchPage.tsx)
At least 2 letters. Results in groups: complaints, websites, scam details, draft notices, linked scams.

## 6. Shared parts

Use these before writing something new. All are in [frontend/src/ui](../frontend/src/ui/) unless a path is given.

| Part | Use it for |
|---|---|
| `Button` | Every normal button. Kinds: primary, secondary, tonal, text. `busy` keeps the keyboard focus |
| `GlowButton` | **Reports only** (section 10) |
| `Badge` | State with a word. Tones: ok, bad, medium, warn, wait, unknown, neutral |
| `DataTable`, `Pager` | Lists. The server sorts and pages; wide tables scroll inside their own box |
| `Dialog` | Windows on top of the page. Handles focus, Tab and Escape |
| `QueryView`, `LoadingState`, `EmptyState`, `ErrorState` | Loading, empty and error with *Try again* |
| `Message` | A sentence after an action: error, warning, success, info |
| `Fact`, `FactList` | A value that is available, none or unknown, with the reason |
| `RiskFacts` | Risk level, percent and how much was checked |
| `AiBlock`, `AiValue`, `DecidedBy` (`Provenance`) | Marks what the AI said and what a person decided. Always the same look |
| `PageHead`, `Info`, `WithInfo` | Page title with explanations behind the "i" button |
| `TraceSteps`, `TraceStep` | Steps and history on the gold line (section 7) |
| `Fingerprint` | The print, only in the four places of section 7 |
| `Hash` | Short SHA-256 with *Copy* |
| `LinkGraph`, `SideBySide` | Picture of linked websites; look-alike names letter by letter |
| `Icon` | Own small icon set. No icon package |
| [CaseBits.tsx](../frontend/src/components/CaseBits.tsx) | `when`, `LevelBadge`, `StatusBadge`, `useLabel`, `PsField` (exact PS name, Tamil meaning below), `Value` (outside data as plain text) |
| [load.tsx](../frontend/src/components/load.tsx) | Loader of the older screens: `useLoad`, `Loading`, `useRefusal` |

## 7. Look

The deck theme (C70, 25 Dec): navy and gold, the colours of the pitch deck. It replaces graphite and amber. Calm, exact, official: paper page, white
boxes with a thin line, no shadow on resting boxes, no gradients.

| Colour | Value | Used for |
|---|---|---|
| Navy | `#20397f` | Menu, main buttons, links, section titles, focus ring on light |
| Navy deep, navy lift | `#182c66`, `#2c4791` | Pressed and menu foot; hover on navy |
| Trace gold | `#f6b73c` | Only the current place, the next action and the trace line. Never as text on a light page |
| Ink, slate | `#18213f`, `#46507a` | Text, quiet text |
| Paper, white, tint | `#f7f8fc`, `#ffffff`, `#e9edf8` | Page; boxes; table heads, chosen rows, quiet buttons |
| Line, field line | `#dce1ee`, `#7f8bb3` | Thin lines; borders of fields and outlined buttons |
| Ridge, periwinkle, mist | `#3f59a6`, `#8fa2da`, `#d3dbf0` | Decoration and lines on navy; quiet text on navy |
| Marker | `#ffdd8a` | Behind the scam details marked in the complaint text |
| Good, bad, medium, warning, unknown, lab | `#2f5a12`, `#a01c2c`, `#8a3c00`, `#704200`, `#4a4a52`, `#692150` | Unchanged, always with a word |

At most one solid gold button per screen: the *Start here* button of the Dashboard. All values live in [tokens.css](../frontend/src/styles/tokens.css);
no other style or component holds a colour code. Two picture files must hold their own: `public/favicon.svg` and `public/chevron.svg`.

| Measure | Value |
|---|---|
| Corners | 8 px controls, 12 px boxes, 6 px badges |
| Spacing | 4 to 40 px, `--s-1` to `--s-10` |
| Text sizes | 12.5, 14, 16, 18, 20, 24 px; h1 28 px in 700, h2 19 px in 600 |
| Height of buttons and fields | 40 px, 44 px on touch and phones |
| Motion | 120 to 180 ms; the gold line on Sign in draws once in 0.9 s; none with reduced motion |

| Part of the theme | Where |
|---|---|
| [Fingerprint](../frontend/src/ui/Fingerprint.tsx): `full` or `mark`, the owner's own two drawings | Sign in, beside the name in the menu, browser tab, `EmptyState`. Nowhere else, and never beside a field like a sensor |
| [TraceSteps](../frontend/src/ui/TraceSteps.tsx): gold line and dots | Four steps of a complaint, eight steps of a file, six steps of a draft notice, history lists |
| [EmptyState](../frontend/src/ui/States.tsx): small quiet print | Lists with nothing in them yet. Not for errors, Unknown, or a filter without a match |

The dot repeats the state word that stands next to it: done = gold, now = larger gold with a navy ring, waiting = hollow, stopped / look / Unknown = the
status colour. The gold line ends at the first step that is not done.

| Sheet | Holds |
|---|---|
| [tokens.css](../frontend/src/styles/tokens.css) | All colours, sizes and spaces |
| [legacy.css](../frontend/src/styles/legacy.css) | Classes of the older screens: `box`, `panel`, `badge`, `act`, `plain`, `linkish` |
| [shell.css](../frontend/src/styles/shell.css) | Frame, signed-out page, filter rows, tabs, table cells |
| `*.module.css` next to a file | Styles of that part only |

Pictures: [deck-theme-screens](samples/deck-theme-screens/).

## 8. How screens get their data

- All calls go to `/api/v1`. There is one file per area in [frontend/src](../frontend/src/):

| File | Area |
|---|---|
| [api.ts](../frontend/src/api.ts) | Sign-in, health, users, files and complaint text |
| [today.ts](../frontend/src/today.ts) | Dashboard, search, reference lists |
| [worklist.ts](../frontend/src/worklist.ts) | Complaints list, approvals, one decision per website |
| [complaints.ts](../frontend/src/complaints.ts) | One complaint, scam details, AI reading, file progress |
| [cases.ts](../frontend/src/cases.ts) | Record, score, visits, domain, payment, evidence, notices |
| [websites.ts](../frontend/src/websites.ts) | Websites and scam details lists |
| [reports.ts](../frontend/src/reports.ts) | PDF reports and ZIPs |
| [campaigns.ts](../frontend/src/campaigns.ts), [monitoring.ts](../frontend/src/monitoring.ts), [investigator.ts](../frontend/src/investigator.ts), [rules.ts](../frontend/src/rules.ts), [audit.ts](../frontend/src/audit.ts) | Linked scams, watchlist, AI investigator, rules, activity log and notices list |

- **Every answer is checked for its shape.** A malformed answer is an error, never data.
- **Changes** send the header `X-Requested-With: thadam`; the server refuses them without it.
- **Newer screens** use react-query with `unwrap` ([query.ts](../frontend/src/api/query.ts)). No automatic retry, no reload on focus, answers count as fresh for
  15 seconds. **Older screens** use `useLoad`. For new work, use react-query.
- **Refusals:** the server sends a code; the screen shows the sentence under `refused.*`. Never show the raw code when a sentence exists.
- **Repeated questions** are kept few:

| Where | How often | When |
|---|---|---|
| Dashboard | 60 s | always while open |
| Files, file progress, AI reading | 5 s | only while something is waiting |
| Complaints list | 2 s | only while a report is being made |

## 9. Rules every UI change must follow

**Truth**
- A failed, offline or missing check is **Unknown**. Never "safe", "not found" or zero.
- AI output is marked as AI and changes nothing by itself. The AI never sets the score or the final label.
- PS field names stay exactly as written. Anything not official is marked `PLACEHOLDER - NOT THE OFFICIAL SCHEMA`; practice data is marked SYNTHETIC.
- No button for something that does not work.

**Safety**
- Complaint text and website content are untrusted: plain text only, never HTML.
- A suspect address is never a link to the real site. It may link to its page inside THADAM.
- Complaint text and suspect details open only on request, and are dropped when the page is left.

**Look and use**
- Red, orange, yellow and green only for risk and status, always with a word.
- No gradients, glow or emoji. The one exception is `GlowButton` (C68, C69).
- Never write a hex colour in a component; use a token.
- Every text in both [en.json and ta.json](../frontend/src/locales/). Tamil is longer: check that it fits.
- Must work at 1366x768, down to 360 px, at all three text sizes, and with the keyboard alone. Touch targets 44 px on phones, text contrast at least 4.5:1.
- A waiting button uses `aria-disabled`, not `disabled`, so the focus is not lost.
- Ask the owner before adding any package.

## 10. Our own part (19 to 25 Dec)

Work done with Claude on Jai Pranav's laptop. The rest of the interface is the team's work.

| # | Change | Where | Status | Commit |
|---|---|---|---|---|
| 1 | Online / Offline switch (C54); the team later added Lab (C64) | System health | Done | `f0921f8` |
| 2 | Shorter Upload page | `/intake` | Done | `f0921f8` |
| 3 | Clearer risk and AI wording ("Not enough checked") | Risk labels, filters, AI suggestion | Done | `f0921f8` |
| 4 | Dashboard opens after the 2FA code | Sign in | Done | `b1c8c43` |
| 5 | Report button and window (F30, C68) | First on the complaint page, moved by no. 6 | Done | `b1c8c43` |
| 6 | Report on every row, *Generate all reports (N)* (F30b, C69) | `/complaints` | Done | `76442b7` |
| 7 | Lists of finished reports | `/reports` | Done | `b1c8c43`, `76442b7` |
| 8 | Dashboard "Quiet cards" | `/` | Done, with the deck theme | branch `ui/deck-theme` |
| 9 | Deck theme, navy and gold (C70) | Every screen | On the branch, not merged | branch `ui/deck-theme` |

### 10.1 Internet switch: [NetworkSwitch.tsx](../frontend/src/components/NetworkSwitch.tsx)
One sentence says what the mode means. If a change fails, the old mode stays and the page says so. An Auditor sees the mode but cannot change it.

### 10.2 Report on every row: [ReportBox.tsx](../frontend/src/pages/ReportBox.tsx)

| State | Words | A press |
|---|---|---|
| Nothing made yet | Generate report | Opens the window with the choices |
| Waiting for its turn | Waiting… | Opens the window (progress, Cancel) |
| Being made | Preparing… | Opens the window (progress, Cancel) |
| Ready | Download | Saves the PDF and opens the window |
| Failed | Try again | Opens the window with the reason |

- **Choices:** language, complaint text, screenshots and QR pictures, full suspect links.
- Always the latest version of the complaint. *Download* appears only for your own report; those of colleagues are under "Earlier reports".
- An Auditor cannot include the complaint text and cannot download officers' reports.

### 10.3 Generate all reports (N): [AllReports.tsx](../frontend/src/pages/AllReports.tsx)
- N = complaints under the current filters, on all pages. At most 100 at a time (`report_limit` from the server).
- Complaint text is off every time, with a warning that says how many texts would be opened.
- Progress "7 of 25", can be cancelled. The result is one ZIP with a PDF per complaint and `INDEX.csv`.
- If the list changed in the meantime, nothing is made and the officer checks the new number.

### 10.4 `GlowButton`: [tsx](../frontend/src/ui/GlowButton.tsx), [css](../frontend/src/ui/GlowButton.module.css)

| Prop | Values |
|---|---|
| `state` | `idle`, `busy`, `ready`, `error` |
| `variant` | `glow` (the one important action), `quiet` (table rows) |
| `size` | `default`, `compact` |
| `look` | `a` navy with a gold ring (owner's choice), `b` solid gold (not used) |
| `waiting` | like `busy`, but nothing moves |
| `label`, `name`, `say` | words on the button, full name for screen readers, what is read out |

At rest only *Generate all reports* glows. All movement stops when the system asks for less motion and while the tab is hidden.

### 10.5 Report routes (under `/api/v1`)

| Action | Route |
|---|---|
| Make / list reports of a complaint | `POST` / `GET /revisions/{id}/reports` |
| State / cancel / file | `GET /reports/{id}`, `POST /reports/{id}/cancel`, `GET /reports/{id}/pdf` |
| Newest reports | `GET /reports?limit=` |
| Make all / list batches | `POST` / `GET /report-batches` |
| Cancel / download a batch | `POST /report-batches/{id}/cancel`, `GET /report-batches/{id}/zip` |

### 10.6 Dashboard "Quiet cards"
- **Asked for:** the Dashboard "looks very much AI"; make it fresh and professional, not modern and fancy.
- **Chosen by the owner:** sample A ([design](superpowers/specs/2026-12-23-dashboard-quiet-cards-design.md),
  [samples page](frontend/redesign/dashboard-options.html)), built with the deck colours. Same words, links, data and order.
- **Different from the sample:** the four numbers stand in one box with thin lines between them, not in four separate cards, because the deck theme rules out
  a row of identical cards. The lists have no column headings, because that would be new wording.

## 11. How the interface came to be

| When | What | Decisions |
|---|---|---|
| 12 to 17 Dec | First screens, one per feature | C33 to C50 |
| 19 Dec | Online / Offline switch on the page | C54 |
| 21 to 22 Dec | Frontend upgrade in 8 stages: tokens, router, `ui/` parts, new screens, accessibility ([stage reports](frontend/)) | C55 to C60 |
| 20 to 22 Dec | Second-tab sign-in fix, Previous / Next across pages | C61, C62 |
| 22 to 23 Dec | Graphite and amber; complaint-first redesign, new screen names ([design](superpowers/specs/2026-12-22-complaint-first-redesign-design.md)) | C63, C65 to C67 |
| 23 Dec | Lab / Offline / Online | C64 |
| 24 Dec | Complaint reports as PDF and ZIP | C68, C69 |
| 25 Dec | Deck theme: navy and gold, fingerprint, trace line; Dashboard "Quiet cards" | C70 |

## 12. How to add or change a screen

1. **Agree the look first.** The project rule is an approved wireframe before each screen.
2. New address: add one row to [routes.ts](../frontend/src/app/routes.ts), then the screen in [App.tsx](../frontend/src/App.tsx).
3. Server call: add it to the file of its area, with the shape check.
4. Build with the parts of section 6 and the tokens of section 7.
5. Add every text to `en.json` **and** `ta.json`. A test compares the two files.
6. Write the test in [frontend/src/test](../frontend/src/test/), then run all of them.
7. Look at it in English and Tamil, at 360 and 1366 px, and with the keyboard only.

**Testing.** Everything runs in Docker with Node 22 (D15). Run from the project folder.

Type check and all UI tests:

```powershell
docker build --progress=plain --no-cache-filter frontend-test --target frontend-test -f backend/Dockerfile .
```

Rebuild and start the app:

```powershell
.\scripts\start.ps1
```

| Test files | Cover |
|---|---|
| `app`, `router`, `neighbours`, `i18n`, `ui` | Frame, addresses, Previous / Next, both languages, shared parts |
| `auth`, `users`, `network`, `audit`, `rules` | Sign-in, users, internet switch, activity log, rules |
| `intake`, `complaints`, `complaint`, `report` | Upload, list, one complaint, reports |
| `cases`, `review`, `approvals`, `suggestion`, `investigator` | Full check, decisions, approvals, AI boxes |
| `payment`, `profile`, `blacklist`, `output`, `verify` | Payment, risk profile, blacklists, record, evidence check |
| `websites`, `campaign`, `monitoring`, `today` | Websites and scam details, linked scams, watchlist, Dashboard |

- [REGRESSION_CHECKLIST.md](frontend/REGRESSION_CHECKLIST.md): check by hand, screen by screen.
- [a11y_check.js](frontend/tools/a11y_check.js): contrast, touch targets and sideways scrolling in the browser.
- [mutate_report_ui.sh](frontend/tools/mutate_report_ui.sh): breaks 16 report rules on purpose; the tests caught all 16 on 24 Dec.
- Pictures of the report screens (SYNTHETIC data): [samples/f30b-screens](samples/f30b-screens/).

## 13. Still open

- **Deck theme:** on the branch `ui/deck-theme`; the owner merges and pushes.
- **Tamil wording** needs a Tamil speaker, above all the report screens and the PDF.
- **Wing logo** in the PDF: its source is not recorded and the Wing's permission is not confirmed (C68).
- **Whole row clickable on the Complaints list:** asked for on 23 Dec, stopped before it was built. Only the complaint number is a link today. If it is
  built, a press on the report button must not open the complaint.
- **An older version of a complaint** cannot be printed from a screen (C69); the server route still can.
- **Official formats are missing:** notice template, certificate wording, fraud-type list, brand list, and the levels of watchlist changes. Until the Wing
  gives them, they stay PLACEHOLDER on screen.
- **Two ways of loading data** exist side by side (`useLoad` and react-query). It works; new screens should use react-query.
