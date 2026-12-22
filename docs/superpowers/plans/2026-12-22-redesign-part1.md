# Redesign part 1: look, menu, words, four dashboards. Implementation plan

> Executed in this session (the owner approved the design on 22 Dec and asked for the UI). The owner runs git by hand: no commit steps.

**Goal:** an officer who signs in sees a clear menu and a dashboard that says what to do next, in the new look.
**Spec:** `docs/superpowers/specs/2026-12-22-complaint-first-redesign-design.md` (sections 4, 5, 8, 9, 10.3, 10.4).
**Stack:** FastAPI + psycopg, React 19 + react-query, plain CSS with tokens. Nothing new is installed.

## Global constraints
- Same role access as today; the Admin's answer holds no case data. Unknown is never shown as safe. PS names are not reworded.
- English and Tamil written together. Contrast 4.5:1. 44 px targets on touch. No sideways scroll at 360 px.
- No menu item without a working screen. Until part 2 builds the one Complaints list, the menu has "Complaints" (files, officers) and "To decide" (the present queue). "Approvals" comes in part 3.

## Review focus
- Nothing waiting: the dashboard says so, no empty box. - A complaint with no amount: "Loss not given", never 0.
- A Reviewer's own decision is not offered to them. - Lab data stays hidden outside Lab mode. - The answer fails: an error, never zeros.

## Tasks
- [ ] 1. `backend/app/desk.py`: `analyst(conn) -> dict` {next[8], shared}, `reviewer(conn, uid) -> dict` {approvals[8], can_approve, own_waiting, rule_drafts, growing[3]}, `auditor(conn) -> dict` {chain, week{decisions, approvals, text_opened, refused, failed_sign_ins}, most_opened, bundles[3]}, `admin(conn) -> dict` {accounts{locked, not_set_up}, lists, mode_since}; added to `GET /dashboard` as `desk`. Tests: `backend/tests/test_desk.py`.
- [ ] 2. Look: `styles/tokens.css`, `styles/legacy.css`, `styles/shell.css`, `ui/Button.module.css`; no underline on links outside sentences.
- [ ] 3. Menu: `app/routes.ts` (one list, `gap` before records), `app/Shell.tsx` (navy menu, Menu button below 900 px, one top line, mode label, Settings sub-menu). Tests: `router.test.tsx`.
- [ ] 4. Words: menu names and screen titles in `locales/en.json` and `ta.json`.
- [ ] 5. `pages/DashboardPage.tsx` + `Dashboard.module.css` replace `TodayPage`; `today.ts` types. Tests: `today.test.tsx`.
- [ ] 6. UI tests, the backend tests touched, browser check per role, English and Tamil, 1366 and 375 px.
