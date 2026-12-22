# Frontend upgrade, Stage 8: polish, QA and docs

Scope (approved design `STAGE2_DESIGN.md` §8): accessibility pass, contrast check, widths 360/768/1366/1440, Tamil pass,
performance (bundle size, first load), dark mode only if time, APP_GUIDE frontend section, analyst guide, full
`test.ps1`, regression checklist. Done in three batches:

- **8a** speed and accessibility (done 22 Dec)
- **8b** UI file compression (owner approved 22 Dec), every screen at 360/768/1366/1440 px in English and Tamil,
  keyboard walk, regression checklist (done 22 Dec)
- **8c** guides and docs, full `test.ps1`, final report (done 22 Dec)

One backend change, approved by the owner on 22 Dec: compressed UI files (batch 8b). No migration.

## Batch 8a: speed and accessibility

### 1 Feature and status

DONE for the parts below; one backend proposal waits for the owner (compression, see 7).

### 2 What now works

- **Screens load when first opened.** `App.tsx` uses `React.lazy` for all 23 screens (Sign in stays in the first file,
  because it is the first thing anyone sees). Vite writes one file per screen; files are same-origin, so the page's
  security policy (`script-src 'self'`) is unchanged.
- **A screen that cannot load says so.** New `src/app/ScreenBoundary.tsx`: if a screen's file cannot be fetched (for
  example THADAM was rebuilt while a page was open, so the old file name is gone) or the screen fails while drawing,
  the officer sees "This screen could not be shown. If THADAM was just updated, reload the page." with a **Reload page**
  button (EN/TA), never a blank page. The menu stays usable. It resets when the officer opens another screen.
- **Two unused font packages removed**: `@fontsource/noto-serif` and `@fontsource/noto-serif-tamil` (unused since C48,
  which said they stay "until the next dependency clean-up"). `npm audit --omit=dev`: 0 vulnerabilities.
- **Heading order**: the AI investigator box on the website profile's Domain tab was an `h3` straight after the page's
  `h1`; it is now an `h2` there (prop `level`), and stays `h3` inside the Case view's Domain part.
- **44 px touch targets at phone width** for the three that were short: download links (Reports "CSV" was 29 px wide,
  Audit log "Download CSV" was 24 px tall), short link-buttons (Rules "திற" in Tamil was 40 px wide), and the skip link
  (40 px tall).
- **Accessibility check script** `docs/frontend/tools/a11y_check.js`: runs in the browser on the screen as it is and
  reports text contrast under WCAG AA (4.5:1, large text 3:1) against the real background, controls with no accessible
  name, duplicate ids, heading count and skipped levels, images without alt, targets under 44 px at 600 px or less, and
  sideways scroll. It was checked on a planted fault first (grey text 2.13:1 and an empty button: both reported).
- **Test setup** `src/test/setup.ts`: loads every screen module before a test file starts, and waits up to 5 s in
  `findBy`; `vite.config.ts` has `setupFiles` and a 20 s per-test limit. Without it, the lazy screens made 5 to 8 tests
  fail at random in a full parallel run (they passed alone).

### 3 How to try it

- Open any screen, then open DevTools → Network: only that screen's file is fetched (`CasePage-….js`, `TodayPage-….js`).
- To see the failure message: open a case, rebuild the app (`docker compose up -d --build api`), then open a screen you
  have not opened yet in that tab. (It may also just load, if the file name did not change.)
- Run the check: open a screen, paste `docs/frontend/tools/a11y_check.js` into the browser console.

### 4 Test results (MEASURED, 22 Dec)

- **Bundle** (`vite build`, before → after):

  | | Before | After |
  |---|---|---|
  | JavaScript files | 1 | 39 |
  | First file (minified) | 793,963 B | 565,903 B |
  | First file (gzip) | 209,608 B | 157,959 B (-25%) |
  | Largest screen file | (in the first file) | CasePage 57,360 B (13,643 gzip) |
  | Fetched for Today (browser, Admin) | 793,963 B | 584,878 B of JavaScript (first file + Today's 6 small files) |

  The first file is now mostly React, i18next, TanStack Query and the two language files (en 83 kB, ta 183 kB as text;
  24 kB and 32 kB gzip).
- **Load time** in the browser on this laptop, Today as Admin: DOMContentLoaded 123 ms, load 126 ms (local server,
  files from cache).
- **The server does not compress**: the browser received the 565,903 B file as is (encoded size = decoded size).
- **UI tests**: 227 passed (24 files; +1 new: a screen that cannot load shows the sentence and Reload). Type check clean.
  Three full runs in a row with the new setup: 226/226 each time (before the new test).
- **Accessibility check, 1,024 px wide (the browser pane), English:**
  - Reviewer: 15 list screens, a file (3 tabs), a website profile (9 tabs), an identifier, a case (7 tabs), a complaint:
    38 screen states. Lowest text contrast **6.53:1** everywhere. No unnamed control, no duplicate id, one `h1` on each,
    no image without alt, no sideways scroll. One skipped heading level (Domain tab, fixed above).
  - Admin: Today, Reports, System health, Rules, Reference lists, Audit log, Users, Blacklists: no finding.
- **Admin screens at 360 px, English and Tamil** (16 screen states): after the fixes, no target under 44 px, no sideways
  scroll; skip link 239 × 44 px when focused.
- The page's security policy held during testing: evaluating a string as code in the page was refused
  ("'unsafe-eval' is not an allowed source of script").

### 5 Not done / not verified

- Officer screens at 360/768/1366/1440 px and in Tamil: batch 8b. (Only the Admin screens were checked at 360 px so far.)
- The check script does not judge text over images or see-through layers (counted as "skipped": 0 on every screen
  checked), and it sees only what is on screen (dialogs and closed panels were not opened).
- No screen reader (NVDA) run; only the accessibility tree and the script.
- The tabs on the website profile, case and file are toggle buttons in a named group (`aria-pressed`), not the ARIA tab
  pattern the design named. Both are accessible; changing it would rewrite many tests for no gain to the officer, so it
  stays (assumption, see 6).
- Language files still load together (both in the first file). Loading Tamil only when chosen would save 32 kB gzip
  for English users; not done, because many tests switch language directly.
- Dark mode: not started (design said "if time"; the 25 Dec abstract comes first).

### 6 Assumptions

- Toggle-button tabs are kept (see 5).
- The Sign in screen stays in the first file, so the first paint needs no second request.

### 7 Questions

1. **Compression (backend change): approved by the owner on 22 Dec, built in batch 8b.** The proposal was: The UI files are sent uncompressed. Proposal, small and additive:
   the Docker build writes a `.gz` copy next to each file in `assets/` (`gzip -k -9`, already in the build image), and
   `main.py` sends the `.gz` copy with `Content-Encoding: gzip` and `Vary: Accept-Encoding` only for `/assets/*` and
   only when the browser asks for gzip. API answers are not compressed (keeps the BREACH question away). Expected first
   file 566 kB → about 158 kB on the wire (ESTIMATED from the gzip size above). It matters only when officers use
   THADAM from another computer on the office network; on the same laptop it changes nothing visible. Make it?

## Batch 8b: compression, widths, Tamil, keyboard, regression checklist

### 1 Feature and status

DONE.

### 2 What now works

- **Compressed UI files (backend change, owner approved 22 Dec).**
  - `backend/Dockerfile` (stage `frontend-build`): after `npm run build`, `gzip -k -9 -n` writes a `.gz` copy next to
    each `.js`, `.css` and `.svg` file in `dist/assets` (fonts are compressed already). `-n`: same build, same bytes.
  - `backend/app/main.py`: new `accepts_gzip()` reads the browser's `Accept-Encoding` (`gzip;q=0` and `*;q=0` mean
    no; a named refusal beats `*`). For `/assets/*` only, when the browser takes gzip and the copy exists, the copy is
    sent with `Content-Encoding: gzip` and the original file's type. Every asset answer now carries
    `Vary: Accept-Encoding`. `index.html`, other files and **all API answers are never compressed**. Security headers
    and caching are unchanged.
- **Phone layout fixes found by the 360 px walk:**
  - Website profile, Complaints tab: "Open case" links were 36 px wide; History tab: complaint links were 21 px tall.
    Table links now get 44 px width too, and a link that is a list item's own line gets a 44 px row.
  - Complaint page in Tamil: two buttons with long labels ("இந்தப் புகாரைப் படிக்க AI யிடம் கேள்", "விடுபட்ட
    அடையாளங்காட்டியைச் சேர்") did not wrap and pushed the page to 385 px. Shared buttons now never grow past their
    box, and wrap onto two lines below 600 px.
  - One file's count tiles (rows, saved, set aside, errors) did not wrap and pushed the page to 414 px in Tamil; they
    wrap now.
  - System health: the table pushed the page past 360 px in English and Tamil; it now scrolls inside its own box
    (C48 e), like the other tables.
- **The check script measured overflow wrongly on phones**, and was fixed: a phone browser widens its layout viewport
  to fit content that is too wide, so comparing with `innerWidth` hid the overflow. It now compares with
  `clientWidth` (`docs/frontend/tools/a11y_check.js`). The batch 8a 360 px result for the Admin screens was
  re-measured with the fixed check (below).
- **Regression checklist** `docs/frontend/REGRESSION_CHECKLIST.md`: every address by role, 26 flows and 7 safety rules,
  each with the automatic test that covers it and when it was seen by eye, plus a box for the owner's sign-off.

### 3 How to try it

- DevTools → Network, reload: the main script shows about 156 kB transferred (565 kB resource).
- Phone: DevTools device toolbar at 360 px, Tamil, open a complaint (Intake → a file → Complaints → one complaint):
  the two long buttons wrap, and there is no sideways scroll.
- Keyboard: on Today press Tab from the top; on a case press `?`, then `J`.

### 4 Test results (MEASURED, 22 Dec)

- **Backend** `test_static_and_headers.py`: 34 passed (+23 new: compressed when asked, plain when refused in six ways,
  plain when no copy exists, never outside `assets/` or for the page or the API, 14 `Accept-Encoding` cases).
- **Mutation** `backend/tools/mutate_gzip.sh`: 7/7 caught (gzip whatever the browser asks, `q=0` ignored, wildcard
  beats a named refusal, no `Vary`, copies used outside `assets/`, a missing copy breaks the file, assets no longer
  cached). One more mutation (drop the explicit type on the copy) was removed as equivalent: Starlette guesses
  `text/javascript` from `x.js.gz` too.
- **Live server**: the main script is sent as 156,379 B to a browser that asks for gzip and as 565,903 B to one that
  does not; both unpack to the same SHA-256 (`a0034f13…959d50`). In the browser: encoded 156,379 B, decoded 565,903 B.
  51 `.gz` copies in the image for 39 scripts and their styles.
- **UI tests**: 227 passed (24 files); type check clean.
- **Screen walk** as Reviewer: 16 list screens, a campaign, a file (3 tabs), a website profile (9 tabs), a case
  (7 tabs), a complaint = 36 screen states per width and language:

  | Width | English | Tamil |
  |---|---|---|
  | 1440 | 36 clean, lowest contrast 6.53:1 | 36 clean |
  | 1366 | 36 clean, lowest 6.53:1 | 36 clean |
  | 768 | 36 clean, lowest 6.53:1 | 36 clean |
  | 360 | 36 clean after the fixes (targets and overflow) | 36 clean after the fixes |

  "Clean": no text under WCAG AA contrast, no unnamed control, no duplicate id, one `h1`, no skipped heading level, no
  image without alt, no sideways scroll; at 360 px also no target under 44 × 44 px. The only other reading was the
  language buttons measured during their 0.15 s colour change straight after a language switch (1.15:1 for a moment);
  measured again when still, they pass.
- **Admin** at 360 px (Today, Reports, System health, Rules, Reference lists, Audit log, Users, Blacklists), English and
  Tamil, with the fixed check: 16 screen states, no target under 44 px, no sideways scroll.
- **Keyboard** (real key presses, 1366 px, Reviewer): Tab from the top reaches the skip link, Sign out, the three text
  sizes, the two languages, search box, Search, every menu item, then the page (Read again, the counts); every stop
  showed a focus ring. Enter on the skip link moved focus to the work area (`main#work`). On a case, `?` showed the
  key list and `J` opened case 2 of 179.

### 5 Not done / not verified

- Auditor and Analyst were not walked by eye: they use the same screens as the Reviewer with fewer controls (menus and
  refusals are covered by `router.test.tsx` and `app.test.tsx`).
- Dialogs, open menus and each filter state were not all opened during the walk; only what each screen shows first and
  each tab.
- A real phone and a screen reader (NVDA) were not used.
- Firefox was not tried; the in-app browser is Chromium.
- Compression was checked on this laptop only; the gain shows on another computer on the office network.

### 6 Assumptions

- A wrapped two-line button on a phone is better than a cut label or sideways scroll.
- `Vary: Accept-Encoding` on every asset answer (also the plain ones) is right for shared caches.

### 7 Questions

None for this batch.

## Batch 8c: guides, records and the full test run

### 1 Feature and status

DONE (results in 4).

### 2 What now works

- **`docs/ANALYST_GUIDE.md` (new):** a short task-by-task guide for Analysts and Reviewers. It covers sign in, Today,
  upload, checking each complaint, the queue, deciding a case (with the exact button words and keys), approval, notice
  and evidence, monitoring, looking things up, the words on screen, and what to do when something goes wrong.
- **`docs/APP_GUIDE.md` brought up to date:**
  - New §4.0 "Finding your way": menu groups, the address keeps your place, keyboard, phone layout, the load-failure
    message, speed.
  - New sections for the five screens it lacked: one file (§4.4a), one complaint (§4.4b), Websites (§4.6a), website
    profile (§4.6b), Identifiers (§4.6c).
  - The queue's six lists and keys, the case view's position line, keys, attachments and Act panel.
  - Roles table rows for the new screens; the frontend items in "Not done".
- **`docs/DECISIONS.md` C60**, `docs/ARCHITECTURE.md` (api row: screens loaded on first use, compressed assets),
  `CLAUDE.md` status line.

### 3 How to try it

Read `docs/ANALYST_GUIDE.md` next to the running app (http://127.0.0.1:8080, signed in as `demo.analyst1`) and follow
sections 2 to 6. Every button name in it is the one on screen.

### 4 Test results (MEASURED, 22 Dec)

Full `scripts/test.ps1` on 22 Dec, after all Stage 8 changes, with no AI model loaded:

- **UI** (inside the image build, node 22.24.0): type check clean, **227 passed** (24 files).
- **Backend**: **1,900 passed**, 0 failed, 1 warning (Starlette's notice that its test client will move to `httpx2`;
  the same warning as in earlier runs), 3,255 s (54 min 15 s). Before Stage 8 the count was 1,877; the 23 new
  compression tests make the difference (1,877 + 23 = 1,900).
- **Capture isolation check**: **20 passed, 0 failed** (no direct internet, no DNS, the proxy refuses loopback,
  metadata and numeric-IP tricks, the capture bus is limited, no secret but its own password).
- Mutation checks run during Stage 8: `mutate_gzip.sh` 7/7 (batch 8b).

### 5 Not done / not verified (whole Stage 8)

- No screen reader (NVDA), no real phone, no Firefox; the in-app browser is Chromium.
- Analyst and Auditor were not walked by eye (same screens as the Reviewer with fewer controls; menus and refusals are
  covered by tests).
- Dark mode not built (design said "if time"; the 25 Dec abstract comes first).
- Both language files still load together (32 kB gzip that English users do not need).
- Saving a decision, approving and writing a notice were not done by eye on the dev data (to leave it unchanged); they
  are covered by UI tests and backend tests on a real database (Stage 6).
- The guides were checked against the button words in `locales/en.json`, not yet read by an officer.

### 6 Assumptions

- The analyst guide is for Analysts and Reviewers. Admin and Auditor tasks stay in APP_GUIDE §4.11-4.14.

### 7 Questions

1. Please go through `docs/frontend/REGRESSION_CHECKLIST.md` and tick what you agree with. That is the design's
   "signed off" condition for Stage 8.
2. Should I commit the frontend upgrade (stages 3 to 8, all uncommitted)? I would suggest one commit per stage report,
   or one commit for the whole upgrade.
