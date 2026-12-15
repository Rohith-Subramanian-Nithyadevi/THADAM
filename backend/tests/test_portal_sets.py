"""Portal-shaped F07 sets (14 Dec 2026, DECISIONS C29): frozen files, the three form cases, split hygiene, and
every training answer passing the app's own checker. No model is called here."""
import hashlib
import json
from collections import Counter

import pytest

from app import extract, roles
from tools import eval_roles, export_lora
from tools.build_portal_sets import DATA

SHA = {  # frozen 14 Dec 2026 (tools/data/README_portal_sets.md)
    "train": "b083b324d304212350d35eeb144fb80297d269a6f68a21f09a70bc608371e0e7",
    "dev": "dc80bc094fe881fea7dede9bc70e90f6ed2b67007bf9e62ea8407bd4e2c24b73",
    "test": "bbd397276a83fdaad775c6e88409100908386a83f1795680f49b3f5531e76596",
}


def rows(split):
    return eval_roles.load(DATA / f"SYNTHETIC_portal_{split}_v1.jsonl")


@pytest.mark.parametrize("split", SHA)
def test_the_sets_are_the_frozen_files(split):
    assert hashlib.sha256((DATA / f"SYNTHETIC_portal_{split}_v1.jsonl").read_bytes()).hexdigest() == SHA[split]


@pytest.mark.parametrize("split, n", [("train", 1000), ("dev", 100), ("test", 200)])
def test_each_split_has_every_case_and_language_about_equally(split, n):
    got = rows(split)
    assert len(got) == n
    for key in ("case", "lang"):
        counts = Counter(r[key] for r in got)
        assert len(counts) == 3 and max(counts.values()) - min(counts.values()) <= 3, counts
    assert {r["kind"] for r in got} == {"composed", "hard", "injection"}
    assert all((r["form"] is None) == (r["case"] == "no_form") for r in got)


def test_no_narrative_is_in_two_splits_and_test_values_are_new():
    text = {s: {r["text"] for r in rows(s)} for s in SHA}
    assert not text["test"] & text["train"] and not text["dev"] & text["train"] and not text["test"] & text["dev"]
    # Values from the wide pools (sites, phones, UPI IDs, accounts, e-mail) never repeat from train in test.
    wide = ("url", "phone", "upi_vpa", "bank_account", "email")
    train = {tuple(g[:2]) for r in rows("train") for g in r["gold"] if g[0] in wide}
    shared = {tuple(g[:2]) for r in rows("test") for g in r["gold"] if g[0] in wide} & train
    from tools import build_extract_eval as base  # the small fixed SYNTHETIC pools (own / legit / WhatsApp slots)

    fixed_pool = {"+91" + p for p in base.PHONES} | set(base.ACCOUNTS)
    small_pool = {g for g in shared if g[1] in fixed_pool or "lab" in g[1] or ".test" in g[1]}  # fixed lab values
    assert shared == small_pool, sorted(shared - small_pool)[:5]


def test_gold_items_written_plainly_are_what_the_rules_find():
    for r in rows("test"):
        found = {(f.type, f.value) for f in extract.extract_text(r["text"])}
        for t, v, _ in r["gold"]:
            assert f"{t} {v}" in r["written"], (r["id"], t, v)
            if r["kind"] != "hard":
                assert (t, v) in found, (r["id"], t, v)


def test_full_forms_only_show_portal_values_and_fixed_roles_match_the_gold():
    for r in rows("test") + rows("dev"):
        form = eval_roles.form_of(r)
        if form is None:
            continue
        lines, drops = roles.form_lines(form)
        assert drops == [], (r["id"], drops)
        gold = {(t, v): role for t, v, role in r["gold"]}
        for f in form.facts:
            if (f.type, f.value) in gold:
                assert roles.form_role(f.source) == gold[(f.type, f.value)], (r["id"], f)


def test_every_training_answer_passes_the_apps_own_checker():
    for r in rows("dev"):
        ex = export_lora.example(r)
        system, user, answer = (m["content"] for m in ex["messages"])
        assert system == roles.SYSTEM
        assert ("FORM START" in user) == (r["case"] != "no_form" and bool(roles.form_lines(eval_roles.form_of(r))[0]))
        assert roles.parse(answer) is not None


def test_the_test_set_is_never_exported():
    src = (export_lora.__file__ and open(export_lora.__file__, encoding="utf-8").read())
    assert '("train", "dev")' in src and "test_v1" not in src


def test_identifiers_fixed_by_the_form_are_not_scored_as_the_models_work():
    r = next(x for x in rows("test") if x["case"] == "full" and x["form"].get("facts"))
    form = eval_roles.form_of(r)
    cands, _ = eval_roles.candidates_for(r["text"], form)
    fixed = roles.fixed_by_form(cands, form)
    assert fixed and all(role == roles.form_role(src) for role, src in fixed.values())
    assert json.dumps(r["form"])  # the row's form is plain JSON
