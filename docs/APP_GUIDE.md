# THADAM application guide: every screen, how it works, what comes out

Written 21 Dec 2026 from the code on `master` (f0921f8) and the running app; screens brought up to date on 22 Dec after the frontend upgrade (stages 3 to 8, DECISIONS C55-C60, reports in `docs/frontend/`). It explains what is built **today**. For a short task-by-task guide for officers, see `docs/ANALYST_GUIDE.md`. For the rules behind each choice see `docs/DECISIONS.md`; for the full technical design see `docs/ARCHITECTURE.md` and `docs/DATABASE_DESIGN.md`.

---

## 1. What THADAM is, in one paragraph

THADAM (Cyber Patrol Workbench) helps Cyber Crime Wing officers go through the daily NCRP complaint file. It reads the complaints, finds every website, phone number, UPI ID and bank account in them, visits the suspect websites safely, looks up who owns them, checks them against blacklists, scores how risky each website is with fixed rules, and groups related websites into campaigns. **Then a person decides.** Nothing is blocked, sent or reported automatically. The officer's decision, checked by a second officer, can produce a draft legal notice under Section 79(3)(b) of the IT Act and a sealed evidence bundle. Everything runs on one computer (Docker + a local AI model). No cloud, no data leaves the machine. Until the real-data gate is passed (CLAUDE.md), it runs only on **SYNTHETIC** (made-up) data.

---

## 2. The whole flow on one page

```mermaid
flowchart TD
  A["Officer uploads the daily NCRP file<br/>(Complaints, Upload a file)"] --> B["Ingest<br/>rows checked, complainant details hashed,<br/>narrative redacted + encrypted, file thrown away"]
  B --> C["Extract<br/>rules find URLs, domains, phones, UPI IDs,<br/>accounts, IFSC, emails, wa.me, t.me ..."]
  C --> D["AI role labelling (local model)<br/>is this the scam site? where money went?<br/>the complainant's own number?"]
  C --> E["Correlate<br/>normalise, seen before?, look-alike of a bank?,<br/>status: New / Previously reported / Blacklisted ..."]
  E --> F["Visit the website safely<br/>(capture service, through the egress proxy)<br/>screenshot, page text, redirects, SHA-256"]
  E --> G["Domain lookups<br/>DNS, RDAP/WHOIS, IP, hosting, CDN, TLS"]
  E --> H["Blacklist check<br/>local copies of lists"]
  F --> I["Payment analysis<br/>UPI / QR / IFSC / gateways / OCR"]
  F --> J["Website content rules"]
  G --> K
  H --> K
  I --> K
  J --> K["Score (rule engine, no AI)<br/>44 rules: TRUE / FALSE / UNKNOWN<br/>% , coverage, level, reasons"]
  K --> L["AI suggests Website Type + Fraud Type<br/>(top 3, or 'undetermined')"]
  K --> M["Linked scams<br/>websites sharing strong links grouped"]
  L --> N["Complaints list: decide the high risk ones first"]
  N --> O["Complaint page, step 4: officer 1 decides<br/>(accept / reject / modify / other ...)"]
  O --> P["Approvals: officer 2 (a Reviewer) approves or sends back"]
  P --> Q["Outputs<br/>24-field record (CSV/XLSX), sealed evidence bundle,<br/>draft notice DOCX/PDF, s.63 certificate draft"]
  K --> R["Watchlist<br/>watched sites re-checked on a schedule,<br/>alerts on change"]
```

Everything after the upload happens **by itself in the background** (workers + timers). The officer's work starts at the Dashboard and the Complaints list.

---

## 3. Who sees what (roles)

Every account signs in with **password + 6-digit authenticator code** (TOTP). There are four roles. The menu only shows screens the role may use, and the server refuses the rest even if someone types the address.

| Menu item (address) | Analyst | Reviewer | Auditor | Admin |
|---|---|---|---|---|
| Dashboard (`/`) | ✔ | ✔ | ✔ | ✔ (system only, no complaints) |
| Complaints (`/complaints`), one complaint | ✔ | ✔ | read only; no complaint text or suspect details | |
| Upload a file (`/intake`) | ✔ | ✔ | | |
| Approvals (`/approvals`) | | ✔ | | |
| Websites (`/websites`) | ✔ | ✔ | read only | |
| Scam details (`/identifiers`) | ✔ | ✔ | read only | |
| Linked scams (`/campaigns`) | ✔ | ✔ | read only | |
| Watchlist (`/monitoring`) | ✔ | ✔ | read only | |
| Notices (`/notices`) | ✔ | ✔ | read only | |
| Evidence (`/evidence`), Check a file (`/verify`) | ✔ | ✔ | read only | |
| Reports (`/reports`) | records, watchlist changes | records, watchlist changes | records, watchlist changes, activity log | activity log only |
| Activity log (`/audit`) | | | ✔ | ✔ |
| Users (`/users`) | | | | ✔ |
| Settings: System health (`/health`) | ✔ | ✔ | ✔ | ✔ |
| Settings: Rules (`/rules`) | | ✔ (turns a draft on) | read only | ✔ (writes drafts) |
| Settings: Reference lists (`/reference`) | | ✔ | ✔ | ✔ |
| Settings: Blacklists (`/blacklists`) | | | | ✔ |
| Full website check (`/case/<number>`, opened from other screens) | ✔ | ✔ | read only | |
| Search box (top) | ✔ | ✔ | ✔ | |

Why Admin sees no cases: the Admin manages the system but must not read evidence (DECISIONS C19). Why an Auditor sees but cannot change: they check that others followed the rules.

Demo accounts (made by `scripts/seed-demo.ps1`, passwords in the git-ignored `demo-accounts.txt`, QR page `demo-totp-qr.html`): `demo.analyst1`, `demo.analyst2`, `demo.reviewer1`, `demo.reviewer2`, `demo.admin`, `demo.auditor`. Two reviewers exist because the person who approves must be different from the person who decided.

---

## 4. Screen by screen

### 4.0 Finding your way (redesign, 22-23 Dec)
- **One plain menu** in the order of the work: *Dashboard, Complaints, Approvals, Websites, Scam details, Linked scams, Watchlist*, then the records: *Notices, Evidence, Reports, Activity log, Users, Settings*. Each role sees only its own items (section 3). The signed-in person, their role and **Sign out** are at the foot of the menu.
- **"i" buttons** hold the longer explanations. Press Escape or anywhere else to close one. Warnings an officer must see before acting are never hidden there.
- **The address keeps your place.** The tab, list, filters, order and page number are in the address bar, so Back, reload, a bookmark or a link sent to a colleague open the same view.
- **Keyboard.** The first Tab stop is "Skip to the work area". Every control shows a focus ring. The full website check has a few keys (4.6); they do nothing while you type in a box, and every key also has a button.
- **Phone or small window** (down to 360 px): the menu moves to the top, wide tables scroll inside their own box, buttons and links have a press area of at least 44 × 44 px, long Tamil labels wrap.
- **Text size** A / A+ / A++ and **English / தமிழ்**, remembered on this computer. Field names of the problem statement always stay in English; in Tamil their meaning is written under them.
- **A screen that cannot load** says so with a **Reload page** button; it is never a blank page.

### 4.1 Top bar and footer (on every screen)
- **Search box** (Analyst, Reviewer, Auditor): see 4.3a.
- **Internet use** (Online / Offline / Lab): opens Settings, System health.
- Text size and language.
- **LAB MODE** line while the switch is on Lab.
- Footer: "Runs on this computer only · Internet: … · Decision support only: an officer verifies every result."

### 4.2 Sign in
1. User name + password. 2. The 6-digit code from the authenticator app. First sign-in of a new account shows **code setup**: the setup key to type into the app (no QR on purpose in the app; use `demo-totp-qr.html` for the demo).
- 5 wrong tries lock the account for 15 minutes. There is no "forgot password" by e-mail: the Admin resets it.
- Output: a session cookie. Every sign-in attempt, good or bad, goes into the audit log.

### 4.3 Dashboard (`/`)
What needs a person now, different for each role. The counts are read again every minute, or with **Refresh**; each number opens its list.
- **Analyst**: how many complaints wait for a decision, the most urgent one with **Open and decide**, the next ones (scam type, money lost, place, website, risk), complaints a Reviewer sent back, those that need more checking, rows to correct in the newest file, the newest file, and the watchlist. **Upload a file** is here too.
- **Reviewer**: decisions, notices and rule changes waiting for approval, high risk complaints nobody has decided, linked scams that are growing, and the watchlist.
- **Auditor**: what was done and whether the activity log is unbroken. Read only.
- **Admin**: whether everything needed is working, locked accounts, accounts not set up yet, complaints waiting for the AI, files that stopped, internet use, blacklists. No complaints or cases (C19).
- An address THADAM does not have, or a screen the role may not open, shows the Dashboard. This includes the old `/queue`.

### 4.3a Search (header box, `/search?q=…`) – Analyst, Reviewer, Auditor
Type at least 2 characters and press **Search**. The text is matched as written anywhere in the value (no wildcards). Results come in groups: Complaints (acknowledgement number), Websites, Scam details (UPI ID, phone, account…), Draft notices (reference number), Linked scams (by a member website). Each group says how many it found and shows the first 5, with **See all** to the full filtered list. Website addresses are text that opens THADAM's own page, never the site.

### 4.3b Settings: System health (`/health`)
Shows whether each part is running right now, with a **Check again** button (no automatic refresh):

| Row | What it means |
|---|---|
| Database | PostgreSQL answers |
| Job queue | Redis (the message queue for background jobs) answers |
| Background worker | how many workers answered |
| Scheduler | the timer service (beat) is alive (last heartbeat) |
| Local AI model | the model runtime (Ollama) answers and which models it has. *Not required*: the app works without it, AI steps just wait |
| Waiting for AI suggestions | how many complaints wait for the model |
| Evidence file storage | the file store can be written and how much space is free |

**Internet use** has three choices (Analyst, Reviewer, Admin; the Auditor only sees it). It takes effect at once, survives a restart and every change is in the Activity log:

| Choice | Websites it visits | Data on the screens |
|---|---|---|
| **Lab** | only the made-up websites of the practice lab | practice (lab) data and your uploads |
| **Offline** | none; lookups answer *Unknown* | your uploads only |
| **Online** | real websites named in your uploads, if `CAPTURE_ONLINE=true` in `.env` | your uploads only |

Lab data is hidden, not deleted: choose Lab to see it again. The Activity log shows everything in every mode. A file counts as lab data only after somebody marks it: `docker compose exec api python -m app.labdata <file numbers>` (`--undo` takes the mark off).

### 4.4 Upload a file (`/intake`) – Analyst, Reviewer
Opened with **Upload a file** on the Dashboard or **Upload Excel file** on Complaints. Takes the NCRP file (XLSX or CSV, up to 50 MB / 200,000 rows).

What happens on upload:
1. **Same file twice = same batch** (its SHA-256 is compared), so nothing is counted twice.
2. **Column layout**: if the header is new, the officer maps each column once to THADAM's fields (labelled `PLACEHOLDER - NOT THE OFFICIAL SCHEMA`, because the official NCRP layout was not supplied). The layout is remembered for the next file.
3. **Real-data guard**: while the real-data gate is closed, only rows whose acknowledgement number starts with `SYNTHETIC-` are accepted.
4. Each row is checked. Bad rows are put under **Needs correction with a reason**; good rows continue.
5. Complainant name / mobile / e-mail are replaced by a keyed hash + a mask (e.g. `98******21`). The complaint story (narrative) is cleaned of the complainant's own details, then **encrypted**. **The uploaded file itself is then thrown away.**

After the upload the Complaints page opens with the new file marked in the table. Its line says when the file needs help (match the columns, send it again, could not be read). **File details** above a file's table goes to the file's own page (4.4a).

### 4.4a One uploaded file (`/intake/<number>`) – Analyst, Reviewer
Three tabs:
- **Progress**: the eight steps after upload (rows, identifiers found, whose they are (AI), compared with earlier complaints, website visits, domain lookups, scored, website type (AI)), each with a word and a plain sentence. The page updates by itself only while something is still waiting, and says so. In offline mode visits are *not attempted*, never "safe". An empty count never means "clean".
- **Complaints**: the complaints of this file. Each opens the complaint (4.4b).
- **Rows and corrections**: every row of the file and the rows that need correction, with the reason. Row 1 of the Excel file is the header, so complaint 1 is Excel row 2; both numbers are shown.

### 4.4b One complaint (`/complaints/<revision>`) – the main working page
Four steps on one page, with **Previous / Next** through the list you came from:
1. **What happened**: category, when, police station, amount lost, masked mobile, NCRP status. The **complaint text** and the **suspect details** open only when asked, and each opening is in the activity log. *AI reading* (on request) is a short summary to check; it changes no score, role or decision.
2. **Scam details found**: websites, where the money went, contacts, and the complainant's own details: how each was found, whose it is, seen before. An officer can **Confirm**, **Reject** (reason required), **Change whose**, or add **one that was missed**; a new website then goes through visits, lookups and scoring like the others. *Partial:* later steps do not yet follow a rejection or a changed role.
3. **Website check**: each website with its risk and the main reasons in words, and how many checks could not be done (unknown, not safe). **See the full check** opens 4.6.
4. **Your decision**: one decision per website, with the AI suggestion beside it, remarks and files. **Save decision** or **Save and open next**.

The **Auditor** sees facts and scam details only: no complaint text, suspect details, AI reading or buttons.

### 4.5 Complaints (`/complaints`) and Approvals (`/approvals`)
**Complaints** – first the Excel files, one line each, newest first; **All complaints** is always the first line. A line shows the date, the file, the number of complaints, how many are left to decide, how many of those are high risk, and the status. Officers start on **Work left**; **All files** also shows the finished ones. Searching by name or choosing a month looks through all files. 25 files at a time, then *Show more files*.
Press a line to see its complaints in a table: complaint number and Excel row, what it is about, money lost, the website with the highest risk ("+1 more" for the others), status and report. **All complaints** is the same table for every file, with the Excel file named in a column.
- Lists with counts: **All, To decide, Sent back, Waiting for approval, Needs more checking, Finished, No website**; a list that holds nothing is not shown. Search by complaint number, website or phone.
- **Filter** opens a window: the order (money lost, risk, date), website risk, money lost, what it is about, and the dates. The filters in use stand under the search; press one to remove it. *Generate all reports* takes only the complaints that are left. All of it stays in the address.
- "Not enough data" does **not** mean safe.
- A complaint that is in two files counts in both, and once in *All complaints*.

**Approvals** (Reviewer only) – three lists: **Decisions**, **Notices**, **Rule changes** that wait for a second person. A Reviewer cannot approve what they made themself (also refused by the database).

The old Triage queue (`/queue`) was removed on 23 Dec: Complaints and Approvals replace its lists, and its filtered download is now on Reports (4.10a).

### 4.6 Full website check (`/case/<number>`)
One website in one complaint, with every reason and its evidence. Opened with **See the full check** on a complaint, and from Approvals, Notices and Evidence.

Top part: the website, its complaint, status labels, the **score** (level, %, coverage), and the **AI suggestion box**. Then seven tabs:

| Tab | What it shows | Where it comes from |
|---|---|---|
| **Reasons** | The red flags. Sub-tabs: *Red flags* (TRUE), *Could not check* (UNKNOWN), *Checked, not found* (FALSE), *Does not apply*, and *All* = the full website risk profile (37 PS (i) parameters in 4 families). Each flag has its weight, its evidence, and the officer can **confirm or reject** it | Rule engine (`scoring.py`, `riskprofile.py`) |
| **Payment** | The payment risk panel: all 11 PS (h) parameters, payment modes found (UPI, QR, bank, gateway, crypto …), UPI fields decoded from QR codes, the 16 payment red flags, each Pending / Confirmed / Rejected | `payments.py`, `payreport.py` (OCR + QR in `doc-worker`) |
| **Website visit** | Every visit: outcome (Success or one of the 10 PS failure types: Page unavailable, Login required, CAPTCHA, Geo-blocked *(suspected)*, Timeout, Domain expired, DNS failure …), HTTP status, final address, redirect chain with IPs, certificate, forms/password fields/links/scripts on the page, screenshot and files by SHA-256, and every request the safety guard blocked. Button: **ask for a new visit** (one per hour) | `capture` service via `egress-proxy`, `capture.py` |
| **Domain** | The 18 PS (e) facts: registrar, created/expiry dates, registrant (usually hidden), name servers, IPs, hosting company and country, ASN, CDN, TLS, history… each *available*, *none* or *Unknown* + why, with the source; RDAP vs WHOIS disagreements shown. Look-alikes (e.g. looks like a bank's domain, with the method and score). Plus three boxes: **Blacklist** check, **Watch** (start monitoring), **AI investigator** | `enrich.py`, `correlate.py`, `intel.py`, `monitor.py`, `investigator.py` |
| **Complaint** | The redacted narrative (each opening is logged in the audit log, with the warning that it may still contain other people's personal data) and every identifier found in it with its role (Scam website / Scam contact / Money was sent here / Complainant's own / Genuine site / Unknown) | `intake.py`, `extract.py`, `roles.py` |
| **Evidence and notice** | Make a **sealed evidence bundle** (ZIP: the 12 PS (n) items, every file hashed, manifest, WACZ web archive), download the **s.63 certificate draft**, and write the **draft Section 79(3)(b) notice** (DOCX + PDF) once allowed | `evidence.py`, `certificate.py`, `notice.py` |
| **Record** | The **consolidated record**: the 24 fields of the PS section C, with the PS names and order, as they are exported, including **Action Recommended** | `output.py` |

**The complaint** goes back to the complaint; **Open the website profile** opens 4.6b.

**Keys** (press **?** to see them): **G** then a letter opens a tab · **1-7** picks a decision · **Ctrl + Enter** saves. No single key works while you type in a box.

Right/bottom part: **the decision panel**, the **Act panel** and the **history**.
- **Supporting evidence**: attach PNG, JPEG or PDF files (up to 20 of 20 MB) to a decision; each is shown with its SHA-256 and can be removed before saving.
- **Flag checks** can carry a remark.
- **Act panel**: before approval it says in words what is still missing; after a second person approved, it offers the **notice steps** (4.9). Seal evidence and Watch work at any time.
- Officer 1 (Analyst or Reviewer) picks one PS (l) action: *Accept / Reject / Modify the AI classification*, *Select another category*, *Requires further examination*, *Mark as benign / false positive*, *Add a remark only*. Accepting or changing needs Website Type (21 PS classes) and Fraud Type (owner's PLACEHOLDER list).
- Officer 2 must be a **different Reviewer**: approves or returns it. This is enforced in the API **and** by a database trigger, so it cannot be bypassed.
- History lists every decision, by whom, when, with remarks.

**AI suggestion box** (F20): the local model proposes the top 3 Website Types and a Fraud Type, each with confidence and the signals it used (12 PS (k) signals). If it is not sure it says **"Suspicious website – category undetermined"**. It only suggests; the officer decides.

**AI investigator box** (F28): on request, the model looks through what THADAM already stored about this site and related sites, in at most 12 read-only steps, and writes notes. Every step is shown. Its notes change nothing.

### 4.6a Websites (`/websites`) – Analyst, Reviewer, Auditor
One row per website (registrable domain) that complaints named: risk (meter, level word, %, how much was checked), number of addresses, complaints, type (marked **AI**), payment risk, status, blacklist, last visit (or "waiting"), review progress. Filters: level (including *Not scored yet*), status, blacklist, last visit outcome, review, watching, find; order by risk / complaints / newest / name; all in the address. **Saved views** keep a named filter in this browser only. A site that could not be checked enough says *Not scored yet*, never Low.

### 4.6b Website profile (`/websites/<number>`)
Everything about one website in one place; **no decision is taken here** (decisions stay on the case view, per complaint).
- Header: status, watching, linked scam (opens it), the **address picker** (which of the site's addresses the per-address tabs show), risk meter and the last visit.
- Four parts: **Overview**, **Checks** (Reasons, Visits, Who registered it, Blacklists, Payments, Linked websites), **Complaints** and **History**. What they hold: **Overview** (red flags heaviest first in the rules' own words, status, strong links, latest screenshot with its SHA-256, the AI type suggestion marked as AI, the officers' decisions, the watch box) · **Reasons** (all 37 PS (i) checks) · **Visits** · **Who registered it** (with the AI investigator) · **Blacklists** · **Payments** · **Linked websites** (table or picture: solid line = strong link, dashed = weak; weak links hidden until asked; a weak link proves nothing alone) · **Complaints** (each opens the complaint and its case) · **History** (visits, scores, lookups, blacklist checks, decisions, approvals, changes, bundles, draft notices).
- On the case view's Domain tab, a look-alike is shown **side by side** with the genuine name, the differing letters bold and underlined.

### 4.6c Scam details (`/identifiers`, `/identifiers/<number>`)
Every phone number, UPI ID, account, e-mail and web address THADAM found, stored once however often it appears. Find, order, a **Filter** button that opens a card with one check box for each kind (with counts, several can be ticked), and "only those in more than one complaint". One identifier's page lists every complaint that named it: where (text or which form field), how it was found (text rules / form field / text model / officer), whose it is, the officer's mark, and when; a web address links to its website profile.

### 4.7 Linked scams (`/campaigns`)
*(called "campaigns" in the code and in the exported files)*

"Websites that share something strong, such as the same payment ID, grouped together."
- **Strong links** put websites in one campaign: for example the same UPI ID or bank account named as where the money went, or the same scam contact. **Weak links** (same server, same registrar, a shared CDN IP that thousands of sites use, an ID with no confirmed role) are shown but **never** join campaigns. The list of link types and their strength is in `cfg.edge_type`.
- Open a campaign: its websites, complaints, and **why each link exists** with its evidence.
- An officer can **split** or **merge** campaigns, always with a reason (audited).
- **Re-emergence leads** (F24): when a site in an already-actioned campaign shows up again under a new domain, it is listed as a lead with the reasons and time gap. A lead is not proof.
- Today: 2 campaigns.

### 4.8 Watchlist (`/monitoring`)
Watched websites are visited and looked up again on a schedule (every 30 s the timer checks what is due). A change between two checks raises an **alert** with a level. The 11 PS (p) change types: IP, DNS, hosting, registrar, SSL certificate, website content, payment gateway, payment identifier (e.g. the UPI ID on the page), new related domain, blacklist status, availability (site up/down). "Unknown" is never counted as a change.
- Two tabs: **Changes** (new / seen / all, kept in the address) and **Watched websites**. Each website opens its profile in THADAM.
- **Mark as seen** (once, by name, with a note if useful), download the history as CSV/XLSX.
- Being on the watchlist does not raise a website's risk score (C65).
- Start watching from a case (Domain tab → Watch box).

### 4.9 Notices (`/notices`)
Every draft Section 79(3)(b) notice, newest first, with its state (preparing, awaiting approval, failed, or the approver's decision) and a link back to the case. A notice is **written on the case view** and **never sent** from THADAM.

How a notice becomes possible (all checked in the database):
1. Officer 1 decides the record (e.g. accepts the category).
2. A second Reviewer approves that decision.
3. The notice is drafted (officer fills rank, office, legal provisions – typed by the officer because the official legal mapping table is not supplied yet).
4. A **third person** approves the notice itself; the approver must not be one who reviewed its records.
5. The `doc-worker` writes the DOCX, converts it to PDF with LibreOffice, both with **DRAFT** watermark and the evidence hashes. Today: 1 notice exists.

### 4.10 Evidence (`/evidence`) and Check a file (`/verify`)
**Evidence** lists every sealed bundle, newest first, with its case, who sealed it and the draft notice it was sealed for. From there: check the seal, download the ZIP, or the DRAFT s.63 certificate (frontend Stage 6, DECISIONS C58).

**Check a file**: Choose an evidence bundle ZIP made by THADAM. Every file is hashed again and compared with the sealed list and the audit log. If one byte was changed, a file added or removed, it **names the file**. This is the tamper check for court use. (A standalone checker, `app/bundlecheck.py`, does the same without the app.)

### 4.10a Reports (`/reports`) – every role, each sees only its own downloads
- **Website records** (PS section C, 24 fields, CSV or Excel): choose which records, the risk level, a file number, or a website / complaint number. THADAM counts them first. One file holds at most **2,000** records: a longer list must be narrowed, and an empty one offers no download. A list that is still over 2,000 with every filter set cannot be downloaded whole.
- **Changes on watched websites** (new or all, CSV or Excel); the **activity log** as CSV (Auditor, Admin).
- Links to the files of one website or complaint: its record, payment risk, evidence ZIP and DRAFT certificate, draft notice.
- **Complaint reports**: PDFs made with *Generate report* on a row of the complaints list (`/complaints`; F30, F30b, C68, C69). Options: language, complaint text (Analyst, Reviewer; recorded), pictures, suspect links in full. An Auditor sees an officer's report in the list but cannot open it.
- **Reports for whole lists**: made with *Generate all reports (N)* at the top of `/complaints`. N is every complaint the filters hold, on all pages (at most 100). Each gets its own PDF; the ZIP holds them and `INDEX.csv` (complaint, report number, SHA-256, time, language, any failure reason). Complaint text is off unless switched on; every text opened is recorded. *Cancel* keeps the finished reports.

Each download is written to the activity log. THADAM sends nothing to anybody.

### 4.11 Settings: Rules (`/rules`) – Admin writes, Reviewer turns on
The rule configuration: the 44 red-flag rules, their weights, the level thresholds, the hard rules. All values are PLACEHOLDER starting values for the Wing to change.
- A change is a **new draft**. **What-if / back-test**: before turning it on, see how every stored case's level and rank would change.
- A **Reviewer who did not write it** turns it on. Activation is **refused with the reason** if the draft makes an action impossible (e.g. Block could never be recommended).
- Every config has a hash; every stored score names the config it used, so any old score can be recomputed exactly.

### 4.11a Settings: Reference lists (`/reference`) – Reviewer, Auditor, Admin
The lists THADAM works from, read only: the 21 website types (PS words and order), fraud types (PLACEHOLDER, owner's list), payment modes (PS), link types (strong links group websites, weak never), status order, visit outcomes, monitoring change types and their levels (levels PLACEHOLDER), brands with their genuine sites and the allow list (SYNTHETIC lab entries marked). Nothing is edited here: a list changes only when the Wing gives its official version.

### 4.12 Activity log (`/audit`) – Auditor, Admin
Every action, newest first, with filters and CSV export. Each entry is linked to the previous one by a hash (a chain), so a changed or removed entry is found by **Check the chain**. Nothing can be changed or deleted, not even by the database owner role without breaking the chain.

### 4.13 Users (`/users`) – Admin
Create accounts (role, name), deactivate (no delete), unlock after lockout, reset the authenticator.

### 4.14 Settings: Blacklists (`/blacklists`) – Admin
Lists of known bad websites that complaints are compared with. Load a list file the Wing is allowed to use, then switch it on. Only the SYNTHETIC lab list exists; internet feeds are not built until their terms of use are confirmed. Five result states (PS (f)): Confirmed Blacklisted / Reported / Suspected / Not Found / Unknown. A stale or unreachable list gives **Unknown**, never "Not Found", and "Not Found" never means "safe". A match is a lead for the officer, not a final finding.

---

## 5. What runs behind the screens

Docker containers (see `docker compose ps`):

| Container | Job |
|---|---|
| `api` | The web server: serves the screens and the `/api/v1/...` endpoints, checks roles. Only this one has a port, and only on 127.0.0.1:8080 |
| `db` | PostgreSQL: all data, plus triggers that enforce maker-checker and insert-only tables |
| `redis` | Job queue between api, timers and workers |
| `worker` | Background jobs: ingest, extraction, correlation, domain lookups, blacklist, scoring, campaigns, monitoring |
| `llm-worker` | Only the AI jobs, **one at a time**, so the slow model never holds up the rest. Talks to Ollama on the host |
| `doc-worker` | Documents: notice DOCX/PDF (LibreOffice), OCR of pictures (Tesseract), QR decoding (zxing) |
| `beat` | The timer: every few seconds asks "is there a visit / lookup / score / monitor check due?" |
| `capture` | A locked-down Chromium (Playwright) that visits one website per job. **No internet route, no database, no secrets.** It refuses anything but GET, downloads nothing |
| `capture-bus` | A separate tiny Redis used only to pass jobs to `capture` and results back |
| `egress-proxy` | The only way out for `capture`. Refuses private/loopback/cloud-metadata addresses, re-checks every redirect (SSRF guard), caps size and time. Offline mode refuses everything |
| `lab-web`, `lab-infra` | The SYNTHETIC scam lab: 10 fake scam sites + 10 failure cases, its own DNS, RDAP, WHOIS and certificate authority, on `.test` names |
| `migrate` | Runs once at start: brings the database schema up to date, then exits |

Timers (beat): capture every 5 s, domain lookups 10 s, scoring 10 s, monitoring 30 s, campaigns 60 s, stuck-job reaper 60 s.

**The local AI model** (`thadam-roles`, a Qwen3.5 4B fine-tuned by a teammate, in Ollama on the host) does only three things: label the role of each identifier, suggest Website/Fraud Type, and the investigator notes. Before any model call the complainant's identifiers are removed, hidden page text is stripped, and the text is wrapped in random markers (prompt-injection defence). The model **never** computes the score or the final label.

---

## 6. Follow one complaint from start to finish

(An illustrative SYNTHETIC example: the names and numbers are made up to show the order of steps.)

1. Officer uploads `SYNTHETIC_ncrp_2026-12-21.xlsx`. Row `SYNTHETIC-1001`: "I paid ₹25,000 to UPI `fastloan@okaxis` after visiting `sbi-kyc-update.test` …, my number is 98…".
2. **Ingest**: the complainant's name and number are hashed; their own number is removed from the story; the story is encrypted.
3. **Extract**: finds the domain `sbi-kyc-update.test`, the UPI ID `fastloan@okaxis`, the phone.
4. **AI roles**: domain = *Scam website*, UPI = *Money was sent here*.
5. **Correlate**: domain is new; it **looks like** the SYNTHETIC brand `sbi` (skeleton match) → look-alike flag. A record "this website in this complaint" waits for a decision.
6. **Visit**: capture opens it through the proxy: screenshot, page text, a form asking for card number → content flags; a QR code on the page → `doc-worker` decodes UPI fields.
7. **Domain lookups**: registered 5 days ago (lab RDAP) → "recently registered" flag; hosting country, name servers …
8. **Blacklist**: listed on the lab feed → Confirmed blacklisted → hard rule H1: level at least **High**.
9. **Score**: e.g. 9 flags TRUE, 20 FALSE, 15 UNKNOWN → percentage from the weights of TRUE vs checked rules, coverage = how many could be checked, level **High**.
10. **AI suggestion**: "Fake bank / KYC update site" (confidence) + fraud type.
11. **Linked scam**: another complaint paid the same UPI ID on a different domain → both websites in one linked scam, link "same UPI ID", with evidence.
12. **Officer 1** (demo.reviewer1) opens the complaint, reads the website check, confirms flags, **accepts** the AI category.
13. **Officer 2** (demo.reviewer2) **approves** it on Approvals.
14. **Record** tab: Action Recommended = **Block** ("High risk and on a blacklist").
15. Evidence tab: **seal the bundle** → download ZIP + s.63 certificate draft; draft the **notice** → a third person approves → DOCX/PDF.
16. Start **watching** the site: if the UPI ID on the page changes next week, a High change appears on the Watchlist.

---

## 7. How the score works (no AI involved)

- 44 rules (from the PS lists: payment, website, domain, content, blacklist …). Each rule answers **TRUE** (red flag found), **FALSE** (checked, not found), or **UNKNOWN** (could not check: offline, page blocked, no data). Rules that cannot apply are *not applicable*.
- **Percentage** = weight of TRUE rules ÷ weight of all rules that could be checked (TRUE + FALSE). UNKNOWN does **not** pull the percentage down or up; it lowers the **coverage**.
- **Coverage** = how much of the applicable rule weight could be checked. Too little coverage → "Not enough data", never 0%.
- **Level** (PLACEHOLDER thresholds): Low 0–24%, Medium 25–49%, High 50–74%, Critical 75%+.
- **Hard rules**: a confirmed blacklist listing (H1) or an unauthorised payment gateway (H2) makes the level at least High.
- Every score keeps its input snapshot file + config hash + scorer version, so it can be recomputed exactly later.

**Action Recommended** (in the Record tab and export) comes from fixed rules, first match wins:

| Order | Condition | Action |
|---|---|---|
| 1 | Officer rejected / benign, or allow-listed, or already actioned | Other |
| 2 | Visit hit a wall (login, CAPTCHA, geo-block…), coverage too low, or AI could not name a type and no officer decided | Verify |
| 3 | High/Critical **and** blacklisted or unauthorised gateway | Block |
| 4 | High/Critical, decided by an officer, and an address for a notice is known | Notice |
| 5 | High/Critical otherwise, or Medium | Verify |
| 6 | Low | Monitor |

THADAM only *recommends*: it never blocks or sends anything.

---

## 8. The honesty and safety rules you will see everywhere

- **Unknown is not "safe" or "not found".** Offline, blocked or failed lookups show *Unknown* with the reason.
- **PLACEHOLDER** marks anything the official PS did not define (NCRP columns, fraud types, weights, notice text, legal mapping, certificate wording). Real values must come from the Wing.
- **SYNTHETIC** marks made-up data. Only synthetic data until disk encryption, retention period and role review are done.
- **Human decides.** AI output is always a suggestion; a notice needs two human decisions plus a third person's approval.
- **Everything is audited** in a hash chain; evidence files are stored once by their SHA-256 and never changed.
- **Local only.** Internet use is off, lab only or on (System health), with a separate switch per kind of lookup in `.env`; the demo can run fully offline or in Lab mode.

---

## 9. What is in the app right now (23 Dec, MEASURED on the owner's laptop)

Lab mode: 5 files, 20,079 complaints, 46,324 website records, 332 scam details. Offline and Online: 1 file, 4 complaints, 6 website records, 16 scam details. Model: `thadam-roles`.

## 10. Not done or partial (so you are not surprised in the demo)

- F05: restarting a failed batch and editing saved column layouts are not built.
- F07: comparison with qwen3.5:4b base and GPU timings not done.
- F10: online RDAP/WHOIS not built (needs IANA bootstrap files approved); online mode generally off.
- F16: no internet blacklist feeds (terms not confirmed).
- F17: RBI gateway list and I4C watch list not supplied → real gateways stay "Requires Verification".
- F22: favicon matching not built.
- F28: investigator run with the real model on 3 SYNTHETIC websites only (22 Dec, `docs/results/F28_*`): it finished, but some notes had small mistakes. Check every note against the steps shown.
- Notice templates, legal mapping table, s.63 certificate wording, official NCRP layout: waiting for the owner / Wing.
- Phase 3 hardening item B8: the api container still has an outbound network route.
- Frontend (22 Dec): officer marks on a complaint's identifiers are stored and shown, but later steps do not follow them yet; the AI reading's quality is not measured; not tried with a screen reader, on a real phone or in Firefox; no dark mode.

## 11. Words used in the app

| Word | Meaning |
|---|---|
| Batch | One uploaded file |
| Complaint / revision | One NCRP row; a later file can update it (new revision) |
| Scam detail (indicator, identifier) | One detail (website, phone, UPI ID, account …), stored once however often it appears |
| Sighting | One place an indicator appears in a complaint |
| Record | One website in one complaint: the unit an officer decides |
| Capture | One visit to a website |
| Flag / rule | One red-flag check, TRUE / FALSE / UNKNOWN |
| Coverage | How much could actually be checked |
| Maker / checker | The officer who decides / the different Reviewer who approves |
| Bundle | Sealed ZIP of evidence with hashes |
| Linked scam (campaign) | Websites joined by strong links |
