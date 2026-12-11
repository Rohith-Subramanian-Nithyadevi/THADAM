# THADAM — Cyber Patrol Workbench

THADAM helps officers of the Tamil Nadu Police Cyber Crime Wing check suspicious websites named in complaints.
It runs only on this computer. An officer checks every result before anything is done with it.

**Status (12 Dec 2026):** two parts are built.
- F00: the services start, and the **System health** screen shows whether each part is working, in English or Tamil.
- F01: the database is set up on every start (tables, limited database accounts, and an **audit log** that cannot be changed or deleted by the application, where each entry is linked to the one before it so that edits can be found). It has no screen yet.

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

## Stop

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
```

Your data is kept. The next start brings it back.

## Run the tests

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

This runs the screen tests and then the server tests against the running services. Start THADAM first.
The database tests use their own throwaway databases, so they never add entries to your real audit log.

To measure how fast the audit log takes new entries (the result is in `docs/DATABASE_DESIGN.md` §8):

```powershell
docker compose --profile test run --rm tests python -m tools.bench_audit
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
