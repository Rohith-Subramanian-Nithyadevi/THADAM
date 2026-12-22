# Frontend upgrade, Stage 3: foundation (report)

21 Dec 2026. Design: `STAGE2_DESIGN.md` (approved, DECISIONS C55). Not committed.

## 1 Feature and status

Foundation for the new screens: tokens, own router and route table, TanStack Query data layer, shared components,
new shell with the grouped menu. **DONE** for the agreed Stage 3 scope. No backend change. No new screen yet: every
current screen is mounted unchanged at its old address.

## 2 What now works

- **Design tokens** `frontend/src/styles/tokens.css`. Layer 1 holds the C48/C50 values, unchanged. Layer 2 holds the role tokens new components use: status families, risk levels, AI vs officer, shape, type, density. The old global CSS moved to `styles/legacy.css`, with its two `:root` blocks taken out and nothing else changed.
- **Medium risk has its own orange**. Before, it used the LAB MODE amber (C55 d). This changes `.lv-medium` in the old screens too.
- **Own router** `src/app/router.ts`: `useLocation`, `navigate`, `setSearch` (changes the query string in place), and `Link`, a real `<a>`. Ctrl/middle click and open-in-new-tab still work.
- **Route table** `src/app/routes.ts`: one list of path, roles and menu place. The menu, the router and the screen check all read it. A test pins it to the pre-upgrade role check, so no role gained a screen.
- **Grouped menu** in the order of the day: Intake · Investigate · Review · Act · Administration. Groups with nothing for the role are hidden. A case keeps "Triage queue" marked.
- **Keyboard**: a skip link is the first Tab stop. After a menu choice, focus moves to the work area.
- **Data layer** `src/api/query.ts`:
  - `ApiError` with the kinds `signed_out | unreachable | refused(code) | not_found`. A wrong answer shape stays refused by the existing checks in `api.ts`/`cases.ts`.
  - `unwrap()` turns the existing `Call<T>` into data or an `ApiError`.
  - One `QueryClient` per app. It never retries, never refetches on focus or reconnect, and ends the session once on a 401.
  - The query cache is cleared at sign-out, so nothing one officer saw stays in memory for the next.
- **Shared components** in `src/ui`, each in a CSS Module:

  | Component | What it does |
  |---|---|
  | `Button` | primary, secondary, tonal, text; busy state |
  | `Badge` | one shape per status family |
  | `RiskMeter` | 4 segments + word + %; "Not scored yet" and "Not enough data" never drawn as Low |
  | `AiBlock`, `AiValue`, `DecidedBy` | AI = dashed grey + "Suggestion: check before use"; officer = navy edge + name |
  | `Fact`, `FactList` | Unknown with its reason; "None" is a different word |
  | `Hash` | short form, full value kept, Copy |
  | `EvidenceCard` | download only through the audited `/api/v1/blobs/{sha}` |
  | `Message` | |
  | `LoadingState`, `EmptyState`, `ErrorState`, `QueryView` | a failure is never shown as empty |
  | `DataTable` | caption, row headers, `aria-sort`, page selection for actions that decide nothing |
  | `Pager` | |
  | `Icon` | 15 functional glyphs |

- **New sentences**, English and Tamil: 37 per language (`nav.skip`, `nav.group.*`, `ui.*`).

## 3 How to try it

- Start the app: `.\scripts\start.ps1 -Lab`. Open http://127.0.0.1:8080 and sign in with a SYNTHETIC demo account.
- Walk the menu for each role and open a case: "Triage queue" stays marked.
- Press Tab once on any screen to see the skip link.
- Switch to தமிழ், and narrow the window to phone width.
- UI tests, inside Node 22 as D15 requires: `.\scripts\test.ps1` (first stage), or by hand:
  ```
  docker run --rm -v E:/THADAM/frontend:/fe -v thadam_fe_nm:/fe/node_modules -w /fe node:22.24.0-bookworm-slim sh -c "npm ci --ignore-scripts && npm run typecheck && npx vitest run"
  ```

## 4 Test results (MEASURED, 21 Dec)

- Typecheck: clean.
- UI tests: **20 files, 175 tests passed**. Before: 18 files, 138 tests. New: `router.test.tsx` 13, `ui.test.tsx` 24.
- Existing tests changed (2 lines, both caused by the approved design):
  - `auth.test.tsx`: the Analyst menu order is now Intake, Campaigns, Triage queue, … (the groups).
  - `i18n.test.ts`: the "Tamil is Tamil" check lets through `ui.ai.chip` and `ui.ai.prefix` ("AI", already used inside Tamil sentences) and `ui.table.range_open` (numbers only).
- Image build: `docker compose up -d --build api` re-ran the Dockerfile `frontend-test` stage (typecheck + all UI tests) and the build. The api reported healthy in lab mode.
- Package: `@tanstack/react-query` 5.108.9 (MIT) + `@tanstack/query-core` 5.108.9. `npm audit --omit=dev`: 0 vulnerabilities.
- Contrast of the new colour pairs (WCAG formula, own script):

  | Pair | Contrast |
  |---|---|
  | Medium text on Medium fill | 6.63:1 |
  | Medium text on white | 7.70:1 |
  | AI text on AI fill | 6.77:1 |
  | AI edge on AI fill (not text) | 3.16:1 |
  | Critical: white on dark red | 7.96:1 |
  | Waiting text on its fill | 6.85:1 |

- Browser check, built-in browser, SYNTHETIC Analyst, lab mode:
  - 1366×768, English: grouped menu; Health, queue and case 9 open; the queue stays marked on `/case/9`.
  - 375×812 phone: page width 375 (no sideways scroll); the menu is one row with all 7 items at 44 px; the current item is scrolled into view.
  - Tamil: group headings, skip link and menu in Tamil.

## 5 Not done / not verified

- **Found, not caused by this stage:** the Monitoring screen shows "This part could not be loaded." `GET /monitor/targets` and `GET /alerts` answer 500 with `relation "app.monitor_target" does not exist`. The dev database says it is at migration 0026, but none of the migration 0021 objects exist: `cfg.change_type`, `app.monitor_target`, `app.monitor_run`, `app.change_event`, `app.alert`. The 0022-0026 tables are there. Backend tests use throwaway databases, so they pass. 
  **Repaired 21 Dec (owner approved):** the `UPGRADE` SQL of `0021_monitoring.py` was run unchanged as `thadam_owner` in one transaction (`psql --single-transaction -v ON_ERROR_STOP=1`). No later migration touches these objects. Checked afterwards:
  - the 5 tables exist, owned by `thadam_owner`;
  - 11 change types;
  - grants as in the migration (`thadam_app` may insert but not delete alerts);
  - triggers `alert_guard`, `alert_no_truncate` and `change_event_no_update_delete` / `_no_truncate`;
  - `status_fact_guard` now allows ending a monitoring claim;
  - the Monitoring screen loads (both requests answer 200);
  - `thadam.monitor_tick` succeeds. Before the repair it had failed 92 times in the 3 hours of worker log (MEASURED).

  Why the tables were missing is not known.
- The new `src/ui` components are not on any screen yet; Stage 4 uses them first. They are checked by tests, not by eye.
- Code splitting (React.lazy) is not done. The old screens are still imported up front; it comes with the new screens.
- Screen reader check (NVDA) not done; only the accessibility tree was read.
- Dark mode: tokens are ready for it (layer 2 only); no dark theme built.
- The full backend suite was not re-run. No backend file changed.

## 6 Assumptions

- Unknown addresses still show System health and keep the address; a screen the role may not open is replaced by System health and the address is corrected (same as before).
- Group headings are in capitals in English only (Tamil has no capitals).
- The menu item "Intake" sits under the group "Intake" until Stage 4 renames it "Daily files".

## 7 Questions

1. Answered: re-create the 0021 tables (done, see section 5).
2. Still open from Stage 2, needed for Stage 4: B10 (analyst can confirm, reject or add identifiers; new insert-only table) and B11 (AI summary of a complaint).
