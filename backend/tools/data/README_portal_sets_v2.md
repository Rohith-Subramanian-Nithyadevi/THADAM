# SYNTHETIC portal role sets, v2 and v3 (F07 LoRA training)

Built 14 Dec 2026 by `python -m tools.build_portal_sets_v2 --write` (tests container; owner lists at `/owner`, as for v1).
They were made after the first LoRA run (Qwen3.5 4B, `docs/results/F07_thadam-roles_portal_2026-12-14.txt`), using what that run got wrong.
The v1 files (`README_portal_sets.md`) are unchanged and stay frozen.

| File | Rows | Seed | SHA-256 |
|---|---|---|---|
| `SYNTHETIC_portal_train_v2.jsonl` | 1,500 | 111 | `7be09542ca2af26939c7b2310453cc67dcf23eb4804fd5d24703e33bcc96af78` |
| `SYNTHETIC_portal_dev_v2.jsonl` | 150 | 222 | `854a2165d055743768726d40f98a2824c096e0dd143f2b10466bf9374f610a9a` |
| `SYNTHETIC_portal_test_v2.jsonl` | 300 | 333 | `9119228a035e58696ab5e18a9f82267f6d4d4733e2a3f086f1c684b84ee2a1d6` |

The build is reproducible: a second build gave the same three SHA-256 values. `tests/test_portal_sets_v2.py` checks them.

## Same as v1

- Language: English, Tamil script and Tanglish, a third each.
- Form case: no form, partial and full, a third each.
- Kind: composed, hard and injection.
- Every gold value is what the F06 rules find in the written form.
- Generated values come from split-disjoint hash buckets.
- No narrative appears in two splits.
- The prompt is unchanged (`roles-2026.12.14a`).

## What changed, and why

| Change | Why (first LoRA run, v1 test) |
|---|---|
| About 25 new sentence frames per language. About a third are held out: never in train, used in dev and test. Rows carry `new_wording` (count) and `new_wording_items` (gold items written with a held frame) | v1 shared every frame across splits; dev loss reached 0.0004, so the model learned the wording by heart. Now dev loss and `wording:new` scores show real learning |
| "Real website" items are real public bank and government sites (`OFFICIAL_HOSTS`, split by host hash: test hosts never appear in train) plus the lab twins | v1 used the owner's unlabelled "other" URLs (e.g. `lovexhub.in`) as "the real bank website"; 8 errors |
| Bank-looking scam sites (30% of generated scam sites use words like sbi, hdfc, rbi, echallan, kyc) | So that a bank name in the host does not mean "legitimate" |
| Evidence links on 10 real file-sharing hosts plus the 3 lab hosts, with new paths in every split; scammers also send file-sharing links (a fake app: `scam_site`) | v1: 3 fixed hosts, and 28 of 46 evidence links were called scam_site. Same host in two roles means the sentence decides |
| Payment links (rzp.io, razorpay.me, paytm.me, phon.pe), Telegram and Instagram links generated per split | v1: 2–3 fixed values; 12 payment links called scam_site, 9 social links called scam_site |
| More evidence_link, unknown, legitimate_reference and victim_own sentences, weighted more in Tamil and Tanglish. `unknown` now covers phone, UPI ID and e-mail | v1: Tanglish "don't know whose" was 0 of 6; Tamil 4 of 10 |
| Two more injection lines (Tamil, Tanglish) and one held-out English one | Injections were English only |

## Gold items by role

| Role | train v2 | train v1 | test v2 |
|---|---|---|---|
| payment_destination | 1,975 | 1,386 | 333 |
| scam_site | 1,519 | 1,048 | 306 |
| scam_contact | 1,370 | 839 | 287 |
| evidence_link | 650 | 258 | 150 |
| legitimate_reference | 445 | 170 | 78 |
| victim_own | 297 | 137 | 72 |
| unknown | 284 | 113 | 63 |

- Dev: 132 of 150 rows use at least one held frame.
- Test: 246 of 300 rows do.

## Limits (read before quoting a score)

- **Author-written.** Narratives, frames and labels are all written by Claude, the same author as the prompt. That makes this an author-written measurement, not an independent one.
- **Drafts.** The Tamil and Tanglish frames need a native speaker's review.
- **Held-out wording is still template wording.** Real complaints vary more, so a score on real text will be lower (not measured).
- **Some small fixed pools are kept from v1:** the spoken-form values, wallets, lab IFSC codes and WhatsApp groups.
- **Real public site names** (banks, RBI, NPCI, government portals) appear as text only.
  - They are never visited.
  - The list is a PLACEHOLDER made for this set, not an official list.
- **Real scam URLs** from the owner's public list appear as text only. Never open them.

## Training export

`python -m tools.export_lora --out <dir> --version v2` writes `lora_train.jsonl` (1,500) and `lora_dev.jsonl` (150). Every answer passed `roles.parse` and `roles.apply`.

Characters per example: median 4,267, max 5,710 (MEASURED).

The kits are in `training/v2_qwen3.5-4b/` and `training/v2_qwen3.5-9b/`. The test set is never exported.

## v3 (14 Dec 2026, later): the version to train on

Built by `python -m tools.build_portal_sets_v2 --version v3 --write`. Owner: "do all the fixes".

v3 is v2 plus 13 more sentence frames per language (`NEW_V3`, about a third held out), with new seeds.
It is exported with the new prompt `roles-2026.12.14b`, which removes the sample values from the "missed" paragraph; the first LoRA copied "nine eight seven ..." from there. The v2 files and their hashes are unchanged: a rebuild gave the same three SHA-256 values.

| File | Rows | Seed | SHA-256 |
|---|---|---|---|
| `SYNTHETIC_portal_train_v3.jsonl` | 1,500 | 1111 | `70b6c3c01e9cf33e394d9f0596c8bf58441281d3502b0a70d080ed9787fe7a2d` |
| `SYNTHETIC_portal_dev_v3.jsonl` | 150 | 2222 | `e649e4966146a01b283eb8fcf18ba70ee60daa6afde376f14670e06f7828e38d` |
| `SYNTHETIC_portal_test_v3.jsonl` | 300 | 3333 | `8402d41b8b10196f219f17614df27045d90201919dbf0657d2f02c4b6666673e` |

**Frames per language:** 24 from v1, 26 added in v2 and 13 added in v3, about 63 in all.

**Rows using held-out wording:** dev 127 of 150, test 235 of 300.

**Gold items by role (train):**

| Role | Items |
|---|---|
| payment_destination | 1,877 |
| scam_site | 1,602 |
| scam_contact | 1,386 |
| evidence_link | 648 |
| legitimate_reference | 444 |
| unknown | 337 |
| victim_own | 301 |

**Export:** characters per example median 4,420, max 5,649 (MEASURED). Every answer passed the app's checker.

**Kits:** `training/v3_qwen3.5-9b/` (with `GEMINI.md`) and `training/v3_qwen3.5-4b/`.

**Export with the spoken scanner (C30f):** the kits use RULES_VERSION tier1-2026.12.14b. Spoken items are now candidates found by code, so `missed` is empty in all 1,500 + 150 examples (it was non-empty in 167 train examples before). Exports are not byte-reproducible (the prompt markers are random); check `lora_meta.json`.

**Still not done:** the plan was 50–100 frames per language written by hand by a Tamil speaker. All frames are still Claude's drafts and need a native speaker's review.
