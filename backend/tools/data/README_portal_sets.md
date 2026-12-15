# Portal-shaped F07 sets v1 (14 Dec 2026, DECISIONS C29)

Built by `python -m tools.build_portal_sets --write` (tests container; owner lists mounted at `/owner`).

| File | Rows | SHA-256 |
|---|---|---|
| SYNTHETIC_portal_train_v1.jsonl | 1,000 | b083b324d304212350d35eeb144fb80297d269a6f68a21f09a70bc608371e0e7 |
| SYNTHETIC_portal_dev_v1.jsonl | 100 | dc80bc094fe881fea7dede9bc70e90f6ed2b67007bf9e62ea8407bd4e2c24b73 |
| SYNTHETIC_portal_test_v1.jsonl | 200 | bbd397276a83fdaad775c6e88409100908386a83f1795680f49b3f5531e76596 |

Inputs (owner, 13 Dec 2026, public lists, read as text only, never visited):
`indian_scam_dataset.csv` sha256 eeef5a72...f18d3 (5,010 URLs; 1,251 scam and 3,340 other kept after removing any
URL with `@`, `%40`, a query string or more than 70 characters) and `payu_upi_handles.csv` sha256 325ed5ee...ee283
(83 handles). Everything else is generated or comes from the F06/F07 SYNTHETIC pools (D24).

Row: `id, split, lang, kind, case, text, gold [[type, value, role]], written {"type value": as written}, form`.
`form` is null (case no_form) or the portal fields a victim might have filled: category path, lost_money,
payment_modes, lost_crypto, platforms, raised_by, facts [[type, value, source label]]. Names and lists are
PLACEHOLDER - NOT THE OFFICIAL SCHEMA (portal capture 13 Dec 2026).

- partial: category (2 levels), usually lost_money, usually the platform. No identifiers.
- full: also sub-sub-category, payment modes, lost crypto, raised by, and about 60% of the scam identifiers as
  typed suspect fields, sometimes one suspect phone that the narrative does not mention.

How it is used: `eval_roles --set <file>` sends each row as the job would (form block, typed identifiers as
candidates); identifiers whose role the form fixes are left out of the scores and counted separately.

Limits (say these with any score):
- Author-written: the same author (Claude) wrote the frames, the labels and the prompt.
- One set of sentence frames for all splits (from build_role_eval). Test measures new values, combinations and
  forms, not new wording. Native speakers should add Tamil and Tanglish frames before any claim about language.
- Values from the wide pools (sites, phones, UPI IDs, accounts, e-mail) are split by hash: none in test is in
  train. Values from the small fixed lab pools (spoken, wallet, evidence, own/legit) repeat across splits.
- Generated phone numbers, accounts and UPI IDs are random and made up; they could match a real one by chance.
  They are never called, paid or looked up.
- The victim's own details in a portal Payments row are never in a row: code removes them before the model.
