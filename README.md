# THADAM — Cyber Patrol Workbench

THADAM helps officers of the Tamil Nadu Police Cyber Crime Wing check suspicious websites named in complaints.
It runs only on this computer. An officer checks every result before anything is done with it.

**Status (12 Dec 2026):** three parts are built.
- F00: the services start, and the **System health** screen shows whether each part is working, in English or Tamil.
- F01: the database is set up on every start (tables, limited database accounts, and an **audit log** that cannot be changed or deleted by the application, where each entry is linked to the one before it so that edits can be found). It has no screen yet.
- F02: officer accounts. Sign-in is a password **and** a 6-digit code from an authenticator app, for every role (Analyst, Reviewer, Admin, Auditor). Five wrong tries lock the account for 15 minutes. An Admin adds officers, changes roles, turns accounts off and on, unlocks them and resets code apps on the **Users** screen.

Nothing else works yet, so nothing else is on the screen. See `FEATURES.md` for the full plan.

Data: **synthetic (made-up) data only**. Do not put real complaint data into THADAM yet (see `CLAUDE.md`, real-data gate).

## What you need

- Windows 11 with Docker Desktop (WSL2), started and showing "Engine running".
- About 5 GB of free disk space where Docker keeps its data (estimate).

## Start

Open PowerShell in this folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

The first start takes a few minutes (it downloads and builds everything). It then prints a table of the parts.
Open **http://127.0.0.1:8080** in a browser. THADAM cannot be opened from other computers.

The first start makes a file called `.env` with new random passwords. Keep it. Never share it or put it in git.
If you delete `.env` but keep the old database, the database will refuse the new passwords.

## Scam lab (SYNTHETIC test websites)

The lab starts together with THADAM. To use it, sign in, open **System health** and choose **Lab** under Internet use.

The lab is a set of made-up websites that copy common scam patterns (fake trading, fake loan, fake bank KYC and
others), plus 10 pages that fail on purpose, one for each failure type in the problem statement (page unavailable,
login required, … DNS resolution failure). It has its own small DNS, RDAP and WHOIS service with made-up
registration records. Every page and record says **SYNTHETIC**. The lab has no internet connection and no port
on your PC: only THADAM's own containers can reach it. In Lab mode the screens show the LAB MODE
banner. Files marked as lab data are shown only in Lab mode; Offline and Online hide them (nothing is deleted).

To make a SYNTHETIC NCRP file (CSV and Excel) for testing file intake:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\lab-ncrp.ps1 -Seed 1 -Rows 200
```

The files go to the `lab-output` folder (not in git). The column layout is the owner's working reference:
**PLACEHOLDER - NOT THE OFFICIAL SCHEMA**. Every file name, sheet and row says SYNTHETIC. The same seed and row
count always make byte-identical files (the script prints their SHA-256). Complaint narratives are in English,
Tamil and Tanglish (Hindi removed, owner decision 14 Dec 2026); the Tamil wording is a draft that needs a native speaker's check.
All phone numbers, UPI IDs, IFSC codes and account numbers come from one fixed list in `lab/labkit/catalog.py`.
They have a real-looking format, so a made-up phone number could belong to a real person: never call or message
them.

## Stop

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
```

Your data is kept. The next start brings it back.

## Demo accounts (SYNTHETIC)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\seed-demo.ps1
```

This creates six made-up accounts (two Analysts, two Reviewers, one Admin, one Auditor) and writes their passwords and code-app links to `demo-accounts.txt`. That file stays on this computer: it is never put in git. Running the script again gives every demo account a new password and code, and logs them out.

## Sign in

1. Open http://127.0.0.1:8080. Type a user name and password from `demo-accounts.txt`, then press *Continue*.
2. In an authenticator app on your phone, add the account by typing its TOTP secret (the screen does not show a QR code). Type the 6-digit code the app shows, then press *Sign in*.
3. A new account (or one whose code app an Admin reset) sees *Set up your code app* instead: it shows the key to type into the app, then asks for the first code.

After sign-in the header shows your name, your role and *Sign out*. The menu lists only the screens your role can use: *System health* for everyone, and *Users* for an Admin.
After 30 minutes without activity (12 hours at most) the session ends. On the Users screen the next action returns to *Sign in* with "Your session has ended. Please sign in again."; reloading the page also shows *Sign in*. The System health screen asks nothing that needs an account, so it stays open until the page is reloaded or another screen is chosen.

## The Users screen (Admin only)

- *Account*: **Active**, **Locked until HH:MM** (after 5 wrong tries; *Unlock* ends it early) or **Turned off**.
- *Change*: edit the name, change the role, turn the account off or on, or reset its code app. Changing the role, turning it off or resetting the code app signs that officer out at once; THADAM asks first.
- You cannot turn off, or change the role of, your own account.
- *Add a user*: name, user name and role. The one-time password appears once, in the green box: give it to the officer in person.
- There is no delete. The audit log must always be able to name who did what.

## Run the tests

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

This runs the screen tests and then the server tests against the running services. Start THADAM first.
The script also starts the scam lab for the lab tests if it is not running, and stops it again afterwards.
The database tests use their own throwaway databases, so they never add entries to your real audit log.

To measure how fast the audit log takes new entries (the result is in `docs/DATABASE_DESIGN.md` §8):

```powershell
docker compose --profile test run --rm tests python -m tools.bench_audit
```

## Check the evidence file store

Stored evidence files (screenshots, page copies and other files, from F09 on) are named by their SHA-256.
To check that every file is still there, unchanged and read-only:

```powershell
docker compose exec api python -m app.blobcheck --full
```

Without `--full` it re-hashes a random 5% sample. "Result: OK" means no problem was found. Any other result
lists the files concerned: report it to the Admin, and do not delete or replace anything. The check is
recorded in the audit log.

## Daily NCRP files (Intake screen, Analyst and Reviewer)

THADAM reads the daily NCRP file (CSV in UTF-8, or `.xlsx`), then discards it; only its fingerprint, name and
column names are kept. Complainant name, mobile and e-mail are stored only as keyed fingerprints (plus the last
4 digits of the mobile); the complaint text is stored with the complainant's own details replaced, and encrypted.
It **may still contain other people's personal data**.

- Limits: 50 MB and 200,000 rows per file. Settings in `backend/app/config.py` (`upload_max_bytes`, `upload_max_rows`).
- Real-data gate: until `real_data_allowed` is switched on (only after disk encryption, the retention period and the
  role review are confirmed), only SYNTHETIC files are accepted: every acknowledgement number must start with `SYNTHETIC-`.
- A SYNTHETIC test file: `scripts/lab-ncrp.ps1 -Seed 7 -Rows 200` (writes to `lab-output/`).
- The column list is a PLACEHOLDER - NOT THE OFFICIAL SCHEMA until the official NCRP layout is received.

On the **Intake** screen: choose the file, press **Upload**. The list shows each file's state and refreshes itself
while files are being saved. A file with new column names opens **Match the columns** once; keep that page open
and it sends the file again after saving. **Open** shows a file's rows, the reason for each row set aside, and
**Show text** for the complaint text (each opening is recorded in the audit log).

## Indicators found in complaints (F06, no screen yet)

After a file is saved, the worker reads every saved complaint and stores the web addresses, domains, IP
addresses, e-mails, phone and WhatsApp numbers, social profiles and handles, UPI IDs, payment links, IFSC codes,
bank accounts (only next to a word such as "account") and crypto wallets (only with a valid checksum) that it
finds, from the suspect columns and the complaint text. Nothing is sent outside the machine. Whose identifier it
is (suspect, victim, someone else) is **not decided yet** (role `unknown` until F07). Each file's run is recorded
in the audit log (`extract.batch`). The screen comes with F15; until then the list is at
`GET /api/v1/revisions/{id}/indicators` (Analyst, Reviewer, Auditor).

To measure the rules on the frozen SYNTHETIC test set (168 complaints in English, Tamil and Tanglish,
written by the team, not real complaints), and on 2,000 complaints from the lab file generator:

```powershell
docker compose --profile test run --rm --no-deps tests python -m tools.eval_extract --lab 2000
```

## AI suggestions for who an indicator belongs to (F07, no screen yet)

THADAM can ask a local AI model, running on this computer only, which found indicators belong to the scammer,
which are where money went, and which are the victim's own. It can also point out identifiers the rules missed,
such as a number written in words. These are **suggestions for a person to check**. They never decide a case, and
the model never computes a score. An answer counts only if the model quotes words that are really in the complaint.
A missed identifier counts only if THADAM's own rules find it in those words. The complainant's own name, mobile
and e-mail were replaced at upload, so the model never sees them.

The model runs outside Docker (Ollama). To set it up once:

1. In Windows Settings, search "environment variables", choose **Edit environment variables for your account**, and
   add `OLLAMA_MODELS` = `E:\Ollama\models` and `OLLAMA_NO_CLOUD` = `1`.
2. Install Ollama from https://ollama.com/download/windows (no administrator rights needed).
3. Download the model: `ollama pull qwen3:4b` (about 2.5 GB).

The `llm-worker` service then works through the complaints one at a time. On this laptop's CPU that is slow, so
**System health** shows how many are still waiting. Rule results can be used meanwhile. If the model is not
running, nothing is lost: the work waits.

**How good is it?** qwen3:4b on the frozen SYNTHETIC set (MEASURED 12 Dec, CPU, `docs/results/F07_qwen3_4b_2026-12-12.txt`): 120/120 answers usable first try; role micro F1 0.681 (scam site 0.743, payment destination 0.760, scam contact 0.614, victim's own 0.314); **recovered 0 missed identifiers** (detection F1 0.959 with and without the model). So treat every role as a hint a person must check, and do not rely on the model to find identifiers the rules missed.

To measure a model on the frozen SYNTHETIC role set (120 complaints written by the team, not real ones):

```powershell
docker compose stop llm-worker
docker compose run --rm --no-deps -v ./backend/tools:/srv/tools:ro llm-worker python -m tools.eval_roles --model qwen3:4b
docker compose start llm-worker
```

## The System health screen

| Word | Meaning |
|---|---|
| Working | Checked just now and fine. |
| Not working | Checked, and it failed. The sentence beside it says what this means. |
| Could not check | The check itself could not run. Treat it as Not working. |

"Local AI model: Not working" is normal until a local model program (Ollama) is installed. The rest still works.

## More

- `FEATURES.md`: every feature, its test, and its status.
- `docs/ARCHITECTURE.md`, `docs/DATABASE_DESIGN.md`, `docs/DECISIONS.md`: how it is built and why.
- `docs/wireframes/`: approved screen designs.

Licence: Apache-2.0 (code). Fonts: Noto, SIL Open Font Licence 1.1.
