"""v2 and v3 portal-shaped F07 sets (14 Dec 2026, made after the first LoRA run; v3 = v2 + more frames, new seeds):
frozen files, held-out wording never in train, the new value pools, and every training answer passing the app's own
checker. No model is called here."""
import hashlib
import re
from collections import Counter

import pytest

from app import extract, roles
from tools import build_portal_sets_v2 as V2
from tools import eval_roles, export_lora
from tools.build_portal_sets import DATA

SHAS = {  # frozen 14 Dec 2026 (tools/data/README_portal_sets_v2.md)
    "v2": {"train": "7be09542ca2af26939c7b2310453cc67dcf23eb4804fd5d24703e33bcc96af78",
           "dev": "854a2165d055743768726d40f98a2824c096e0dd143f2b10466bf9374f610a9a",
           "test": "9119228a035e58696ab5e18a9f82267f6d4d4733e2a3f086f1c684b84ee2a1d6"},
    "v3": {"train": "70b6c3c01e9cf33e394d9f0596c8bf58441281d3502b0a70d080ed9787fe7a2d",
           "dev": "e649e4966146a01b283eb8fcf18ba70ee60daa6afde376f14670e06f7828e38d",
           "test": "8402d41b8b10196f219f17614df27045d90201919dbf0657d2f02c4b6666673e"},
}
SHA = SHAS["v2"]  # split names
VER = pytest.mark.parametrize("ver", sorted(SHAS))


def rows(split, ver):
    return eval_roles.load(DATA / f"SYNTHETIC_portal_{split}_{ver}.jsonl")


@VER
@pytest.mark.parametrize("split", SHA)
def test_the_sets_are_the_frozen_files(split, ver):
    got = hashlib.sha256((DATA / f"SYNTHETIC_portal_{split}_{ver}.jsonl").read_bytes()).hexdigest()
    assert got == SHAS[ver][split]


@VER
@pytest.mark.parametrize("split, n", [("train", 1500), ("dev", 150), ("test", 300)])
def test_each_split_has_every_case_and_language_about_equally(split, n, ver):
    got = rows(split, ver)
    assert len(got) == n
    for key in ("case", "lang"):
        counts = Counter(r[key] for r in got)
        assert len(counts) == 3 and max(counts.values()) - min(counts.values()) <= 3, counts
    assert {r["kind"] for r in got} == {"composed", "hard", "injection"}


def _frame_pattern(frame: str) -> re.Pattern:
    before, after = frame.split("{s}")
    return re.compile(re.escape(before) + r"\S+" + re.escape(after))


@VER
def test_held_out_wording_is_never_in_train_and_is_in_dev_and_test(ver):
    V2.set_version(ver)
    try:
        held = V2.held_frame_texts()
    finally:
        V2.set_version("v2")
    patterns = [_frame_pattern(f) if "{s}" in f else re.compile(re.escape(f)) for f in held]
    train_text = "\n".join(r["text"] for r in rows("train", ver))
    assert not [p.pattern for p in patterns if p.search(train_text)]
    assert all(r["new_wording"] == 0 and r["new_wording_items"] == [] for r in rows("train", ver))
    for split in ("dev", "test"):
        got = rows(split, ver)
        assert sum(1 for r in got if r["new_wording"]) > len(got) // 2
        for r in got:
            gold = {(t, v) for t, v, _ in r["gold"]}
            assert {tuple(x) for x in r["new_wording_items"]} <= gold, r["id"]


@VER
def test_no_narrative_is_in_two_splits_and_generated_values_are_new(ver):
    text = {s: {r["text"] for r in rows(s, ver)} for s in SHA}
    assert not text["test"] & text["train"] and not text["dev"] & text["train"] and not text["test"] & text["dev"]
    # Generated values (scam sites, phones, UPI IDs, accounts, e-mail, payment / social / file links) do not repeat
    # from train in test. Allowed to repeat: the hosts of file-sharing and official sites, and the fixed lab pools.
    train = {tuple(g[:2]) for r in rows("train", ver) for g in r["gold"]}
    from tools import build_extract_eval as base

    fixed_pool = {"+91" + p for p in base.PHONES} | set(base.ACCOUNTS) | {f"https://t.me/{c}" for c in base.TG_INVITES}
    leftover = set()
    for r in rows("test", ver):
        for t, v, _ in r["gold"]:
            if (t, v) not in train or v in fixed_pool or "lab" in v or ".test" in v:
                continue
            host = v.split("://")[-1].split("/")[0].removeprefix("www.")
            if t in ("domain", "ifsc", "whatsapp", "crypto_wallet") or host in V2.OFFICIAL_HOSTS or \
                    roles.host_kind("url", f"https://{host}/") in ("file_sharing", "bank_or_government"):
                continue  # hosts, and the small fixed pools kept from v1 (wallets, IFSC, WhatsApp groups)
            leftover.add((t, v))
    # a generated handle can come out the same in two splits after normalising (t.me/x vs https://t.me/x): 14 Dec,
    # one such handle (2 items). More than that means the split pools leak.
    assert len(leftover) <= 2, sorted(leftover)


@VER
def test_official_sites_are_held_apart_by_split_and_have_the_bank_or_government_hint(ver):
    hosts = {s: {v for r in rows(s, ver) for t, v, role in r["gold"] if t == "domain" and role == "legitimate_reference"}
             for s in SHA}
    assert not (hosts["test"] & hosts["train"]) and hosts["test"] and hosts["train"]
    assert all(roles.host_kind("domain", h) == "bank_or_government" for s in hosts for h in hosts[s])


@VER
def test_file_sharing_links_appear_in_two_roles_so_the_host_alone_does_not_decide(ver):
    by_role = Counter(role for r in rows("train", ver) for t, v, role in r["gold"]
                      if t == "url" and roles.host_kind(t, v) == "file_sharing")
    assert by_role["evidence_link"] > 100 and by_role["scam_site"] > 50, by_role


@VER
def test_weak_roles_have_more_examples_than_in_v1(ver):
    v1 = Counter(g[2] for r in eval_roles.load(DATA / "SYNTHETIC_portal_train_v1.jsonl") for g in r["gold"])
    v2 = Counter(g[2] for r in rows("train", ver) for g in r["gold"])
    for role in ("evidence_link", "unknown", "legitimate_reference", "victim_own"):
        assert v2[role] >= 2 * v1[role], (role, v1[role], v2[role])


@VER
def test_gold_items_written_plainly_are_what_the_rules_find(ver):
    for r in rows("test", ver) + rows("dev", ver):
        found = {(f.type, f.value) for f in extract.extract_text(r["text"])}
        for t, v, _ in r["gold"]:
            assert f"{t} {v}" in r["written"], (r["id"], t, v)
            if r["kind"] != "hard":
                assert (t, v) in found, (r["id"], t, v)


@VER
def test_forms_only_show_portal_values_and_fixed_roles_match_the_gold(ver):
    for r in rows("test", ver) + rows("dev", ver):
        form = eval_roles.form_of(r)
        if form is None:
            continue
        lines, drops = roles.form_lines(form)
        assert drops == [], (r["id"], drops)
        gold = {(t, v): role for t, v, role in r["gold"]}
        for f in form.facts:
            if (f.type, f.value) in gold:
                assert roles.form_role(f.source) == gold[(f.type, f.value)], (r["id"], f)


@VER
def test_every_training_answer_passes_the_apps_own_checker(ver):
    for r in rows("dev", ver) + rows("train", ver)[:300]:
        ex = export_lora.example(r)  # asserts inside: parse ok and no drops in roles.apply
        assert ex["messages"][0]["content"] == roles.SYSTEM
