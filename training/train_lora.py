"""QLoRA fine-tune of the F07 role labeller on one 6 GB NVIDIA GPU (RTX 3050 laptop). NOT RUN by the THADAM team
yet: written 14 Dec 2026 on a machine with no NVIDIA GPU. Follow docs/TRAINING_GUIDE.md.

    python train_lora.py --data data --out out            # train, then write out/thadam-roles-q4_k_m.gguf

Input: data/lora_train.jsonl and data/lora_dev.jsonl from `python -m tools.export_lora` (chat messages exactly as
the app sends them, SYNTHETIC narratives). Only the assistant answer is trained on (the prompt is masked).
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="out")
ap.add_argument("--base", default="unsloth/Qwen3-4B", help="must be the same model as the Ollama tag you compare with")
ap.add_argument("--max-len", type=int, default=3072)
ap.add_argument("--epochs", type=float, default=2)
ap.add_argument("--rank", type=int, default=16)
ap.add_argument("--lr", type=float, default=2e-4)
ap.add_argument("--check-only", action="store_true", help="count tokens and stop (no training)")
a = ap.parse_args()

from unsloth import FastLanguageModel  # noqa: E402  (unsloth must be imported before transformers / trl)
from unsloth.chat_templates import train_on_responses_only  # noqa: E402
from datasets import load_dataset  # noqa: E402
from trl import SFTConfig, SFTTrainer  # noqa: E402

model, tok = FastLanguageModel.from_pretrained(model_name=a.base, max_seq_length=a.max_len, load_in_4bit=True)
data = load_dataset("json", data_files={"train": f"{a.data}/lora_train.jsonl", "dev": f"{a.data}/lora_dev.jsonl"})


def to_text(batch):
    # enable_thinking=False: the app turns thinking off (reasoning_effort none), so train the same way.
    return {"text": [tok.apply_chat_template(m, tokenize=False, enable_thinking=False) for m in batch["messages"]]}


data = data.map(to_text, batched=True)
lengths = sorted(len(tok(t).input_ids) for t in data["train"]["text"])
too_long = sum(n > a.max_len for n in lengths)
print(f"tokens per example: median {lengths[len(lengths) // 2]}, max {lengths[-1]}; over {a.max_len}: {too_long}")
if too_long:
    sys.exit(f"{too_long} examples are longer than --max-len {a.max_len}: raise it (more memory) or tell the team.")
if a.check_only:
    sys.exit(0)

model = FastLanguageModel.get_peft_model(
    model, r=a.rank, lora_alpha=a.rank, lora_dropout=0, bias="none", random_state=3407,
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    use_gradient_checkpointing="unsloth")
trainer = SFTTrainer(
    model=model, tokenizer=tok, train_dataset=data["train"], eval_dataset=data["dev"],
    args=SFTConfig(dataset_text_field="text", max_seq_length=a.max_len, per_device_train_batch_size=1,
                   gradient_accumulation_steps=8, num_train_epochs=a.epochs, learning_rate=a.lr, warmup_steps=10,
                   lr_scheduler_type="linear", optim="adamw_8bit", weight_decay=0.01, logging_steps=5,
                   eval_strategy="steps", eval_steps=50, save_strategy="no", seed=3407, output_dir=a.out,
                   report_to="none"))
trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n",
                                  response_part="<|im_start|>assistant\n")
stats = trainer.train()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
model.save_pretrained(out / "adapter")  # the LoRA adapter alone (small); keep it with the run record
model.save_pretrained_gguf(str(out / "gguf"), tok, quantization_method="q4_k_m")
import torch  # noqa: E402

(out / "run_record.json").write_text(json.dumps({
    "base": a.base, "max_len": a.max_len, "epochs": a.epochs, "rank": a.rank, "lr": a.lr,
    "train_runtime_s": stats.metrics.get("train_runtime"), "final_train_loss": stats.metrics.get("train_loss"),
    "eval": trainer.evaluate(), "gpu": torch.cuda.get_device_name(0),
    "peak_vram_gb": round(torch.cuda.max_memory_reserved() / 2**30, 2), "python": platform.python_version(),
    "meta": json.loads(Path(a.data, "lora_meta.json").read_text()),
}, indent=1), encoding="utf-8")
print("done: see", out / "run_record.json")
