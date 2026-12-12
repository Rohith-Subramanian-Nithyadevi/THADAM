# SYNTHETIC labelled set for F06 indicator extraction

`SYNTHETIC_extract_eval_v1.jsonl`: 224 made-up complaint narratives (56 each in English, Tamil, Hindi and
Tanglish; 40 hand-written hard cases, 184 composed from sentence frames; 20 with no indicator). Built by
`python -m tools.build_extract_eval --write` and **frozen on 12 Dec 2026 before any extraction rule was
written**. SHA-256 `16bb46633e56908d214c6a6a8aa95bbe2a6b2dad8b0b1127fe2df5c87679c2bd` (a test checks it).
Changing a label means a new file (`_v2`) and a new entry in DECISIONS, never an edit of this one.

**Limits.** The narratives and labels were written by Claude, who also writes the rules, so scores on this
set are an author-written measurement, not an independent one (owner decision, 12 Dec). Tamil and Hindi
wording is a draft. Real complaints are longer, messier and contain things this set does not.

Each line: `{"id", "lang", "kind": "hand"|"composed", "text", "gold": [[type, value], ...]}`. Scoring
compares the set of `(type, value)` pairs per narrative (a value mentioned twice counts once).

## What is labelled, and how values are written

| Type | Labelled when | Value |
|---|---|---|
| url | Any web link (`http(s)://`, `hxxp(s)://`, `www.`, or a host followed by a path) that is not a social, WhatsApp or payment link | `scheme://host/path?query`: scheme and host lower-case (`hxxp`→`http`, no scheme → `http`), path kept as written (`/` if none), `utm_*`, `fbclid`, `gclid` dropped from the query, no fragment |
| domain | The host of every url, and a bare host in the text (`sbi-kyc.top`, `sbi-kyc dot top`) | Host, lower-case, leading `www.` removed. **Not** for e-mail domains or social/WhatsApp/payment hosts |
| ip | An IPv4 address, alone or as a url host | Dotted form |
| email | An e-mail address, also written `[at]`, `(at)`, `[dot]` | Lower-case |
| phone | A phone number (Indian with or without +91 or 0, spaces or dashes inside; foreign only with `+` and country code); also the number of a WhatsApp mention | E.164 (`+919000010101`) |
| whatsapp | `wa.me/<number>`, a number next to the word WhatsApp (any of the four languages), or a `chat.whatsapp.com` group link | E.164 number, or `chat.whatsapp.com/<code>` (code as written) |
| social_profile_url | A link to an Instagram, Facebook or Telegram profile, page, channel or group | `https://host/path`, host without `www.`/`m.`, path lower-case except Telegram invite codes (`/+code`), trailing `/` removed, only `profile.php?id=` kept |
| instagram_handle | `instagram.com/<h>`, or `@h`/`h` right after Insta/Instagram/IG | Lower-case, no `@` |
| facebook_profile | `facebook.com/<name>` or `profile.php?id=<n>` | `facebook.com/<name>` lower-case, or `facebook.com/profile.php?id=<n>` |
| telegram_handle | `t.me/<h>`, or `@h` right after Telegram/TG (invite links are not handles) | Lower-case, no `@` |
| upi_vpa | `name@handle` with no dot after the handle; also the `pa=` of a `upi://pay` link | Lower-case |
| payment_link | `upi://pay?...`, or a link on a payment-link service (`rzp.io`, `razorpay.me`, `paytm.me`, `phon.pe`) | `upi://pay?pa=<vpa>`, or `https://host/path` (path as written) |
| ifsc | 4 letters, `0`, 6 letters/digits | Upper-case |
| bank_account | 9 to 18 digits (spaces or dashes inside) next to an account word (account, A/c, Acct, கணக்கு, खाता) | Digits only |
| crypto_wallet | Bitcoin, Tron or Ethereum address | As written; Ethereum and `bc1` addresses lower-case |

**Not labelled:** amounts, dates, times, UTR and order numbers, PIN codes, file names, version numbers,
the redaction tokens (`[COMPLAINANT_MOBILE]`…), and anything only an AI reading could find (tier 3, F07).
`other_identifier` is not in this set.
