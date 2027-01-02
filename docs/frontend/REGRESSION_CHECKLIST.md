# Frontend upgrade: regression checklist (Stage 8)

Every screen and every flow that worked before the upgrade (Stage 1 audit §1: Sign in, System health, Intake, Triage
queue, Case view with 7 tabs, Campaigns, Monitoring, Notices, Verify a bundle, Rules, Audit log, Users, Blacklists),
plus the screens the upgrade added. For each line: what checks it automatically, and what was checked by eye on the lab
data. The last column is for the owner's sign-off.

"UI test" = `frontend/src/test/<file>` (Vitest, server answers set by the test). "Backend" = pytest on a real database.
"Browser 22 Dec" = walked in the in-app browser on the SYNTHETIC lab data with `docs/frontend/tools/a11y_check.js`
(contrast, names, headings, touch size, sideways scroll) at 360, 768, 1366 and 1440 px, English and Tamil.

**Changed by the redesign (C66, C67, 23 Dec):** menu names, `/queue` removed, `/complaints` and `/approvals` added. The
screens below were swept again on 23 Dec with the same script.

## 1 Addresses (every route, by role)

The route table `frontend/src/app/routes.ts` is the single source for the menu and for who may open what;
`router.test.tsx` checks the menu of every role and that a screen a role may not open shows the Dashboard with the address
corrected. The server refuses the data in any case.

| Address | Screen | Roles | Browser 22 Dec | Owner |
|---|---|---|---|---|
| `/` | Dashboard, by role | all | R, Admin | [ ] |
| `/search?q=` | Search | A, R, U | R | [ ] |
| `/intake` | Upload a file, match the columns | A, R | R | [ ] |
| `/intake/{id}` | One file: Progress, Complaints, Rows and corrections | A, R | R (3 tabs) | [ ] |
| `/complaints/{revision}` | One complaint, four steps | A, R, U | R | [ ] |
| `/websites` | Websites | A, R, U | R | [ ] |
| `/websites/{id}` | Website profile: Overview, Checks (6), Complaints, History | A, R, U | R (9 tabs) | [ ] |
| `/identifiers`, `/identifiers/{id}` | Scam details | A, R, U | R | [ ] |
| `/campaigns` (`?id=`) | Linked scams, link picture | A, R, U | R | [ ] |
| `/complaints`, `?file=<id>`, `?file=all` | Excel files as a table, table of one file or of all | A, R, U | A (2 Jan) | [ ] |
| `/approvals` | Approvals: decisions, notices, rule changes | R | R (23 Dec) | [ ] |
| `/case/{id}` | Full website check, 7 tabs | A, R, U | R (7 tabs) | [ ] |
| `/monitoring` (`?tab=watched`) | Watchlist | A, R, U | R (2 tabs) | [ ] |
| `/notices` | Notices | A, R, U | R | [ ] |
| `/evidence` | Evidence bundles | A, R, U | R | [ ] |
| `/verify` | Check an evidence file | A, R, U | R | [ ] |
| `/reports` | Reports | all | R, Admin | [ ] |
| `/health` | System health (was `/`) | all | R, Admin | [ ] |
| `/rules` | Rules | R, U, Admin | Admin | [ ] |
| `/reference` | Reference lists | R, U, Admin | R, Admin | [ ] |
| `/audit` | Activity log | U, Admin | Admin | [ ] |
| `/users` | Users | Admin | Admin | [ ] |
| `/blacklists` | Blacklists | Admin | Admin | [ ] |
| any other address | Dashboard | all | (UI test) | [ ] |

A = Analyst, R = Reviewer, U = Auditor. The Analyst and Auditor menus are covered by `router.test.tsx` and
`app.test.tsx`; their screens are the same components as the Reviewer's with fewer controls.

## 2 Flows that must keep working

| Flow | Automatic check | By eye | Owner |
|---|---|---|---|
| Sign in: password, then 6-digit code; code setup without QR; wrong code; code step times out | `auth.test.tsx`; backend `test_auth*` | 22 Dec (helper sign-in, TOTP replay refused within the same 30 s) | [ ] |
| Session ends: back to Sign in with "Your session has ended"; nothing from the last officer stays on screen | `app.test.tsx`, `ui.test.tsx` | Stage 7 | [ ] |
| Sign out | `app.test.tsx` | Stage 7 | [ ] |
| English / Tamil switch, kept after reload | `i18n.test.ts`, `app.test.tsx` | 22 Dec, every screen | [ ] |
| Text size A / A+ / A++, kept after reload | `app.test.tsx` | Stage 3 | [ ] |
| Upload a daily file; column layout; progress; set-aside rows | `intake.test.tsx`, `complaint.test.tsx`; backend `test_intake*` | Stage 4 | [ ] |
| Complaint: facts, identifiers, officer marks, narrative only on request (audited) | `complaint.test.tsx`; backend `test_complaint_api.py` | Stage 4 | [ ] |
| Complaints: lists, filters in the address, Previous / Next, Back returns to the same list | `complaints.test.tsx`, `complaint.test.tsx` | 23 Dec | [ ] |
| Reports: filtered records download, refused for 0 or more than 2,000 records | `today.test.tsx` | 23 Dec | [ ] |
| Case view: score and reasons, "could not check" apart from "not found", flag confirm/reject with remark | `cases.test.tsx`, `review.test.tsx` | Stage 6 | [ ] |
| Decision, then approval by a **different** Reviewer; same person refused, in words | `review.test.tsx`; backend `test_review*` (DB trigger) | Stage 6 (tests only, dev data left unchanged) | [ ] |
| Notice: two decisions, third person's approval; DOCX/PDF | `review.test.tsx`; backend `test_notice.py` | Stage 6 (tests only) | [ ] |
| Evidence bundle: sealed, verify, DRAFT certificate | `verify.test.tsx`; backend `test_evidence.py`, `test_certificate.py` | Stage 6 | [ ] |
| Website visit request, visit outcome words, Unknown never "safe" | `cases.test.tsx`, `websites.test.tsx`; backend `test_capture*` | Stage 5 | [ ] |
| Website profile tabs, look-alikes side by side, link picture | `profile.test.tsx`, `websites.test.tsx`, `campaign.test.tsx` | Stage 5, 22 Dec | [ ] |
| Payment risk, risk profile, AI suggestion marked as AI | `payment.test.tsx`, `suggestion.test.tsx`, `output.test.tsx` | Stage 5 | [ ] |
| AI investigator: notes are advice, trace kept | `investigator.test.tsx`; backend `test_investigator.py` | Stage 5 | [ ] |
| Monitoring: watch, alerts, acknowledge once, export | `monitoring.test.tsx`; backend `test_monitor.py` | Stage 7 | [ ] |
| Dashboard counts open the same lists with the same numbers | `today.test.tsx`; backend `test_dashboard.py` | Stage 7 | [ ] |
| Search: grouped hits, "See all", text taken as written | `today.test.tsx`; backend `test_dashboard.py` | Stage 7 | [ ] |
| Reports: every export by role, each audited | `today.test.tsx`; backend `test_output*`, `test_audit_api.py` | Stage 7 | [ ] |
| Rules: Admin drafts, a Reviewer turns on, back-test refusal | `rules.test.tsx`; backend `test_whatif.py`, `test_score*` | Stage 7 (Admin view) | [ ] |
| Users: create, roles, lock/unlock (Admin) | `users.test.tsx`; backend `test_users*` | 22 Dec (Admin view) | [ ] |
| Blacklists: list copies, refresh (Admin) | `blacklist.test.tsx`; backend `test_intel*` | 22 Dec (Admin view) | [ ] |
| Audit log: filters, chain check, CSV | `audit.test.tsx`; backend `test_audit_api.py` | 22 Dec (Admin view) | [ ] |
| Lab / Offline / Online switch (System health); lab data only in Lab mode | `network.test.tsx`; backend `test_netmode.py`, `test_labdata.py`, mutation `tools/mutate_labdata.sh` | 23 Dec: all three modes over the api | [ ] |
| A screen that cannot load: sentence + Reload, never blank (new in Stage 8) | `ui.test.tsx` | not forced in the browser | [ ] |
| UI files compressed for browsers that ask; same bytes after unpacking (new in Stage 8) | backend `test_static_and_headers.py`, mutation `tools/mutate_gzip.sh` | 22 Dec: 156,379 B on the wire for the 565,903 B file, same SHA-256 | [ ] |

## 3 Safety rules (unchanged by the upgrade)

| Rule | Where it is checked | Owner |
|---|---|---|
| Website addresses shown as text, never as links to the site | `websites.test.tsx`, `cases.test.tsx` | [ ] |
| No route or button posts anything to a suspect site | design §7.4; no such API route exists | [ ] |
| AI output always marked as a suggestion; no decision from AI | `ui.test.tsx` (AiBlock), `suggestion.test.tsx` | [ ] |
| Notice and Block only after a human decision and a different person's approval | backend DB trigger tests; `review.test.tsx` | [ ] |
| Admin sees no case data (C19) | `today.test.tsx`, `router.test.tsx`; backend `test_dashboard.py` | [ ] |
| Page security policy: only THADAM's own files, no inline or evaluated script | backend `test_static_and_headers.py`; 22 Dec the browser refused `eval` | [ ] |
| Red, amber and green only for risk and status, always with words | `ui.test.tsx` (Badge, RiskMeter) | [ ] |
