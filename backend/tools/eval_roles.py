"""Scores F07 role labelling and recovery with a REAL local model on the frozen SYNTHETIC role set.

Run it where the model runtime is reachable (the llm-worker container), with this folder mounted:

    docker compose run --rm --no-deps -v ./backend/tools:/srv/tools:ro llm-worker python -m tools.eval_roles --model qwen3:4b

Options: --model NAME (default: THADAM_LLM_MODEL / settings), --limit N (first N narratives), --kind K
(composed, hard or injection only), --json PATH (also write every answer's outcome, no complaint text).

What it prints (every number MEASURED on an author-written set, tools/data/README_role_eval.md):
  1. indicators found: rules only vs rules + verified model recoveries (precision, recall, F1), overall and
     on the "hard" kind where the spoken forms are;
  2. roles: per role precision, recall and F1 with gold counts, and coverage (share of gold items the model gave
     a role other than unknown); "unknown" from the model counts as no answer;
  3. answers: usable on the first try, sent to a person (needs_human), time per narrative (median, 95th
     percentile, mean) and tokens.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

from app import extract, llm, roles
from app.config import Settings
from tools.eval_extract import Counts

SET_PATH = Path(__file__).parent / "data" / "SYNTHETIC_role_eval_v1.jsonl"


def load() -> list[dict]:
    return [json.loads(line) for line in SET_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]


Pair = tuple[list, dict]  # (gold items (type, value, role), predicted {(type, value): role})


def score_roles(pairs: list[Pair]) -> dict[str, Counts]:
    out: dict[str, Counts] = defaultdict(Counts)
    for gold, pred in pairs:
        for t, v, g in gold:
            p = pred.get((t, v))
            if p == g:
                out[g].tp += 1
                continue
            out[g].fn += 1
            if p is not None and p != "unknown":
                out[p].fp += 1
    return out


def coverage(pairs: list[Pair]) -> float:
    items = [(pred.get((t, v)) or "unknown") for gold, pred in pairs for t, v, _ in gold]
    return sum(p != "unknown" for p in items) / len(items) if items else 1.0


def detection(rows: list[tuple[set, set]]) -> Counts:
    c = Counts()
    for gold, found in rows:
        c.tp += len(gold & found)
        c.fp += len(found - gold)
        c.fn += len(gold - found)
    return c


def _line(name: str, c: Counts, gold: int | None = None) -> str:
    g = c.tp + c.fn if gold is None else gold
    return f"{name:<22}{g:>6}{c.tp:>6}{c.fp:>6}{c.fn:>6}{c.precision:>8.3f}{c.recall:>8.3f}{c.f1:>8.3f}"


def _arg(name: str, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> None:
    settings = Settings()
    model = _arg("--model", settings.llm_model)
    client = llm.LlmClient(settings.llm_base_url, model, timeout=settings.llm_timeout_seconds,
                           disable_thinking=settings.llm_disable_thinking, max_tokens=settings.llm_max_tokens)
    rows = load()
    if _arg("--kind"):
        rows = [r for r in rows if r["kind"] == _arg("--kind")]
    if _arg("--limit"):
        rows = rows[:int(_arg("--limit"))]
    digest = client.model_digest()
    print(f"Model {model} (digest {digest or 'not reported'}) at {settings.llm_base_url}; prompt {roles.PROMPT_VERSION}; "
          f"{len(rows)} SYNTHETIC narratives from {SET_PATH.name}")
    pairs: dict[str, list[Pair]] = defaultdict(list)
    det_rules: dict[str, list] = defaultdict(list)
    det_hybrid: dict[str, list] = defaultdict(list)
    seconds, tokens_in, tokens_out, first_ok, needs_human, dropped, log = [], [], [], 0, 0, 0, []
    for n, r in enumerate(rows, 1):
        text = r["text"]
        gold = [tuple(g) for g in r["gold"]]
        gold_set = {(t, v) for t, v, _ in gold}
        written: dict[tuple[str, str], str] = {}
        for f in sorted(extract.extract_text(text), key=lambda f: (f.start is None, f.start or 0)):
            if f.start is not None and f.end is not None:
                written.setdefault((f.type, f.value), text[f.start:f.end])
        found = sorted({(f.type, f.value) for f in extract.extract_text(text)})
        cands = [roles.Candidate(f"c{i}", t, v, written.get((t, v)))
                 for i, (t, v) in enumerate(found[:roles.MAX_CANDIDATES], 1)]
        started = time.monotonic()
        try:
            res = roles.label_text(client, text, cands)
        except llm.LlmUnavailable as exc:
            print(f"Stopped at {r['id']}: the model runtime is not reachable ({exc}). Nothing more was scored.")
            break
        seconds.append(time.monotonic() - started)
        for a in res.attempts:
            if a.reply:
                tokens_in.append(a.reply.tokens_in or 0)
                tokens_out.append(a.reply.tokens_out or 0)
        first_ok += res.attempts[0].schema_valid
        pred: dict[tuple[str, str], str] = {}
        recovered: set = set()
        if res.outcome == "labelled":
            by_id = {c.id: (c.type, c.value) for c in cands}
            pred = {by_id[cid]: role for cid, role in res.applied.roles.items()}
            for rec in res.applied.recovered:
                pred[(rec.type, rec.value)] = rec.role
                recovered.add((rec.type, rec.value))
            dropped += res.applied.dropped
        else:
            needs_human += 1
        for key in ("all", r["kind"]):
            pairs[key].append((gold, pred))
            det_rules[key].append((gold_set, set(found)))
            det_hybrid[key].append((gold_set, set(found) | recovered))
        log.append({"id": r["id"], "outcome": res.outcome, "seconds": round(seconds[-1], 2),
                    "first_try_valid": res.attempts[0].schema_valid, "recovered": sorted(map(list, recovered)),
                    "roles": sorted([list(k) + [v] for k, v in pred.items()])})
        print(f"  {n:>3}/{len(rows)} {r['id']:<14} {res.outcome:<12} {seconds[-1]:6.1f} s", flush=True)
    done = len(seconds)
    if not done:
        return
    head = f"{'':<22}{'gold':>6}{'tp':>6}{'fp':>6}{'fn':>6}{'P':>8}{'R':>8}{'F1':>8}"
    print(f"\n1. Indicators found ({done} narratives; MEASURED, author-written set)")
    print(head)
    for key in ("all", "composed", "hard", "injection"):
        if det_rules.get(key):
            print(_line(f"{key}: rules only", detection(det_rules[key])))
            print(_line(f"{key}: rules + model", detection(det_hybrid[key])))
    print("\n2. Roles (model 'unknown' = no answer)")
    print(head)
    s = score_roles(pairs["all"])
    for role in roles.ROLES:
        if role in s:
            print(_line(role, s[role]))
    micro = Counts(sum(c.tp for c in s.values()), sum(c.fp for c in s.values()), sum(c.fn for c in s.values()))
    print(_line("ALL (micro)", micro))
    print(f"coverage (gold items given a role other than unknown): {coverage(pairs['all']):.3f}")
    for key in ("composed", "hard", "injection"):
        if pairs.get(key):
            items = [(g, p.get((t, v))) for gold, p in pairs[key] for t, v, g in gold]
            print(f"  {key:<10} role accuracy {sum(g == p for g, p in items) / len(items):.3f} on {len(items)} items")
    print("\n3. Answers")
    print(f"usable on the first try: {first_ok}/{done}; sent to a person (needs_human): {needs_human}/{done}; "
          f"items dropped for evidence not in the text: {dropped}")
    q95 = sorted(seconds)[max(0, int(round(0.95 * done)) - 1)]
    print(f"seconds per narrative: median {statistics.median(seconds):.1f}, 95th percentile {q95:.1f}, "
          f"mean {statistics.mean(seconds):.1f}; tokens in/out per answer: mean "
          f"{statistics.mean(tokens_in or [0]):.0f}/{statistics.mean(tokens_out or [0]):.0f}")
    if _arg("--json"):
        Path(_arg("--json")).write_text(json.dumps({"model": model, "digest": digest, "prompt": roles.PROMPT_VERSION,
                                                    "rows": log}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
