# Frontend upgrade, Stage 1: audit and coverage map

Written 21 Dec 2026 from the code on `master` (f0921f8). **No code was changed in Stage 1.**
Method: read every frontend file, every backend API route, the migrations that hold the data the screens need, `docs/DECISIONS.md` (C19, C33, C47-C50, D13-D22), `docs/APP_GUIDE.md`, and the two reference documents.

**Not done in Stage 1:** a live walk through the running app. Docker was not running, and I did not start it. The screenshots in `docs/wireframes/` are from 15-16 Dec, before the C48 look. A live walk-through is the first step of Stage 2 if you agree.

Numbers are tagged MEASURED (counted from the code) or ESTIMATED.

---

## 0. Summary in five lines

1. The backend can show far more than the screens do. Almost all of it is reachable, but only inside **one case at a time** (Case view tabs). Nothing gives a view across complaints, indicators or websites, except Campaigns and Monitoring.
2. The officer's day has no starting point. The home screen is **System health**. Nothing says what needs attention today.
3. The Triage queue lists **one row per complaint × address**. The same site can show up many times (URL variants and its domain, in each complaint), so an officer can end up deciding the same site again and again.
4. What the system understood from a complaint (suspect fields, narrative, identifiers, AI roles) is **split up or not shown at all**. The suspect details are stored but no endpoint returns them. Identifiers and narrative are shown separately, and nothing is highlighted in the text.
5. The current frontend is careful and honest (Unknown ≠ Not found, AI labelled, no links to scam sites, audited reads, keyboard walk MEASURED 15 Dec, contrast MEASURED 17 Dec). Those rules carry over as they are. The problems are structure, density and missing views, not correctness.

---

## 1. Frontend today: what exists

| Item | Today |
|---|---|
| Stack | React 19.3, TypeScript 7, Vite 8, i18next (EN/Tamil), Vitest. No router, no data-fetching library, no component library, no icons (D14, D16, D22) |
| Size | 4,553 lines of source excluding tests (MEASURED); 1,156 lines per locale file (MEASURED); one 441-line `styles.css` (MEASURED); 131 test cases (MEASURED, grep of `it(`/`test(`) |
| Screens | Sign in, System health (= home), Intake, Triage queue, Case view (7 tabs), Campaigns, Monitoring, Notices, Verify a bundle, Rules, Audit log, Users, Blacklists |
| Routing | Page kept in React state; `history.pushState` for 12 paths + `/case/{id}` (`App.tsx`). Tabs, filters and sub-views are not in the URL |
| Data | Each component loads its own data with `useLoad` (`components/load.tsx`). No cache, no shared state. Strict answer-shape checks in `api.ts`/`cases.ts` (good) |
| Security headers | CSP `default-src 'self'`, **`style-src 'self'` with no inline styles**, `img-src 'self'` (`backend/app/main.py:17`). This rules out libraries that inject `<style>` tags at runtime (CSS-in-JS). Build-time CSS is fine |
| Look | C48/C49/C50: slate canvas, white cards, navy primary, Noto Sans + Noto Sans Tamil, 4 px spacing scale, text size A/A+/A++, phone layout to 360 px |

---

## 2. Gaps and UX problems (most important first)

| # | Problem | Where | Effect on the officer |
|---|---|---|---|
| G1 | **No home / dashboard.** Landing page is System health | `App.tsx` | No answer to "what needs me today?" (to decide, to approve, high/critical, open alerts, failed visits, notices waiting, files still processing) |
| G2 | **Queue is record-level, not website-level.** One row = complaint × URL or domain. URL variants of one site are separate rows | `QueuePage.tsx`, `/records` | Repeated work; hard to see that one site has 6 complaints. Columns miss AI type, payment risk %, blacklist state, visit outcome and evidence. The API's `batch_id` filter is not used |
| G3 | **No complaint screens.** A complaint is seen only through the Case view's Complaint tab | — | No way to look at one day's file complaint by complaint, or to find complaints where nothing was found |
| G4 | **Suspect details never shown.** `complaint_revision` holds suspect name, mobile, e-mail, URL, handle, account, IFSC, UPI, wallet, amount, transaction, and the portal child tables (C29). No endpoint returns them | `0004_intake.py:152`, `0013_portal_fields.py` | The officer cannot check the raw input against what was extracted |
| G5 | **Narrative and identifiers are separate.** The text opens on request (audited, correct). The identifiers are a table elsewhere. The API already returns character spans and the extractor, but they are not used | `CasePage.tsx` Complaint, `/revisions/{id}/indicators` | Cannot see *where* in the story each identifier came from, or what was missed |
| G6 | **No indicator explorer.** Phones, UPI IDs, Telegram handles and accounts are only visible inside one case | — | PS (b)/(c) say repeated handles and payment IDs matter; today the only cross-complaint view is a campaign |
| G7 | **Pipeline progress stops at ingest.** Batch state covers reading rows only. Extraction, AI roles, correlation, visits, lookups, scoring and AI suggestions have no progress view. Only the "waiting for AI" count appears, on System health | `IntakePage.tsx`, `/batches` | After upload the officer cannot tell whether the day's file is ready to work on |
| G8 | **Case view has no one-glance summary.** Seven flat tabs. Blacklist, Watch, AI investigator, look-alikes and 18 domain fields are all stacked in the Domain tab. Correlation is loaded twice (`Summary` and `Domain`) | `CasePage.tsx` | The full story of a site (AI suggestion, blacklist, visit result, payment %, domain age, related sites) needs 4-5 tab clicks |
| G9 | **Relationships hidden outside campaigns.** `app.edge` holds 12 link types for every website (strong: same payment ID, contact, template, analytics ID, certificate, redirect; weak: same IP, ASN, name server, registrar, registration burst, named together). The Case view shows none of them | `0020_campaign.py:27` | PS (m) is visible only for sites that ended up in a campaign |
| G10 | **Decision flow is slow.** No keyboard shortcuts, no "save and open next", no way to attach supporting evidence. The backend accepts evidence files (`POST /evidence-files`) and a list of evidence hashes in each decision; the UI sends neither. A flag confirmation cannot carry a remark (API accepts one) | `DecisionForm`, `FlagTable.tsx` | PS (l) "attach supporting evidence" is not usable from the UI |
| G11 | **No evidence view across cases.** Bundles are listed per record only; captures per website only; who read a file is only in the Audit log | `EvidenceTab.tsx` | Chain of custody is there but hard to show |
| G12 | **Exports are scattered.** 24-field record (queue), alerts, payment CSV, audit CSV each sit on their own screen | — | No single "Reports" place |
| G13 | **Configuration is only partly visible.** Rules screen edits weights and thresholds. Website types, fraud types, link types, status order, brand list, allow list, capture patterns and monitoring levels cannot be seen in the UI | `RulesPage.tsx` | The Wing cannot check what the system is configured with |
| G14 | **Navigation basics missing.** No global search, no breadcrumbs except on the Case view, tabs and filters not in the URL (a reload loses the queue filter and the open tab), column sort only through the "Order" dropdown | `App.tsx` | Slower work; links cannot be shared between officers |
| G15 | **Design system is one CSS file.** Status and risk badges exist; no shared Table, Tabs, Dialog, Toast, Empty-state or Skeleton components; tabs use `aria-pressed` buttons instead of the ARIA tab pattern | `styles.css`, components | Every new screen re-solves layout; inconsistency grows |
| G16 | Small: domain field names shown as codes (`f.field`); screenshot shown inline with no zoom or full-size viewer; no side-by-side compare for look-alikes | `CasePage.tsx` | Readability |

What is **already good and must be kept** (regression list for Stage 8): Unknown shown with reason and never as Not found; AI output labelled and actions hidden until a suggestion exists (C33f); addresses never links (C33d); narrative opened only on request and audited; maker ≠ checker warnings before the server refuses; strict answer checks (anything malformed = "not answering"); 401 → "session ended"; EN/Tamil for every string; text size control; no sideways scroll at 375 px; keyboard-only walk.

---

## 3. Coverage matrix: problem statement → backend → UI

Legend: **Shown** = an officer can see and use it today; **Partial** = visible but incomplete or buried; **Missing** = backend has it, no screen; **Backend gap** = not built in the backend either.

| PS item | Backend today (feature) | UI today | Rating | Gap to close (stage) |
|---|---|---|---|---|
| (a) Ingest XLSX/CSV | F05: upload, same-file check, column mapping (PLACEHOLDER layout), real-data guard, quarantine with reasons, PII hashing, encrypted narrative | Intake: upload, mapping, batch list, rows, quarantine | Shown | Downstream progress per batch (G7); drill into complaints (G3). Stage 4 |
| (b) Extract indicators | F06 rules (16 types incl. Instagram, Facebook, Telegram, WhatsApp, UPI, account, IFSC, wallet, payment link, other); F07 AI roles; method per sighting (`structured_field` / `regex` / `llm`), spans | Case → Complaint tab: type, value, where, role, "by AI" | Partial | Batch view, inline highlighting, method, "seen before", explorer, analyst correction (Section 4 layer). Stage 4 |
| (c) Correlate, domain status | F08: 6 statuses by precedence + tags + the facts behind them, look-alikes (method, score, brand), complaint/batch counts, first/last seen | Status badges (queue, case); look-alike table (Domain tab) | Partial | Show *why* (facts); side-by-side look-alike; repeated identifiers across complaints. Stages 4-5 |
| (d) Website visit | F09: screenshot + SHA-256, original/final URL, time, HTTP status, redirects with IPs, page title, blocked requests, files; 10 PS failure types + 4 honest system outcomes | Case → Website visit tab | Shown (per case) | Screenshot viewer; list of failed visits across sites (dashboard). Stages 5, 7 |
| (e) Domain intelligence | F10: 18 PS fields, each available / none / Unknown + reason + source; RDAP vs WHOIS disagreements; history = own lookups | Case → Domain tab: one flat table | Shown | Group into Registration / DNS / Network / TLS / History; plain field names. Stage 5 |
| (f) Blacklist | F16: five states, per-source rows with reliability and freshness, related blacklisted domains, prior complaints, prior actions, "a match is a lead" reason | Blacklist box (Domain tab); Blacklists admin | Shown, buried | Own section with the "indicator, not proof" note; state in lists. Stage 5 |
| (g) Payment modes + 16 flags | F17: OCR, QR (UPI fields), IFSC, gateways; RBI/I4C lists missing → Requires Verification | Case → Payment tab | Shown | Payment % in lists. Stage 5 |
| (h) Payment risk scoring | F18: 11 PS (h) parameters, payment %, per-flag Pending/Confirmed/Rejected, CSV | Case → Payment tab | Shown | Same as (g) |
| (i)/(j) Website risk, 4 groups | F11/F19: 44 rules, 4 families, red flags, applicable, checked, %, coverage, level, hard rules, config version | Numbers strip + Reasons tab + "All" risk profile | Shown | "How this % was worked out" explanation; level in more lists. Stage 5 |
| (k) Website/fraud type | F20: top-3 website types (21 PS classes), fraud type, signals, abstain → "undetermined" | Suggestion box | Shown (case only) | AI type in queue/website list, clearly marked AI. Stages 5-6 |
| (l) Human verification | F12: 7 actions, maker ≠ checker (API + DB trigger), flag confirm, evidence hashes on decisions, evidence file upload | Decision panel, approval, flag Confirm/Reject | Partial | Attach evidence; flag remarks; keyboard queue flow; "next case". Stage 6 |
| (m) Infrastructure correlation | F22/F24: 12 link types with evidence, campaigns (strong only), split/merge with reason, re-emergence leads | Campaigns screen | Partial | Links on every website profile; graph + table. Stage 5. *Backend gap:* shared registrant patterns not built; historical IP only from THADAM's own lookups |
| (n) Evidence | F04/F13/F25: write-once store, sealed bundle (12 PS items, manifest, WACZ), verify, s.63 draft; every read audited | Evidence tab per record; Verify screen | Partial | Evidence across cases; chain of custody per item. Stage 6 |
| (o) Draft s.79(3)(b) notice | F14: DOCX + PDF, DRAFT watermark, two human decisions + third-person approval | Evidence tab form; Notices list | Partial (backend-limited) | Step-by-step flow with a check of the evidence list. *Backend gap:* one PLACEHOLDER template; category-specific justification templates and legal mapping wait for the Wing; no text preview before the files are written (ESTIMATED from the code; to confirm live). Stage 6 |
| (p) Monitoring + exports | F23: 11 PS (p) change types, levels (PLACEHOLDER), acknowledge once, CSV/XLSX | Monitoring screen (targets, alerts with before/after), Watch box | Shown | Alert counts on home; Reports hub for every export. Stage 7 |
| 24-field record | F21: PS section C names and order, Action Recommended, CSV/XLSX | Record tab; queue export | Shown | Also on the website profile. Stage 5 |
| Configurable scoring | F11/F27: draft → back-test → second person activates | Rules screen | Shown | Clearer layout by family; read-only views of the other config. Stage 7 |
| Extensible categories / rules / sources / payment indicators **without code change** | Website types, fraud types, flags, payment flags, link types, sources all come from DB/config | Mostly rendered from API data already (types, fraud types, flags, sources) | Mostly | Keep it that way: no hard-coded lists in new screens. Editing categories needs backend writes (not built) |
| Human-in-the-loop before enforcement | API + DB triggers; Action Recommended only; nothing sent | AI labelled; actions hidden without suggestion | Shown | Make "AI suggests" vs "Officer decided" a single visual rule everywhere. Stage 3 |
| Local only | No CDN, bundled fonts, CSP self | Yes | Shown | Every new package bundled, licence checked |
| **Section 4: Complaint Intelligence layer** | Spans, extractor, roles, role pass, narrative (audited) exist. Suspect fields stored, not served. No complaint summary from the model. No analyst correction of extraction | None | Missing | New layer. Stage 4, with backend additions B1-B3 and, if approved, B10-B11 |
| Live pipeline visibility | Per-stage state exists in many tables (extraction, role_pass, capture_job, enrich_job, score_job, classification) | Only ingest state + AI waiting count | Missing | B3 + polling. Stage 4 |
| Dashboard | Health only | System health | Missing | B4. Stage 7 (an early version in Stage 3) |

---

## 4. Endpoints the new UI will use

All of these exist today (83 API routes counted, MEASURED). The new UI keeps using them as they are.

| Area | Endpoints |
|---|---|
| Auth, users, health, network | `GET /health`, `/auth/me`, `POST /auth/login`, `/auth/totp`, `/auth/logout`, `/users*`, `POST /network-mode` |
| Intake | `GET/POST /batches`, `GET /batches/{id}`, `/batches/{id}/rows`, `POST /batches/{id}/mapping`, `GET /ncrp-fields`, `GET /revisions/{id}/narrative` (audited) |
| Indicators and correlation | `GET /revisions/{id}/indicators` (type, value, source field, **span**, **extractor**, role, role source, role pass), `GET /indicators/{id}/correlation` |
| Queue and records | `GET /records` (step, level, **batch_id**, find, sort, offset, limit; counts), `GET /records/{id}`, `GET /websites/{id}/records` *(unused today)* |
| Website analysis | `/websites/{id}/score` (GET/POST), `/websites/{id}/risk-profile`, `/websites/{id}/captures` (GET/POST), `/captures/{id}`, `/domains/{id}/intel` (GET/POST), `/domains/{id}/blacklist`, `/websites/{id}/payment` (+ `.csv`), `/records/{id}/suggestion` (GET/POST), `/websites/{id}/investigations` (GET/POST), `/investigations/{id}` *(unused today)* |
| Human verification | `POST /records/{id}/decisions` (incl. `evidence` hashes, *unused today*), `POST /records/{id}/approval`, `POST /flags/{id}/confirmation` (incl. `remark`, *unused today*), `POST /evidence-files` *(unused today)*, `GET /website-types`, `GET /fraud-types` |
| Evidence and notices | `/records/{id}/evidence-bundles` (GET/POST), `/evidence-bundles/{id}`, `/download`, `/certificate.docx`, `/verify`, `POST /evidence-bundles/verify-file`, `/notices` (GET/POST), `/notices/prepare`, `/notices/{id}`, `/notices/{id}/{docx|pdf}`, `/notices/{id}/approval` |
| Output | `GET /records/{id}/output`, `GET /output-records.{csv|xlsx}` |
| Campaigns | `GET /campaigns`, `/campaigns/{id}`, `POST /campaigns/merge`, `/{id}/split`, `/{id}/status` |
| Monitoring | `/monitor/targets` (GET/POST/PATCH), `/monitor/targets/{id}/check`, `/alerts`, `/alerts.{csv|xlsx}`, `/alerts/{id}/acknowledge` |
| Config, sources, audit | `/rule-configs*` (list, read, back-test, draft, activate), `/intel-sources*`, `/audit/events`, `/audit/events.csv`, `/audit/verify`, `GET /blobs/{sha256}` (audited) |

---

## 5. Backend additions I believe are needed

Each one is **additive** (new route or new fields; nothing renamed or removed). None changes scoring, the pipeline order or an existing table. Nothing is built before you approve it.

### 5.1 Read-only (new GET routes; no new tables)

| # | Route (proposed) | Returns | Why the UI needs it | Notes |
|---|---|---|---|---|
| B1 | `GET /revisions/{id}/details` | Complaint metadata (dates, category, district, police station, amount, transaction) and **suspect fields as given**, plus portal child rows (payment, crypto, platform, suspect) | Section 4: "show all raw suspect details" (G4) | Analyst and Reviewer only, the same roles that may read the narrative (`intake_api.py:26`). **Audited like the narrative**, because suspect fields are personal data. Complainant fields stay hashed/masked |
| B2 | `GET /batches/{id}/complaints` | Per row: ack no., revision id, new or updated complaint, indicator counts by type, websites found, AI-role outcome, "nothing found" | Section 4 batch view (G3) | Paged; counts only, no text |
| B3 | `GET /batches/{id}/progress` | Counts per stage for the batch: rows read, extracted, AI roles (done / waiting / needs a person), correlated, visits (queued / done / failed by outcome), lookups, scored, AI suggestions | Live pipeline view (G7) | Polled every few seconds like Intake today. **No WebSocket/SSE**: polling is enough here and adds no new moving part |
| B4 | `GET /dashboard` | Counts: to decide, to approve, returned, by level, needs further examination, open alerts by level, failed visits (24 h), notices waiting for approval, AI waiting, recent batches with state | Home screen (G1) | Counts only; filtered by role (Admin gets system counts, no case counts, C19) |
| B5 | `GET /indicators` and `GET /indicators/{id}/sightings` | Search/filter by type, value, repeated-only; each with complaint count, first/last seen, status; sightings = complaint + field + span + method | Indicator explorer (G6) | Readers only; values shown as text |
| B6 | `GET /websites` | One row per website (domain level): URLs seen, complaints, latest score, payment %, status, blacklist state, AI type (marked AI), last visit outcome, monitoring, review counts | Website-level list (G2) | Paged, sortable. The existing `/records` queue stays as it is |
| B7 | `GET /websites/{id}/links` | Every active link (strong and weak) with type, other site, evidence, first/last seen | Relationships on every profile, graph (G9) | Reads `app.edge`; already built by F22 |
| B8 | `GET /search?q=` | Grouped hits: complaints (ack no.), websites, indicators, notices, campaigns | Global search (G14) | Can wait until Stage 7 |
| B9 | `GET /config/reference` | Read-only lists: website types, fraud types, link types and strength, status order, capture outcomes, monitoring change types and levels, brands and allow list | Settings views rendered from data (G13) | Admin, Reviewer, Auditor |

### 5.2 Need your decision: they add stored data or a new AI task

| # | What | Why | What it touches | My recommendation |
|---|---|---|---|---|
| B10 | **Analyst review of extraction**: confirm / reject / edit a found identifier, add a missed one. New insert-only table (e.g. `app.sighting_review`) and two POST routes. An added identifier is stored as a sighting with extractor `analyst` (already in the `extractor_kind` enum) and goes through the normal correlation, visit and scoring steps | Section 4 asks for it; the design already planned an `analyst` extractor | New migration; queues the normal next step for that one complaint | **Yes**, insert-only and audited. A rejection is a mark with a reason; it does not delete the identifier or its records (those are closed with the normal decision). Needs your OK on the migration |
| B11 | **AI reading of a complaint**: per revision, a short summary, probable fraud type, key entities, stored like other model calls (encrypted, prompt version, retry rules) | Section 4 asks for "the LLM's contextual understanding" | New prompt and task on the existing `llm-worker` queue; new table | **Not in the first pass.** Stage 4 first shows the AI output that already exists (identifier roles + each website's suggestion). B11 comes after you approve it and after it is measured on the SYNTHETIC set, like F07 and F20. It also costs model time on the 4B model |
| B12 | Editing website types / fraud types from the UI | PS "extensible without major changes" | Write routes on `gov.*` tables | **Later.** The fraud-type list is PLACEHOLDER waiting for the Wing; the 21 website types are fixed by the PS. Show them read-only (B9) now |

Not proposed: SSE/WebSockets, changes to `/records`, any change to scoring or decision rules, any write that bypasses maker ≠ checker.

---

## 6. Ideas from the two ChatGPT documents

| Idea | Verdict | Why |
|---|---|---|
| Dashboard with work queues; every card opens the filtered list | **Adopt** | Fixes G1. Counts from stored data only, with time range |
| Indicator explorer: "not every indicator is a website" | **Adopt** | Fixes G6; PS (b)/(c) |
| Website/domain profile as the central workspace, header always visible | **Adopt, adapted** | Our unit of decision stays the record (complaint × website) because maker ≠ checker is per record. The profile groups the site's records and shows the story; decisions stay per record |
| Keep status families separate (monitoring vs visit vs review) | **Adopt** | Already our rule |
| "Unavailable / Unknown is not Not found"; blacklist match ≠ fraud | **Adopt** | Already our rule; keep wording |
| Relationship graph **plus** a table; every link says why and its source | **Adopt** | `app.edge` already stores the evidence; weak links never shown as "same actor" |
| Review queue as a first-class screen | **Adapt** | Our Triage queue already is it, with a second step (approval by a different Reviewer) that the documents miss. Keep To decide / To approve / Approved / All; add "Needs further examination" and "Returned" views |
| 12-item sidebar (Imports, Complaints, Indicators, Websites, Graph, Review, Evidence, Monitoring, Notices, Reports, Admin) | **Adapt** | Fewer groups (decided in Stage 2). Graph is a view inside Websites/Campaigns, not a top item |
| Evidence Vault | **Adapt** | A read-only list of bundles and captured files across cases; needs a small read route (decide in Stage 2 whether B6/B7 cover it or a B-route is added) |
| Notice editor with template choice, versions, free editing | **Adapt** | We have one PLACEHOLDER template and officer-typed provisions. A guided flow (check record → check evidence → fill → approve → files) yes; template choice and free legal text **no** until the Wing gives the official text |
| Reports & Exports builder | **Adapt** | A hub that lists the existing exports (24-field record, alerts, payment, audit). No new report builder |
| Admin pages for categories, scoring, sources, templates | **Adapt** | Read-only views from data (B9); editing only where the backend supports it (rules, sources) |
| Import preview and confirm before creating the batch | **Reject for now** | Our flow is upload → map → ingest, with quarantine visible. A pre-import preview needs a backend change to staging; not worth the risk now |
| Indicator states Candidate / Validated / Unverified / Duplicate | **Reject** | We don't store these states. Show what we do have: how it was found, role, and the officer review once B10 exists |
| Alert states Under Review / Resolved / Dismissed | **Reject** | Backend has open / acknowledged. No UI state the backend does not hold |
| LLM confidence numbers per indicator | **Reject** | By design the model's own confidence is not used as a number (F07). Show method and role source instead |
| "13 agents + orchestrator" framing in the UI | **Reject** | Our pipeline is workers and fixed rules; the only agent is the F28 investigator. Calling everything an agent would overclaim |
| Task assignment, assignees, due dates | **Reject** | Not in the PS, no backend |
| Bulk select for review decisions | **Reject** | Each decision must be one person's look at one record. Bulk only for safe actions (export selection, ask for a new visit, start watching) |

---

## 7. Conflicts with the project rules, and my assumptions

1. **"You decide the visual language" vs. C48-C50 (your earlier decisions).** I will keep the C48 look as the base (slate, white, navy, Noto Sans, Tamil line heights, 44 px targets) and extend it into a fuller design system. I won't restyle from scratch.
2. **Dark mode.** Not in C48. Doable with colour tokens, but every pair needs a new contrast check. I will design the tokens so it can be added, and only build it in Stage 8 if time allows.
3. **New packages.** CLAUDE.md requires your approval before any new tool. Stage 2 will list each candidate (router, data fetching, table, graph, icons) with version, licence and size. Constraint: CSP `style-src 'self'` rules out runtime CSS-in-JS.
4. **Wireframes first.** CLAUDE.md wants a wireframe approved before each screen. The Stage 2 text wireframes will serve as that approval step.
5. **Tamil.** Every new string needs a Tamil version. The current Tamil is a DRAFT (wireframe notes). New Tamil text will be marked DRAFT too.
6. **Assumption:** the sighting spans refer to the same redacted narrative that `/revisions/{id}/narrative` returns, so highlighting lines up. I will check this with a test at the start of Stage 4 before building on it.
7. **Assumption:** the 50-row pages in the queue are fast enough. C33 measured 0.35 s for the first page at 50,000 records. Virtualised tables are not needed if pages stay paged.

---

## 8. Risks

| Risk | How to keep it small |
|---|---|
| Breaking a working flow while restructuring (most of all the Case view and maker-checker hints) | Keep every existing screen reachable at its current path until its replacement passes the same tests; the 131 existing UI tests stay and must pass at every stage |
| Too many new packages | Ask per package; prefer small, bundled, MIT/ISC/Apache; no runtime style injection |
| Tamil text volume (about 1,100 lines today, ESTIMATED to double) | Write keys in both files as each screen is built; a test already checks EN/TA key parity (`i18n.test.ts`) |
| Suspect details on screen (B1) | Same treatment as the narrative: on request, audited, warning shown |
| B11 model load on the dev laptop (15.6 GB usable) | Not in the first pass; never run the model and the full tests together (CLAUDE.md) |
| The deadline (abstract 25 Dec) | Stages 3-4 bring the most visible gain (home, Complaint Intelligence, website list); later stages can slip without breaking anything |

---

## 9. What to test (to check this audit yourself)

1. Open `/` after sign-in: you land on System health, with no list of today's work (G1).
2. Open the Triage queue: the same site shows up in several rows (URL variants and its domain, per complaint) (G2).
3. Open any case → Complaint tab: identifiers are a table, the text opens separately, nothing is highlighted, no suspect fields (G4, G5).
4. Case → Domain tab: blacklist, watch, investigator, look-alikes and 18 fields are stacked in one tab (G8).
5. Case → decision panel: there is no way to attach a file (G10).
6. Upload a SYNTHETIC file: the batch shows "completed" while visits and scores are still running elsewhere (G7).
7. Check my endpoint claims: `grep -rn "evidence-files\|websites/.*records\|investigations/" frontend/src` finds nothing outside tests.
