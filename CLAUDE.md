# CLAUDE.md — Cyber Patrol Workbench (THADAM)

Local, human-gated cyber patrol workbench for TN Police Hackathon 2026, PS "Agentic AI for Cyber Patrolling & Digital Intelligence". Full rules: `docs/MASTER_PROMPT.md` (copy of the owner's file; ignore its last line "Start with Phase 0" - we are in Phase 2). This file is the short version. **New session: read `docs/HANDOFF.md` first.**

## Rules (short)
- **Phase gates.** Phase 0 ask → Phase 1 design docs → Phase 2 one feature at a time (explain → tests first → build → run → docs → report) → stop until the owner says "next" → Phase 3 verify/package.
- **Source order:** official PS > government samples > PRD (none; PS + dossier act as PRD) > dossier > own knowledge. Report every conflict.
- **Government formats:** use exact PS names, order and value sets. Anything not in the PS (NCRP columns, notice template, s.63 certificate text, legal mapping, fraud-type list) is a PLACEHOLDER from owner input, labelled `PLACEHOLDER - NOT THE OFFICIAL SCHEMA` in code, seed, screen and README. Internal tables live in `app`/`cfg`; government shapes live in `gov`, mapped in one place.
- **No faking:** no mock results or random scores in app code; no button for a feature that does not work; synthetic data only in the scam lab and test fixtures, labelled SYNTHETIC; failed or offline lookups = **Unknown**, never "Not Found"/"safe"; tag every number MEASURED / DERIVED / ESTIMATED; claim no NCRP/I4C/CFCFRMS/Suspect Registry/Sahyog integration; say PARTIAL when partial. Never say it works without running it and showing the output.
- **Local only:** no cloud DB/LLM/telemetry. Internet functions are switchable and listed in docs/ARCHITECTURE.md §6. Dev visits only the scam lab. Never ask for real complainant data.
- **Security:** TOTP local accounts; roles Analyst/Reviewer/Admin/Auditor; server-side checks; maker ≠ checker (also enforced in DB); Argon2id; upload limits; spreadsheet formula-injection protection; SSRF egress proxy re-checking each redirect; capture sidecar has no secrets and no DB access; all complaint text and pages are untrusted (prompt injection); complainant identifiers removed before model calls and logs; the model never computes the score or final label; no secrets in the repo.
- **Real-data gate:** synthetic data only until (1) disk encryption is confirmed on the target machine, (2) the Wing has set the narrative retention period, (3) access roles are reviewed. Narratives can still contain other people's personal data even after redaction; never claim full anonymisation (DATABASE_DESIGN §13).
- **Stop and ask** for: missing official formats, legal interpretation, real personal data, touching live suspect sites, licence doubts, new technology/paid service/API key/admin permission, deleting data or breaking an applied migration, a test failing after 3 honest attempts, deadline slip.
- **UI:** plain government-office look per DECISIONS D13 (navy header band, warm sand neutrals, dark text, flat 2–4 px corners, one dotted-trail motif on Home only, Noto Sans + Noto Serif titles; red/amber/green only for risk/status with text labels; text contrast at least 4.5:1); no gradients/glow/emoji/chat bubbles; plain words; English/Tamil switch; 1366x768; keyboard friendly; wireframe approved before each screen.
- Every Phase 2 feature report uses: 1 Feature and status, 2 What now works, 3 How to try it, 4 Test results (real output), 5 Not done / not verified, 6 Assumptions, 7 Questions.

## Environment
- Dev laptop: Windows 11, Core Ultra 7 258V, 32 GB RAM, Intel Arc 140V (no NVIDIA), Docker Desktop on WSL2 (disk image to be moved to E:). Demo GPU: a team member's RTX 3050 (VRAM to confirm).
- Python 3.12 in containers (host has 3.14 — do not use it for the app).
- LLM runs natively on the host: Ollama (dev), llama.cpp `llama-server` CUDA (demo), via one OpenAI-compatible adapter.

## Key documents
- FEATURES.md — feature table, PS traceability, calendar.
- docs/DECISIONS.md — every decision; PROPOSED ones await approval.
- docs/ARCHITECTURE.md — components, data flow, trust boundaries, API list, network egress table, tools table.
- docs/DATABASE_DESIGN.md — schemas, ER, data dictionary, indexes, audit chain, ingest recovery, backup.

## Dates
- Abstract deadline: 25 Dec 2026 (owner). Event: 29 Jan 2027, Chennai (third-party listing; confirm).

## Current status (12 Dec 2026, F07 PARTIAL)
- Phase 1 approved 12 Dec. Phase 2 started. First commit 7359c90 on master.
- F00 DONE: compose (db, redis, api, worker, beat; `tests` profile), `scripts/start.ps1` / `stop.ps1` / `test.ps1` / `init-env.ps1`, `GET /api/v1/health` with reason codes, UI shell + System health screen (React, EN/Tamil, bundled Noto fonts) served at http://127.0.0.1:8080. UI 17 tests, backend 52 tests pass. Clean-clone run passed 12 Dec.
- F01 DONE (not committed): migration 0001 (extensions, schemas app/cfg/gov/audit, app.app_user, audit.event hash chain with triggers, audit.verify_chain), roles thadam_owner/thadam_app/thadam_readonly, one-shot `migrate` service, tests on throwaway databases (`backend/tools/scratch_db.py`), benchmark `python -m tools.bench_audit`. Backend 87 tests pass. Audit throughput 1,286-1,431 events/s (MEASURED).
- F02 DONE backend (not committed): migration 0002 (app.session, totp_last_step), `/api/v1/auth/*` and `/api/v1/users*`, password + TOTP for all roles, lockout 5/15 min, `X-Requested-With: thadam` on changes, `THADAM_APP_KEY` (api only), `scripts/seed-demo.ps1` -> git-ignored demo-accounts.txt. Backend 135 tests pass. Wireframe 01 approved 12 Dec; screens built (sign in, code, code setup without QR, Users, header sign-out, role-based menu, no router package). UI 42 tests pass.
- F02 committed b82b47f.
- F03 DONE (not committed): scam lab (`lab/`, profile `lab`, internal network 10.231.203.0/24): 10 SYNTHETIC scam sites + 10 PS failure fixtures, lab DNS/RDAP/WHOIS/CA (stdlib servers + dnslib, D23), SYNTHETIC identifier registry (D24), NCRP CSV/XLSX generator `scripts/lab-ncrp.ps1` (byte-identical per seed). `start.ps1 -Lab` sets lab mode; plain start stops the lab. `test.ps1` starts/stops the lab for its tests. Backend 258 tests pass, UI 42.
- F03 committed 3d7b79c.
- F04 DONE (not committed): migration 0003 `app.artifact_blob` (write-once, trigger), `app/blobstore.py` (hash while writing, hard-link into `sha256/ab/cd/<hex>`, 0444, re-check existing), `GET /api/v1/blobs/{sha256}` for Analyst/Reviewer/Auditor (re-hash before and while sending, every read audited, sandbox download), `python -m app.blobcheck`. Backend 312 tests, UI 42.
- F04 committed fd09e6d. C19 ACCEPTED (owner): Admin has no access to evidence files; 256 MiB kept for now (uncommitted doc change).
- F05 PARTIAL (not committed): migration 0004 (gov.ncrp_canonical_field + gov.mapping_profile seeded PLACEHOLDER, app.batch/batch_row/complaint/complaint_revision/work_item), `app/ncrp_file.py`, `app/pii.py`, `app/intake.py`, `app/intake_api.py`, worker tasks `thadam.ingest_batch` / `thadam.reap` (beat 60 s). Real-data guard on by default (SYNTHETIC- ack numbers only). 50 MB / 200,000 rows. openpyxl now runtime. Backend 361 tests, UI 42. Wireframe 02 approved 12 Dec; Intake screens built (`pages/IntakePage.tsx`) and checked in the browser. Backend 363 tests, UI 68. Also fixed an F04 bug: `BlobStore.put` insert now `ON CONFLICT DO NOTHING` (parallel writers could fail on the storage_path key).
- F05 committed 2359dab (with the browser-check fixes).
- F06 DONE (not committed): migration 0005 (app.indicator / app.sighting / app.extraction; queues batches saved before F06), `app/extract.py` (own rules + phonenumbers 9.0.45, IANA TLD list 2026121200 in `app/data/`), worker task `thadam.extract_batch` queued after ingest, stage-aware reaper, `GET /api/v1/revisions/{id}/indicators`. Worker holds only `THADAM_TEXT_KEY` (HKDF of THADAM_APP_KEY; api refuses to start on mismatch; init-env adds it). Frozen eval set `backend/tools/data/SYNTHETIC_extract_eval_v1.jsonl` (224, SHA checked): F1 1.000 all 15 types; `python -m tools.eval_extract --lab 2000`. Backend 453 tests, UI 68. DECISIONS C21. No screen yet (F15).
- F06 committed ec6d6ea.
- F07 PARTIAL (not committed): migration 0006 (app.llm_call one row per attempt, prompt+answer encrypted; app.role_pass; sighting.llm_call_id + column grant on role only), `app/llm.py` (one OpenAI-compatible adapter, json_schema, temperature 0, reasoning_effort none), `app/roles.py` (prompt PROMPT_VERSION roles-2026.12.13b (shows each indicator as written; listed value accepted as evidence), random markers, schema check, retry once then needs_human, evidence-in-text and rules-confirm checks for recoveries), `llm-worker` service (-Q llm, concurrency 1, slices of 10), System health row ai_queue (EN/TA). Frozen role set `backend/tools/data/SYNTHETIC_role_eval_v1.jsonl` (120, SHA checked); `tools/eval_roles.py` runs in llm-worker. Models: Qwen3 4B + Qwen3.5 4B (Gemma dropped, licence doubt). Tests use a scripted fake runtime (`tests/fake_llm.py`). qwen3:4b scored (12 Dec): role micro F1 0.681, 0 missed identifiers recovered; `docs/results/`. Not done: qwen3.5:4b (needs download approval). HTTP 404 (model not installed) now waits instead of marking needs_human. DECISIONS C22.
- Frontend builds and tests only inside node:22.24.0 (host Node 20 is too old) - DECISIONS D15.
- Waiting for owner: B8 (api outbound route), D14 (Tailwind/shadcn deferred).

## Next step
See `docs/HANDOFF.md` §6 for the exact order (full tests and mutation check after the late fixes, score qwen3:4b, ask before downloading qwen3.5:4b).
Then decide on qwen3.5:4b and finish the F07 report. After "next": F08 normalisation, correlation, look-alikes.
