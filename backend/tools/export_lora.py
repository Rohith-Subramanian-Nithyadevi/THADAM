"""Turns the portal-shaped train / dev sets into chat examples for a LoRA run (docs/TRAINING_GUIDE.md).

    python -m tools.export_lora --out /out              # v1 sets: writes lora_train.jsonl, lora_dev.jsonl, lora_meta.json
    python -m tools.export_lora --out /out --version v2 # the same from SYNTHETIC_portal_{train,dev}_v2.jsonl

Each example is exactly what the app sends (roles.build_prompt: the same SYSTEM text, candidates, optional form
block, random marker) and the answer a careful labeller would give, as the JSON schema the runtime enforces.
Every answer is put through the app's own checker (roles.parse and roles.apply) before it is written: an answer
the app would drop is a bug here, and the export stops. The test set is never exported.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from app import extract, roles
from tools.eval_roles import candidates_for, form_of, load

DATA = Path(__file__).parent / "data"


def example(row: dict) -> dict:
    text, form = row["text"], form_of(row)
    cands, _ = candidates_for(text, form)
    fixed = roles.fixed_by_form(cands, form)
    asked = [c for c in cands if c.id not in fixed]
    gold = {(t, v): role for t, v, role in row["gold"]}
    labels = []
    for c in asked:
        evidence = c.as_written or row["written"].get(f"{c.type} {c.value}") or c.value
        labels.append({"id": c.id, "role": gold.get((c.type, c.value), "unknown"), "evidence": evidence})
    listed = {(c.type, c.value) for c in cands}
    missed = [{"type": t, "value": v, "role": role, "evidence": row["written"][f"{t} {v}"]}
              for (t, v), role in sorted(gold.items()) if (t, v) not in listed and t in roles.RECOVER_TYPES]
    answer = json.dumps({"labels": labels, "missed": missed}, ensure_ascii=False)
    parsed = roles.parse(answer)
    assert parsed is not None, row["id"]
    applied = roles.apply(text, asked, parsed)
    assert not applied.drops, (row["id"], [vars(d) for d in applied.drops])
    p = roles.build_prompt(text, asked, form)
    return {"id": row["id"], "case": row["case"], "lang": row["lang"], "kind": row["kind"],
            "messages": [{"role": "system", "content": p.system}, {"role": "user", "content": p.user},
                         {"role": "assistant", "content": answer}]}


def main() -> None:
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else Path("/out")
    out.mkdir(parents=True, exist_ok=True)
    version = sys.argv[sys.argv.index("--version") + 1] if "--version" in sys.argv else "v1"
    meta = {"set_version": version, "prompt_version": roles.PROMPT_VERSION, "rules_version": extract.RULES_VERSION,
            "system_sha256": hashlib.sha256(roles.SYSTEM.encode()).hexdigest(), "files": {}}
    for split in ("train", "dev"):
        src = DATA / f"SYNTHETIC_portal_{split}_{version}.jsonl"
        rows = [example(r) for r in load(src)]
        data = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows).encode("utf-8")
        (out / f"lora_{split}.jsonl").write_bytes(data)
        chars = sorted(sum(len(m["content"]) for m in x["messages"]) for x in rows)
        meta["files"][f"lora_{split}.jsonl"] = {
            "rows": len(rows), "sha256": hashlib.sha256(data).hexdigest(),
            "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
            "chars_median": chars[len(chars) // 2], "chars_max": chars[-1]}
        print(f"{split}: {len(rows)} examples, every answer passed roles.apply; characters per example median "
              f"{chars[len(chars) // 2]}, max {chars[-1]}")
    (out / "lora_meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
