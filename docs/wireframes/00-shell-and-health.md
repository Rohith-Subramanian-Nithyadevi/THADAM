# Wireframe 00 — Application shell, Home and System health (revision 2, 12 Dec 2026)

Status: **WAITING FOR OWNER APPROVAL.** Nothing here is built yet.

Images (each 1366 x 768, rendered in headless Chrome from `src/build.py` with the bundled Noto fonts):

| Image | Screen | Language | Network mode shown |
|---|---|---|---|
| `00-home-en.png` | Home | English | Lab (banner on) |
| `00-home-ta.png` | Home | Tamil | Lab (banner on) |
| `00-health-en.png` | System health | English | Offline (no banner) |
| `00-health-ta.png` | System health | Tamil | Offline (no banner) |

The numbers on the Home images are **examples** and the page says so. The built screen shows only counts read from the database.

## Changes from revision 1 (owner, 12 Dec)

1. Name is **THADAM**, with "Cyber Patrol Workbench · Tamil Nadu Police, Cyber Crime Wing" beside it.
2. Plain status words: **Working / Not working / Could not check** (Tamil: இயங்குகிறது / இயங்கவில்லை / சரிபார்க்க இயலவில்லை).
3. No "Required" column. Whether a part is needed is said in its own sentence (for example the AI model row).
4. No version numbers or technical errors on the officer screen. The health API keeps them in its JSON and logs for the Admin; the screen shows a plain sentence per part.
5. Footer: "Runs on this computer only · Internet: off | lab only (synthetic sites) | on · Decision support only: an officer verifies every result."
6. Lab banner under the header whenever `NETWORK_MODE=lab`.
7. No PowerShell instruction. It now says: tell your system administrator.

## Style (owner direction, 12 Dec)

- **Header:** navy band `#1B2B4B`, white "THADAM" in Noto Serif, subtitle `#D5DCE8`. Language switch on the right: the chosen language is white with navy text.
- **Neutrals:** warm sand. Page `#FBF8F2`, menu and footer `#F4EEE3`, current item `#E9E0D0`, lines `#D8CDB8`, text `#221D16`, secondary text `#5B5145`.
- **Corners:** 2–4 px everywhere (badges 2 px, boxes and buttons 3 px). No shadows, gradients, icons or emoji.
- **One motif:** a dotted trail (2 px dotted `#8A7B66`) joining five small navy square markers. It is used only for the five-step trail on Home.
- **Type:** Noto Sans for body text (Tamil: Noto Sans Tamil); Noto Serif for page and panel titles (Tamil: Noto Serif Tamil). All four fonts are bundled from @fontsource 5.3.1 (OFL-1.1), so no internet font is used.
- **Status colours** appear only on status badges, always with the word: green Working, red Not working, grey-brown Could not check. Amber is used only for the lab banner.

## Menu

```
   Home
1  Intake                    (dossier screen 1: intake and batch health)
2  Triage queue              (screen 2; the case view, screen 3, opens from here)
3  Campaigns                 (screen 4)
4  Notices and evidence      (screen 5)
5  Monitoring                (screen 6)
── Administration ──         (screen 7, split into its parts)
   System health
   Rules and weights
   Sources
   Templates
   Users
   Audit log
```

Rule kept: a menu item appears only when its screen works. The images show the full menu for approval. **The F00 build shows only the items that work.**

## Home: the five-step trail

| Step | Count shown | Extra line | Opens | Becomes real in |
|---|---|---|---|---|
| Received | complaints imported | how many today | 1 Intake | F05 |
| Checked | websites looked up | could not be reached | 1 Intake | F09, F10 |
| Scored | risk score worked out | "not enough data" (coverage too low) | 2 Triage queue | F11 |
| Verified | checked by an officer | waiting for you | 2 Triage queue | F12 |
| Actioned | action recorded | notices approved | 4 Notices and evidence | F14, F21 |

Below the trail there are two panels:
- **Waiting for you:** cases to review, notices waiting for a second reviewer, websites that could not be checked.
- **Last import:** file name, rows read, rows rejected, finish time.

Every number is a database count made when the page opens (MEASURED). Nothing is estimated.

## System health

The screen shows:
- the title;
- what it shows;
- what to do if a part stays Not working;
- an overall box (Working / Not working, the time checked, and a **Check again** button);
- a table with the columns Part | Status | What this means;
- a one-line legend for the three words.

"Could not check" means the check itself could not run. The legend tells the officer to treat it as Not working.

States:
- **Loading:** the button reads "Checking…" and is disabled.
- **Server not answering:** the overall box shows Could not check and "THADAM is not answering. Tell your system administrator." The table is hidden. An old answer is never shown as current.
- **Refresh:** only when the officer presses Check again.

To show translated plain sentences, the health API will add a `reason_code` (plus values such as seconds) to each part. The technical `detail` stays in the JSON for the Admin.

## Checks done on these mockups (12 Dec 2026)

**Contrast** (`src/contrast.py`, WCAG 2 formula): all 21 text/background pairs pass 4.5:1. The lowest is 6.65:1 (the red Not working badge); body text is 15.78:1. Lines, badge borders and the dotted trail are below 3:1, but they are decorative or doubled by text, so they carry no meaning on their own. The keyboard focus ring will be checked when the screen is built.

**Fit** (`src/measure.sh`, headless Chrome, fonts loaded):

| Viewport | Home EN | Home TA | Health EN | Health TA |
|---|---|---|---|---|
| 1366 x 768 (full screen) | fits | fits | fits | fits |
| 1366 x 633 (browser window maximised, with taskbar) | content scrolls 52 px | content scrolls 127 px | fits | content scrolls 13 px |

- At 1366 x 768, no page scrolls sideways, no menu item wraps, and nothing is clipped, in either language.
- In a maximised browser window only the content area scrolls; the header, menu and footer stay in place.
- 633 px is an ESTIMATE of Chrome's viewport on a 1366 x 768 screen with the Windows taskbar showing.

**Tamil:** every string is a draft translation and must be checked by a Tamil-speaking officer.

## Keyboard

- Tab order: language switch → menu → page actions → content.
- Enter and Space activate buttons.
- A visible 2 px navy focus ring.
- Tables use real header cells.
