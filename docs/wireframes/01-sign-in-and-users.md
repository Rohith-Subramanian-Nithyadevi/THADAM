# Wireframe 01: sign in, code, first-time code setup, Users

Status: **approved by the owner on 12 Dec 2026, and built** (frontend `SignIn.tsx`, `UsersPage.tsx`, `Shell.tsx`).

Differences between the images and the built screens (all found during the browser check at 1366x768):
- *Unlock* sits in the table row of a locked account (one click), not inside the *Change* panel.
- While *Change* is open, *Add a user* is hidden, so the Users screen still fits 1366x768 in Tamil with 7 accounts (with both panels it needed 96 px of scrolling, MEASURED). The one-time password stays on the page until the Admin leaves it.
- Turning an account off, changing a role and resetting a code app ask "Are you sure?" first (a plain browser confirmation box).
- Session end: the "Your session has ended" message appears when a call that needs an account is refused (today: anything on Users). System health uses no account, so an expired session there is noticed only on reload or on choosing Users; a reload shows *Sign in* without the sentence.
- Narrower than 1366 px (not a target size): the header tagline is shortened with "…", and only the Users table scrolls sideways, never the whole page.

Images (1366x768, built with `src/build01.py`, same fonts and colours as wireframe 00, DECISIONS D13):

| Screen | English | Tamil (DRAFT translation, to be checked by a Tamil-speaking officer) |
|---|---|---|
| Sign in (shown with the "wrong password" message) | `01-login-en.png` | `01-login-ta.png` |
| Code (second step) | `01-code-en.png` | `01-code-ta.png` |
| First-time code setup | `01-enrol-en.png` | `01-enrol-ta.png` |
| Users (Admin only), shown just after adding an account | `01-users-en.png` | `01-users-ta.png` |

Every name, key and password in the images is a SYNTHETIC example.

## Behaviour

**Sign in.** No menu before sign-in. User name and password, then *Continue*.
- Wrong name or wrong password: the same message either way, so the screen does not reveal which accounts exist.
- Locked (5 wrong tries): "This account is locked after too many wrong tries. Wait up to 15 minutes, or ask your administrator to unlock it." (server answer 423; the end time is shown only to Admins on *Users*). Limit: this message does tell someone that the user name exists, because only real accounts can be locked (DECISIONS D20).

**Code.** One 6-digit field (numbers only, the cursor starts there), then *Sign in*. *Start again* goes back to the password step. The code from the step just before or just after is accepted (clock drift); each code works only once.

**First-time code setup.** Shown instead of *Code* when the account has no code app yet (new account, or reset by an Admin).
- The setup key is shown in groups of four, with the account name.
- The QR code is **not shown**: drawing one needs one more package (owner decision, question 2 of the F02 report). Typing the key works with every authenticator app.
- The key is shown again on each sign-in until the first correct code confirms it.

**After sign-in.** The header shows the officer's name and role and a *Sign out* button. The menu shows only screens that work for that role. Today that is *System health* for everyone, plus *Users* for an Admin.

**Session ends** (30 minutes idle, 12 hours at most, signed out by an Admin, or role changed): the next action returns to *Sign in* with "Your session has ended. Please sign in again."

**Users (Admin only).**
- Table: name, user name, role, account state (*Active*, *Locked until HH:MM*, *Turned off*; colour plus words), code app (*Set up* / *Not set up*).
- *Change* opens a panel to edit the name, change the role, turn the account off or on, reset the code app, or unlock it. Changing a role, turning an account off, or resetting the code app signs that officer out at once.
- *Add a user*: name, user name, role. The one-time password is shown **once**, in the green box, to be handed over in person.
- There is no delete: the audit log must always be able to name who did what.

## Fit and contrast (MEASURED, 12 Dec 2026, headless Chrome, viewport 1366x768)

- All 8 pages fit with no scroll and no clipped text, in English and Tamil.
- New colour pairs:

| Pair | Contrast |
|---|---|
| Input border on white (a UI part, needs 3:1) | 3.92:1 |
| Error box text | 6.65:1 |
| Success box text | 7.03:1 |
| Warning text | 10.39:1 |
| Setup key text | 14.49:1 |

  All text pairs from wireframe 00 are unchanged (lowest 6.65:1).
