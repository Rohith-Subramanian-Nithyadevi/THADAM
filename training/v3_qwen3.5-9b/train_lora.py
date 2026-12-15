"""LoRA / QLoRA fine-tune of the THADAM F07 role labeller (v2 and v3 data, 14 Dec 2026). Same script for the 4B and the 9B
run; only the command-line settings differ (see the GEMINI.md or README.md next to this file).

NOT RUN by the THADAM team: written on a machine with no NVIDIA GPU. The first v1 run (Qwen3.5 4B, RTX 3050 6 GB) was
done by a teammate with their own copy of the v1 script; this version adds what that run taught us:
  - --max-steps for a short memory test before the long run;
  - examples longer than --max-len stop the run (never cut: the answer is at the end and would be lost);
  - 1 epoch and learning rate 1e-4 by default (v1: 2 epochs at 2e-4 reached dev loss 0.0004 = memorised);
  - the adapter is saved before the GGUF export, so a crash in the export does not lose the training;
  - --loader auto: tries Unsloth's text loader, then its general loader (Qwen3.5 small models may load as
    vision-language models; the vision layers are not trained).

    python train_lora.py --base <HF repo id> --check-only                   # count tokens, no training
    python train_lora.py --base <HF repo id> --max-steps 3 --gguf none       # memory test (a few minutes)
    python train_lora.py --base <HF repo id>                                 # the real run

Input: data/lora_train.jsonl and data/lora_dev.jsonl (chat messages exactly as the app sends them; SYNTHETIC
narratives; some URL values are real scam URLs: text only, never open them). Only the answer is trained on.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True, help="Hugging Face repo id of the SAME model as the Ollama base tag")
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="out")
ap.add_argument("--max-len", type=int, default=2048, help="tokens; every example must fit (checked)")
ap.add_argument("--epochs", type=float, default=1)
ap.add_argument("--max-steps", type=int, default=-1, help="stop after this many steps (memory test); -1 = full run")
ap.add_argument("--rank", type=int, default=16)
ap.add_argument("--alpha", type=int, default=16)
ap.add_argument("--lr", type=float, default=1e-4)
ap.add_argument("--grad-accum", type=int, default=8)
ap.add_argument("--eval-steps", type=int, default=25)
ap.add_argument("--load", choices=("4bit", "16bit"), default="4bit", help="4bit = QLoRA (fits 6 GB), 16bit = LoRA")
ap.add_argument("--loader", choices=("auto", "text", "general"), default="auto")
ap.add_argument("--gguf", default="q4_k_m", help="quantisation for the Ollama file, or 'none' to skip the export")
ap.add_argument("--check-only", action="store_true", help="count tokens and stop (no training)")
a = ap.parse_args()

import unsloth  # noqa: E402,F401  (unsloth must be imported before transformers / trl)
from unsloth.chat_templates import train_on_responses_only  # noqa: E402
from datasets import load_dataset  # noqa: E402
from trl import SFTConfig, SFTTrainer  # noqa: E402
import torch  # noqa: E402

t0 = time.time()
kw = dict(model_name=a.base, max_seq_length=a.max_len, load_in_4bit=a.load == "4bit")
loader_used = None
if a.loader in ("auto", "text"):
    try:
        from unsloth import FastLanguageModel as Loader
        model, tok = Loader.from_pretrained(**kw)
        loader_used = "FastLanguageModel"
    except Exception as exc:  # noqa: BLE001
        if a.loader == "text":
            raise
        print(f"text loader failed ({type(exc).__name__}: {exc}); trying the general loader")
if loader_used is None:
    from unsloth import FastModel as Loader
    model, tok = Loader.from_pretrained(**kw)
    loader_used = "FastModel"
text_tok = getattr(tok, "tokenizer", tok)  # a vision-language model returns a processor
print(f"loaded {a.base} with {loader_used} ({a.load}) in {time.time() - t0:.0f} s")

data = load_dataset("json", data_files={"train": f"{a.data}/lora_train.jsonl", "dev": f"{a.data}/lora_dev.jsonl"})


def to_text(batch):
    # enable_thinking=False: the app turns thinking off (reasoning_effort none), so train the same way.
    return {"text": [text_tok.apply_chat_template(m, tokenize=False, enable_thinking=False) for m in batch["messages"]]}


data = data.map(to_text, batched=True)
for split in ("train", "dev"):
    lengths = sorted(len(text_tok(t).input_ids) for t in data[split]["text"])
    too_long = sum(n > a.max_len for n in lengths)
    print(f"{split}: {len(lengths)} examples; tokens median {lengths[len(lengths) // 2]}, "
          f"95th pct {lengths[int(len(lengths) * .95)]}, max {lengths[-1]}; over --max-len {a.max_len}: {too_long}")
    if too_long:
        sys.exit(f"{too_long} {split} examples are longer than --max-len {a.max_len}. Raise --max-len to at least "
                 f"{lengths[-1]} (more memory). Never cut examples: the answer is at the end.")
if a.check_only:
    sys.exit(0)

peft = dict(r=a.rank, lora_alpha=a.alpha, lora_dropout=0, bias="none", random_state=3407,
            use_gradient_checkpointing="unsloth")
if loader_used == "FastLanguageModel":
    model = Loader.get_peft_model(model, target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj",
                                                         "up_proj", "down_proj"], **peft)
else:  # general loader: language layers only, never the vision part
    model = Loader.get_peft_model(model, finetune_vision_layers=False, finetune_language_layers=True,
                                  finetune_attention_modules=True, finetune_mlp_modules=True, **peft)

trainer = SFTTrainer(
    model=model, tokenizer=text_tok, train_dataset=data["train"], eval_dataset=data["dev"],
    args=SFTConfig(dataset_text_field="text", max_seq_length=a.max_len, per_device_train_batch_size=1,
                   per_device_eval_batch_size=1, gradient_accumulation_steps=a.grad_accum,
                   num_train_epochs=a.epochs, max_steps=a.max_steps, learning_rate=a.lr, warmup_steps=10,
                   lr_scheduler_type="linear", optim="adamw_8bit", weight_decay=0.01, logging_steps=5,
                   eval_strategy="steps", eval_steps=a.eval_steps, save_strategy="no", seed=3407,
                   output_dir=a.out, report_to="none"))
trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n",
                                  response_part="<|im_start|>assistant\n")
stats = trainer.train()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)
record = {
    "base": a.base, "loader": loader_used, "load": a.load, "max_len": a.max_len, "epochs": a.epochs,
    "max_steps": a.max_steps, "rank": a.rank, "alpha": a.alpha, "lr": a.lr, "grad_accum": a.grad_accum,
    "train_runtime_s": stats.metrics.get("train_runtime"), "final_train_loss": stats.metrics.get("train_loss"),
    "eval_history": [h for h in trainer.state.log_history if "eval_loss" in h],
    "gpu": torch.cuda.get_device_name(0), "peak_vram_gb": round(torch.cuda.max_memory_reserved() / 2**30, 2),
    "python": platform.python_version(), "meta": json.loads(Path(a.data, "lora_meta.json").read_text()),
    "test_split_used": False,
}
(out / "run_record.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
print(f"peak VRAM {record['peak_vram_gb']} GB; record written to {out / 'run_record.json'}")
if a.max_steps > 0:
    sys.exit("memory test finished (no adapter saved). Run again without --max-steps for the real run.")
model.save_pretrained(str(out / "adapter"))  # the LoRA adapter alone (small); saved first on purpose
text_tok.save_pretrained(str(out / "adapter"))
print("adapter saved:", out / "adapter")
if a.gguf != "none":
    model.save_pretrained_gguf(str(out / "gguf"), text_tok, quantization_method=a.gguf)
    print("GGUF written under", out / "gguf")
