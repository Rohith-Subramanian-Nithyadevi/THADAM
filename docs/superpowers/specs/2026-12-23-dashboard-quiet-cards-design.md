# Dashboard: "Quiet cards" look (option A) — short design

Date: 23 Dec 2026. Owner picked option A from `docs/frontend/redesign/dashboard-options.html`.

## Why
The owner liked the colours but felt the Dashboard's parts "look very much AI". They asked for parts that look fresh and professional, not fancy, taken from React Bits, 21st.dev and Aceternity UI. The change covers the Dashboard page only, not the rest of THADAM.

## Approaches considered
1. Copy the components' code in. This adds Tailwind and Motion to the app for one page, needs a licence check per component, and is new technology (CLAUDE.md "stop and ask"; D14 deferred Tailwind/shadcn). Rejected.
2. **Use the sites as a catalogue and rebuild the chosen patterns in THADAM's own CSS. Picked by the owner.** It adds no new library, has no licence risk, keeps working offline, keeps the colours and Tamil support, and matches the other screens.
3. Same as 2, plus Motion for small animations. Rejected: that is the "fancy" look the owner doesn't want, and it still adds a library.

## Goals
- The four Dashboards (Analyst, Reviewer, Auditor, Admin) get the option A look:
  - **"Start here" block:** a white card with a 1px line, 12 px corners and a 4 px stripe on the left. The stripe is amber, or red when the news is bad (broken activity log, a required part not working). The small heading is in capitals. The title is 24 px. The facts sit on one line, separated by dots. The ack number is in a monospace font. The amber main button keeps its words.
  - **Four numbers:** four white cards. Each card shows its label, then the number (32 px, semibold), then a small "Open list →" line when the number opens a list. A zero is shown in grey. The border gets darker on hover. On a phone the cards are two per row.
  - **Lists** (next complaints, approvals waiting, sealed evidence files): a card with a header row (title, plus the "All …" link on the right) and a table with column headings.
    - Analyst columns: Complaint (type, with district below), Website, Lost (right-aligned), Filed, Risk.
    - Reviewer columns: Website (who decided and when, below), Type, Risk.
    - Auditor columns: Website, Sealed.
    - The whole row is clickable through the first cell's link, and the row is shaded on hover. On a phone each row becomes a stacked block.
  - **Side panels:** cards with a header row (title, plus one status label on the right, such as "Done" or "2 changes") and a body.
    - Newest file: the file name, a thin bar showing complaints accepted out of rows, and the counts.
    - Watchlist, Growing linked scams, Things to look at, Internet mode and Lists use the same card.
  - **Page header:** "Read at …" stays as muted text, Refresh becomes a quiet text button, and Upload a file stays an outlined button.

## Non-goals
- No change to what the Dashboard says or where its links go. Words change only where a heading or label is added or moved, in both English and Tamil.
- No change to the API, the database, other screens or the menu.
- No "since yesterday" changes on the numbers, because the server doesn't send yesterday's numbers.

## Anti-goals
- No gradients, glow, spotlight effects, animation, emoji or count-up numbers.
- No new npm package.
- No colour used alone for meaning: every colour comes with a word.

## Constraints
- Use the colour tokens in `styles/tokens.css`.
- Text contrast at least 4.5:1.
- Touch targets 44 px on phones; no sideways scrolling at 360 px.
- Tamil line heights follow C49.
- Must look right at 1366×768.
- Screen-reader text of the number links stays "number label", for example "2 Rows to correct…". The label is placed above the number by CSS only.
- Frontend builds and tests run only inside node 22 (Docker, D15).

## Builder's calls
- **Files:** `pages/DashboardPage.tsx` and `pages/Dashboard.module.css`. No new shared `ui/` part unless one is plainly reusable.
- **Tests:** `test/today.test.tsx` is updated where it checks the old list or text shapes. Its checks on words and link addresses stay.
- **Checking:** UI tests in Docker, then a look in the browser on the running app at 1366 and 375 px, in English and Tamil, for each role the demo accounts allow.
