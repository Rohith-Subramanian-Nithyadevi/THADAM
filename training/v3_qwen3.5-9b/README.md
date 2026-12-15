# v3_qwen3.5-9b: THADAM role labeller LoRA kit for the RTX 4050 laptop (Qwen3.5 9B)

Start with `GEMINI.md`. Gemini CLI reads it on its own; a person should read it too.

Short version, after the steps in GEMINI.md sections 4–6:

    python train_lora.py --base <Unsloth Qwen3.5 9B repo id> --max-len <N from --check-only> --rank 8

Data: v3, SYNTHETIC narratives (1,500 train / 150 dev), prompt `roles-2026.12.14b`, rules `tier1-2026.12.14b` (spoken numbers and sites found by code).
- Some URL values are real scam URLs: text only, never open them.
- The data is byte-identical to the 4B kit's data (check `data/lora_meta.json`).
- v3 replaces v2: do not use the v2 kit.

Status: NOT RUN.
