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

## 3. Machine and setup facts (dev laptop)

- Windows 11, 32 GB RAM, Intel Arc iGPU (no NVIDIA), Docker Desktop on WSL2. The C: drive is nearly full, so keep big files on E:.
- Python 3.12 runs only inside the containers. The host Python 3.14 is for small helper scripts only.
- Frontend builds and tests run only inside the `node:22.24.0` image (part of the Docker build). The host Node 20 is too old.
- **Ollama 0.40.22** is installed for the user (`%LOCALAPPDATA%\Programs\Ollama`).
  - Models are in `E:\Ollama\models`. Setting the `OLLAMA_MODELS` environment variable alone was **ignored**: it took effect only after the owner set **Model location** in the Ollama app's Settings.
  - `OLLAMA_NO_CLOUD=1` is in effect: the server log shows `OLLAMA_NO_CLOUD:true`.
  - Ollama listens only on 127.0.0.1:11434. Containers still reach it at `http://host.docker.internal:11434` (MEASURED 12 Dec: HTTP 200 from the llm-worker container), so no firewall or bind change is needed.
- **Model downloaded:** `qwen3:4b`, 2,497,293,931 bytes, Q4_K_M, digest `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7`. Its bundled licence text is Apache 2.0.
- **Not downloaded yet:** `qwen3.5:4b` (3.3 to 4.0 GB). It needs the owner's approval first.

## 4. Running it

```powershell
.\scripts\init-env.ps1     # once: creates .env with fresh keys (git-ignored)
.\scripts\start.ps1        # builds and starts everything; System health at http://127.0.0.1:8080
.\scripts\seed-demo.ps1    # SYNTHETIC demo accounts -> demo-accounts.txt (git-ignored)
.\scripts\test.ps1         # UI + backend tests on throwaway databases
.\scripts\start.ps1 -Lab   # lab mode with the SYNTHETIC scam lab
```

Gotchas:
- After changing backend code, rebuild before running tools in a service container: `docker compose build llm-worker` (or `start.ps1`). Mounting `backend/tools` alone does not update `app/`.
- The container user cannot write to bind mounts. Write output to stdout and redirect it on the host.
- In Git Bash, put `MSYS_NO_PATHCONV=1` before `docker compose ... -v` commands. PowerShell does not need it.
- `start.ps1` also starts `llm-worker`. It will then begin on the backlog of **20,037** waiting complaints (SYNTHETIC lab files). At about 30 s each on this CPU, that would take about 7 days (ESTIMATED). Run `docker compose stop llm-worker` when you need the laptop, and always during a scoring run.

## 5. Where F07 stands (local model adapter, role labelling and recovery): PARTIAL

**Built** (see the CLAUDE.md status line and DECISIONS C22):
- migration 0006;
- `backend/app/llm.py`, `backend/app/roles.py` and the `llm-worker` service;
- roles in `GET /revisions/{id}/indicators`;
- the System health row "Waiting for AI suggestions" (EN/TA);
- the frozen SYNTHETIC role set (120 narratives) and `backend/tools/eval_roles.py`.

**Tests last run:**
- Full `test.ps1` before the two late fixes: backend 500 passed, UI 69 passed, audit chain `t|72`. The mutation check caught 6 of 6.
- **Two late fixes** (prompt now `roles-2026.12.13b`). Reading the model's answers on the first 3 eval rows showed correct labels being thrown away:
  - each candidate is now shown with `as_written`, its words in the narrative;
  - a label may quote the listed value itself;
  - a listed indicator returned under "missed" keeps its role.
- After these fixes, only `test_roles.py` and `test_extract.py` were re-run: 139 passed. **The full `test.ps1` and the mutation check (`backend/tools/mutate_roles.sh`, now 7 mutations) were not re-run after the fixes.**

**Real-model results so far** (MEASURED, qwen3:4b, CPU):
- First 3 narratives, prompt version a: all answers usable on the first try, about 29 s each. Role micro F1 0.421 on only 12 items.
- A full 120-row run with prompt b was in progress when this note was written. Its output was in a temporary file, **not in the repo**. Re-run it.

## 6. Next steps, in order

1. Run `.\scripts\test.ps1` and the mutation check; fix anything that fails.
2. `docker compose stop llm-worker`, then score qwen3:4b on all 120 narratives (about 65 min):
   ```powershell
   docker compose build llm-worker
   docker compose run --rm --no-deps -v ./backend/tools:/srv/tools:ro llm-worker python -m tools.eval_roles --model qwen3:4b
   ```
3. Ask the owner to approve the `qwen3.5:4b` download (3.3 to 4.0 GB, Ollama library, into `E:\Ollama\models`). Then `ollama pull qwen3.5:4b` and score it the same way with `--model qwen3.5:4b`.
4. Pick the default model by F1 and time per complaint. Put the MEASURED numbers in DECISIONS C22, FEATURES (F07 row), README and CLAUDE.md.
5. Decide with the owner whether `llm-worker` should work through the 20,037-row backlog, and when.
6. Write the F07 report in the 7 sections. Be honest about weak role scores if they are weak. Possible next moves:
   - use the model only to recover missed identifiers;
   - few-shot examples taken from outside the test set;
   - fine-tuning, which needs new tools and a training set, so it is the owner's decision.
7. Stop. After the owner says "next": **F08** normalisation, correlation, look-alikes, status labels.

## 7. Open questions for the owner

- C22 (e–g): the trust rules for model answers, storage, and behaviour when the runtime is down. PROPOSED.
- C21 (e–g): the F06 extraction choices. PROPOSED.
- CSV upload limit: 50 MB.
- B8: the api's outbound route.
- D14: Tailwind and shadcn deferred.
- A Tamil and Hindi review of the SYNTHETIC eval sets (drafts by Claude).
