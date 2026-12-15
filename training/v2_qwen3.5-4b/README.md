# v2_qwen3.5-4b: THADAM role labeller LoRA kit for the RTX 3050 laptop (Qwen3.5 4B)

The full guide is `GEMINI.md` in the 9B kit (`v2_qwen3.5-9b/`). It covers both laptops; section 3 has the 4B settings.

Short version, after the steps in the guide sections 4–6:

    python train_lora.py --base <the same Unsloth Qwen3.5 4B repo id as the v1 run> --max-len <N from --check-only> --rank 16

Data: v2, SYNTHETIC narratives (1,500 train / 150 dev).
- Some URL values are real scam URLs: text only, never open them.
- The data here is byte-identical to the 9B kit's data (check `data/lora_meta.json`).

Status: NOT RUN.
