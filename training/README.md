# training/ (F07 role labeller LoRA kit)

Copy this whole folder to the training laptop. Read `docs/TRAINING_GUIDE.md` first.

- `data/lora_train.jsonl`, `data/lora_dev.jsonl`: chat examples (SYNTHETIC narratives; some URL values from the
  owner's public scam list, text only, never open them). `data/lora_meta.json`: prompt version and SHA-256s.
- `train_lora.py`: QLoRA with Unsloth on one 6 GB GPU. NOT RUN yet (14 Dec 2026).
- `Modelfile`: loads the GGUF into Ollama with temperature 0.
- `out/` (made by the run): adapter, GGUF, run record. Not committed.
