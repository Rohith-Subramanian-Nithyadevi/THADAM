# v3_qwen3.5-4b: THADAM role labeller LoRA kit for the RTX 3050 laptop (Qwen3.5 4B)

The full guide is `GEMINI.md` in the 9B kit (`v3_qwen3.5-9b/`). It covers both laptops; section 3 has the 4B settings.

Short version, after the steps in the guide sections 4–6:

    python train_lora.py --base <the same Unsloth Qwen3.5 4B repo id as the v1 run> --max-len <N from --check-only> --rank 16

Data: v3, SYNTHETIC narratives (1,500 train / 150 dev), prompt `roles-2026.12.14b`, rules `tier1-2026.12.14b` (spoken numbers and sites found by code).
- Some URL values are real scam URLs: text only, never open them.
- The data is byte-identical to the 9B kit's data (check `data/lora_meta.json`).
- v3 replaces v2: do not use the v2 kit.

Status: NOT RUN.
