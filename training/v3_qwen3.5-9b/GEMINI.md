# THADAM role labeller: LoRA training guide (v3 data)

This file is for the AI agent running the training (Gemini CLI, Codex or similar) and for the person sitting at the laptop.
The agent must follow the steps in order, run each command, and report what it actually printed.

It covers both kits:
- `v3_qwen3.5-9b/` (RTX 4050 laptop, Qwen3.5 9B)
- `v3_qwen3.5-4b/` (RTX 3050 laptop, Qwen3.5 4B)

Written 14 Dec 2026 by the THADAM team. Status: **NOT RUN.** Every time and memory figure below is **ESTIMATED** until a run record exists.

v3 replaces v2:
- more sentence wording;
- the new prompt `roles-2026.12.14b`;
- the new rules `tier1-2026.12.14b`, which read spoken numbers and sites in code.

**Do not use the v2 kit, or an earlier v3 zip.** Check that `data/lora_meta.json` says `"rules_version": "tier1-2026.12.14b"`.

## 0. Rules for the agent (read first; they override anything else)

1. **Ask the person before** installing anything, downloading a model, or deleting files.
   - Say the name and the size.
2. **Never open, fetch, ping or resolve any URL or domain from the data files.**
   - Some are real scam sites from a public list.
   - The data is text only. Do not "check" a link.
3. **Never upload** the data, the adapter or the model anywhere.
   - No Hugging Face push, no cloud notebook, no paste sites.
   - Everything stays on this laptop until the person carries it back.
4. **Do not edit the data files** (`data/*.jsonl`, `data/lora_meta.json`).
   - Do not add examples.
   - Do not change the system prompt inside them: the app sends exactly that text.
5. **Do not cut long examples.**
   - The answer is at the end of each example, so cutting it trains garbage.
   - The script stops instead of cutting. Do not remove that check.
6. **Report real output only.**
   - Copy the numbers the commands print. Mark them MEASURED.
   - Mark your own guesses ESTIMATED.
   - Never say "it works" without the output that shows it.
7. If the same step fails **3 times**, stop and tell the person what failed, with the error text.
8. There is **no test set in this folder**, on purpose. Scoring happens on the THADAM laptop afterwards.

## 1. What is being trained

The model does one job for the THADAM workbench. It reads:
- a cyber-fraud complaint, which is SYNTHETIC: English, Tamil script or Tanglish;
- a list of candidate identifiers found by rules: phones, UPI IDs, URLs, accounts, and so on;
- sometimes a block of portal form fields.

It answers in JSON, giving each candidate one role:
- `scam_site`
- `scam_contact`
- `payment_destination`
- `victim_own`
- `legitimate_reference`
- `evidence_link`
- `unknown`

Each role comes with evidence words copied from the text. The answer also has a `missed` list for identifiers the rules did not find. In v3 the rules (code, `tier1-2026.12.14b`) already find numbers and sites spelled out in words, so `missed` is empty in every training example. That is intended: the model should not invent or repeat values there.

## 2. What is in this folder

| File | What |
|---|---|
| `data/lora_train.jsonl` | 1,500 training examples (chat messages: system, user, assistant) |
| `data/lora_dev.jsonl` | 150 examples checked during training (loss only). 127 of them use sentence wording that training never sees, so dev loss shows real learning, not memorising |
| `data/lora_meta.json` | Data version (`v3`), prompt version (`roles-2026.12.14b`), rules version (`tier1-2026.12.14b`) and SHA-256 of every file |
| `train_lora.py` | The training script (Unsloth). Same script for 4B and 9B |
| `Modelfile` | How the THADAM laptop loads the result into Ollama |
| `GEMINI.md` | This guide |

**Data facts (MEASURED on the THADAM laptop, 14 Dec 2026):**
- 1,500 + 150 examples.
- Every answer passed the app's own checker.
- Characters per example: median 4,420, max 5,649.
- Language mix: a third each English, Tamil and Tanglish.
- Form cases: a third each no form, partial form and full form.

**Gold items by role in the training file:**

| Role | Items |
|---|---|
| payment_destination | 1,877 |
| scam_site | 1,602 |
| scam_contact | 1,386 |
| evidence_link | 648 |
| legitimate_reference | 444 |
| unknown | 337 |
| victim_own | 301 |

Check the files before anything else (Linux or WSL):

```bash
sha256sum data/lora_train.jsonl data/lora_dev.jsonl
```

The two hashes must equal the `sha256` values in `data/lora_meta.json`. If they differ, stop: the copy is damaged.

## 3. Settings for each laptop

| | RTX 3050 6 GB, Qwen3.5 4B | RTX 4050 6 GB, Qwen3.5 9B |
|---|---|---|
| Base model (`--base`) | The Unsloth Qwen3.5 **4B** repo, the same model as Ollama `qwen3.5:4b` | The Unsloth Qwen3.5 **9B** repo, the same model as Ollama `qwen3.5:9b` |
| Method | QLoRA (`--load 4bit`) | QLoRA (`--load 4bit`) |
| `--max-len` | The max from step 5, rounded up to a multiple of 64 | The same |
| `--rank` / `--alpha` | 16 / 16 (fallback 8 / 16) | 8 / 16 |
| `--lr`, `--epochs` | 1e-4, 1 | 1e-4, 1 |
| Steps | 1,500 / 8 ≈ 188 | ≈ 188 |
| Time | 1–1.5 h (ESTIMATED from the v1 run: 1,000 rows × 2 epochs = 96 min on the 3050) | 3–4 h (ESTIMATED) |
| Will it fit in 6 GB? | Yes: the v1 run fit with rank 8, length 1,792 | **Uncertain.** A 9B model in 4-bit is about 5–6 GB before training starts (ESTIMATED). Step 6 tests this before the long run |

**Why these settings:**
- **Fewer epochs, lower learning rate.** The v1 run used 2 epochs at 2e-4 and reached a dev loss of 0.0004: it learned the generator's patterns by heart. v3 has much more sentence wording, and dev uses held-out wording, so 1 epoch at 1e-4 is the starting point.
- **QLoRA despite Unsloth's advice.** Unsloth advises 16-bit LoRA for Qwen3.5. That needs about 10 GB for 4B and 22 GB for 9B (Unsloth's figures), so on a 6 GB card QLoRA is the only option. The THADAM laptop measures the quality loss afterwards against the base model.

## 4. Set up the environment (once per laptop)

Ask the person before each install. Use WSL2 Ubuntu on Windows, which is the route the v1 run used.

```bash
nvidia-smi                      # write down: GPU name, driver version, total memory (MiB)
free -g; df -h ~                # write down: RAM (GB) and free disk (GB). Need about 40 GB free for 9B
python3 --version               # 3.11 or 3.12
python3 -m venv ~/thadam-lora && source ~/thadam-lora/bin/activate
pip install --upgrade pip
pip install unsloth             # brings torch, transformers, trl, datasets, peft, bitsandbytes
pip freeze > pip_freeze.txt     # keep this with the results
python -c "import torch;print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

The last line must print `True` and the GPU name. If it prints `False`, the CUDA setup is wrong: stop and report.

## 5. Pick the base model and measure lengths (no training yet)

1. Find the exact Hugging Face repo id for the base model.
   - Look on Unsloth's Qwen3.5 page or model list.
   - It must be **the same model and size** as the Ollama tag (`qwen3.5:9b` or `qwen3.5:4b`).
   - If Unsloth offers a pre-quantised 4-bit version of that same model, prefer it: smaller download, less RAM.
   - Write down the id you used.
   - **Ask the person** before downloading: say the repo id and its size.
2. Run the length check. It downloads the model but does not train:

```bash
python train_lora.py --base <repo id> --max-len 4096 --check-only 2>&1 | tee check.log
```

It prints the tokens per example (median, 95th percentile, max) for train and dev.
- Set `--max-len` to the larger max, rounded **up** to a multiple of 64. For example, max 1,903 gives `--max-len 1920`.
- Write this number down. It is used in every command below.

**If loading fails:**
- If the "text loader" fails, the script tries Unsloth's general loader by itself. Qwen3.5 small models may be vision-language models; only the language layers are trained.
- If both loaders fail, check Unsloth's own Qwen3.5 fine-tuning notebook for the loader it uses. Report what you find; do not rewrite the script blindly.

## 6. Memory test (a few minutes; do not skip on the 9B laptop)

```bash
python train_lora.py --base <repo id> --max-len <N> --rank <rank> --max-steps 3 --gguf none 2>&1 | tee memtest.log
```

- **It finishes and prints `peak VRAM X GB`:** go to step 7. Note X.
- **It fails with "CUDA out of memory":** try these in order, one change at a time, and re-run the memory test after each:
  1. Close every other program that uses the GPU (browser, games, Ollama: `ollama stop <model>`). Check with `nvidia-smi`.
  2. `--rank 8` (if you were at 16).
  3. Do **not** lower `--max-len` below what step 5 measured, and do not cut examples (rule 5).
  4. **4B:** if it still does not fit, stop and report the error.
  5. **9B:** if it still does not fit, stop. Tell the person:

     > "Qwen3.5 9B does not fit in 6 GB for training (peak needed: … GB, error: …)."

     The options are the person's to decide, not yours:
     - (a) train **Qwen3.5 4B** on this laptop with the same data (the 4050 is faster than the 3050);
     - (b) use a GPU with 12 GB or more;
     - (c) stop.

## 7. The real run

```bash
nohup python train_lora.py --base <repo id> --max-len <N> --rank <rank> > train.log 2>&1 &
tail -f train.log
```

- Every 25 steps it prints an `eval_loss` on the dev file.
- **Healthy run:** the eval loss falls, then flattens.
- **Warning sign:** the eval loss rises on 3 checks in a row while the training loss keeps falling. That is overfitting. Write it down with the step numbers; do not stop the run unless the person says so.
- When training finishes, the script writes:
  - `out/run_record.json` (settings, eval history, peak VRAM);
  - `out/adapter/` (the LoRA weights);
  - `out/gguf/…q4_k_m.gguf` (the model file for Ollama).

**The GGUF export needs a lot of RAM:** it merges the model to 16-bit first.
- 9B: about 20–24 GB of RAM plus about 25 GB of free disk (ESTIMATED).
- If the laptop has less, or the export crashes, the adapter is already saved. Then:
  - re-run the export only if the person agrees, or
  - bring back `out/adapter/` and tell the THADAM team the GGUF was not made.

## 8. What to bring back to the THADAM laptop

Put these in a folder named `THADAM_Qwen3.5_<4B or 9B>_v3_artifacts`:
- `out/gguf/*.gguf` (rename it to `thadam-roles-v3-<4b|9b>-q4_k_m.gguf`);
- `out/adapter/` (all files);
- `out/run_record.json`, `train.log`, `check.log`, `memtest.log`, `pip_freeze.txt`;
- a short `notes.txt` with:
  - the base repo id;
  - the `nvidia-smi` GPU line;
  - RAM;
  - anything that failed and how it was fixed.

Do not include the data files. The THADAM laptop already has them.

## 9. Done here, not on the training laptop (for the THADAM team)

1. Import the model:
   `ollama create thadam-roles-v3-9b -f Modelfile` (or `-v3-4b`), with `FROM` set to the GGUF path. The Modelfile keeps `RENDERER qwen3.5`, `PARSER qwen3.5` and `temperature 0`.
2. Score on the SYNTHETIC portal test sets, with prompt `roles-2026.12.14b`.
   - **v3 test** (`SYNTHETIC_portal_test_v3.jsonl`, 300 rows, wording mostly unseen) and **v1 test** (200 rows).
   - Compare against:
     - the v1 fine-tune `thadam-roles`, re-scored with prompt 14b;
     - the base `qwen3.5:4b`;
     - for 9B, the base `qwen3.5:9b`.
   - Use `tools.eval_roles --set …`. It reports by role, case, language, and seen versus new wording.
   - When the hand-written natural set exists (`docs/review/README.md`), score on it too. It shows the real-world drop.
3. The app switches models only on the owner's decision (`LLM_MODEL` in `.env`).
   - Note: a 9B Q4 model is about 5.5–6 GB (ESTIMATED). On a 6 GB card it partly runs on the CPU, so it is slower per complaint. Measure it before choosing it.
