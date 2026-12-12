# Handoff: how a new Claude session continues THADAM

Written 12 Dec 2026 (evening), in the middle of **F07**. Read this file first, then the files in "Read in this order".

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

THADAM was built on the owner's laptop (Intel CPU, no NVIDIA, 32 GB RAM). It is now expected to run on **a teammate's laptop: 16 GB RAM and an RTX 3050**. Do not assume either machine. The person you are talking to may be the owner or a teammate. The owner's rules apply either way; decisions marked "owner" go to the owner.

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
.\scripts\start.ps1 -Lab   # lab mode with the SYNTHETIC scam lab
.\scripts\lab-ncrp.ps1 -Seed 1 -Rows 200   # SYNTHETIC NCRP file (CSV + XLSX) in .\lab-output, to upload on the Intake screen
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

## 7. Open questions for the owner

- C22 (e–g): the trust rules for model answers, storage, and behaviour when the runtime is down. PROPOSED.
- C21 (e–g): the F06 extraction choices. PROPOSED.
- CSV upload limit: 50 MB.
- B8: the api's outbound route.
- D14: Tailwind and shadcn deferred.
- A Tamil and Hindi review of the SYNTHETIC eval sets (drafts by Claude).
