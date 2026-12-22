# Frontend upgrade, Stage 2: experience design and architecture

Written 21 Dec 2026. Builds on `STAGE1_AUDIT.md`. **No code in Stage 2.**

**Status: design APPROVED by the owner, 21 Dec 2026** (DECISIONS C55). The new package (§9.2) was approved the same day; Stage 3 is built (see `STAGE3_REPORT.md`). B10 and B11 were approved on 21 Dec and Stage 4 is built (see `STAGE4_REPORT.md`, DECISIONS C56). The text wireframes in §5 are the wireframes CLAUDE.md asks you to approve before each screen is built.

Two answers from you are still open. The design below works either way:
- **B10, officers correcting extraction.** It is drawn in the wireframes, marked *[B10]*. Without your yes, those controls are not built and the layer is read-only. CLAUDE.md does not allow a button for a feature that does not work.
- **Live walk-through.** I have not started Docker. The design rests on the code and the 15-16 Dec screenshots.

---

## 1. Who uses it

| Persona | Role in THADAM | Their day | What they need most |
|---|---|---|---|
| **Patrol officer** (SI / Head Constable, Cyber Crime Wing) | Analyst | Uploads the morning NCRP file, checks what was found, works the queue from highest risk down, decides (officer 1) | One place that says what is new today; fast, repeatable decisions; trust that nothing was missed in the complaint |
| **Supervising officer** (Inspector) | Reviewer | Approves or returns decisions (officer 2); may also decide; approves notices as third person; turns on rule changes | A clean "to approve" list; the reasons and evidence in one screen; a clear view of who decided what |
| **Auditor** | Auditor | Checks that others followed the rules: audit chain, bundles, decisions | Read-only everything they may see; the audit trail and bundle checks |
| **System administrator** | Admin | Accounts, blacklist files, rule drafts, health | System state; **no case data** (C19) |

Language: English or Tamil, switchable at any time. Screen: 1366×768 laptop first, down to 360 px phones (C48).

## 2. Core journeys

| # | Journey | Steps (screens) |
|---|---|---|
| J1 | **Morning file** | Today → Daily files → upload → map columns if new → Batch: *Progress* fills in → Batch: *Complaints* (what was found) → open complaints with nothing found or AI doubts |
| J2 | **Triage** | Today ("12 Critical/High to decide") → Review queue (website-grouped, highest risk first) → Review workspace |
| J3 | **Decide and approve** | Review workspace: summary → reasons → evidence → decision (keyboard) → *Save and next*. Reviewer: *To approve* → Approve / Return |
| J4 | **Act** | Approved record → Evidence: seal bundle → Notice steps → third-person approval → DOCX/PDF. Or *Watch* the site |
| J5 | **Watch** | Today ("3 new alerts") → Monitoring → alert (before/after) → acknowledge → open website |
| J6 | **Follow a lead** | Website profile → Links → other site or campaign; Identifiers → a UPI ID seen in 5 complaints → those complaints |
| J7 | **Audit** | Audit log → check chain; Evidence → verify a bundle file |
| J8 | **Change rules** | Admin drafts weights → back-test → a different Reviewer turns it on |

---

## 3. Information architecture

### 3.1 Menu (left side; a single scrolling row on phones, as today)

```
TODAY            Today                         /                  (Stage 7; until then "/" stays System health)
INTAKE           Daily files                   /intake            (batches → batch → complaints)
INVESTIGATE      Websites                      /websites
                 Identifiers                   /identifiers
                 Campaigns                     /campaigns
REVIEW           Review queue                  /queue             (decision unit = one complaint × one website)
ACT              Monitoring                    /monitoring
                 Notices                       /notices
                 Evidence                      /evidence          (bundles across cases + verify a file; /verify kept)
                 Reports                       /reports
ADMINISTRATION   System health                 /health
                 Rules and scoring             /rules
                 Reference lists               /reference
                 Blacklist sources             /blacklists
                 Users                         /users
                 Audit log                     /audit
```

Eleven work items in five labelled groups, instead of the reference documents' twelve flat items. Every group follows the officer's day from top to bottom.

```mermaid
flowchart LR
  T[Today] --> I[Daily files] --> B[Batch] --> C[Complaint]
  C --> W[Website profile]
  T --> Q[Review queue] --> R[Review workspace]
  W --> R
  W --> L[Links / Campaign]
  ID[Identifiers] --> C
  ID --> W
  R --> E[Evidence + Notice steps]
  R --> M[Watch → Monitoring]
  M --> W
  N[Notices] --> R
  S[Search, top bar] --> C & W & ID & N
```

### 3.2 Who sees which item

| Item | Analyst | Reviewer | Auditor | Admin |
|---|---|---|---|---|
| Today | work view | work view + approvals | read view | system view (no case counts) |
| Daily files, Batch | ✔ | ✔ | — | — |
| Complaint (identifiers) | ✔ | ✔ | read | — |
| Complaint text, suspect details | ✔ audited | ✔ audited | — (same as narrative today) | — |
| Websites, Identifiers, Campaigns | ✔ | ✔ | read | — |
| Review queue, workspace | ✔ decide | ✔ decide + approve | read | — |
| Monitoring, Notices, Evidence | ✔ | ✔ | read | — |
| Reports | ✔ | ✔ | ✔ | audit export only |
| Health, Rules, Reference, Sources, Users, Audit | as today (C47) | as today | as today | as today |

The server already checks every route. The menu and the router read **one** role table (`app/roles.ts`), so menu, screen and server can't disagree.

### 3.3 Where the new Complaint Intelligence layer sits, and why

**Right after the upload, as the inside of a batch:** *Daily files → Batch → tab "Complaints" → one complaint.*

Why here:
1. After an upload, the officer's first question is "what did THADAM make of today's file?" The batch is the thing they just touched.
2. Extraction mistakes are cheapest to catch **before** they turn into websites, visits and queue rows.
3. It is also reachable from everywhere a complaint is named (Review workspace, Website profile, Identifiers). One complaint has one address, `/complaints/{revision}`, wherever you come from.
4. It does **not** sit between the officer and the queue as a forced step. Forcing every complaint through a check would slow the 100s-a-day flow. The layer is where you go to look and to trust, and it flags what needs a look: nothing found, AI unsure, AI failed.

---

## 4. Screens

| # | Screen | Path | Replaces | Stage | Backend used (B = new, from Stage 1 §5) |
|---|---|---|---|---|---|
| S1 | Sign in | (no path) | same | kept | auth |
| S2 | Today | `/` | — (new) | 7 | B4 |
| S3 | Daily files | `/intake` | Intake list + upload + mapping | 4 | batches |
| S4 | Batch | `/intake/{batch}` tabs: Progress · Complaints · Rows and quarantine · Column layout | Intake batch detail | 4 | batches, B2, B3 |
| S5 | **Complaint** (CI layer) | `/complaints/{revision}` | Case → Complaint tab | 4 | indicators, narrative, B1, records, suggestion, (B10) |
| S6 | Websites | `/websites` | — (new) | 5 | B6 |
| S7 | Website profile | `/websites/{id}` tabs: Summary · Visits · Domain · Blacklist · Payment · Risk · Links · Complaints · History | Case view's website tabs | 5 | score, risk-profile, captures, intel, blacklist, payment, suggestion, investigations, B7, website records |
| S8 | Identifiers | `/identifiers`, `/identifiers/{id}` | — (new) | 5 | B5, correlation |
| S9 | Campaigns | `/campaigns`, `/campaigns/{id}` (+ graph) | Campaigns | 5 | campaigns, B7 |
| S10 | Review queue | `/queue` | Triage queue | 6 | records (`batch_id` now used) |
| S11 | Review workspace | `/case/{record}` (**path kept**) | Case view | 6 | as today + evidence-files, decision evidence, flag remark |
| S12 | Notice steps | inside S11, Act panel | Evidence tab notice form | 6 | notices |
| S13 | Evidence | `/evidence` (+ `/verify` kept) | Verify | 6 | bundles, verify, B13* |
| S14 | Monitoring | `/monitoring` tabs: Alerts · Watched sites | Monitoring | 7 | monitor, alerts |
| S15 | Notices | `/notices` | Notices | 6 | notices |
| S16 | Reports | `/reports` | — (hub of existing exports) | 7 | output, alerts, payment, audit exports |
| S17 | System health | `/health` (moves from `/` in Stage 7) | Health | 7 | health, network |
| S18 | Rules and scoring | `/rules` | Rules | 7 | rule-configs |
| S19 | Reference lists | `/reference` | — (new, read-only) | 7 | website-types, fraud-types, B9 |
| S20 | Blacklist sources, Users, Audit log | as today | same, restyled | 7 | as today |

\*One more read-only route, found while designing S13. **B13** = `GET /evidence-bundles`: list sealed bundles across records, newest first, paged, Analyst/Reviewer/Auditor. Today bundles can only be listed per record.

**Paths:** every current path keeps working. `/case/{id}` stays the decision screen, so links in notices and the audit log stay valid. In Stage 7 `/` moves from System health to Today, and System health moves to `/health`. That is the only change you will see.

---

## 5. Text wireframes (1366 × 768, English; Tamil uses the same layout with the C49 line heights)

Conventions: `[Button]` primary, `(Button)` secondary, `‹AI›` marks AI output, `▮▮▮▯` is the risk meter (§6.3), `⟲` = still working.

### W1. Today (S2), Analyst

```
┌ THADAM  Cyber Patrol Workbench ─────────────[ Search website, ack no., UPI, phone… ]── Ravi · Analyst  A A+ A++  EN|தமிழ் ┐
│ LAB MODE  Practice data only …                                                                                          │
├────────────┬────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ TODAY      │ Today · Sat 21 Dec                                       Data as of 10:42  (Check again)                  │
│ Today      │                                                                                                            │
│ INTAKE     │ ┌ Needs you ───────────────────────────────────────────────────────────────────────────────────────────┐ │
│ Daily files│ │ 14 to decide  ▮▮▮▮ 2 Critical  ▮▮▮▯ 5 High  ▮▮▯▯ 7 Medium      →  Open review queue                  │ │
│ …          │ │  3 returned to you by a Reviewer                                 →  Open                              │ │
│            │ │  2 need further examination                                      →  Open                              │ │
│            │ └──────────────────────────────────────────────────────────────────────────────────────────────────────┘ │
│            │ ┌ Today's files ──────────────────────────┐ ┌ Watching ───────────────────────────────────────────────────┐ │
│            │ │ SYNTHETIC_ncrp_2026-12-21.xlsx          │ │ 3 new alerts (1 High)                  → Monitoring          │ │
│            │ │ 82 complaints · ⟲ visits 41/55 · scored │ │ 12 sites watched · next check 11:00                         │ │
│            │ │ 38/55 · 4 complaints: nothing found  →  │ └─────────────────────────────────────────────────────────────┘ │
│            │ └─────────────────────────────────────────┘ ┌ Could not check ────────────────────────────────────────────┐ │
│            │ ┌ Notices ────────────────────────────────┐ │ 6 visits failed today: 2 CAPTCHA · 2 timeout · 1 DNS · 1 geo │ │
│            │ │ 1 waiting for a third person's approval │ │ (Unknown is not safe)                    → Websites, filtered │ │
│            │ └─────────────────────────────────────────┘ └─────────────────────────────────────────────────────────────┘ │
└────────────┴────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
- Every number links to the list behind it, already filtered. Counts come from B4, with the time they were read. No charts that don't lead anywhere.
- Reviewer: adds "N to approve" at the top. Auditor: same cards without "to you". Admin: health, AI queue, disk, last batch state, no case counts.

### W2. Batch (S4), tab Progress

```
Daily files / SYNTHETIC_ncrp_2026-12-21.xlsx                            Uploaded 09:12 by Ravi · SHA-256 3f9a… (copy)
[Progress]  Complaints (82)  Rows and quarantine (3)  Column layout

 Step                         Done          Waiting   Problems                         
 1 Rows read                  85 / 85        –        3 quarantined → see reasons
 2 Identifiers found          82 / 82        –        4 complaints with nothing found →
 3 AI roles (local model)     70 / 82       12 ⟲      0 needs a person
 4 Compared with past data    82 / 82        –
 5 Website visits             41 / 55       14 ⟲      6 could not visit → by reason
 6 Domain lookups             55 / 55        –        offline: 55 Unknown (not "not found")
 7 Risk scored                38 / 55       17 ⟲
 8 AI type suggestion         20 / 55       35 ⟲
 Updates every 5 s while something is waiting. Stops when nothing is waiting.
```
- Each "Problems" cell opens the list it counts. "Offline: Unknown" is said in words so an empty result is never read as clean.

### W3. Batch (S4), tab Complaints: what was found in each complaint

```
[ Find ack no. or value…        ]  Show: (All) (Nothing found 4) (AI unsure 3) (New complaints) (Updated)   (Export list)

 Ack no.                 Found                                           Websites  AI roles        Seen before
 SYNTHETIC-2026122100012 🌐2  ☎1  UPI 1  ✉0  TG 0  WA 1  Acct 0          2         done            UPI in 3 earlier
 SYNTHETIC-2026122100013 —  nothing found                                0         done            –
 SYNTHETIC-2026122100014 🌐1  ☎2  UPI 0                                   1         ⟲ waiting       site in 6 earlier
 …                                                                               50 per page  ‹ 1 2 › 
```
- Type chips are text labels with counts (the glyphs above are only wireframe shorthand; the screen uses words like "2 websites"). "Nothing found" is a first-class filter, because that is where extraction misses hide.

### W4. Complaint (S5), the Complaint Intelligence layer

```
Daily files / …12-21.xlsx / SYNTHETIC-2026122100012                          Revision 2 of 2 · complaint first seen 18 Dec
┌ Complaint details ───────────────────────────────┐ ┌ Found in this complaint (7) ────────── Show: (All) (Websites) (Money) ┐
│ Category: Online financial fraud · Sub: UPI       │ │ WEBSITES                                                             │
│ Reported: 20 Dec 2026 · District: Chennai         │ │ ● sbi-kyc-update.test   Text, rules   ‹AI› Scam website  Seen in 6 → │
│ Amount: ₹25,000 · Txn: 41xx… (as given)           │ │   → Website profile · 1 record in queue (High)                       │
│ Complainant: hashed · mobile 98******21           │ │ MONEY WENT TO                                                        │
├ Suspect details (as given in the file) ─ audited ┤ │ ● fastloan@okaxis       Text, rules   ‹AI› Money sent here   3 earlier│
│ (Show suspect details)  Opening is recorded.      │ │ ● fastloan@okaxis       Suspect field "UPI ID"   Form             same │
│  Name: …  Mobile: …  UPI: fastloan@okaxis  …      │ │ CONTACTS                                                             │
├ Complaint text ─────────────────────── audited ──┤ │ ● 9000012345            Text, rules   ‹AI› Scam contact            New │
│ (Show text)  Opening is recorded. May still hold  │ │ COMPLAINANT'S OWN (hidden from the model)                            │
│ other people's personal data.                     │ │ ● [token]               Text, rules   Complainant's own             –  │
│ … I paid ₹25,000 to UPI [fastloan@okaxis] after   │ │                                                                      │
│ visiting [sbi-kyc-update.test] … call [9000012345]│ │ [B10] (Confirm) (Reject…) (Edit…) on each row · (+ Add a missed one) │
│ (each [ ] is a highlight; click ↔ list row)       │ └──────────────────────────────────────────────────────────────────────┘
└───────────────────────────────────────────────────┘
┌ ‹AI› What the local model made of it ──────────── suggestion only: check before use ─────────────────────────────────────┐
│ Roles: done 21 Dec 09:31 · model thadam-roles · prompt roles-2026.12.14b                                                   │
│ Website type for sbi-kyc-update.test: Fake banking / financial website (top of 3) · Fraud type: KYC update fraud          │
│ [B11, if approved: short summary · probable fraud type · key entities]                                                     │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
Next step: (Open in review queue)  (Open website profile)                                       ‹ Previous complaint  Next ›
```
- **Highlights:** the text opens on request (audited). Each identifier's span is marked in the text with its type as a text label. Selecting a highlight selects its row, and the other way round. An identifier from a suspect field has no span, so it shows "Suspect field: UPI ID".
- **Method** is shown in words: *Text, rules* (regex), *Text, local model* (LLM recovery), *Form field* (structured field), and later *Officer* (B10). **No confidence number** (the model's own confidence is not used; F07).
- **Seen before** comes from the correlation counts: "New", "3 earlier complaints", and the status (Previously reported, Blacklisted …) with its reason on hover or focus.
- **B10 (if approved):** confirm, reject (a reason is needed) or edit an identifier, or add a missed one (type, value, and the text span when it came from the narrative). Each change is a new row by name and time, shown in the list ("Added by Ravi, 21 Dec 10:05"). An added identifier goes through the normal steps; a rejected one keeps its records, which the officer then closes with a normal decision.
- Auditor sees the identifiers and AI box, not the text or suspect details (same rule as the narrative today).

### W5. Websites (S6)

```
[ Find website…  ] Level (Any▾) Status (Any▾) Blacklist (Any▾) Visit (Any▾) Review (Any▾) Watching (Any▾)  Saved views ▾  (Export)
 Risk           Website                              Complaints  ‹AI› type          Payment  Blacklist   Last visit     Review
 ▮▮▮▮ Critical  kyc-update-labbank.test  +3 URLs     6           Fake banking       71%      Confirmed   Success 21 Dec 1 to decide · 2 approved
   82% · 60% checked
 ▮▮▯▯ Medium    festival-deals-shop.test             2           Fake e-commerce    –        Not found   CAPTCHA        2 to decide
 ▯▯▯▯ Not scored  green-garden-tips.test             1           –                  –        Unknown     ⟲ waiting      1 to decide
```
- **One row per website (registrable domain)**; its URL variants open under it. This is the fix for G2. Sort by any column header; the sorting is done on the server.
- *Saved views* are filters saved by name on this computer (localStorage), no backend.

### W6. Website profile (S7): header and Summary tab

```
Websites / kyc-update-labbank.test                                                     (Ask for a new visit) (Watch) (Export record)
kyc-update-labbank.test      Previously reported · Blacklisted (lab feed)      Watching: no      Last visit 21 Dec 10:02 Success
▮▮▮▮ Critical  82%  ·  9 red flags of 31 checked (44 rules, 13 not applicable)  ·  coverage 60%  ·  Hard rule H1: at least High
[Summary] Visits(3) Domain Blacklist Payment Risk(44) Links(5) Complaints(6) History
┌ Story at a glance ─────────────────────────────────────┐ ┌ ‹AI› Suggested type ───────────────────────────────────────┐
│ • Registered 5 days before the first complaint          │ │ 1 Fake banking / financial  2 Phishing  3 Impersonation    │
│ • Looks like labbank-official.test (brand lure 0.93)    │ │ Fraud type: KYC update · signals: login form, brand words…│
│ • Asks for card number and password on the page         │ │ Suggestion only. Officers decide in the review workspace. │
│ • Pays to fastloan@okaxis (also in 3 other complaints)  │ └────────────────────────────────────────────────────────────┘
│ • Listed on lab feed (Confirmed) – a lead, not proof    │ ┌ Officers' decisions ──────────────────────────────────────┐
│ • Same payment ID as festival-deals-shop.test → Links   │ │ 6 complaints: 1 to decide · 1 to approve · 4 approved      │
│ Each line opens the tab and the flag it comes from.     │ │ Action Recommended (approved records): Block               │
└─────────────────────────────────────────────────────────┘ └────────────────────────────────────────────────────────────┘
┌ Screenshot (21 Dec 10:02) ─ SHA-256 9c1e… (copy) ─ (Open full size) ┐  Domain age 5 d · Hosting LabHost (lab) · TLS lab CA
└─────────────────────────────────────────────────────────────────────┘
```
- The **Story** lines are not written by AI. They are the TRUE red flags in weight order, plus status and link facts, each worded from its rule's reason. Clicking a line opens the tab and the row it came from.
- Tabs reuse today's working parts: Visits = Visit tab, Domain = grouped 18 fields (Registration, DNS, Network, TLS, History) plus look-alikes **side by side** (two names letter-aligned, differing characters underlined), Blacklist = Blacklist box, Payment = Payment tab, Risk = Reasons + full profile, Links = B7 table + small graph (W8), Complaints = its records with their states, History = timeline (visits, lookups, scores, blacklist checks, decisions, alerts, bundles, notices, merged by time).
- **No decision controls here.** Decisions are made per record in the review workspace, so maker ≠ checker stays simple and visible.

### W7. Review workspace (S11, path `/case/{record}`)

```
Review queue (To decide, High+) / kyc-update-labbank.test · SYNTHETIC-…012          Case 3 of 14   (‹ Prev  J)  (Next ›  K)
┌ left: the evidence (scrolls) ──────────────────────────────────────┐ ┌ right: the decision (stays in view) ─────────────┐
│ Compact header: ▮▮▮▮ Critical 82% · Blacklisted · Success visit     │ │ State: To decide                                  │
│ [Summary] Reasons(9) Payment Visit Domain Complaint Links Evidence  │ │ ‹AI› Fake banking / financial · KYC update        │
│ Record                                                              │ │                                                   │
│ (same tabs as the website profile, plus Complaint = W4 in short,    │ │ Your decision                                     │
│  and Record = the 24 fields)                                        │ │ (1) Accept AI   (2) Reject AI  (3) Modify         │
│                                                                     │ │ (4) Another category (5) Further examination      │
│ Reasons: each red flag  [Confirm] [Reject] (+ remark)               │ │ (6) Benign / false positive  (7) Remark only      │
│                                                                     │ │ Website type [▾]   Fraud type [▾]                 │
│                                                                     │ │ Remarks [                                    ]    │
│                                                                     │ │ Supporting evidence: (+ Attach PNG/JPEG/PDF)      │
│                                                                     │ │   screenshot-call.png  SHA-256 7d2… ✓ stored      │
│                                                                     │ │ [Save decision]   (Save and open next  Ctrl+↵)    │
│                                                                     │ ├ Act (after approval) ────────────────────────────┤
│                                                                     │ │ Seal evidence · Notice steps · Watch              │
│                                                                     │ ├ History ─────────────────────────────────────────┤
└─────────────────────────────────────────────────────────────────────┘ └───────────────────────────────────────────────────┘
```
- **Keyboard:** `J`/`K` next/previous case in the current queue filter; `1`-`7` pick a decision; `G` then `R`/`P`/`V`/`D` jump to a tab; `Ctrl+Enter` save and next; `?` lists the shortcuts. Single keys work only when focus is not in a text field. Every shortcut also has a visible button.
- **Attach evidence:** uses the existing `POST /evidence-files` (PNG, JPEG or PDF). The returned SHA-256 values go into the decision's `evidence` list, which the backend already accepts.
- **Approve (Reviewer):** the same panel shows Approve / Return with remark, and today's early warning if this Reviewer decided the record.
- **Act** appears only when the server says the step is possible (approved decision). Otherwise it says why ("needs an approved decision by a second Reviewer").

### W8. Links tab and campaign graph (S7, S9)

```
Links (5)        Show: [✓] Strong  [ ] Weak          (Table)  (Picture)
 Strength  Link                       Other website               Evidence                         Since
 Strong    Same payment ID            festival-deals-shop.test    UPI fastloan@okaxis, 2 complaints 18 Dec
 Strong    Sends visitors to          kyc-update-labbank.test/x   redirect hop 2 (visit 21 Dec)      21 Dec
 Weak      Same server address        12 other sites              203.0.113.7 – shared, not proof   21 Dec
```
- The **picture** is a small own-drawn SVG: this site in the centre, linked sites around it, grouped by link type, each edge labelled in words. Solid line = strong, dashed = weak (also written). Same data as the table, which stays the main, accessible view. Weak links never say "same operator".

### W9. Notice steps (S12, in the Act panel)

```
Draft notice under Section 79(3)(b) — DRAFT, never sent from THADAM
 ① Record approved ✓ (by Reviewer 2, 21 Dec)   ② Evidence bundle sealed ✓ #14, 12 items, check passed
 ③ Details: Addressee [▾ suggested from domain facts] · Officer name · Rank · Order no. · Legal provisions (typed; mapping table not supplied)
 ④ Check: template "PLACEHOLDER - NOT THE OFFICIAL SCHEMA" · category from the approved decision · evidence hashes listed   (Back) [Create draft]
 ⑤ Third-person approval: waiting for a Reviewer who did not review these records
 ⑥ Files: DOCX · PDF (DRAFT watermark)
```
- No template choice and no free editing of the legal text, until the Wing gives the official text. Step ④ shows what goes into the draft, built from the fields the server uses. A rendered preview of the document itself would need a backend change, so it is not in this plan.

### W10. Review queue (S10)

As today's Triage queue, with these changes: tabs **To decide · To approve · Returned · Further examination · Approved · All**; filters add *Daily file* (the existing `batch_id`) and *Website*. The row shows the risk meter, the website (domain bold, URL under it), ack no., ‹AI› type, status, payment %, and a Review cell. `J`/`K` move, `Enter` opens. "Returned" and "Further examination" are filters on states the backend already has. If they need a new `step` value in `/records`, I will list it in Stage 6 as an additive query value before building it.

Monitoring (S14), Evidence (S13), Reports (S16) and Reference (S19) use the same list pattern (filter bar + table + side detail) and are drawn in their stages.

---

## 6. Design system

### 6.1 Base: the C48/C49/C50 look stays

Colours (from `styles.css`, owner-approved): page `#F3F5F8`, surface `#FFFFFF`, line `#DCE2EA`, ink `#101B2D`, ink-2 `#4A5568`, navy `#14284B` (primary action, current place), navy-ink `#1D4F91` (links, focus), ok/bad/unknown/lab sets as today. Noto Sans + Noto Sans Tamil, bundled. 4 px spacing scale `--s-1`…`--s-10`. Corners 6 px controls, 10 px surfaces. Body 16/1.5, Tamil 1.75. 40 px controls, 44 px on touch.

Changes:
- **Tokens become two layers.** *Base* tokens (the colour values) and *role* tokens (`--color-text`, `--color-surface`, `--risk-high-ink`, `--ai-edge` …). Components use role tokens only, so dark mode (Stage 8, if time) means swapping one set.
- **Density.** A *compact* table density (32 px rows, 14 px text) for the queue and lists, chosen per officer and saved like the text size. The default stays as now.
- **Medium risk no longer uses the LAB amber.** A new amber pair keeps the lab strip and the Medium level apart. Contrast is checked with the same script as C48 before use.

### 6.2 One visual rule for AI vs human (used everywhere)

| | AI suggestion | Officer's decision |
|---|---|---|
| Label | "‹AI› Suggestion: check before use" (EN/TA) | "Decided by Ravi (Analyst), 21 Dec 10:05" |
| Box | Dashed 1px left edge, tinted grey background | Solid navy left edge, white |
| Colour | Never navy, never green or red | Navy for the person's name |
| Actions | None (it cannot be "accepted" from where it is shown, except in the decision panel) | — |
| In tables | Text prefix `AI:` before the value | Value plain, with a "verified" word in the review column |

### 6.3 Risk meter (never colour alone)

| Level | Meter | Text | Colour |
|---|---|---|---|
| Critical | ▮▮▮▮ | Critical | white on dark red |
| High | ▮▮▮▯ | High | red ink on light red |
| Medium | ▮▮▯▯ | Medium | new amber pair |
| Low | ▮▯▯▯ | Low | green ink on light green |
| Not enough data | ▯▯▯▯ dashed | Not enough data | grey |
| Not scored yet | ▯▯▯▯ dotted | Not scored yet | grey |

Next to it always: percentage and coverage ("82% · 60% checked"). The meter is drawn with CSS (no images, CSP-safe) and has an accessible name ("Risk Critical, 82 percent, 60 percent checked").

### 6.4 Status vocabularies (exact values the backend stores; labels from the locale files)

| Family | Values |
|---|---|
| Review state | AI proposed · Under review · Confirmed · Modified · Rejected · Needs further examination · Benign / false positive |
| Approval | None · Waiting · Approved · Returned |
| Flag check | Pending · Confirmed · Rejected |
| Batch | Received · Needs column layout · Queued · Processing · Completed · Completed with errors · Failed |
| Domain status | New · Previously reported · Blacklisted · Under monitoring · Previously actioned · Allow-listed |
| Blacklist | Confirmed blacklisted · Reported · Suspected · Not found · Unknown |
| Visit outcome | Success · 10 PS failure types · Blocked by safety guard · Skipped (allow-listed) · Not attempted (offline) · Other error |
| Monitoring | Watching (hourly/daily/weekly) · Paused |
| Alert | Open · Acknowledged |
| Pipeline step | Waiting · Working · Done · Problem · Unknown (offline) |

Each family has its own badge shape, so two badges side by side can't be confused: review = pill, domain status = square tag, outcome = outlined. No status family borrows another's colours.

### 6.5 Core components (own code, in `src/ui/`)

Button, IconButton, Badge (by family), RiskMeter, AiBlock, HumanBlock, Fact (label + value + source + "Unknown because …"), Hash (short form, copy, full on focus), DataTable (server-sorted headers, paging, density, column choice, empty/loading/error rows), FilterBar, SavedViews, Tabs (ARIA tab pattern, arrow keys, tab in URL), Dialog (native `<dialog>`), Toast (one `role=status` region), EmptyState, Skeleton, Progress (step list), Timeline, Stepper, Highlighter (text + spans → marked text), ScreenshotViewer (fit / full size / hash), CompareNames (look-alike side by side), LinkGraph (SVG), Kbd + ShortcutHelp, Breadcrumbs, PageHeader, Callout (warn / info / problem).

Icons: about 15 small functional SVG glyphs drawn for THADAM (external link off, copy, download, warning, check, cross, clock, filter, search, sort, expand, keyboard), always with a text label or accessible name. C48 forbids decorative icons; these are functional.

---

## 7. Frontend architecture

### 7.1 Stack decision

**Keep** React 19 + TypeScript + Vite + i18next + Vitest. They work and are tested (131 tests), they are bundled and offline, and the team knows them. A migration would cost weeks and gain nothing for this app.

| Need | Decision | Why | Rejected |
|---|---|---|---|
| Routing with params, query state, nested tabs | **Own small router** (~150 lines + tests): typed route table, `useRoute()`, `<Link>`, search params as state, role check from the same table as the menu | Flat routes (about 20); D22's style; nothing new to audit | React Router (fine, but one more dependency for what a small table does) |
| Server data: caching, polling, refresh after a change, no double loads | **@tanstack/react-query** (MIT, no runtime dependencies). **The only new runtime package**, needs your approval; version pinned and `npm audit` run in Stage 3 | Solves G8's double loads, gives polling for Progress (W2), and refresh after decisions, with tested code | Extend `useLoad` by hand: possible, but means rewriting cache and polling logic and getting it wrong |
| Tables | Own `DataTable` | Paging and sorting happen on the server, at 50 rows a page | TanStack Table (not needed at this size) |
| Long lists | Paging, no virtualisation | First queue page 0.35 s at 50,000 records (C33, MEASURED) | Virtualised lists |
| Graph | Own SVG, centre + rings layout, at most ~60 nodes, table as main view | Campaigns are small; deterministic layout is easier to read and explain | Cytoscape.js / d3-force (large; force layout moves on each load) |
| Charts (Today, Reports) | CSS bars and own SVG | Only counts and simple distributions | Chart libraries |
| Styling | Plain CSS: `tokens.css` + `base.css` + **CSS Modules** per component (built into Vite, nothing to install) | CSP `style-src 'self'`: everything is compiled at build time | Tailwind + shadcn (D14, many packages), CSS-in-JS (blocked by CSP) |
| Dialogs | Native `<dialog>` | Focus trap and Esc handled by the browser | Dialog libraries |

### 7.2 Folders

```
frontend/src/
  app/        App.tsx, router.ts, routes.ts (path, screen, roles, lazy import), roles.ts, Shell/, providers.tsx
  api/        client.ts (request, toCall, errors – today's api.ts core kept), queryKeys.ts,
              one module per area: auth, intake, complaints, websites, review, evidence, notices, monitor, campaigns, config, audit
  ui/         the design system (§6.5), each with its .module.css and test
  features/   today/, intake/, complaints/, websites/, identifiers/, campaigns/, review/, evidence/, notices/,
              monitoring/, reports/, admin/ – screens and their parts
  styles/     tokens.css, base.css, print.css
  locales/    en.json, ta.json (split by area later only if needed; the parity test stays)
  test/       shared test helpers, fixtures (SYNTHETIC, test-only)
```

### 7.3 Data flow and errors

- **API layer stays strict.** Every answer is checked by a shape test (as `api.ts`/`cases.ts` do today); an answer that fails the check is "not answering", never shown as data. Query functions throw one typed error: `signed_out` | `unreachable` | `refused(code)` | `not_found` | `bad_answer`.
- **One handler for `signed_out`**: back to Sign in with "Your session has ended" (as today). Refusal codes are turned into sentences by the existing `refused.*` locale keys.
- **Query keys** per resource (`['website', id, 'score']`). After a decision, approval, flag check, visit request or watch, the affected keys are refreshed. No optimistic updates on decisions: the screen shows what the server stored.
- **Polling** only where something is waiting: batch progress every 5 s, the case's visit/score while a job is queued, alerts every 60 s on Today. It stops when the tab is hidden or nothing is waiting.
- **URL is the state** for page, tab, filters, sort and page number, so reload, Back and shared links work (fixes G14).
- **Loading, empty, partial, error** are four separate looks from one `LoadState` component, and none of them can be mistaken for "nothing found".
- **Code splitting:** each screen is loaded on first use (`React.lazy`, Vite chunks, CSP-safe: same-origin files).

### 7.4 Safety rules carried into every new screen

Website addresses as text, never links; screenshots as images only; page text as text (never HTML); narrative and suspect details only on request, audited; nothing posts to a suspect site (the UI has no route to one); no button for a step that does not work; every AI value in an AiBlock or with the `AI:` prefix; enforcement-type actions (notice, Block recommendation) only shown after the server says the record is approved.

---

## 8. Staged build and no-regression plan

**Strangler pattern.** The new shell and router come first and mount **today's screens unchanged** at their current paths. Then each screen is replaced in its stage. An old component is deleted only when its replacement passes the old tests (ported) plus new ones. At no point is a working flow unreachable.

| Stage | Frontend | Backend (additive, each with pytest tests) | Done when |
|---|---|---|---|
| 3 Foundation | tokens, `src/ui` components, own router, TanStack Query, new Shell + menu groups, global search box (disabled until B8, so not shown), all current screens mounted as they are | none | All 131 existing tests pass; new component tests; keyboard walk and 375 px check on the shell; every current path opens the same screen |
| 4 Intake + CI layer | S3, S4 (Progress, Complaints), S5 | B1, B2, B3 (+ B10 if approved) | Morning-file journey J1 end to end on SYNTHETIC lab data, EN and TA |
| 5 Investigation | S6, S7, S8, S9 (+ graph) | B5, B6, B7 | J6; every PS (c)-(k), (m) item reachable from a website profile |
| 6 Verify + act | S10, S11 (keyboard, evidence attach, flag remarks), S12, S13, S15 | B13 (and a `step` value if needed for Returned/Further examination) | J2-J4 including maker ≠ checker refusals shown in words |
| 7 Home + ops + settings | S2 (Today; `/` moves), S14, S16, S17-S20 | B4, B8, B9 | J5, J7, J8; every export reachable from Reports |
| 8 Polish | accessibility pass (axe-style manual checklist, keyboard walk, screen reader labels), contrast script, 360/768/1366/1440 widths, Tamil pass, performance (bundle size, first load), dark mode if time, APP_GUIDE frontend section, analyst guide | — | Full `test.ps1` green; regression checklist (Stage 1 §2 "keep" list + every route) signed off |

**Regression guard at every stage:** run the full UI tests in `node:22.24.0` (D15); run the backend tests for any backend change; walk the current screens in the browser with lab data. Report every result as MEASURED.

---

## 9. Decisions I need from you

1. **Approve the design**, or mark the wireframes you want changed. This counts as the wireframe approval for S2-S16.
2. **New runtime package `@tanstack/react-query`** (MIT, no dependencies). Exact version, size and licence will be checked before install in Stage 3.
3. **B10** (officers correcting extraction: new insert-only table and two routes): yes or no.
4. **B11** (AI summary of each complaint): leave out for now, as recommended?
5. **Docker:** may I start the stack for a live walk-through before Stage 3?

## 10. What to test (to review this stage)

1. Read §3.1: can you find each of your daily jobs in the menu within two clicks?
2. Follow journey J1 through W2-W4: is anything missing that you'd need to trust the extraction?
3. W6 Summary: is the Story list what you would want to read first about a site?
4. W7: try the keyboard plan on paper. Is anything awkward for Tamil keyboards? (The single-letter shortcuts are Latin letters, active only outside text fields.)
5. §6.2: would a jury member see at once which values are AI and which are an officer's?
6. §8: does the stage order fit the 25 Dec abstract deadline? Stages 3-4 carry the most visible gain.
