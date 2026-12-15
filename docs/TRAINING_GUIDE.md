# Training guide: F07 role labeller, LoRA on an RTX 3050 6 GB

Status 14 Dec 2026: **NOT RUN.** The data and the export are built and checked (below). The training script has
not been run by the team: the dev laptop has no NVIDIA GPU. Every time or memory figure here is **ESTIMATED**
until a run record exists. Written so that a person or a coding assistant (Codex) can follow it step by step.

## 1. What is being trained, and what is not

- The model does one job (DECISIONS C22, C29): it gets a complaint narrative, a list of candidate identifiers found
  by the rules, and sometimes a form block of portal fields. For each candidate it gives a role (scam_site,
  scam_contact, payment_destination, victim_own, legitimate_reference, evidence_link, unknown) with evidence
  copied from the text. It can also list identifiers the rules missed (e.g. a number written in words).
- It never scores, never decides the final label, and never sees the victim's own details (code removes them).
- Identifiers the victim typed into a portal field get their role from **code**, not the model. The training
  answers therefore never label those; they are not in the candidate list the model sees.

## 2. The data (all on the dev laptop; nothing here is real complaint data)

| File | Rows | What |
|---|---|---|
| `backend/tools/data/SYNTHETIC_portal_train_v1.jsonl` | 1,000 | training |
| `backend/tools/data/SYNTHETIC_portal_dev_v1.jsonl` | 100 | checked during training |
| `backend/tools/data/SYNTHETIC_portal_test_v1.jsonl` | 200 | **never trained on**; the score after training |
| `training/data/lora_train.jsonl`, `lora_dev.jsonl` | 1,000 / 100 | the same rows as chat examples |

Each set: English, Tamil and Tanglish a third each; no form / partial form / full form a third each; kinds:
composed (2-3 sentences), hard (one identifier written in words), injection (an instruction aimed at the AI;
the labels ignore it). Details and limits: `backend/tools/data/README_portal_sets.md`. Most important limit:
all splits use the same sentence frames, so the test score shows how well the model handles **new values and
new forms**, not new wording. A score on real complaints will be lower (ESTIMATED; not measured).

Some URL values come from the owner's public scam list (`indian_scam_dataset.csv`). They are text only. **Never
open them in a browser.** URLs with an `@`, `%40` or a query string were left out (some carried a person's
e-mail address).

To rebuild (dev laptop, tests container, owner lists copied into a folder mounted at `/owner`):

```powershell
docker compose --profile test run --rm --no-deps -v "$PWD\backend\tools:/srv/tools" -v "<folder with the two owner csv files>:/owner:ro" tests python -m tools.build_portal_sets --write
docker compose --profile test run --rm --no-deps -v "$PWD\backend\tools:/srv/tools:ro" -v "$PWD\training\data:/out" tests python -m tools.export_lora --out /out
```

The export puts every answer through the app's own checker (`roles.parse` + `roles.apply`) and stops on any
drop. Measured 14 Dec: 1,000 + 100 examples, 0 drops; characters per example median 4,152, max 5,055.
Prompts carry a random marker, so `lora_*.jsonl` differ byte-for-byte on each export; `lora_meta.json` records
the source sets' SHA-256.

## 3. On the friend's laptop (RTX 3050 6 GB)

Ask the THADAM owner first: this installs new tools and downloads a base model (about 8 GB in total, ESTIMATED).

1. NVIDIA driver recent enough for CUDA 12.x; check with `nvidia-smi` and write down the driver and VRAM.
2. Python 3.11 or 3.12 in a new virtual environment (WSL2 Ubuntu is the easiest route for Unsloth on Windows).
3. `pip install unsloth` (it brings torch, transformers, trl, datasets, peft, bitsandbytes). Write down
   `pip freeze > training/out/pip_freeze.txt` for the run record.
4. Copy the `training/` folder (with `data/`) to the laptop. Do not copy anything else from the repo.
5. Check lengths first (downloads the base model, no training):
   `python train_lora.py --check-only`
   It prints the token count per example. If any example is longer than 3,072 tokens, stop and tell the team.
6. Train: `python train_lora.py`
   Settings: 4-bit base (QLoRA), rank 16, alpha 16, all attention and MLP projections, batch 1 x 8
   accumulation, 2 epochs (250 steps), learning rate 2e-4, 8-bit AdamW, loss only on the answer.
   ESTIMATED: 4.5-5.5 GB VRAM, 1-3 hours. If it runs out of memory: `--max-len 2560` first (only if step 5
   showed every example fits), then `--rank 8`.
7. Output: `out/gguf/*q4_k_m.gguf` (the model for Ollama), `out/adapter/` (LoRA weights) and
   `out/run_record.json` (settings, loss, time, peak VRAM). Bring all three back.

Base model: the script defaults to `unsloth/Qwen3-4B`. It must be the same base as the `qwen3:4b` the app scores
against. Check `ollama show qwen3:4b` on the dev laptop before training and tell the person training if it
differs. Licence: Qwen3 is Apache-2.0 (owner accepted the model, C22).

## 4. Back on the dev laptop: load and score

```powershell
# training\Modelfile has one line: FROM ./thadam-roles-q4_k_m.gguf  (plus temperature 0)
ollama create thadam-roles -f training\Modelfile
```

Score the base model and the trained one on the **same** test set, same prompt version (llm-worker stopped
first, as in docs/HANDOFF.md):

```powershell
docker compose run --rm --no-deps -v "$PWD\backend\tools:/srv/tools:ro" llm-worker python -m tools.eval_roles --model qwen3:4b --set tools/data/SYNTHETIC_portal_test_v1.jsonl
docker compose run --rm --no-deps -v "$PWD\backend\tools:/srv/tools:ro" llm-worker python -m tools.eval_roles --model thadam-roles --set tools/data/SYNTHETIC_portal_test_v1.jsonl
```

The report gives role F1 overall and per case (`case:no_form`, `case:partial`, `case:full`), the count of
identifiers given their role by the form (code, not scored), answers usable on the first try and seconds per
complaint. Also run the old frozen set (`SYNTHETIC_role_eval_v2.jsonl`, no `--set`) to check nothing got worse.
Save both outputs under `docs/results/` with the date. Only then decide (owner) whether the app uses the trained
model; changing `THADAM_LLM_MODEL` is a decision, not a test.

## 5. What not to do

- Do not train on the test set or on `SYNTHETIC_role_eval_v2.jsonl` (both are for scoring).
- Do not add real complaint text, even "anonymised" (real-data gate, CLAUDE.md).
- Do not change the SYSTEM prompt in the examples: the app sends that exact text; a different one at training
  time makes the trained model worse in the app.
- Do not use a model that thinks aloud for the app; the app turns thinking off.
