# Handoff: how a new Claude session continues THADAM

Written 12 Dec 2026 (evening), in the middle of **F07**; the box below is the newest part. Read this file first, then the files in "Read in this order".

> **Where we are, 24 Dec 2026.** F00-F30 and F30b are built (F05, F07 and F22 PARTIAL). The screens were redesigned around the complaint (DECISIONS C66, C67; parts 1-5 done): menu Dashboard, Complaints, Approvals, Websites, Scam details, Linked scams, Watchlist, Notices, Evidence, Reports, Activity log, Users, Settings. Colours are final: graphite and amber (C63). The old Triage queue screen is gone. Older notes below still use the old screen names (Intake, Triage queue, Campaigns, Monitoring, Today).
>
> **Lab / Offline / Online switch: done** (C64, migrations 0028 and 0029, `app/netmode.py`, `app/labdata.py`). Chosen in the app on System health; `.env` is only the starting mode; the lab containers always run. On the owner's database files 1-4 are marked as lab data and are shown only in Lab mode. `start.ps1 -Lab` in older notes below no longer does anything.
>
> **F30 complaint report: done 24 Dec** (C68, migration 0030, commit b1c8c43). **F30b reports from the complaints list, one or all: done 24 Dec** (C69, migration 0031), not committed. The Wing logo is in place. Waiting for the owner: where the logo picture came from; a Tamil speaker for the wording. The Dashboard "Quiet cards" design is written (`docs/superpowers/specs/2026-12-23-dashboard-quiet-cards-design.md`) and waits for the owner's go-ahead.
>
> **Next:** the F07 comparison with qwen3.5:4b (section 6) and the owner's open answers.
>
> The owner runs git themself: give the commands, do not commit or push. A teammate pushes to the same repository, so `git fetch` first.

## 1. Read in this order

1. `CLAUDE.md`: the short rules, current status and next step.
2. `docs/MASTER_PROMPT.md`: the owner's full rules. Its last line says "Start with Phase 0". **Ignore that line.** Phase 0 and Phase 1 are finished and approved (12 Dec). We are in **Phase 2**, one feature at a time.
3. `FEATURES.md`: the feature table, status and PS traceability.
4. `docs/DECISIONS.md`: every decision. Items marked PROPOSED still wait for the owner.
5. `docs/ARCHITECTURE.md` and `docs/DATABASE_DESIGN.md`.

The source files are **not in the repo**. Ask the owner for them before you rely on a fact from them:
- the official problem statement and brochure (`Brochure.pdf`);
- `TN_Police_Hackathon_2026___Research_Dossier_and_Build_Plan.pdf` (the dossier);
- `TN_Police_Hackathon_2026_Research_and_Project_Blueprint (1).pdf`.

## 2. Working with the owner

- Call them "the owner". They are the backend and database member of a team of 4. They must explain every choice to a jury, so write in short, plain English.
- Phase 2 loop per feature: explain → tests first → build → run → docs → report in the 7 sections → **stop until the owner says "next"**.
- Never overclaim. Every "enforced / never / reproducible" claim must be literally true, or must state its limit. Tag every number MEASURED, DERIVED or ESTIMATED.
- Commit or push only when the owner asks. The owner may prefer to run git themselves.
- Ask before every download, naming the file, source and size. Ask before any new tool or technology.
- Never print the demo passwords (`demo-accounts.txt` is git-ignored). Never put the owner's personal details into requests to outside services.
- Ask the owner, with options, when a decision is theirs.

## 3. First: find out what this computer is, and adapt

THADAM was built on the owner's laptop (Intel CPU, no NVIDIA, 32 GB RAM). It is now expected to run on **a teammate's laptop: 16 GB RAM and an RTX 3050**. (The first teammate laptop checked, on 12 Dec, turned out to have an i5-13420H, 15.6 GB RAM and an **RTX 2050 with 4 GB**, not a 3050. Always go by the check's output.) Do not assume either machine. The person you are talking to may be the owner or a teammate. The owner's rules apply either way; decisions marked "owner" go to the owner.

### 3.1 Run the read-only check

```powershell
.\scripts\check-machine.ps1
```

It changes and downloads nothing. It prints:
- Windows, RAM and CPU;
- the GPU and its memory (from `nvidia-smi`);
- free space per drive;
- whether Docker is running and how much RAM containers get;
- for Ollama: installed or not, the user settings, the settings the **running server actually uses**, the downloaded models, and how much of a loaded model sits in GPU memory.

Re-run it after every setup step to check the step worked. Never say a step worked without this output.

### 3.2 Install what is missing (ask before every download)

For each missing item, tell the person the file, the source and the size shown on the official page, and wait for a yes. Never download from anywhere else.

| Missing | What to do |
|---|---|
| Docker Desktop | Install from docker.com with the WSL2 backend. If the drive holding its disk image has little space, move it in Docker Desktop: Settings → Resources → Advanced → Disk image location. That is a settings change, so ask first. |
| NVIDIA driver (`nvidia-smi` not found, but the machine has an RTX GPU) | Ask the person to install NVIDIA's current driver from nvidia.com. It is a system change, so ask first. |
| Ollama | Install from https://ollama.com/download/windows. It installs for the current user, with no administrator rights needed. |

### 3.3 Make Ollama store models on the right drive, with cloud features off

Pick the local drive with the most free space, and at least 15 GB free: two models are about 6.5 GB, with room to spare. Call its folder `<drive>:\Ollama\models`. Then do all of the following. On the owner's laptop (Ollama 0.40.22), the environment variable alone was **ignored**: only the app setting worked.

1. Create the folder `<drive>:\Ollama\models`.
2. In the Ollama app (tray icon → **Settings**), set **Model location** to that folder.
3. In PowerShell, set both user settings (no administrator rights needed):

   ```powershell
   setx OLLAMA_MODELS <drive>:\Ollama\models
   ```

   ```powershell
   setx OLLAMA_NO_CLOUD 1
   ```

4. Quit Ollama (tray icon → **Quit Ollama**) and start it again from the Start menu. It only reads its settings when it starts.
5. Run `.\scripts\check-machine.ps1`. Under "server uses" it must show `OLLAMA_MODELS` = your folder and `OLLAMA_NO_CLOUD` = true. If not, do not download yet: find out why first.

   Learnt on the teammate's laptop (12 Dec, Ollama 0.40.22):
   - The app also ignored `OLLAMA_NO_CLOUD`. Cloud was turned off only by the cloud switch in the app's Settings. That switch is **not** "Airplane mode" (which stayed off).
   - Next to it is **"Expose Ollama to the network"**. It got switched on by mistake, and the server then listened on every address (`0.0.0.0`, port 11434). Keep it **off**: "server uses" must show `OLLAMA_HOST` = `http://127.0.0.1:11434`.
   - Choosing "Start menu" while the app is still running only brings its window forward; it does not restart the server. The settings switches restart the server themselves. Check the "server uses" lines, not the clicks.
   - On that laptop only administrators may create folders at the top of E:, so the models went to `D:\Ollama\models`.
6. Leave `OLLAMA_HOST` unset, so Ollama listens on 127.0.0.1 only. Containers reach it at `http://host.docker.internal:11434`: on the owner's laptop the llm-worker container got HTTP 200 (MEASURED). Check it on the new machine after `start.ps1`:

   ```powershell
   docker compose run --rm --no-deps llm-worker python -c "import httpx; print(httpx.get('http://host.docker.internal:11434/api/version', timeout=5).text)"
   ```

   If that fails, ask before changing how Ollama listens: listening beyond 127.0.0.1 can expose it to the network.

### 3.4 Choose the model from the check's output

Models agreed with the owner: **`qwen3:4b`** (2.5 GB, Apache-2.0, default) and **`qwen3.5:4b`** (3.3 to 4.0 GB, Apache-2.0 per its Hugging Face card) for comparison. Gemma was dropped over a licence doubt; do not add other models without the owner. Ask before each download, naming the model and its size.

| What the check shows | What to do |
|---|---|
| NVIDIA GPU with 4 GB memory (common for a laptop RTX 3050) | Start with `qwen3:4b`. After the first answer, the check's "loaded now" line should say 100% in GPU memory; if it does not, part of the model runs on the CPU, which is slower but still works. `qwen3.5:4b` may not fit fully in 4 GB: measure it, do not assume. |
| NVIDIA GPU with 6 GB or more | Both models are expected to fit. Confirm with the "loaded now" line. |
| No NVIDIA GPU, or "server GPU line" says `library=cpu` | CPU only. `qwen3:4b` took about 31 s per complaint on the owner's Core Ultra 7 258V (MEASURED, 12 Dec). Expect similar or slower. |
| Less than 8 GB RAM free for Ollama when on CPU | Close other programs. Consider the model only with the owner. |

To use a model other than the default, put `LLM_MODEL=<name>` (exactly as `ollama list` shows it) in `.env`, then run `.\scripts\start.ps1`. The containers read it, and the scoring tool takes `--model <name>`.

Speed on the RTX 3050 is **not measured**. Do not quote a number until the scoring tool has printed one on that machine.

The design also names llama.cpp `llama-server` (CUDA) for the demo (DECISIONS). It has **never been run**, and adding it is a new tool, so ask the owner. Ollama itself uses an NVIDIA GPU when the driver is present, so first measure whether Ollama is fast enough.

### 3.5 Memory on a 16 GB laptop

- Docker on WSL2 gets half the RAM by default (8 GB on 16 GB), shown by the check as "available to containers". That is enough for THADAM's containers.
- The model runs outside Docker (Ollama on Windows), in GPU memory when it fits.
- Do not change `.wslconfig` without asking.
- If tests or the UI build fail with out-of-memory errors, report them; do not lower limits silently.

## 4. Running it

```powershell
.\scripts\init-env.ps1     # once per machine: creates .env with fresh random keys (git-ignored, never copied between machines)
.\scripts\start.ps1        # builds and starts everything; System health at http://127.0.0.1:8080
.\scripts\seed-demo.ps1    # SYNTHETIC demo accounts -> demo-accounts.txt (git-ignored; do not print the passwords)
.\scripts\test.ps1         # UI + backend tests on throwaway databases
                           # practice lab: choose Lab in the app, System health, Internet use
.\scripts\lab-ncrp.ps1 -Seed 1 -Rows 200   # SYNTHETIC NCRP file (CSV + XLSX) in .\lab-output, to upload with Complaints, Upload a file
```

A fresh clone starts with an **empty database**. The owner's laptop had 20,037 SYNTHETIC complaints waiting for the model; a new machine has none until a SYNTHETIC file is uploaded. Real complaint data is not allowed until the real-data gate in CLAUDE.md is passed.

Gotchas:
- After changing backend code, rebuild before running tools in a service container: `docker compose build llm-worker` (or `start.ps1`). Mounting `backend/tools` alone does not update `app/`.
- The container user cannot write to bind mounts. Write output to stdout and redirect it on the host.
- In Git Bash, put `MSYS_NO_PATHCONV=1` before `docker compose ... -v` commands. PowerShell does not need it.
- `start.ps1` also starts `llm-worker`, which then labels every waiting complaint one at a time. Run `docker compose stop llm-worker` during a scoring run, so the two do not share the GPU or CPU, and when the laptop is needed for other work.
- Plug the laptop into power during measurements. On battery, laptop GPUs and CPUs slow down, and the numbers would not be fair.

## 5. Where F07 stands (local model adapter, role labelling and recovery): PARTIAL

**Built** (see the CLAUDE.md status line and DECISIONS C22):
- migration 0006;
- `backend/app/llm.py`, `backend/app/roles.py` and the `llm-worker` service;
- roles in `GET /revisions/{id}/indicators`;
- the System health row "Waiting for AI suggestions" (EN/TA);
- the frozen SYNTHETIC role set (120 narratives) and `backend/tools/eval_roles.py`;
- `LLM_MODEL` in `.env` / compose.

**Tests last run (12 Dec, evening):**
- Full `test.ps1`: backend 504 passed, UI 69 passed, audit chain `t|79`. After that run, `llm.py` got one more fix (HTTP 404), and only `test_roles.py` was re-run: 51 passed.
- `mutate_roles.sh`: 7 of 7 safeguards caught.
- `scripts/check-machine.ps1` has not been run on an NVIDIA machine.

**Real-model results** (MEASURED, owner's laptop, CPU): `docs/results/F07_qwen3_4b_2026-12-12.txt`.
- qwen3:4b, 120/120 answers usable first try. Role micro F1 **0.681**. Weakest: victim's own (0.314) and legitimate reference (0.444).
- **The model recovered 0 missed identifiers.** On the "hard" rows the rules found 38 of 62 and the model added none. Why has not been looked into (does it not list them, or do the checks drop them?). Use the tool's `--json` option on `--kind hard` to find out.
- Speed: mean 31.2 s on the first 29 rows. Later rows are inflated because `llm-worker` was sharing the model.

**14 Dec (prompt `roles-2026.12.14a`, rules `tier1-2026.12.14`, not scored yet; DECISIONS C28, C29):** (1) Hindi removed everywhere (C28): rules, language guess, lab generator, UI label, eval sets rebuilt as `_v2` (extract 168, role 90). (2) **Optional NCRP portal fields** (C29, owner: layout A five sheets; Payments = the victim's own account): migration **0013** (4 Complaints columns, child tables revision_payment / _crypto / _platform / _suspect, second PLACEHOLDER mapping profile; **applied to the dev DB 14 Dec** (running api/workers pick up the new code at the next start script)); `app/portal.py` (lists, source labels, FIELD_ROLES); `ncrp_file` reads child sheets; `intake` checks, hashes the victim's own account/UPI/wallet (HMAC + last 4) and replaces them in the narrative; `extract.extract_portal` reads platforms, suspects (cyber identifiers only) and crypto receiver. (3) F07: `roles.form_for()` builds the form block from the DB; identifiers from structured fields (portal and the old Suspect_* columns) get the field's role by code (`llm_call_id` NULL, API `role_source` = "form"), are not sent to the model, and stand even when the model answer is unusable. Changed 4 old role tests that assumed the model labels Suspect_* values. (4) Lab: `ncrp_gen --portal` / `lab-ncrp.ps1 -Portal` (thirds: no / partial / full form). (5) Sets: `tools/build_portal_sets.py` -> SYNTHETIC_portal_train/dev/test_v1 (1,000/100/200, README_portal_sets.md); `eval_roles --set` reports per case; `tools/export_lora.py` -> `training/data` (every answer passes roles.apply); `training/train_lora.py` + docs/TRAINING_GUIDE.md (NOT RUN, no NVIDIA here). Tests: test_roles 111, portal intake/extract/sets, mutation `mutate_roles.sh` 18/18. Owner's Tamil/Tanglish number words in `backend/app/data/spoken_words_ta.json` (spoken-number scanner not built). Design: docs/NCRP_PORTAL_FIELDS.md §5. Next: score qwen3:4b on the portal test set (base line before any LoRA), Tamil review of the new frames' categories, F07 items 6-12.

**14 Dec, later (LoRA scored, model switched):** the owner's teammate trained Qwen3.5 4B with LoRA (rank 8, 2 epochs, RTX 3050 6 GB, Unsloth; run record in `THADAM_Qwen3.5_4B_artifacts/run_record.json`, folder git-ignore pending, 2.7 GB GGUF sha256 6fff315e...f83a). Imported into Ollama as `thadam-roles` (RENDERER/PARSER qwen3.5, temperature 0). Portal test set, prompt roles-2026.12.14a, same laptop (MEASURED): role micro F1 **0.866** fine-tuned vs **0.821** base qwen3.5:4b; paired 43 vs 9 items, McNemar z 4.71; median 10.0 s vs 22.6 s per complaint. Weak spots kept: evidence links -> scam_site (28/46), Tamil/Tanglish "unknown owner" numbers, spelled-out identifiers, Tanglish 0.787. Training dev loss 0.0004 = the generator's patterns were learned; expect lower on real text. Files: docs/results/F07_thadam-roles_portal_2026-12-14.txt, F07_qwen3.5_4b_portal_2026-12-14.txt. **Owner switched the app to `thadam-roles`** (`.env` LLM_MODEL; start.ps1 run; health ok). The model exists only on machines where it was imported: `ollama create thadam-roles -f <Modelfile>` with FROM the GGUF, RENDERER qwen3.5, PARSER qwen3.5, PARAMETER temperature 0.

**14 Dec, later (v2 training data, DECISIONS C30):** `tools/build_portal_sets_v2.py` -> SYNTHETIC_portal_{train,dev,test}_v2 (1,500/150/300; README_portal_sets_v2.md; `tests/test_portal_sets_v2.py` 14 tests; v1 untouched). `export_lora --version v2`. `eval_roles` now also prints accuracy per language and `wording:seen` / `wording:new` (v2 rows). Kits: `training/v2_qwen3.5-4b/` and `training/v2_qwen3.5-9b/` (same data, new `train_lora.py`: --max-steps memory test, no truncation, 1 epoch, lr 1e-4, adapter saved before GGUF, loader fallback; `GEMINI.md` guide for the 9B laptop, NOT RUN). When results come back: score on v2 test AND v1 test against `thadam-roles` and base qwen3.5:4b (and qwen3.5:9b for the 9B model: needs owner approval to download).

**14 Dec, later still (all fixes, C30e):** prompt **roles-2026.12.14b** (no sample values in the "missed" paragraph). v3 sets (`build_portal_sets_v2 --version v3`; SHA pins in tests/test_portal_sets_v2.py, which now covers v2 and v3) and kits `training/v3_qwen3.5-9b` (GEMINI.md) / `training/v3_qwen3.5-4b`; zips in lab-output. The v2 kits are superseded (do not train on them). The running llm-worker still has the old image (14a) until the next `scripts/start.ps1`; `thadam-roles` was trained on 14a, so check its 14b re-score (docs/results) before restarting. Frames are still Claude's drafts: Tamil speaker review outstanding.

**14 Dec, last (C30f):** F06 spoken-identifier scanner (RULES_VERSION tier1-2026.12.14b; tests/test_spoken.py 33, mutation `tools/mutate_spoken.sh` 9/9; frozen extraction set F1 1.000; lab 2,000 narratives 1.000). test_roles recovery test now uses a case the scanner leaves (no payment word). v3 kits re-exported with it (lora_meta has rules_version) and re-zipped; earlier v3 zips are superseded. `docs/review/`: frame and spoken-word review sheets (218 + 300 rows) and the natural test-set template; `tools/natural_set.py` converts a filled sheet. Waiting on people: Tamil review, natural test set (50 per writer). Running containers still use the old image until `scripts/start.ps1`. Re-score (docs/results/F07_thadam-roles_14b_scanner_2026-12-14.txt, MEASURED): thadam-roles with prompt 14b role F1 0.872 (14a: 0.866); 24 hard rows with the scanner: found F1 0.714 -> 1.000, role accuracy 0.717 -> 0.933. Safe to restart with start.ps1 (owner decision).

**Improvements built 13 Dec (prompt `roles-2026.12.13c`, owner said yes to items 1-5; not scored yet):**
1. IFSC rule (code): an IFSC at most 60 characters from a bank account, in the same sentence, takes the role the model gave that account. `Applied.ifsc_from_account` records it.
2. `host_kind` on each link candidate (`file_sharing`, `bank_or_government`, `payment`) from a PLACEHOLDER host list in `roles.py`, whole host names only. The `.test` entries are SYNTHETIC lab twins and include the frozen set's own evidence and official hosts, so a frozen-set gain from this item is partly built in.
3. Prompt line: "If the complaint says it does not know whose it is, use unknown."
4. `SYSTEM` is static; the random marker is named on the first line of the user message. Time saved: not measured yet.
5. `Applied.drops` gives a reason per dropped item; `eval_roles --json -` logs candidates, raw answers, drops and IFSC rule hits, plus section "4. Checks".
Items 1-3 came from errors seen on the frozen set: measure them on a separate dev set (item 7) before trusting a gain. Changing `PROMPT_VERSION` means old batches marked done are not relabelled (known gap below, item 12).

Remaining F07 improvement items: 6 probe the 24 hard rows with the new log; 7 SYNTHETIC dev set (~40, n-gram overlap checked); 8 two or three fixed contrast examples; 9 per-complaint examples (owner); 10 free memory before timing (ask about `warrant-*` containers); 11 default model (owner); 12 relabel after a prompt change (owner).

**Two things learnt from the real backlog:**
- With Ollama up and no model downloaded, 1,105 complaints were marked `needs_human` (HTTP 404). Fixed: 404 now waits. Those rows are under the old prompt version and were not deleted.
- **Known gap:** after `PROMPT_VERSION` changes, batches whose `llm_label` work item is already `done` (batch 2 on the owner's laptop) are counted as waiting but are never re-queued. Ask the owner before fixing it.

## 6. Next steps, in order

**Owner decision (12 Dec):** test `qwen3.5:4b` on the friend's laptop (RTX 3050), not on the owner's. Also score `qwen3:4b` there, so both are compared on the same machine. Still ask before each download on that machine.

1. Do §3 (check the machine, install, set up Ollama storage, check again) and §4 (`init-env`, `start`, `test`).
2. Fix anything that fails in `.\scripts\test.ps1` and the mutation check:
   ```powershell
   docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_roles.sh
   ```
   Every line must end in "1 failed".
3. With the person's yes to the download (`qwen3:4b`, about 2.5 GB): `ollama pull qwen3:4b`. Then `docker compose stop llm-worker` and score it (about 65 min on CPU; GPU time not known):
   ```powershell
   docker compose build llm-worker
   docker compose run --rm --no-deps -v ./backend/tools:/srv/tools:ro llm-worker python -m tools.eval_roles --model qwen3:4b
   ```
   Run `.\scripts\check-machine.ps1` during the run, and record the "loaded now" GPU share with the results.
4. Ask before downloading `qwen3.5:4b` (3.3 to 4.0 GB). Score it the same way with `--model qwen3.5:4b`.
5. Pick the default by role F1, detection F1 and seconds per complaint on this machine, and set `LLM_MODEL` if it is not `qwen3:4b`. Put the MEASURED numbers, with the machine they came from, in DECISIONS C22, FEATURES (F07 row), README and CLAUDE.md.
6. Write the F07 report in the 7 sections. Be honest about weak role scores if they are weak. Possible next moves:
   - use the model only to recover missed identifiers;
   - few-shot examples taken from outside the test set;
   - llama-server or fine-tuning, which are new tools, so they are the owner's decision.
7. Stop. After the owner says "next": **F08** normalisation, correlation, look-alikes, status labels.

**Update 13 Dec:** steps 1-4 were done on the teammate laptop (both models scored, `docs/results/*rtx2050*`). The F07 improvements run in their own session. **F08 was built in parallel** (owner: "start running the next feature implementation"):
- Migration 0007, `app/correlate.py`, task `thadam.correlate_batch` (main queue, after extraction, in parallel with labelling), `GET /api/v1/indicators/{id}/correlation`. Details: DECISIONS C23, DATABASE_DESIGN §4.3.
- Data files `backend/app/data/public_suffix_list.dat` and `confusables.txt` were downloaded with the owner's yes. Their SHA-256 is pinned in `tests/test_correlate.py`. Never refresh them silently.
- Check it: `tests/test_correlate.py` and the mutation check below (every line "1 failed"):
  ```powershell
  docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_correlate.sh
  ```
  Look-alike score: `python -m tools.eval_lookalike --misses`. Speed: `python -m tools.bench_lookalike 50000` (both in the tests container). Results: `docs/results/F08_lookalikes_2026-12-13.txt`.
- **Gotcha:** for `label % x`, PostgreSQL costs the trigram index above a full table read, and its choice flipped from run to run. `correlate.candidates()` switches full reads off for that one statement. Do not "simplify" it back to one `WHERE ... OR ...`: that took a median of 187 ms against 23 ms at 50,000 domains.
- `tests/conftest.py` stubs `correlate.dispatch` for every test (autouse), so no test sends a real task.
- No screen yet (F15). The brand list and allow-list are PLACEHOLDER, with only SYNTHETIC lab brands seeded.

**F09 built 13 Dec** (after "next" on F08): capture sidecar + egress-proxy. Details: DECISIONS C24, ARCHITECTURE §3 (services, networks), DATABASE_DESIGN §4.4.
- New services: `capture-bus` (redis with ACL), `egress-proxy` (our own standard-library proxy, `capture/egress_proxy/proxy.py`), `capture` (Playwright 1.66, `capture/capture_svc/`). They start with the rest; the egress-proxy follows the switch in the app (lab mode = lab network only; offline = refuses everything).
- Flow: correlation queues one first-seen job per new URL/domain → beat `thadam.capture_tick` every 5 s (collect results, expire overdue jobs, send queued jobs within the rate limits) → capture visits through the proxy and writes files to the `capture_outbox` volume → the worker re-hashes every file into the blob store and **decides the outcome** (`app/capture.classify`).
- Chromium's own sandbox is **on** (owner decision 13 Dec). Docker's default seccomp blocks it, so `capture` uses `capture/seccomp/chromium.json` = Docker's default profile + two rules (namespaces, chroot). A test pins its hash. If the sandbox stops starting on another machine (log line "No usable sandbox!"), ask the owner; do not set `CHROMIUM_SANDBOX=0` silently.
- `.env` needs two new secrets (`CAPTURE_BUS_PASSWORD`, `CAPTURE_BUS_WORKER_PASSWORD`); `init-env.ps1` adds them to an existing `.env`.
- Check it: `test.ps1` starts the capture services in lab mode, runs the live capture tests against the scam lab (`tests/test_capture_live.py`) and then the isolation check inside the capture container (20 checks). Mutation check (every line "1 failed"):
  ```powershell
  docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_capture.sh
  ```
- Lab traps on every scam site (SYNTHETIC): `/trap/loopback` and `/trap/metadata` redirect to addresses the proxy must refuse; `/trap/autopost` tries a POST and a form submit by itself.
- Not done: no System health row for capture, the egress IP is not recorded, real-platform failure patterns are not verified (PLACEHOLDER), no screen yet (F15).

**F10 built 13 Dec** (after "next" on F09): domain intelligence, PS (e) 18 fields. Details: DECISIONS C25, ARCHITECTURE §2 and §6, DATABASE_DESIGN §4.5.
- The 18 PS (e) field names were counted from the official PS PDF (not in the repo; owner's Downloads folder). FEATURES had said 17.
- Flow: correlation queues one first-seen lookup per domain (a URL counts for its host's domain) → beat `thadam.enrich_tick` every 10 s → DNS (dnspython; lab DNS in lab mode), RDAP and WHOIS for the registrable name, IP RDAP and AS name for each resolved address → insert-only snapshots, raw answers as blobs. The 18 fields are built when read: `GET /api/v1/domains/{id}/intel` (POST asks for a fresh lookup).
- Own RDAP/WHOIS code (`app/enrich.py`), not the D1 libraries (owner decision). `dnspython==2.9.2` added (owner approved the download).
- RDAP, IP RDAP and WHOIS go through the egress-proxy on the internal network `lookup_proxy`; WHOIS uses a CONNECT tunnel to port 43, which the proxy allows only for tags starting `whois-`. The worker also joined the `lab` network (for the lab DNS).
- Switches `DNS_ONLINE`, `RDAP_ONLINE`, `WHOIS_ONLINE`: off. Online RDAP/WHOIS are **not built** (they need the IANA bootstrap files: a download, owner approval) and are recorded as `not_built` (Unknown).
- Lab additions (SYNTHETIC): IP RDAP and AS records for the lab network, `green-garden-tips.test` whose WHOIS disagrees with RDAP (creation date, registrar), `festival-deals-shop.test` behind a lab CDN name. The lab WHOIS now writes EPP status words as real servers do (`clientTransferProhibited`).
- Check it: `tests/test_enrich_rules.py`, `test_enrich_flow.py`, and `test_enrich_live.py` (real lookups against the lab through the proxy, run by `test.ps1`). Mutation check (every line must fail at least one test):
  ```powershell
  docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_enrich.sh
  ```
- `tests/conftest.py` stubs `enrich.dispatch` (autouse).
- Measured 13 Dec: full `test.ps1` backend 815 passed, isolation 20/20, UI 69; mutation 21/21; 20 lab domains looked up in 4.7 s. Results: `docs/results/F10_domain_intel_2026-12-13.txt`.
- Not done: screen (F15); online RDAP/WHOIS (bootstrap files); a System health row; MaxMind/GeoIP left out; the worker can still reach the internet directly on `egress`, so "only through the proxy" is our code's promise, not the network's.

**F11 built 13 Dec** (after "next" on F10): the rule engine, PS (j). Details: DECISIONS C26, DATABASE_DESIGN §4.7 and §7, ARCHITECTURE S7 and API rows.
- Owner decisions (13 Dec): config in **JSON** (no new package); the 31 rules without a detector **count as UNKNOWN** with "detector not built yet (Fxx)"; seed values are PLACEHOLDER; draft (Admin) + activate (Reviewer, not the author) is part of F11.
- Two modules. `app/scoring.py` is the pure scorer: no database, no clock, no model; exact fractions; 44 rules (PS lists, A16) with 13 detectors on F08-F10 facts; `SEED_CONFIG`; `SCORER_VERSION` = hash of this file. `app/score.py` gathers the input snapshot, stores it as a blob, writes `app.score_run` + 44 `app.flag_result` rows, and `verify_run()` recomputes a stored run exactly.
- Seed v1 is frozen in `backend/app/data/rule_config_v1.json`; migration 0010 reads that file and a test pins its hash. **Changing `SEED_CONFIG` breaks that test on purpose**: a real change is a new config version (POST /rule-configs + activate), never an edit to v1.
- **Changing `app/scoring.py` changes `SCORER_VERSION`**, and `verify_run()` then reports old runs as "scored by another version" instead of replaying them. Keep old scorer files (or tags) if old runs must replay after a change.
- Re-score triggers: first seen (correlation), a finished lookup (the domain + its URLs), a finished capture (the site + its domain), an analyst request (one per hour), a new active config (every website already scored). Beat `thadam.score_tick` every 10 s. `tests/conftest.py` stubs `score.dispatch` (autouse).
- Check it: `tests/test_scoring_rules.py` (pure, fast), `test_score_flow.py`, `test_score_live.py` (lab, run by `test.ps1`). Mutation check (every line must fail at least one test):
  ```powershell
  docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_score.sh
  ```
- Measured 13 Dec: full `test.ps1` backend 974 passed, isolation 20/20, UI 69; mutation 40/40 (after 4 tests were added for the first-pass survivors); 20 lab websites scored in 1.66 s. Results: `docs/results/F11_rule_engine_2026-12-13.txt`.
- Not done: screen (F15); `what-if` and `backtest` (F27); detectors for 31 rules (F16 blacklists, F17 payments, F19 content); the model's paraphrase of a flag (F18); human confirmation of a flag (F12); Tamil titles and reasons are drafts.

**F12 built 13 Dec** (after "next" on F11): human verification and maker-checker, PS (l). Details: DECISIONS C27, DATABASE_DESIGN §4.8, ARCHITECTURE S10 and the Review API row.
- Owner decisions (13 Dec): the AI-proposal table exists but stays empty until F20, so accept / reject / modify answer 409 `no_ai_classification`; Website Type only (Fraud Type list pending); the notice part of the trigger moves to F14; Analysts or Reviewers decide, a different Reviewer approves.
- Migration 0011, `app/review.py`, `app/review_api.py`. Records (complaint x website named in it) are created by correlation. The trigger `app.enforce_maker_checker()` works out the maker itself, needs the checker = the transaction user (`app.user_id`, set by the API on every request), an active Reviewer who made no state-changing decision on the record since its last approval. Decisions and flag confirmations must also be in the transaction user's name. F11 config activation now writes an approval row through the same trigger.
- **Gotcha:** `SELECT ... FOR UPDATE/SHARE` needs UPDATE rights, which the app role does not have on insert-only tables. `review.py` uses an advisory lock per record instead.
- **Gotcha (tests):** signing the same person in twice inside one 30 s TOTP step is refused (replay guard). `as_user()` in `tests/test_review_flow.py` moves the test clock 30 s first.
- Check it: `tests/test_review_flow.py` (51 tests, including direct-SQL attacks on the trigger). Mutation check (every line must fail at least one test):
  ```powershell
  docker compose --profile test run --rm --no-deps -v ./backend/tools:/scratch:ro tests sh /scratch/mutate_review.sh
  ```
- Measured 13 Dec: full `test.ps1` backend 1025 passed, isolation 20/20, UI 69; mutation 20/20. Results: `docs/results/F12_review_2026-12-13.txt`.
- Added 13 Dec (owner's list): Fraud Type, migration 0012 (`gov.fraud_category` 6, `gov.fraud_type` 23 + `category_undetermined`, PLACEHOLDER), `GET /fraud-types`, `fraud_type` on decisions (accept takes the AI's; modify / select another may set one; others refused, also by CHECK). C27 (a)-(l) all ACCEPTED; Tamil website type labels accepted as they are. Measured: full `test.ps1` backend 1033 passed, isolation 20/20, UI 69; mutation 24/24.
- Not done: screens (F15); AI proposals (F20); notices and their maker-checker (F14). Two layers that only back each other up (the API role check and the trigger refuse an Analyst checker; the API and the trigger both refuse confirming an Unknown flag), so a mutation of just one layer is not caught by design.

**F13 built 15 Dec.** The owner said on 15 Dec: "Finish till F22 i give you all permission and say me once you finish each feature just push it to github." So F13-F22 go on without a stop between features, and each one is committed and pushed.
- Evidence bundle, PS (n): migration 0014, `app/evidence.py`, `app/evidence_api.py`, `app/wacz.py`, `app/bundlecheck.py` (standard library only: copy this one file to another PC and run `python bundlecheck.py bundle.zip`). Decisions: C31.
- Check it: `tests/test_evidence.py`; mutation check `sh /scratch/mutate_evidence.sh` (same command as the others). Results: `docs/results/F13_evidence_2026-12-15.txt`.
- Not done: payment items 7-10 (F17), the s.63 certificate draft (P3), opening the WACZ in an outside viewer.

**F14 built 15 Dec.** Draft Section 79(3)(b) notice, PS (o): migration 0015, `app/notice.py` (rules), `app/notice_api.py`, `app/noticedoc.py` (the document), service `doc-worker`. Decisions: C32.
- Check it: `tests/test_notice.py` (runs the real LibreOffice in the tests image); mutation check `sh /scratch/mutate_notice.sh`. Results: `docs/results/F14_notice_2026-12-15.txt`.
- The `test` image is now built on the `docs` image (it needs LibreOffice), so the first build downloads 131 MB.

**F15 built 15 Dec.** Screens Triage queue and Case view: `frontend/src/pages/{QueuePage,CasePage,EvidenceTab}.tsx`, `frontend/src/cases.ts` (API calls), `app/triage_api.py`. Decisions: C33; what each part shows: `docs/wireframes/03-queue.md`, `04-case.md`.
- Check it: UI tests `frontend/src/test/cases.test.tsx`, API `tests/test_triage.py`, speed `python -m tools.bench_queue 50000` (tests container). Results: `docs/results/F15_screens_2026-12-15.txt`.
- To see it with data: `scripts/start.ps1`, choose Lab on System health, `scripts/seed-demo.ps1`, `scripts/lab-ncrp.ps1 -Seed 7 -Rows 60`, sign in as `demo.analyst1`, upload the CSV from `lab-output` in Intake.

**F16 built 16 Dec.** Blacklist checks, PS (f): migration 0016, `app/intel.py` (reading lists, checking, the five states), `app/intel_api.py`, beat `thadam.intel_tick` 30 s; screens `BlacklistBox.tsx` (case view, Domain) and `BlacklistsPage.tsx` (Admin). Decisions: C34.
- Check it: `tests/test_intel.py`, `tests/test_intel_live.py` (lab), mutation `sh /scratch/mutate_intel.sh`. Results: `docs/results/F16_blacklist_2026-12-16.txt`.
- Needed from the owner: which internet feeds may be used (terms), or a list file from the Wing.

**F17 built 16 Dec (backend).** Payment analysis, PS (g): migration 0017, `app/payments.py` (reads the saved files), `app/payrules.py` (the 16 red flags and I03), `app/payflow.py` (queue, storage, facts for the score), task `thadam.payment_tick` in the `doc-worker`. Shipped rule set v2: `app/data/rule_config_v2.json`. Decisions: C35.
- Check it: `tests/test_payments.py`, `test_payflow.py`, `test_payments_live.py` (lab), mutation `sh /scratch/mutate_payments.sh`. Results: `docs/results/F17_payments_2026-12-16.txt`.
- Needed from the owner: the RBI list of authorised payment aggregators and the I4C watch list. Until then a real gateway is "Requires Verification".

**F18 built 16 Dec.** Payment risk panel, PS (h): `app/payreport.py`, `app/payreport_api.py` (`GET /websites/{id}/payment`, `.csv`), `app/sheets.py` (safe cells), screen `PaymentTab.tsx` (Case view, Payment) with the shared `FlagTable.tsx`. Decisions: C36.
- Check it: `tests/test_payreport.py`, UI `payment.test.tsx`, mutation `sh /scratch/mutate_payreport.sh`. Results: `docs/results/F18_payment_panel_2026-12-16.txt`.

**F19 built 16 Dec.** Website risk profile, PS (i): migration 0018, `app/content.py` (what the page says and asks for), `app/contentrules.py` (the rules), `app/contentflow.py` (queue, storage, facts), `app/riskprofile.py` (`GET /websites/{id}/risk-profile`), task `thadam.content_tick` in the `doc-worker`, shipped rule set v3 `app/data/rule_config_v3.json`. Screen: Case view, Reasons, button "All 37 checks" (`RiskProfileTable.tsx`). Decisions: C37.
- Check it: `tests/test_content.py`, `test_content_flow.py`, `test_content_live.py` (lab), UI `profile.test.tsx`, mutation `sh /scratch/mutate_content.sh`. Results: `docs/results/F19_risk_profile_2026-12-16.txt`.
- Known limit: the automatic visit uses the desktop profile, so a page that shows its scam only to phones (the lab's `green-garden-tips.test`) looks harmless. The phone profile (`android_in`) sees it; visiting every website both ways is not built.
- Needed from the Wing: a check of the word lists in `app/content.py` (claims, urgency, guaranteed returns, secrets asked for) in English and Tamil.

**F20 built 16 Dec.** Website type suggestion, PS (k): migration 0019, `app/classify.py` (facts, prompt, checks), `app/classifyflow.py` (queue, storage), `app/classify_api.py` (`GET/POST /records/{id}/suggestion`), task in the `llm-worker` (which now reads the evidence folder, read-only). Screen: Case view, Review. Decisions: C38.
- Check it: `tests/test_classify.py`, `test_classify_flow.py`, UI `suggestion.test.tsx`, mutation `sh /scratch/mutate_classify.sh`. Score a model: `python -m tools.eval_classify --split test [--attack]` in the `llm-worker`. Results: `docs/results/F20_classify_2026-12-16.txt`.
- The labelled set is SYNTHETIC and written by the author of THADAM: it says nothing about real websites.

**F21 built 16 Dec.** The PS section C record: `app/output.py` (24 fields, Action Recommended, CSV, XLSX), `app/output_api.py` (`GET /records/{id}/output`, `GET /output-records.csv|.xlsx`). No migration. Screens: Case view, Record; Triage queue, Download. Decisions: C39.
- Check it: `tests/test_output.py`, UI `output.test.tsx`, mutation `sh /scratch/mutate_output.sh`. Results: `docs/results/F21_output_2026-12-16.txt`.

**Drafts of the next features** (not in the app): `lab-output/wip_F18_F20/` (git-ignored, this laptop only): `draft18/`, `draft19/`, `draft20/` with `wire18.py`, `wire19.py`, `wire20.py` (argument: `backend`). Then F21 and F22.

**F22 built 16 Dec (PARTIAL).** Campaigns: `app/campaign.py`, `app/campaign_api.py` (`/campaigns*`), migration 0020, screen `CampaignsPage.tsx`. Check it: `tests/test_campaign.py`, UI `campaign.test.tsx`, mutation `sh /scratch/mutate_campaign.sh`. Favicon matching not built; the certificate serial is recorded from this version on. The lab NCRP file picks payment IDs at random, so it puts most lab sites into one campaign. Open: should one complaint be enough to join two websites (today yes)? Model: `thadam-roles` imported on the owner's laptop 16 Dec.

**F23 DONE 17 Dec (C41):** migration 0021, `app/monitor.py`, `app/monitor_api.py`, beat `thadam.monitor_tick` 30 s, Monitoring screen + watch box on the case view (Domain part). **F24 DONE 17 Dec (C42):** migration 0022, leads written by `campaign.regroup`, shown on the Campaigns screen. Next: F25 certificate draft. **F25 DONE 17 Dec (C43):** certificate draft + Verify a bundle screen. **F27 DONE 17 Dec (C45):** back-test + reachability check + Rules screen. **F28 DONE 17 Dec (C46):** investigator, own loop, 7 read-only tools, 12 steps, trace. **F29 DONE 17 Dec (C47):** Notices list + Audit log; template editing not built. **F26 DONE 17 Dec (C44):** injection suite, 6/40 -> 0/40.

## 7. Open questions for the owner
- F14: **the BNS / IT Act table (A12) is not in the project files.** Please send it again; until then the officer types the provisions. Also needed from the Wing or counsel: office name and address, response period, the direction's wording, and a Tamil speaker's check of the notice text.
- F11: the seed weights, levels (25/50/75), hard rules (D07, P08 → at least High) and parameters (90 days, 30 days, 2 complaints, 1 neighbour) are PLACEHOLDER starting values. The Wing should set them (a new config version; v1 stays as it is).
- F11: C26 (c), (d), (e), (h) PROPOSED.
- F11: the Tamil rule titles and reasons need a Tamil speaker's review.
- F12: whether the Wing's NCRP list differs from the owner's Fraud Type list; the Tamil fraud type labels are drafts.

- F08: the real brand list (names, genuine sites, keywords) and the allow-list. Both are PLACEHOLDER; only SYNTHETIC lab brands are seeded.
- F08: the look-alike thresholds (2 edits, Jaro-Winkler 0.90, short name = 5 letters or fewer) are starting values tuned on a SYNTHETIC set only.
- F09: C24 (outcome rules, certificate check, job design, rate limits). PROPOSED; only (d), the sandbox, is decided.
- F09: the failure-page patterns (`cfg.capture_pattern`) are PLACEHOLDER, written for the SYNTHETIC lab only. Real platforms (Instagram, Facebook, Telegram, X) need checking before online use, which also needs the owner to switch `CAPTURE_ONLINE` on.
- F10: C25 (b–h) PROPOSED; (a) own code + dnspython is decided.
- F10: the CDN list (`cfg.cdn_marker`) and the privacy-service words are PLACEHOLDER (lab entry SYNTHETIC; 9 CDN names from general knowledge).
- F10: online RDAP/WHOIS need the IANA bootstrap files (`dns.json`, `ipv4.json`, `ipv6.json`, `asn.json` from data.iana.org): download only with the owner's yes.
- F10: should the worker leave the `egress` network (so the proxy is enforced by the network)? Today online DNS goes straight from the worker to the resolver; leaving `egress` means a DNS forwarder behind the proxy (a design change).

- C22 (e–g): the trust rules for model answers, storage, and behaviour when the runtime is down. PROPOSED.
- C21 (e–g): the F06 extraction choices. PROPOSED.
- CSV upload limit: 50 MB.
- B8: the api's outbound route.
- D14: Tailwind and shadcn deferred.
- A Tamil review of the SYNTHETIC eval sets (drafts by Claude). Hindi was removed on 14 Dec (owner).

**15 Dec (v3 4B LoRA scored):** teammate's v3 LoRA imported as Ollama `thadam-roles-v3-4b` (files in untracked `THADAM_Qwen3.5_4B_v3_artifacts/`, not git-ignored yet). docs/results/F07_thadam-roles-v3-4b_2026-12-15.txt: v1 test role F1 0.871 (first LoRA 0.872: no gain); v3 test 0.828 against 0.844 for `thadam-roles` on the same rows (borderline, 95% interval by complaint just includes zero). No gain from v3 training: keep `thadam-roles`. Biggest shared mistake: evidence_link labelled scam_site. Both models fill "missed" (v3 training answers were always empty) (not a pipeline fault, see the results file); option: stop asking for "missed" now that code reads spoken forms (owner decision). App still uses `thadam-roles`. Docker Desktop 4.81 failed to start once (stale socket `%LOCALAPPDATA%\Docker\run\dockerInference`; deleting it fixed it).
