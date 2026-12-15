# Work for people, not for Claude (F07 training, 14 Dec 2026)

There are two tasks in this folder. Claude cannot do either of them well.
- Claude drafted every sentence frame and the spoken-word list, so it cannot judge its own Tamil.
- A test set written by Claude would not show how real people write.

**SYNTHETIC only.** Never write a real complaint, a real person's name or number, or a real scam site. Use the lab values listed below.

## 1. Review the wording (a Tamil speaker, about 2 hours)

| File | What to check |
|---|---|
| `F07_frames_review.csv` | 218 sentence frames (v1, v2, v3) in English, Tamil and Tanglish. Is each one natural, the way a victim would really write it? |
| `F06_spoken_words_review.csv` | 300 words for spoken digits and symbols. Is each word right, and is anything common missing? |

For each row:
1. Fill `reviewer_ok` with yes or no.
2. If no, write a better version in `corrected_frame` / `corrected_word`, and keep the `{s}` slot.
3. Add `comment` if useful.

New frames can be added at the end. Say the role, and whether the frame is for dev/test only.

Then the THADAM team:
1. Copies the corrections into the builders (`backend/tools/build_role_eval.py`, `build_portal_sets_v2.py`) and `backend/app/data/spoken_words_ta.json`.
2. Builds a new set version (v4).
3. Re-exports the training data.

The frozen v1–v3 files are never changed.

Re-make the sheets after a change:
`docker compose --profile test run --rm --no-deps --user 0 -v <repo>/docs/review:/out tests python -m tools.frame_review --out /out`

## 2. Write a natural test set (2–4 people, about 50 complaints each)

Start from `F07_natural_test_template.csv`, which has 3 EXAMPLE rows; they are skipped. Each new row is one complaint, written the way a victim would write it:
- mixed order, missing words, typing mistakes, half sentences;
- English, Tamil or Tanglish;
- if possible, a third of each.

**Do not copy** the generated sentences or the template sentences.

The `items` column has one identifier per line:

    type | value | role
    domain | quickprofit-trade.test | scam_site | quickprofit hyphen trade dot test

- **Types:** phone, whatsapp, email, upi_vpa, domain, url, bank_account, ifsc, crypto_wallet, payment_link, telegram_handle, instagram_handle, facebook_profile, social_profile_url, ip.
- **Roles:** scam_site, scam_contact, payment_destination, victim_own, legitimate_reference, evidence_link, unknown.
- **The fourth part (how it is written)** is only needed when the rules do not find the value by themselves. The checker tells you when.
- **A link gives two items:** the url and its domain, with the same role.

**Lab values you may use** (anything else is refused):

| Kind | Allowed values |
|---|---|
| Phones | +91 90000 1xxxx, +91 80000 1xxxx, +91 70000 1xxxx, +91 63000 1xxxx |
| Sites, links, e-mails | any name ending in `.test` (for example `quickprofit-trade.test`, `labdrive.test/s/abc`, `support@refund-helpdesk.test`) |
| Official bank or government sites | allowed **only** as `legitimate_reference` (for example `onlinesbi.sbi`, `cybercrime.gov.in`) |
| UPI IDs | ending in `@labupi`, or starting with `lab` |
| Accounts | 50100123456781, 60200987654312, 31000456789023, 12340056781234, 90876543210011 |
| IFSC | starting `LABK` (for example LABK0004521) |
| Handles | starting with `lab` |
| IPs | 192.0.2.x, 198.51.100.x or 203.0.113.x |

Check, convert and score (THADAM laptop):

    docker compose --profile test run --rm --no-deps -v <folder with the csv>:/in:ro tests python -m tools.natural_set --check /in/natural.csv
    docker compose --profile test run --rm --no-deps --user 0 -v <repo>/backend/tools:/srv/tools -v <folder>:/in:ro tests python -m tools.natural_set --write /in/natural.csv
    docker compose run --rm --no-deps -v <repo>/backend/tools:/srv/tools:ro llm-worker python -m tools.eval_roles --model thadam-roles --set tools/data/SYNTHETIC_natural_test_v1.jsonl

Compare that score with the score on the generated test sets. The gap is the real-world drop.

**Never train on this set.**
