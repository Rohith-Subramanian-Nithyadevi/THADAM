# Database design

Status: Phase 1 design, approved 12 Dec 2026. **Built so far (F01, migration `0001_foundation`):** the three extensions, the four schemas, `app.user_role`, `app.app_user`, `audit.event` with its triggers, and the functions `audit.verify_chain`, `audit.payload_hash`, `audit.compute_event_hash`, `audit.forbid_change`. **F02, migration `0002_sessions`:** `app.session` and `app.app_user.totp_last_step`. Every other table below is still design and will be created by a later Alembic migration (master prompt §10: "Alembic migrations only").

Engine: PostgreSQL 16 (pinned 16.x in P0). Extensions: `pg_trgm` (look-alike search), `pgcrypto` (SHA-256 in triggers), `citext` (case-insensitive user names). pgvector is deferred (DECISIONS C3).

---

## 1. The big picture in plain words

- **Four schemas** (a schema is a named folder of tables inside one database):
  - `app`: our own working data (complaints, indicators, captures, scores, reviews…).
  - `cfg`: settings the Wing can change (rules, weights, sources, gateways). Every version is kept and hash-stamped.
  - `gov`: everything shaped by a **government format**: the NCRP column-mapping profiles, the official website-type list, the notice and certificate templates, the legal mapping, and the **24-field output view**. Real government formats are dropped in here without touching `app`.
  - `audit`: the append-only, hash-chained log of everything that happened.
- **One row per real thing.** An indicator (for example a domain) is stored once, however many complaints mention it. Each mention is a "sighting".
- **Nothing important is overwritten.** Decisions, status changes, scores and evidence are new rows; the "current" value is the latest row. That gives history for free and makes court questions answerable.
- **Files live on disk, named by their SHA-256** ("content-addressed"). Rows point to files by that hash.
- **Personal data is minimised and the remainder is stated honestly** (§13): the original file is not kept, complainant columns are hashed, and narrative text is redacted for the complainant's own details and then encrypted. It may still contain other people's details.
- **Unknown is a real value.** Flags are TRUE, FALSE or UNKNOWN; lookups record `unknown_offline` / `error`; nothing turns Unknown into "Not Found".

---

## 2. ER diagram

Split into four parts so each fits on a screen. Arrows read "many → one".

### 2.1 Intake, complaints and indicators

```mermaid
erDiagram
  APP_USER ||--o{ SESSION : has
  APP_USER ||--o{ BATCH : uploads
  MAPPING_PROFILE ||--o{ BATCH : "maps columns of"
  BATCH ||--o{ BATCH_ROW : contains
  COMPLAINT ||--o{ COMPLAINT_REVISION : "versions"
  BATCH_ROW ||--o| COMPLAINT_REVISION : "produces"
  COMPLAINT_REVISION ||--o{ SIGHTING : "mentions"
  INDICATOR ||--o{ SIGHTING : "seen in"
  INDICATOR ||--o| DOMAIN : "detail (type=domain)"
  INDICATOR ||--o| URL : "detail (type=url)"
  DOMAIN ||--o{ URL : "hosts"
  INDICATOR ||--o{ INDICATOR_STATUS_FACT : "status facts"
  INDICATOR ||--o{ LOOKALIKE_MATCH : "similar to"
  LLM_CALL ||--o{ SIGHTING : "labelled by"
  WORK_ITEM }o--|| BATCH_ROW : "tracks (polymorphic)"
```

### 2.2 Capture, enrichment, intelligence, payments

```mermaid
erDiagram
  URL ||--o{ CAPTURE_JOB : "queued for"
  PERSONA ||--o{ CAPTURE_JOB : uses
  CAPTURE_JOB ||--o| CAPTURE : "result"
  CAPTURE ||--o{ CAPTURE_HOP : "redirect chain"
  CAPTURE ||--o{ CAPTURE_ARTIFACT : "files"
  ARTIFACT_BLOB ||--o{ CAPTURE_ARTIFACT : "stored as"
  CAPTURE ||--o{ BLOCKED_REQUEST : "blocked"
  CAPTURE ||--o{ PAYMENT_FINDING : "shows"
  PAYMENT_MODE ||--o{ PAYMENT_FINDING : "mode"
  GATEWAY ||--o{ PAYMENT_FINDING : "gateway"
  INDICATOR ||--o{ PAYMENT_FINDING : "payment id"
  DOMAIN ||--o{ DNS_SNAPSHOT : ""
  DOMAIN ||--o{ REGISTRATION_SNAPSHOT : ""
  DOMAIN ||--o{ TLS_SNAPSHOT : ""
  INDICATOR ||--o{ IP_SNAPSHOT : "type=ip"
  INTEL_SOURCE ||--o{ INTEL_FEED_ENTRY : mirrors
  INTEL_SOURCE ||--o{ INTEL_SOURCE_REFRESH : refreshes
  INDICATOR ||--o{ INTEL_CHECK : checked
  INTEL_CHECK ||--o{ INTEL_HIT : hits
  INTEL_FEED_ENTRY ||--o{ INTEL_HIT : ""
```

### 2.3 Scoring, classification, review, campaigns

```mermaid
erDiagram
  RULE_CONFIG ||--o{ RULE : defines
  RULE_CONFIG ||--o{ SCORE_RUN : "scored with"
  URL ||--o{ SCORE_RUN : scored
  SCORE_RUN ||--o{ FLAG_RESULT : "one per rule"
  FLAG_RESULT ||--o{ FLAG_CONFIRMATION : "human check"
  URL ||--o{ CLASSIFICATION_PROPOSAL : "AI proposal"
  WEBSITE_TYPE ||--o{ REVIEW_DECISION : ""
  FRAUD_TYPE ||--o{ REVIEW_DECISION : ""
  COMPLAINT ||--o{ RECORD : ""
  URL ||--o{ RECORD : ""
  RECORD ||--o{ REVIEW_DECISION : decisions
  RECORD ||--o{ ACTION_SUGGESTION : suggestions
  APPROVAL }o--|| APP_USER : "maker / checker"
  INDICATOR ||--o{ EDGE : "src / dst"
  EDGE_TYPE ||--o{ EDGE : typed
  CAMPAIGN ||--o{ CAMPAIGN_MEMBER : has
  INDICATOR ||--o{ CAMPAIGN_MEMBER : "in"
  CAMPAIGN ||--o{ CAMPAIGN_EVENT : "split/merge log"
```

### 2.4 Outputs, monitoring, audit

```mermaid
erDiagram
  NOTICE_TEMPLATE ||--o{ NOTICE : "rendered from"
  CAMPAIGN ||--o{ NOTICE : "one notice per campaign"
  NOTICE ||--o{ NOTICE_ITEM : "URL annex"
  RECORD ||--o{ NOTICE_ITEM : ""
  RECORD ||--o{ EVIDENCE_BUNDLE : ""
  COMPLAINT_REVISION ||--o{ REPORT : "PDF about one version (F30)"
  REPORT_BATCH |o--o{ REPORT : "all reports of a list (F30b)"
  EVIDENCE_BUNDLE ||--o{ BUNDLE_FILE : contains
  ARTIFACT_BLOB ||--o{ BUNDLE_FILE : ""
  FRAUD_TYPE ||--o{ LEGAL_MAPPING : "PLACEHOLDER provisions"
  INDICATOR ||--o| MONITOR_TARGET : watched
  MONITOR_TARGET ||--o{ MONITOR_RUN : runs
  MONITOR_RUN ||--o{ CHANGE_EVENT : detects
  CHANGE_EVENT ||--o| ALERT : raises
  AUDIT_EVENT ||--|| AUDIT_EVENT : "prev_hash chain"
```

---

## 3. Enums (fixed system states) vs lookup tables (Wing-extensible vocabularies)

Rule (DECISIONS C13): if the **Wing must be able to add a value without a code change**, it is a lookup table. If a value is a **state the code itself acts on**, it is a Postgres enum (adding one needs a migration, which is right, because code must handle it).

### 3.1 Enums

| Enum | Values | Source |
|---|---|---|
| `user_role` | analyst, reviewer, admin, auditor | Master prompt §16 |
| `batch_state` | received, mapping_required, queued, processing, completed, completed_with_errors, failed | Design |
| `row_state` | pending, quarantined, parsed, extracted, done, error | Design |
| `work_state` | queued, leased, done, failed, dead | Design (C8) |
| `indicator_type` | url, domain, ip, email, phone, social_profile_url, instagram_handle, facebook_profile, telegram_handle, whatsapp, upi_vpa, bank_account, ifsc, crypto_wallet, payment_link, other_identifier, **infrastructure:** asn, nameserver, certificate, registrar, gateway, page_fingerprint, favicon_hash, analytics_id | PS (b) list + graph node kinds (dossier F10) |
| `extractor_kind` | structured_field, regex, ner, llm, capture, enrichment, analyst | Design |
| `indicator_role` | scam_site, scam_contact, payment_destination, victim_own, legitimate_reference, evidence_link, unknown | Dossier F2 |
| `correlation_status` | new, previously_reported, blacklisted, under_monitoring, previously_actioned, whitelisted_benign | PS (c), verbatim set |
| `lookalike_method` | tld_variant, edit_distance, jaro_winkler, confusable_skeleton, brand_lure, permutation, html_tlsh, screenshot_phash | Dossier F3 |
| `capture_outcome` | success, **PS (d) failures:** page_unavailable, login_required, private_profile, account_suspended, access_denied, captcha_bot_protection, geo_blocked, timeout, domain_expired, dns_resolution_failure; **system:** blocked_by_safety_guard, skipped_allow_listed, not_attempted_offline, error_other | PS (d) 10 failure types + 4 honest system outcomes. `geo_blocked` is always stored with `outcome_confidence = 'suspected'` and shown as "Geo-blocked (suspected)" |
| `artifact_kind` | screenshot, dom_html, visible_text, har, warc, wacz, qr_image, favicon, image_crop, raw_rdap, raw_whois, score_input, docx, pdf, manifest | Design (no `upload` kind: original files are not kept, C5) |
| `lookup_status` | ok, no_record, timeout, error, refused, offline, switched_off, not_built, skipped (built F10) | Design (Unknown ≠ Not Found) |
| `tri_state` | true, false, unknown | Dossier §3 hidden requirement |
| `blacklist_state` | confirmed_blacklisted, reported, suspected, not_found, unknown | PS (f), verbatim set |
| `review_state` | ai_proposed, under_review, confirmed, rejected, modified, needs_examination, benign_false_positive | PS (l) + dossier F9 |
| `review_action` | accept, reject, modify, select_other_category, requires_further_examination, mark_benign_false_positive, add_remark, record_evidence | PS (l), 8 actions (+ "confirm individual red flags" lives in `flag_confirmation`) = all 9 |
| `flag_human_state` | pending, confirmed, rejected | PS (h) "Human Verification" values |
| `risk_level` | low, medium, high, critical | PS section C |
| `action_recommended` | monitor, verify, block, notice, other | PS section C, verbatim |
| `change_type` | ip_change, dns_change, hosting_change, registrar_change, ssl_certificate_change, website_content_change, payment_gateway_change, payment_identifier_change, new_related_domain, blacklist_status_change, availability_status_change | PS (p), 11 verbatim |
| `alert_state` | open, acknowledged, closed | Design |
| `config_state` | draft, active, retired | Design |
| `notice_state` | draft, approved_draft, superseded | Design (the tool never "issues") |
| `campaign_status` | open, actioned, closed | Dossier A1 |

### 3.2 Lookup tables (seeded, editable through Admin, versioned through audit)

`gov.website_type` (21 PS classes), `gov.fraud_type` (PLACEHOLDER 21 + abstain), `gov.classification_signal` (12 PS signals), `gov.classification_signal_feature`, `gov.ncrp_canonical_field`, `gov.mapping_profile`, `gov.notice_template`, `gov.legal_mapping`, `gov.legal_setting`, `gov.output_value_map`, `cfg.payment_mode` (14 PS modes), `cfg.rule_family`, `cfg.rule_config`, `cfg.rule`, `cfg.status_precedence`, `cfg.action_rule`, `cfg.intel_source`, `cfg.gateway`, `cfg.psp_handle`, `cfg.ifsc_bank`, `cfg.brand`, `cfg.allow_list_entry`, `cfg.persona`, `cfg.edge_type`, `cfg.network_switch`.

---

## 4. Data dictionary

Conventions for every table unless stated: `id` is `bigint GENERATED ALWAYS AS IDENTITY` primary key; times are `timestamptz` stored in UTC (screens show IST, Asia/Kolkata); `created_at timestamptz NOT NULL DEFAULT now()`; hashes are `bytea` of exactly 32 bytes (`CHECK (octet_length(x)=32)`); `is_synthetic boolean NOT NULL DEFAULT false` on rows that can originate from test data.

### 4.1 Schema `app` — users and sessions

**app.app_user**: one local officer account.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | uuid PK default gen_random_uuid() | no | Account id |
| username | citext UNIQUE | no | Login name, case-insensitive |
| display_name | text | no | Name shown on screens and documents |
| role | user_role | no | One role per account (keeps permission checks simple) |
| password_hash | text | no | Argon2id hash string |
| totp_secret_enc | bytea | yes | TOTP secret encrypted with Fernet; the key is derived (HKDF-SHA256) from `THADAM_APP_KEY` in `.env`, outside the database. Null until the first login after creation or a TOTP reset |
| totp_enabled | boolean | no | Enrolment confirmed by a first correct code. **Every role must use TOTP** (owner decision, 12 Dec 2026): until this is true, a correct password only leads to enrolment. CHECK: cannot be true without a secret |
| totp_last_step | bigint | yes | 30-second step of the last accepted code; a code from the same or an earlier step is refused (no reuse) |
| failed_logins | smallint | no | Consecutive failures (wrong passwords and wrong TOTP codes both count); reset by a full login or when a lock runs out |
| locked_until | timestamptz | yes | Lockout end: 15 minutes after the 5th failure (config `lockout_minutes`) |
| is_active | boolean | no | Disabled accounts cannot log in (never deleted: audit references them) |
| created_by | uuid FK app_user | yes | Admin who created it |
| created_at | timestamptz | no | |

**app.session**: one login session.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | uuid PK | no | |
| user_id | uuid FK app_user | no | |
| token_sha256 | bytea UNIQUE | no | Hash of the cookie token (the token itself is never stored) |
| totp_passed | boolean | no | Second factor completed |
| created_at, last_seen_at, expires_at | timestamptz | no | Idle timeout 30 min, absolute 12 h (config). Before the TOTP step, `expires_at` is 5 minutes after the password |
| revoked_at, revoke_reason | timestamptz, text | yes | Ended: logout, expired, locked, user_changed (role), disabled, totp_reset, reseeded. CHECK: both set or both null. Sessions are never deleted (no DELETE grant) |
| client_ip, user_agent | text | yes | For audit |

### 4.2 Schema `app` — intake

**app.batch**: one uploaded daily file.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| file_name | text | no | Original name (display only) |
| file_sha256 | bytea UNIQUE | no | Hash of the uploaded bytes; **same file twice → same batch** (idempotency) |
| file_size | bigint CHECK ≤ upload limit | no | |
| header_list | text[] | no | Column headers as received (no personal data). **The original file itself is not kept** (DECISIONS C5): it contains complainant details. The file hash proves which file was received; NCRP remains the system of record. |
| mapping_profile_id | bigint FK gov.mapping_profile | yes | Null while waiting for the officer to map columns |
| state | batch_state | no | |
| row_count, ok_count, quarantined_count, error_count | integer | no | Counters for the Intake screen. `row_count` is set at upload; the other three are **counted from the rows** when the batch finishes (never incremented). While a batch is open the API adds `pending_count`, counted from the partial index `batch_row_pending` |
| uploaded_by | uuid FK app_user | no | |
| uploaded_at, completed_at | timestamptz | no / yes | |
| is_synthetic | boolean | no | True when every non-empty `Acknowledgement_No` starts with `SYNTHETIC-` (and there is at least one). While `real_data_allowed` is false (the default, real-data gate), any other file is refused and **no row of it is stored** |
| CHECK `mapped_when_past_mapping` | | | Past `received`/`mapping_required`, a mapping profile must be set |

Built in F05 (migration 0004). States used: `mapping_required` → `queued` → `processing` → `completed` / `completed_with_errors` / `failed`.

**app.batch_row**: one spreadsheet row.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| batch_id | bigint FK batch | no | |
| row_no | integer | no | Row number in the file (UNIQUE with batch_id) |
| row_sha256 | bytea | no | Keyed HMAC-SHA256 of the canonicalised **original** row (canonical field → trimmed value, sorted-key JSON). Keyed (HKDF from `THADAM_APP_KEY`, its own label), so it cannot be used to guess phone numbers by brute force |
| cells | jsonb | no | Non-personal cell values keyed by **canonical** field name. The complainant columns are already replaced by HMAC + mask, and the **narrative is not in here** (it goes only to the encrypted column in `complaint_revision`). JSONB because the file layout is the one thing we do not control. |
| ncrp_ack_no | text | yes | Acknowledgement number of the row (null when missing or unsafe) |
| complainant_name_hmac, complainant_mobile_hmac, complainant_email_hmac, complainant_mobile_mask | bytea / text | yes | Computed **by the api at upload**, so the worker never needs the key. Mask CHECK `^\*{6}[0-9]{4}$` |
| narrative_enc, narrative_redactions, narrative_lang | bytea / jsonb / text | yes | **Staging only**: the redacted, encrypted narrative waits here until the worker copies it into `complaint_revision`, then it is set to NULL (also for rows that end in `error`) |
| state | row_state | no | `pending` → `done` / `error`; or `quarantined` at upload |
| quarantine_reason | text ≤ 300 | yes | Plain words that name the column, never the value: "Acknowledgement_No is missing", "Acknowledgement_No has characters that are not allowed", "Cell in column X starts like a spreadsheet formula", "Cell in column X is longer than 20000 characters". CHECK: present exactly when quarantined. A quarantined row keeps **no cell values** (`cells = {}`), no narrative and no HMACs |
| error | text ≤ 300 | yes | Database refusal for one row (class name only, no values) |
| complaint_revision_id | bigint FK complaint_revision | yes | Set when processed (also when identical content already existed) |

Formula rule: a cell is formula-like if it starts with `=`, `@`, tab or carriage return, or with `+`/`-` unless the whole cell is number-like (`^[+-]?[\d\s().,-]+$`), so `+91 90000 10101` and `-500` pass.

**app.complaint**: one NCRP complaint, identified by its acknowledgement number.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| ncrp_ack_no | text UNIQUE | no | External key (`Acknowledgement_No` / `Complaint_ID` in the placeholder profile) |
| latest_revision_id | bigint FK complaint_revision | yes | Fast pointer to the current version |
| first_batch_id | bigint FK batch | no | Where we first saw it |
| is_synthetic | boolean | no | |

**app.complaint_revision**: the content of a complaint as delivered in one row. The same complaint can come again with updated status → new revision; identical content → no new row (`UNIQUE(complaint_id, row_sha256)`).

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| complaint_id | bigint FK complaint | no | |
| batch_row_id | bigint FK batch_row | no | Provenance |
| row_sha256 | bytea | no | |
| complaint_datetime, incident_datetime | timestamptz | yes | Parsed; raw text kept in `cells` if unparseable |
| category, sub_category | text | yes | As given by NCRP |
| state_name, district, police_station | text | yes | |
| complainant_name_hmac, complainant_mobile_hmac, complainant_email_hmac | bytea | yes | Keyed HMAC-SHA256; lets us link repeat complainants without storing who they are |
| complainant_mobile_mask | text | yes | e.g. `******4321`, for officer orientation only |
| suspect_name, suspect_mobile, suspect_email, suspect_website_url, suspect_social_handle, suspect_bank_account, suspect_ifsc, suspect_upi_id, suspect_wallet_id | text | yes | Suspect fields as given; also turned into indicators with extractor `structured_field` |
| transaction_id, transaction_date_raw | text | yes | |
| fraud_amount | numeric(14,2) | yes | Parsed; `fraud_amount_raw text` keeps the original |
| narrative_enc | bytea | yes | `Crime_Additional_Information` after replacing this complainant's own name, mobile and email (matched from the same row) with `[COMPLAINANT_NAME]`, `[COMPLAINANT_MOBILE]`, `[COMPLAINANT_EMAIL]`; then encrypted by the app (Fernet). **May still contain other personal data**: see §13 |
| narrative_redactions | jsonb | yes | Counts of tokens replaced, e.g. `{"COMPLAINANT_MOBILE": 2}`; no values |
| narrative_cleared_at | timestamptz | yes | Set when the retention job clears `narrative_enc` (§13) |
| narrative_lang | text | yes | Guessed by script and a short Tanglish word list (no model): en, ta, hi, tanglish, mixed, unknown. Identifiers (URLs, e-mails, UPI IDs, tokens) are ignored when guessing |
| ncrp_status | text | yes | `Current_NCRP_Status` |

**app.work_item**: the per-step progress tracker that makes processing restartable.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| stage | text | no | e.g. `ingest` (F05, subject `batch`), later `extract`, `llm_label`, `capture`, `enrich`, `score` |
| subject_type, subject_id | text, bigint | no | What it works on (e.g. `complaint_revision`, 42) |
| state | work_state | no | |
| attempts, max_attempts | smallint | no | Default max 3 |
| lease_owner | text | yes | Celery worker id |
| lease_until | timestamptz | yes | If now() > lease_until and state=leased, the reaper re-queues it |
| last_error | text | yes | Shown on the Intake screen |
| updated_at | timestamptz | no | |
| UNIQUE (stage, subject_type, subject_id) | | | The same step on the same thing is never queued twice |

### 4.3 Schema `app` — indicators and correlation

**app.indicator**: one distinct thing (a URL, a domain, a phone, a UPI ID, an IP, a nameserver…).

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| type | indicator_type | no | |
| value_norm | text | no | Normalised value (lower-case, punycode, canonical URL, E.164 phone, lower-case VPA) |
| value_display | text | no | As first seen (for screens) |
| first_seen_at, last_seen_at | timestamptz | no | Updated on every sighting |
| is_synthetic | boolean | no | |
| UNIQUE (type, value_norm) | | | De-duplication: one row per real thing |

As built in F06 (migration 0005): `value_norm` is 1–2048 characters. The app role has SELECT and INSERT, and UPDATE on `last_seen_at` and `is_synthetic` only (column grants): it cannot change a value or delete an indicator. `is_synthetic` stays true only while every sighting comes from a SYNTHETIC complaint. The `app.domain` and `app.url` side tables below come with F08.

**app.domain**: extra columns when `indicator.type = 'domain'`. Primary key is also a foreign key to `indicator` (1:1).

| Column | Type | Null | Meaning |
|---|---|---|---|
| indicator_id | bigint PK FK indicator | no | |
| registrable | text | no | eTLD+1 from the Public Suffix List **including private suffixes**, so `x.netlify.app` is its own registrable name |
| label | text | no | Registrable minus suffix (`sbi-kyc` for `sbi-kyc.top`) — the look-alike key |
| suffix | text | no | `top`, `co.in` |
| unicode_form | text | no | Human-readable form of an IDN |
| skeleton | text | no | Unicode confusables skeleton of the label |
| label_len | smallint | no | Short labels need a second signal (dossier F3 pitfall) |

**app.url**: extra columns when `indicator.type = 'url'`.

| Column | Type | Null | Meaning |
|---|---|---|---|
| indicator_id | bigint PK FK indicator | no | |
| domain_id | bigint FK domain(indicator_id) | no | Host's registrable domain |
| scheme, host, path | text | no | |
| query_kept | text | yes | Query string after removing tracking parameters (`utm_*`, `fbclid`…) |

**app.sighting**: one mention of an indicator in a complaint (or on a page).

As built in F06 (migration 0005): `complaint_revision_id` is **NOT NULL** for now (only complaints are read); `capture_id`, `llm_call_id` and the CHECK below are added with the capture (F09) and model (F07) features. Extra columns: `rule text` (which rule matched, `^[a-z0-9_.-]{1,40}$`), `rules_version text` (`tier1-2026.12.12`), `created_at`. `source_field` is checked against `^[a-z_]{2,40}$`; `span_end > span_start` when both are set. A unique index `sighting_once (complaint_revision_id, indicator_id, source_field, coalesce(span_start, -1))` makes a re-run add nothing. The app role has SELECT and INSERT only: no UPDATE, no DELETE (role labelling in F07 will get a column grant on `role`, `role_confidence`, `llm_call_id`).

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| indicator_id | bigint FK indicator | no | |
| complaint_revision_id | bigint FK complaint_revision | yes | Null when seen on a captured page |
| capture_id | bigint FK capture | yes | Set when seen on a page |
| source_field | text | no | `narrative`, `suspect_upi_id`, `page_text`… |
| span_start, span_end | integer | yes | Character offsets of the evidence span |
| snippet_enc | bytea | yes | ±60 characters around the span, encrypted like the narrative (a snippet is narrative text, so it gets the same protection) |
| extractor | extractor_kind | no | |
| role | indicator_role | no | Default `unknown` until labelled |
| role_confidence | numeric(4,3) | yes | 0–1 |
| llm_call_id | bigint FK llm_call | yes | Which model call set the role |
| CHECK (complaint_revision_id IS NOT NULL OR capture_id IS NOT NULL) | | | Every sighting has a source |

**app.extraction** (F06): marks that a revision has been read by one version of the rules, so a stopped job restarts where it stopped.

| Column | Type | Null | Meaning |
|---|---|---|---|
| complaint_revision_id | bigint FK complaint_revision | no | |
| rules_version | text | no | |
| sighting_count | integer | no | How many sightings this run stored |
| extracted_at | timestamptz | no | |
| PRIMARY KEY (complaint_revision_id, rules_version) | | | One mark per revision per rules version |

The app role has SELECT and INSERT only. A new rules version (a later feature) reads every revision again; the old sightings stay, tagged with their version.

**app.llm_call**: one call to the local model (the "trace").

As built in F07 (migration 0006): one row per **attempt**. Changes from the table below: `response` is stored as `response_enc` (encrypted), because the answer quotes complaint text; `model_digest` is NULL when the runtime does not report one (llama-server), never guessed; `injection_suspected` is NULL (= not checked) until the detector in F26. Extra columns: `complaint_revision_id`, `runtime_url`, `prompt_version`, `tokens_in`, `tokens_out`, `error_code` (`schema_invalid`, `http_500`, `timeout`...). `attempts` is replaced by `attempt` (1 or 2). The app role has SELECT and INSERT only.

**app.role_pass** (F07): `PRIMARY KEY (complaint_revision_id, prompt_version)`; `model_name`, `outcome` (`labelled`, `needs_human` = two unusable answers, `no_text`), `llm_call_id` (last attempt), counts `labelled`, `recovered`, `dropped` (labels or recoveries refused because the quoted evidence was not in the text or the rules did not confirm the value), `created_at`. Insert-only for the app role. It makes the slow model job restartable and is what System health counts ("waiting for AI suggestions").

**app.sighting** in F07: `llm_call_id` added; the app role may UPDATE only `role`, `role_confidence` and `llm_call_id` (column grant). Model-recovered sightings have `extractor = 'llm'`, `rule = 'llm.recover'`, `rules_version` = the prompt version, and the span of the quoted evidence. `role_confidence` stays NULL: the model's own confidence is not used as a number.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| purpose | text | no | `role_label`, `classify`, `explain`, `claims` |
| model_name, model_digest | text | no | Exact model and file hash, for reproducibility |
| prompt_sha256 | bytea | no | |
| prompt_enc | bytea | no | The prompt as sent (complainant identifiers already removed), encrypted like the narrative because it contains narrative text |
| response | jsonb | yes | Parsed JSON output |
| schema_valid | boolean | no | False → routed to a human |
| attempts | smallint | no | |
| latency_ms | integer | no | For MEASURED performance |
| injection_suspected | boolean | no | From the separate injection detector |

**app.indicator_status_fact**: one current or past status claim about an indicator, with its source. The **primary** status shown on screen is computed by precedence over the active facts; the others become secondary tags.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| indicator_id | bigint FK indicator | no | |
| status | correlation_status | no | |
| source | text | no | `internal_complaints`, `intel:openphish`, `notice:N-2026-0007`, `allow_list`, `analyst` |
| reason | text | no | Plain words |
| valid_from | timestamptz | no | |
| valid_to | timestamptz | yes | Null = still active |
| created_by | uuid FK app_user | yes | Null for system |
| UNIQUE (indicator_id, status, source) WHERE valid_to IS NULL | | | One active fact per status and source |

**app.lookalike_match**

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| indicator_id | bigint FK indicator | no | The new domain |
| matched_indicator_id | bigint FK indicator | yes | The known domain it resembles, when that domain was seen in a complaint |
| brand_id | bigint FK cfg.brand | yes | The brand, when the known domain is a brand's genuine site (not an indicator) |
| matched_domain | text | no | Registrable name compared with (shown on screen) |
| method | lookalike_method | no | Which similarity fired (always shown) |
| score | numeric(5,4) | no | 0–1 |
| computed_at | timestamptz | no | |
| CHECK num_nonnulls(matched_indicator_id, brand_id) = 1; UNIQUE (indicator_id, matched_domain, method) | | | |

Built in F08 (migration 0007). **Change from the first design (DECISIONS C23):** `matched_indicator_id` was NOT NULL, but a brand's genuine site is configuration, not an indicator, so a match is to exactly one of an indicator or a brand. Also built in 0007: `app.domain` (registrable, label, suffix, unicode_form, skeleton, label_len, psl_version; gin trigram index on `label`), `app.url`, `app.indicator_status_fact` (one active fact per indicator, status and source; `new` is never stored), `cfg.status_precedence`, `cfg.brand` (plus a `keywords` column), `cfg.allow_list_entry`, and the SQL functions `app.primary_status(id)` and `app.status_tags(id)` that apply §7. The app may only SELECT and INSERT these tables; configuration is read-only to it. A downgrade is refused while facts or matches exist.

### 4.4 Schema `app` — capture and files

**app.artifact_blob**: one stored file (content-addressed). Built in F04 (migration 0003). Write-once: `SELECT, INSERT` for `thadam_app`, and the `audit.forbid_change` trigger stops UPDATE, DELETE and TRUNCATE for every role, the owner included. Checks: `sha256` is 32 bytes, `storage_path` must equal the path made from the hash, `size_bytes` ≥ 0, `mime` is a lowercase type, `created_by_component` is a short lowercase name. A downgrade is refused while rows exist.

| Column | Type | Null | Meaning |
|---|---|---|---|
| sha256 | bytea PK | no | Hash of the bytes; also the file name on disk |
| size_bytes | bigint | no | |
| mime | text | no | Checked by content sniffing, not trusted from the source |
| storage_path | text | no | `sha256/ab/cd/<hex>` relative to the blob root |
| created_by_component | text | no | `capture`, `ingest`, `notice`… |
| created_at | timestamptz | no | |

**app.capture_job** — built in F09 (migration 0008). Also the queue: `queued` → `leased` (sent to the capture service) → `done` / `failed`. **Design change (DECISIONS C24e):** the job points at the indicator (a URL or a bare domain; a bare domain has no `app.url` row) and keeps the exact address visited.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| indicator_id | bigint FK indicator | no | The URL or domain indicator |
| target_url | text | no | Address visited (a bare domain as `https://<domain>/`) |
| persona_id | smallint FK cfg.persona | no | Desktop Chrome (default) or Pixel 7; both `en-IN`, `Asia/Kolkata` |
| reason | text | no | `first_seen`, `monitoring`, `analyst_request` |
| requested_by | uuid FK app_user | yes | Analyst or reviewer who asked |
| idempotency_key | text UNIQUE | no | `indicator_id:persona_id:reason:yyyymmddhh` (first-seen: `indicator_id:persona_id:first_seen`) so retries never double-capture |
| token | text UNIQUE | no | Random job token; the outbox folder name and the proxy tag. Results with an unknown token are refused |
| state | work_state | no | |
| attempts | smallint | no | Sent at most `capture_max_attempts` (2) times |
| created_at, sent_at, completed_at | timestamptz | — | |
| last_error | text | yes | Short reason of the last failed attempt |

`thadam_app`: SELECT, INSERT, UPDATE (no DELETE).

**cfg.persona** (F09): `id smallint`, `name`, `device` (Playwright device name), `locale`, `timezone`, `is_default` (one only), `active`. **cfg.capture_pattern** (F09, PLACEHOLDER): `outcome`, `field` (`title` / `text`), `pattern` (case-insensitive regular expression), `host_suffixes text[]` (empty = any site; private-profile and suspended-account patterns list their platform hosts), `is_placeholder`, `active`, `note`. Seeded with SYNTHETIC lab patterns only; a test keeps the seed equal to the code's defaults.

**app.capture**: the result of one visit — success, one of the 10 PS (d) failure types, or a system outcome (`blocked_by_safety_guard`, `not_attempted_offline`, `skipped_allow_listed`, `error_other`; never shown as a PS failure type). Built in F09; insert-only (the `audit.forbid_change` trigger stops UPDATE/DELETE/TRUNCATE; `thadam_app` has SELECT, INSERT). The same applies to `capture_hop`, `capture_artifact` and `blocked_request`.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| job_id | bigint FK capture_job UNIQUE | no | |
| input_url | text | no | PS (d) "actual URL" |
| final_url | text | yes | After redirects |
| outcome | capture_outcome | no | |
| outcome_confidence | text CHECK IN ('confirmed','suspected') | no | `CHECK (outcome <> 'geo_blocked' OR outcome_confidence = 'suspected')`: geo-blocking can only ever be suspected from a single egress location (DECISIONS C16) |
| outcome_detail | text | yes | Plain-words reason (e.g. "Cloudflare challenge page detected") |
| http_status | smallint | yes | Final status |
| scheme | text | yes | http / https |
| started_at, finished_at | timestamptz | no | UTC; IST shown on screens and documents |
| page_title | text | yes | |
| egress_ip | inet | yes | The address we visited from. **Not filled yet in F09** (Unknown) |
| screenshot_sha256 | bytea FK artifact_blob | yes | PS (d) SHA-256 of the screenshot, computed at write time and re-checked on collect |
| elements | jsonb | yes | Forms (password/OTP/card/Aadhaar/PAN/UPI fields), login, registration, payment, contact, claims. JSONB: varies per page. |
| third_party_domains | text[] | yes | Hosts the page loaded from |
| tls | jsonb | yes | Certificate checked separately with Python `ssl` through the proxy (the browser ignores certificate errors so a bad certificate does not hide evidence; C24c): checked, valid, error, which trust (system or lab CA), subject, issuer, dates, SANs |
| tool_versions | jsonb | no | Playwright, Chromium, our code version |
| persona_id | bigint FK cfg.persona | no | |

**app.capture_hop**: `PRIMARY KEY (capture_id, hop_no)`; columns `url text`, `status smallint`, `location text`, `ip inet`.

**app.capture_artifact**: `PRIMARY KEY (capture_id, kind, sha256)`; `kind artifact_kind`, `sha256 FK artifact_blob`. Links a capture to its files.

**app.blocked_request**: `id`, `capture_id FK`, `method text`, `url text`, `reason text` (e.g. "POST blocked by read-only policy", "private address refused"), `at timestamptz`. A blocked POST to a Telegram bot API is itself a signal (dossier F4).

### 4.5 Schema `app` — enrichment and intelligence

**Built in F10 (migration 0009, 13 Dec; DECISIONS C25).** All three snapshot tables are insert-only (UPDATE, DELETE and TRUNCATE stopped by `audit.forbid_change()` triggers; the app role has SELECT, INSERT only). Changes from the design are marked.

**app.lookup_status** (enum): `ok`, `no_record`, `timeout`, `error`, `refused`, `offline`, `switched_off`, `not_built`, `skipped`. Only `ok` and `no_record` are answers; everything else makes the field **Unknown** with the reason kept in `detail`. *Changed:* no `not_found` value (PS (f) keeps "Not Found" for blacklist checks).

**app.enrich_job**: one requested lookup of one domain, and the queue. `id`, `indicator_id FK domain`, `reason` (first_seen, monitoring, analyst_request), `requested_by FK app_user NULL`, `idempotency_key UNIQUE` (`<id>:first_seen`, or `<id>:analyst_request:<hour>`), `state work_state`, `attempts`, `created_at`, `lease_until`, `completed_at`, `last_error`.

**app.dns_snapshot**: `id`, `domain_id FK`, `job_id FK`, `queried_at`, `resolver text`, `status lookup_status`, `detail text`, `a inet[]`, `aaaa inet[]`, `cname text[]`, `ns text[]`, `mx jsonb` (`[{"preference", "host"}]`), `txt text[]`, `soa jsonb`. A new row each time → our own DNS history (PS (e) "historical DNS/IP" from an authorised source: ourselves). *Changed:* `cname` is a list, `mx` keeps the preference.

**app.registration_snapshot**: merged RDAP + WHOIS for one registrable name at one time.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, domain_id, job_id, queried_at | | no (job_id yes) | |
| registrable | text | no | The name RDAP/WHOIS were asked for (registrable part of the host) |
| rdap_status, whois_status | lookup_status | no | |
| rdap_detail, whois_detail | text | yes | Plain reason when not `ok` |
| registrar, registrar_iana_id | text | yes | |
| created_on, expires_on | date | yes | Domain age is computed from `created_on` |
| statuses | text[] | no | EPP status words, spaced form (`client transfer prohibited`) |
| abuse_email, contact_email | text | yes | PS (e) abuse and legal/contact email |
| registrant | text | yes | As published (often a privacy service) |
| nameservers | text[] | no | As registered (DNS NS is in dns_snapshot) |
| privacy_protected | boolean | yes | From PLACEHOLDER words; NULL when no registrant was published |
| field_sources | jsonb | no | `{"registrar": {"source": "rdap", "at": "..."}}` — per-field provenance |
| disagreements | jsonb | no | `{"created": {"rdap": "...", "whois": "..."}}` — fields where both answered and differ |
| raw_rdap_sha256, raw_whois_sha256 | bytea FK artifact_blob | yes | Raw answers kept as files |

**app.ip_snapshot**: `id`, `ip inet`, `job_id FK`, `queried_at`, `status lookup_status`, `detail`, `network`, `handle`, `ip_range`, `org`, `country`, `asn bigint`, `as_name`, `abuse_email`, `raw_sha256`, `raw_autnum_sha256`. *Changed:* keyed by the address, not an indicator (resolved addresses are not complaint indicators); CDN is worked out when read, not stored. An address answered within 24 h is not asked again.

**cfg.cdn_marker** (PLACEHOLDER - NOT THE OFFICIAL SCHEMA): `kind` (`cname_suffix` whole-label match, or `org_keyword` in the network owner's name), `value`, `cdn_name`, `is_placeholder`, `active`. Seed: the SYNTHETIC lab CDN plus 9 common CDN names from general knowledge, for the owner to review.

**app.tls_snapshot**: **not built** (C25 f). The certificate fields of PS (e) are read from the latest F09 capture's `tls` (the browser-side certificate check), so no second connection to the site is made.

*The four tables below are as built in migration 0016 (F16).*

**cfg.intel_source**: `code text PK`, `name`, `kind` (`lab_feed`, `file_list`), `endpoint` (feeds only), `reliability numeric(3,2)` 0..1, `ttl_hours`, `licence_note`, `authorised`, `enabled` (CHECK: only when authorised), `switched_at`, `lab_only`, `is_placeholder`. Used only when authorised **and** enabled.

**app.intel_source_refresh** (insert-only): `id`, `source_code FK`, `started_at`, `finished_at`, `status lookup_status`, `detail`, `entry_count`, `bad_rows`, `file_sha256 FK artifact_blob`, `requested_by FK app_user` (file lists).

**app.intel_feed_entry** (local copy): `id`, `source_code FK`, `value_type` (`domain`, `url`), `value_norm`, `registrable`, `category`, `listed_at`, `first_seen_at`, `last_refresh_id FK`, `removed_at` (set when the value leaves the list). `UNIQUE (source_code, value_type, value_norm)`.

**app.intel_check** (insert-only): the five-state answer for one domain at one time: `id`, `indicator_id FK app.domain`, `checked_at`, `state blacklist_state`, `reason_en`, `reason_ta`, `sources jsonb` (every source asked, its freshness and result), `related jsonb` (blacklisted names tied to it and the link), `prior_complaints`, `prior_actions`. Trigger: `not_found` needs every source current and negative; `confirmed_blacklisted` needs a current source that lists it.

**app.intel_hit** (insert-only): `intel_check_id FK`, `feed_entry_id FK`, `source_code`, `matched_value`, `listed_at`, `category`, `reliability`; PK (check, entry).

### 4.6 Schema `app` / `cfg` — payments (built in F17, migration 0017)

**cfg.payment_mode**: `code text PK`, `label_ps text` (verbatim PS (g)), `label_ta text` (draft), `sort smallint`. 14 rows.

**cfg.gateway** (PLACEHOLDER): `id`, `name`, `domains text[]`, `rbi_status` (`rbi_authorised`, `i4c_illegal_watchlist`, `unlisted`), `source_ref`, `is_placeholder`, `active`. Seeded: 2 SYNTHETIC lab gateways and 10 real names, all real ones `unlisted` because no official list was supplied.

**app.payment_scan** (insert-only): one analysis of one visit. `capture_id PK`, `analysed_at`, `status` (`ok`, `failed`), `detail`, `analyser_version`, `tool_versions`, `ocr_ran`, `qr_seen`, `claims` (what the page says about itself). No row or `failed` = payment facts Unknown.

**app.payment_finding** (insert-only): one payment clue on one visit.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, capture_id | | no | |
| mode | text FK cfg.payment_mode | no | |
| extractor | text, dom, request, qr, ocr | no | How it was found |
| identifier_id | bigint FK indicator | yes | UPI ID, account, wallet, link |
| beneficiary_name | text | yes | `pn` from a UPI QR, or the account name shown |
| gateway_id, gateway_domain | | yes | `gateway_id` null with a domain = unidentified gateway |
| qr_fields | jsonb | yes | pa, pn, mc, tr, tn, am, cu |
| evidence_sha256 | bytea FK artifact_blob | no | The saved file it was read from, or the QR cut-out |
| quote | text | yes | Up to 200 characters around it |
| confidence | numeric(4,3) | only for other ways than ocr | Picture text is best effort |

**app.payment_link_visit** (insert-only): `capture_id`, `link_url`, `capture_job_id`: which visit followed which payment link to its landing page. `capture_job.reason` has the value `payment_link`.

**cfg.rule_config.shipped**: rule sets that come with THADAM (`cfg.ship_rule_config`, migrations only). Not built: `cfg.psp_handle`, `cfg.ifsc_bank` (no official list).

### 4.7 Schema `cfg` / `app` — scoring

**cfg.rule_family**: `code text PK` (domain_infrastructure, website_content, payment, intelligence_correlation), `label_ps text`.

**cfg.rule_config** (built in F11, migration 0010): one version of the whole rule set. DECISIONS C26.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| version | integer UNIQUE | no | 1, 2, 3 … |
| body | text | no | The full config as **canonical JSON** (sorted keys, no spaces, UTF-8; JSON, not YAML: C26a). Must parse as JSON |
| sha256 | bytea UNIQUE | no | SHA-256 of `body` — the **score config hash**. Set by a BEFORE INSERT trigger from the text, never by the app |
| state | config_state | no | draft / active / retired. `UNIQUE (state) WHERE state='active'` → exactly one active config |
| authored_by | uuid FK app_user | yes | Null only for the seed (version 1) — CHECK |
| activated_by | uuid FK app_user | yes | `CHECK (activated_by IS NULL OR activated_by <> authored_by)` — maker-checker in the database |
| activated_at | timestamptz | yes | Required (CHECK) for every non-draft version except the seed |
| note | text | no | Why it changed. The seed's note says PLACEHOLDER |
| created_at | timestamptz | no | |

A trigger refuses any change to body, sha256, version, author, note or created_at ("save a new version"), any state change other than draft→active, draft→retired, active→retired, any change of an activation once made, and DELETE/TRUNCATE. Version 1 is seeded from `backend/app/data/rule_config_v1.json` (frozen; a test pins its hash `12ba3fd2…5dba`).

**cfg.rule**: the rules of one config, expanded from `body` by an AFTER INSERT trigger, for querying and screens. Never changed. `PRIMARY KEY (config_id, rule_code)`, `UNIQUE (config_id, position)`.

| Column | Type | Meaning |
|---|---|---|
| config_id | FK rule_config | |
| rule_code | text | e.g. `P08`, `D01`, `C07`, `I03`, `X01` |
| position | smallint | Order in the config (screens list rules in this order) |
| family | FK rule_family | |
| ps_reference | text | Verbatim PS bullet it implements (X01: "Not in the PS: …") |
| title_en, title_ta | text | Shown to officers (Tamil: drafts, need review) |
| weight | smallint CHECK 1..10 | |
| detector | text | Name of the detector function, or `not_built` (then `needs` names the feature, and the result is always UNKNOWN: C26b) |
| needs | text | e.g. `F17` for a rule whose detector is not built yet |
| applies_to | text | `all`, or `payment_mode` = applies unless payment modes were checked and none found |
| counts_for_payment_risk | boolean | True for P01–P16 |

Design change (C26): the 11 Dec design had `severity` and an `applicability` predicate in jsonb. Built: no severity (the PS (j) formula uses weights only), and `applies_to` with two values; anything richer waits for a real need.

**cfg.status_precedence**: `status correlation_status PK`, `rank smallint UNIQUE`. Default (higher wins): blacklisted 60, previously_actioned 50, under_monitoring 40, previously_reported 30, new 10; `whitelisted_benign` 20 **and only if no active fact of rank ≥30 exists** (enforced in `app.primary_status()`).

**cfg.action_rule**: ordered rules for Action Recommended (DECISIONS A13). `config_id FK`, `position smallint`, `action action_recommended`, `condition jsonb`, `description_en`, `description_ta`. `PRIMARY KEY (config_id, position)`. First match wins.

Default order and conditions (each rule's condition differs from the ones before it, so every action is reachable):

| Position | Action | Condition |
|---|---|---|
| 1 | Other | primary status whitelisted/benign; or review state rejected / benign-false-positive; or duplicate of an actioned record |
| 2 | Verify | capture outcome is a wall (login required, CAPTCHA/bot protection, access denied, private profile, geo-blocked suspected); or coverage < 50%; or classifier abstained |
| 3 | Block | level ≥ High **and** (blacklist = Confirmed Blacklisted **or** P08 illegal gateway = TRUE) |
| 4 | Notice | level ≥ High **and** review state confirmed/modified **and** addressee contact known |
| 5 | Verify | level Medium, or level ≥ High not matched by 3 or 4 |
| 6 | Monitor | level Low |

On activation the config is back-tested on the fixture set. Activation is **refused if any of the five actions never fires**, which catches a rule hidden behind an earlier one (the 11 Dec design had exactly that bug: Notice was unreachable).

**app.score_job** (F11): one requested scoring of one website; also the queue. `indicator_id FK indicator` (URL or domain), `reason` (first_seen, inputs_changed, analyst_request, config_changed), `requested_by`, `idempotency_key UNIQUE` (analyst requests: one per website per hour), `state work_state`, `attempts`, `created_at`, `lease_until`, `completed_at`, `last_error`. `UNIQUE (indicator_id) WHERE state='queued'` → at most one queued job per website.

**app.score_run**: one scoring of one website. Insert-only (triggers refuse UPDATE, DELETE, TRUNCATE).

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| indicator_id | bigint FK indicator | no | The website: a URL **or** a bare domain (C26c; the 11 Dec design had `url_id`) |
| job_id | bigint FK score_job | yes | |
| config_id | bigint FK cfg.rule_config | no | |
| config_sha256 | bytea | no | Copied for fast verification; a BEFORE INSERT trigger checks it equals the config's hash |
| inputs_sha256 | bytea FK artifact_blob | no | The **input snapshot file**: canonical JSON of every fact the scorer read (DECISIONS C14). Stored in the blob store, not just hashed |
| scorer_version | text | no | `scorer-1+` and the first 12 hex of SHA-256 of `app/scoring.py` (C26d). Same snapshot + same config + same scorer version → identical numbers |
| as_of, computed_at | timestamptz | no | `as_of` is the "now" the rules used (e.g. days since registration) |
| applicable_weight, evaluated_weight, triggered_weight | integer | no | Sums of weights for A, E and triggered (CHECK triggered ≤ evaluated ≤ applicable) |
| applicable_count, evaluated_count, triggered_count | smallint | no | PS (j) "number of applicable criteria", "number of red flags" |
| payment_flag_count, website_flag_count | smallint | no | PS C fields 15, 16 (TRUE payment rules / TRUE other rules; CHECK they add up to triggered_count) |
| weighted_score | numeric(6,5) | yes | triggered ÷ evaluated weight, half-up; null when nothing evaluated (CHECK) |
| red_flag_pct | numeric(5,2) | yes | 100 × exact score, half-up; null = "Not enough data" |
| payment_risk_pct | numeric(5,2) | yes | Same formula over payment rules only; null when no payment rule was evaluated |
| coverage_pct | numeric(5,2) | yes | 100 × evaluated ÷ applicable weight; null only if no rule applies |
| level | risk_level | yes | From thresholds on the **exact** value; raised by hard rules; null when not enough data and no hard rule fired |
| hard_rule_code | text | yes | Set only when a hard rule actually raised the level |

The latest run of a website is the one with the highest id. Design change (C26e): no `superseded_by` column, because filling it would be an UPDATE on an insert-only table.

**app.flag_result**: one rule's outcome inside a score run. Insert-only. `UNIQUE (score_run_id, rule_code)`, `CHECK (applicable OR result IS NULL)`.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, score_run_id, rule_code, family | | no | |
| applicable | boolean | no | |
| result | boolean | yes | TRUE / FALSE; null = UNKNOWN (or not applicable) |
| weight | smallint | no | Copied from the rule |
| evidence | jsonb | no | Pointers, e.g. `[{"kind":"capture","id":7,"field":"tls"}, {"kind":"domain","value":".."}]` |
| reason_en, reason_ta | text | no | Deterministic text from the detector (Tamil: drafts). Unknown always says why |

Not built yet: `explanation` / `explanation_llm_call_id` (the model's paraphrase, F18). **app.flag_confirmation** is in §4.8 (F12). **cfg.action_rule** above comes with the output record (F21); what-if and back-test with F27.


**app.content_scan** (built F19, migration 0018, insert-only): one content analysis of one website visit. `capture_id PK`, `analysed_at`, `status` (`ok`, `too_little_text`, `language_not_supported`, `failed`), `analyser_version`, `facts jsonb` (claims, requests, contacts, trackers, each with the words read), `sketch bigint[]` (hashes of the page's word pieces, GIN index, to find copied pages). No row or `failed` = content facts Unknown. Migration 0018 also ships rule set v3.

### 4.8 Schema `gov` / `app` — classification, records and review

**gov.website_type** (built F12, migration 0011): `code text PK`, `label_ps text UNIQUE` (verbatim PS (k); "Suspicious website – category undetermined" with an en dash), `label_ta text` (drafts), `sort smallint UNIQUE`, `is_official boolean` (true for the 21), `active boolean`.

**gov.fraud_type**: `code text PK`, `label text`, `label_ta text`, `is_placeholder boolean DEFAULT true`, `active boolean`. Seed: owner's 21 + `suspicious_category_undetermined`. **Built 13 Dec (migration 0012)** from the owner's list: `gov.fraud_category` (code, label, label_ta, sort, is_placeholder) with 6 rows, and `gov.fraud_type` (code, category_code FK, label, label_ta, sort, is_placeholder, active) with 23 sub-categories + `category_undetermined` (no category, for abstention). All PLACEHOLDER. `app.review_decision.fraud_type_code` (FK) is allowed only for accept, modify and select another category (CHECK `fraud_type_only_with_a_category`).

**gov.classification_signal**: `code text PK`, `label_ps text` — the 12 PS (k) signals.

**gov.classification_signal_feature**: `signal_code FK`, `feature_group text`, `PRIMARY KEY (signal_code, feature_group)`. Maps owner's 12 technical groups onto the PS signals (for example "Lexical & URL Signals" → "URL/domain characteristics"; "Visual & Structural Fingerprints" → "Similarity with previously classified websites").

**app.classification_proposal** (built F12, filled by F20, migration 0019): one AI suggestion for a record. Insert-only.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, record_id, created_at | | no | Per record (complaint x website), because the narrative is an input |
| website_type_top3 | jsonb | no | `[{"code":..,"confidence":..,"evidence":[..]}]`, 1 to 3 entries |
| fraud_type_top3 | jsonb | yes | same; null until the fraud type list exists |
| confidence | numeric(4,3) | no | Of the top choice (PS C "AI Confidence") |
| abstained | boolean | no | True → "Suspicious website – category undetermined" |
| signals_used | jsonb | no | Which of the 12 PS signals had data, which were Unknown |
| llm_call_id | bigint FK llm_call | yes | |
| is_synthetic | boolean | no | Tests insert SYNTHETIC proposals until F20 exists |
| prompt_version, model_name, facts_sha256 | | no | What was asked with |
| revision_id, capture_id | bigint FK | no, yes | The complaint text and the visit that were read; null visit = no page was read |
| why_abstained | text | yes | Set exactly when `abstained` (CHECK) |
| reasons_enc | bytea | yes | Checked reasons, encrypted: they quote the complaint and the page |

**app.classify_request** (built F20, insert-only): `record_id`, `requested_by`, `requested_at`: a person asked the model again; answered by the next proposal. `app.llm_call` has the purpose `classify` and `record_id`. Not built: `gov.classification_signal` and `_feature` (the 12 signals are in `app/classify.py`).

**app.record** (built F12): the PS "consolidated record", one per complaint × website named in it (a URL or a domain, as written; a domain seen only inside an e-mail address counts). `id`, `complaint_id FK`, `indicator_id FK indicator` (the design had `url_id`), `batch_id FK` (first seen), `created_at`; `UNIQUE (complaint_id, indicator_id)`. Created by correlation (F08) for each batch. Insert-only. The record's state is `app.record_state(id)`: the latest decision that is not a remark or evidence; with none, `ai_proposed` if a proposal exists, else `under_review`.

**app.review_decision**: insert-only.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, record_id | | no | |
| action | review_action | no | One of the 8 record actions of PS (l) |
| resulting_state | review_state | no | CHECK ties it to the action (accept → confirmed, reject → rejected, modify / select another → modified, further examination → needs_examination, benign → benign_false_positive). For add_remark and record_evidence the trigger sets the current state: they never change it |
| website_type_code | text FK gov.website_type | yes | Required (CHECK) for accept, modify, select another; `benign_legitimate` for benign |
| proposal_id | bigint FK classification_proposal | yes | Required (CHECK) for accept, reject, modify; must belong to the same record (trigger) |
| remarks | text ≤ 2000 | yes | PS C "Reviewer Remarks"; required for add_remark |
| evidence_sha256 | bytea[] ≤ 20 | no | Supporting evidence files; each must be in `app.artifact_blob` (trigger); required for record_evidence |
| decided_by | uuid FK app_user | no | Must be the transaction's user and an active **Analyst or Reviewer** (trigger; owner decision 13 Dec) |
| decided_at | timestamptz | no | |

**app.approval**: maker-checker for records and rule configs (notices join in F14). Insert-only.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| subject_type | text CHECK IN ('record','rule_config') | no | 'notice' is added with notices (F14) |
| subject_id | bigint | no | |
| decision_id | bigint FK review_decision | yes | For a record: the decision approved (set by the trigger); null for a rule config (CHECK) |
| maker_id | uuid FK app_user | no | **Set by the trigger**, never by the caller |
| checker_id | uuid FK app_user | no | Must equal the transaction's user |
| decision | text CHECK IN ('approved','returned') | no | A return needs a remark (CHECK) |
| remark | text | yes | |
| at | timestamptz | no | |
| CHECK (maker_id <> checker_id) | | | Last line of defence |

`UNIQUE (subject_type, subject_id, coalesce(decision_id, 0)) WHERE decision = 'approved'`: a decision is approved once.

`BEFORE INSERT` trigger `app.enforce_maker_checker()` (DECISIONS C15, C27). It:
1. Requires `checker_id = current_setting('app.user_id')::uuid` (the API sets it with `set_config(..., true)` for every request), the checker active, and role `reviewer`.
2. Record: takes the latest decision that is not a remark or evidence; refuses if there is none or its state is not final (confirmed, modified, rejected, benign_false_positive); sets `decision_id` and `maker_id` from it; refuses a checker who made **any** such decision on the record since its last approval (not just the latest: otherwise A decides, B decides again, A approves); refuses a second approval of the same decision.
3. Rule config: maker = `authored_by`; the config must be a draft; the author cannot approve. F11 activation now writes this row (and keeps its own CHECK).
4. Notice (F14): maker = `notice.created_by`, and the checker must not have decided on any of its records.

**Honest limit:** the database cannot authenticate a person. It trusts the API's per-transaction user setting. This catches bugs and accidental bypass; it does not stop someone who holds the app's database password and forges `app.user_id`. That risk is covered by keeping the password in `.env` on the machine only and by the audit chain.

Consequence for the demo: at least **two Reviewer accounts** are needed (one decides, the other approves), plus Analyst, Admin and Auditor. These are seeded as SYNTHETIC demo accounts, with passwords generated at setup and never in the repo.

**app.flag_confirmation** (built F12): insert-only. `id`, `flag_result_id FK`, `state flag_human_state` (confirmed or rejected; pending = no row), `remark`, `confirmed_by uuid` (transaction user, active Analyst or Reviewer: trigger), `at`. Only a TRUE or FALSE outcome can be confirmed (trigger). It never changes the score. The score view shows the latest confirmation per rule for the website, marked `current` when it was made on the run shown.

**app.action_suggestion**: `id`, `record_id FK`, `computed_at`, `action action_recommended`, `matched_rule_position smallint`, `config_id FK`, `reasons jsonb`. Latest row feeds the 24-field view.

### 4.9 Schema `app` / `cfg` — campaigns and graph

**Built in F22 (migration 0020, 16 Dec; DECISIONS C40).** Changes from the design below: edges join `app.domain` rows (one node per website) and carry `active`; `app.campaign` has only `id`, `status`, `created_at` (the code CMP-year-id is derived; no fingerprint yet, F24); `campaign_member` holds one campaign per website and no reason column; analyst decisions are in the new insert-only `app.campaign_override`; `campaign_event` is insert-only. Favicon matching is not built.

**Built in F23 (migration 0021, 17 Dec; DECISIONS C41).** `cfg.change_type` (the 11 PS (p) types in PS order, EN/TA names, `severity` PLACEHOLDER); `app.monitor_target` (one per domain, `tier` hourly/daily/weekly, `next_due_at`, `active`; column UPDATE grants only); `app.monitor_run` (reason first/scheduled/analyst_request, `capture_job_id`, `enrich_job_id`, status collecting/done/incomplete, `state` jsonb with the values read, one collecting run per target); `app.change_event` (insert-only, one per run and type, before/after jsonb); `app.alert` (one per change, severity copied, state open → acknowledged once, enforced by trigger `app.alert_guard`). `app.status_fact_guard` now also lets the 'monitoring' fact be ended once.

**Built in F24 (migration 0022, 17 Dec; DECISIONS C42).** `app.reemergence_lead` (campaign, website, campaign status, when it was actioned/closed, when found, `reasons` jsonb = the strong links; UNIQUE (campaign, website); insert-only).

**Built in F28 (migration 0023):** `app.investigation` (one request; status queued/running/done/stopped_budget/failed; one open per website by partial unique index; summary only when done) and `app.investigation_step` (insert-only, n 1-12 CHECK, UNIQUE (investigation, n), tool, argument, model reason, result jsonb). thadam_app may update only the status columns of app.investigation.

**cfg.edge_type**: `code text PK`, `strength text CHECK IN ('strong','weak')`, `description_en`, `description_ta`. Seed: strong = same payment ID, same page template (TLSH), same favicon hash, same analytics ID, same phone/Telegram contact, same certificate serial, redirects_to; weak = same IP, same ASN, same nameserver, same registrar, registration burst.

**app.edge**

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| src_id, dst_id | bigint FK indicator | no | `CHECK (src_id < dst_id)` for symmetric types so each pair is stored once |
| edge_type | text FK cfg.edge_type | no | |
| first_seen_at, last_seen_at | timestamptz | no | |
| evidence | jsonb | no | Pointers to the snapshot rows / files that prove the link ("why linked") |
| UNIQUE (src_id, dst_id, edge_type) | | | |

**app.campaign**: `id`, `code text UNIQUE` (CMP-2026-0001), `status campaign_status`, `created_kind text` (algorithm, analyst), `fingerprint jsonb` (template hash, favicon hash, payment IDs, handles, ASN — for re-emergence, F24), `created_at`.

**app.campaign_member**: `PRIMARY KEY (campaign_id, indicator_id)`, `added_at`, `added_by uuid NULL` (null = algorithm), `reason text`.

**app.campaign_event**: append-only `id`, `campaign_id`, `kind text` (created, merged_into, split_from, member_added, member_removed, closed), `actor_id`, `detail jsonb`, `at`.

### 4.10 Schema `gov` / `app` — notices and evidence

**Built in F14 (migration 0015, 15 Dec; DECISIONS C32).** Changes from the design below:
- `gov.notice_template`: the text itself is in the row (`subject_en/ta`, `justification_en/ta`, `website_types`), no DOCX file. Three PLACEHOLDER rows.
- `gov.legal_mapping`: `fraud_type_code`, `version`, `provisions`, `is_placeholder`, `reviewed_by`, `active`. **Empty** until the owner's table arrives.
- `gov.legal_setting`: `value_en`, `value_ta` (PLACEHOLDER).
- `app.notice` links to its websites only through `app.notice_item` (several records of one template may share a notice; campaigns come with F22). `provisions` is text plus `provisions_source` (officer / legal_mapping). `app.notice_item` holds `decision_id` (the approved human decision, filled by the trigger) and `bundle_id` (the sealed evidence bundle); addresses, times and IPs are read from the bundle.
- `app.notice_file` (DOCX and PDF hashes, tool versions; insert-only) and `app.notice_job` (queue) are new. There is no `state` column: the state is read from the job and the latest approval.
- `app.enforce_maker_checker()` now also covers `subject_type = 'notice'`.

**gov.notice_template**: `id`, `code text`, `version integer`, `applies_to_website_types text[]`, `applies_to_fraud_types text[]`, `docx_sha256 bytea FK artifact_blob`, `is_placeholder boolean`, `state config_state`, `approved_by uuid`. `UNIQUE (code, version)`.

**gov.legal_mapping**: `id`, `fraud_type_code FK gov.fraud_type`, `bns_provisions text`, `it_act_provisions text`, `other_acts text`, `is_placeholder boolean DEFAULT true`, `reviewed_by text NULL` (counsel name when reviewed), `version integer`.

**gov.legal_setting**: `key text PK` (e.g. `response_period`, `statutory_citation`), `value text`, `is_placeholder boolean`, `note text`.

**gov.output_value_map**: how internal values become the PS output values. `field text`, `internal_value text`, `output_value text`, `PRIMARY KEY (field, internal_value)`. Seeds DECISIONS A14 (blacklist) and A15 (human verification).

**app.notice**

| Column | Type | Null | Meaning |
|---|---|---|---|
| id | bigint PK | no | |
| ref_no | text UNIQUE | no | Generated reference |
| campaign_id | bigint FK campaign | yes | One notice per campaign … |
| record_id | bigint FK record | yes | … or per single record; `CHECK (num_nonnulls(campaign_id, record_id) = 1)` |
| template_id | bigint FK gov.notice_template | no | Chosen by the **human-confirmed** category |
| state | notice_state | no | |
| addressee | jsonb | no | Name and abuse email from RDAP/WHOIS, editable |
| officer_name, officer_rank, authorisation_order_no | text NOT NULL, CHECK (btrim(x) <> '') | no | Mandatory officer authorisation fields |
| authorisation_order_date | date | no | |
| provisions | jsonb | no | Copied from `gov.legal_mapping` or picked by the reviewer; with `is_placeholder` flag |
| created_by | uuid FK app_user | no | Maker |
| docx_sha256, pdf_sha256 | bytea FK artifact_blob | yes | Rendered files |
| created_at | timestamptz | no | |

A trigger refuses INSERT unless every linked record's latest review state is confirmed or modified **and** has an `approved` approval written through `app.enforce_maker_checker()` (so the checker is a different, active Reviewer). That is the "two human decisions" rule (dossier §8.6). Approving the notice itself is a second maker-checker step, with the checker different from the notice's creator and from the reviewers of its records.

**app.notice_item**: `PRIMARY KEY (notice_id, record_id)`, `url text`, `final_url text`, `captured_at timestamptz`, `ip inet`, `asn integer`, `screenshot_sha256 bytea`, `bundle_id FK evidence_bundle`.

**app.evidence_bundle** (built F13, migration 0014): `id`, `record_id FK`, `capture_id FK NULL` (the visit used), `manifest_sha256 bytea FK artifact_blob`, `wacz_sha256 bytea FK artifact_blob NULL`, `created_by`, `created_at`, `audit_seq bigint` (the audit entry that sealed it; a trigger checks that the entry carries the same manifest hash). Insert-only. The s.63 draft is not built (P3).

**app.bundle_file**: `PRIMARY KEY (bundle_id, path_in_bundle)`, `sha256 bytea FK artifact_blob`, `role text` (screenshot, dom, har, warc, rdap, payment_qr…).

### 4.11 Schema `app` — monitoring

**app.monitor_target**: `id`, `indicator_id FK UNIQUE`, `tier text CHECK IN ('hourly','daily','weekly')`, `next_due_at`, `jitter_seconds integer`, `backoff_level smallint`, `active boolean`, `created_by`, `created_at`.

**app.monitor_run**: `id`, `target_id FK`, `started_at`, `finished_at`, `status lookup_status`, `snapshots jsonb` (ids of the new dns/registration/tls/capture/intel rows).

**app.change_event**: `id`, `target_id FK`, `run_id FK`, `change_type change_type`, `before jsonb`, `after jsonb`, `detected_at`.

**app.alert**: `id`, `change_event_id FK UNIQUE`, `severity text CHECK IN ('low','medium','high')`, `dedup_key text`, `state alert_state`, `acknowledged_by`, `acknowledged_at`. `UNIQUE (dedup_key) WHERE state = 'open'` → no duplicate open alerts.

### 4.11a Schema `app` — officer review of extraction and the AI reading (migration 0027, C56)

**app.sighting_review** (insert-only): `id`, `complaint_revision_id FK`, `sighting_id FK`, `action text CHECK IN ('confirm','reject','role','add')`, `role indicator_role` (set exactly for role and add), `reason text 1-500` (required for reject), `created_by FK app_user`, `created_at`. A trigger checks that the sighting belongs to the named revision, and that `add` is only on a sighting an officer added (extractor `analyst`). The newest row per sighting is the officer's current mark.

**app.reading_request**: `id`, `complaint_revision_id FK`, `requested_by`, `requested_at` (insert-only). **app.complaint_reading** (insert-only): `id`, `complaint_revision_id FK`, `request_id FK`, `llm_call_id FK`, `prompt_version`, `model_name`, `abstained`, `why_abstained` (set exactly when abstained), `summary_enc`, `points_enc` (Fernet, like the complaint text), `fraud_type_top3 jsonb`, `checks jsonb`, `is_synthetic`, `created_at`. `app.llm_call.purpose` also allows `complaint_reading`.

### 4.11b Schema `app` — the switch and hidden lab data (migrations 0026, 0028, 0029, C64)
`app.network_switch` (insert-only; the newest row is the mode). `app.batch.is_lab` marks a practice file; only `app.mark_lab_batches()` sets it. `app.lab_revision` and `app.lab_indicator` list what comes **only** from such files; triggers take an entry off as soon as an ordinary file has it too. Row-level security hides those rows from a connection that has set `thadam.hide_lab = 'on'` (the api, outside Lab mode) on batch, complaint, complaint_revision, record, sighting, indicator, lookalike_match, edge, capture_job, capture, score_run, investigation, monitor_target, change_event, alert, campaign, campaign_member, reemergence_lead, evidence_bundle and notice. `app.batch_row` has no such rule (intake uses COPY); its readers join `app.batch`. Index `batch_row_revision` serves "which file is this complaint in". A display rule, not an access control.

### 4.11c Schema `app` — complaint reports (F30 and F30b, migrations 0030 and 0031, C68, C69)

**app.report**: one row per report asked for; it holds the state and the result. The waiting line and the retries are in `app.work_item` (stage and subject_type `report`, two tries) since 0031.

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, ref_no | bigint PK, text UNIQUE | no | `THADAM-RPT-<year>-<6 digits>` |
| complaint_id, revision_id | bigint FK | no | The complaint and the version printed; `complaint_id` is filled by the trigger |
| language, options | text (`en`, `ta`), jsonb | no | Options: complaint text, pictures, full links |
| officers_only, is_synthetic | boolean | no | Set by the trigger, never by the caller. `officers_only` = made by an Analyst or Reviewer: not for Auditors |
| state | text | no | queued, building, rendering, ready, failed, cancelled |
| report_batch_id | bigint FK report_batch | yes | The "all reports" request it belongs to; empty for a single report |
| error_code, warnings | text, text[] | yes / no | Codes only, never an error text: `logo_missing`, `integrity_failed` |
| key_enc | bytea | yes | This report's own key, encrypted with the text key |
| model_blob, pdf_blob | bytea FK artifact_blob | yes | Collected data and PDF, both stored encrypted with that key |
| data_fingerprint, pdf_sha256, pdf_size, pages | bytea, bytea, integer, integer | yes | `pdf_sha256` is the hash of the readable PDF, `pdf_blob` that of the encrypted file |
| created_by, created_at, finished_at | uuid FK, timestamptz | no / no / yes | |

Trigger `app.report_guard`: `created_by` must be the transaction user, an active Analyst, Reviewer or Auditor; an Auditor may not include the complaint text; a finished report never changes. No delete, no truncate. A report joins a batch only when it is made, only by the same person and only while the batch runs. Unique index: one running single report per person and complaint. Row-level security hides reports of lab complaints outside Lab mode.

**app.report_batch**: one press of *Generate all reports* (F30b).

| Column | Type | Null | Meaning |
|---|---|---|---|
| id, ref_no | bigint PK, text UNIQUE | no | `THADAM-RPB-<year>-<6 digits>` |
| created_by, created_at | uuid FK, timestamptz | no | Must be the transaction user |
| options | jsonb | no | Language and report options. The search words of the list are **not** kept: they can be personal data |
| total | integer | no | Number of complaints, at least 1; the app allows at most 100 |
| state, finished_at | text, timestamptz | no / yes | running, done, cancelled. Worked out from the reports; how many are ready or failed is always counted, never stored |
| is_synthetic, officers_only | boolean | no | `is_synthetic`: at least one complaint is synthetic. `officers_only` is set by the trigger, as for a report |

Trigger `app.report_batch_guard`: the same role and complaint-text rules as for one report; a finished batch never changes. No delete, no truncate. Unique index: one running batch per person. Outside Lab mode a batch shows only when at least one of its reports does. The app role may update only `state` and `finished_at`.

### 4.12 Schema `cfg` — other configuration

`cfg.persona` (`id`, `name`, `user_agent`, `viewport jsonb`, `locale`, `timezone`, `referrer`, `is_mobile`), `cfg.brand` (`id`, `name`, `legit_domains text[]`, `sector`), `cfg.allow_list_entry` (`id`, `kind`, `value_norm`, `brand_id`, `source`, `added_by`, `active`), `cfg.network_switch` (`name PK`, `enabled boolean`, `changed_by`, `changed_at`) — the switches in ARCHITECTURE §6.

### 4.13 Schema `gov` — NCRP input mapping

**gov.ncrp_canonical_field**: `code text PK`, `label text`, `data_type text`, `is_pii boolean`, `sort smallint`, `is_placeholder boolean DEFAULT true`. Seeded with the owner's Working Reference Schema (`Acknowledgement_No` … `Current_NCRP_Status`); PII fields flagged so intake hashes them.

**gov.mapping_profile**: `id`, `name text UNIQUE`, `version integer`, `header_signature bytea` (hash of the sorted normalised header list, used to auto-select the profile), `columns jsonb` (`{"<file header>": "<canonical code>"}`), `is_placeholder boolean`, `created_by`, `created_at`. JSONB because the mapping is a small dictionary read whole.

### 4.14 Schema `audit`

**audit.event**

| Column | Type | Null | Meaning |
|---|---|---|---|
| seq | bigint PK, set by the trigger (last seq + 1, under the lock) | no | Order of the chain. Not an identity column: a sequence leaves gaps after a rollback, and a gap would look like a deleted event (DECISIONS C17) |
| occurred_at | timestamptz | no | Set by the trigger (clock of the DB) |
| actor_id | uuid FK app_user | yes | Null for system |
| actor_kind | text CHECK IN ('user','system') | no | |
| action | text | no | e.g. `batch.upload`, `review.decide`, `notice.draft`, `blob.read` |
| entity_type, entity_id | text | no | What it touched |
| payload | jsonb | no | Small details (no PII, no complaint text). At most 8 KiB (CHECK) |
| payload_sha256 | bytea | no | |
| prev_hash | bytea | no | Previous event's `event_hash` (32 zero bytes for seq 1) |
| event_hash | bytea UNIQUE | no | SHA-256 of one fixed text form: the JSON array [prev_hash hex, seq, occurred_at in UTC to the microsecond, actor_id, actor_kind, action, entity_type, entity_id, payload_sha256 hex]. Every value is quoted, so no field can shift into its neighbour |

### 4.15 Government output views (schema `gov`)

**Not built as a view (DECISIONS C39): `app/output.py` builds the record on read.** The mapping below is what it follows. `app.action_suggestion` is not built either.

**gov.v_output_record**: the PS section C record, **exact PS names, PS order**, one row per `app.record`.

| # | Column (quoted identifier) | Built from |
|---|---|---|
| 1 | "Complaint ID" | complaint.ncrp_ack_no |
| 2 | "URL" | url.indicator.value_display |
| 3 | "Final URL" | latest successful capture.final_url, else latest capture outcome text |
| 4 | "Domain" | domain.registrable |
| 5 | "Website Type" | latest review decision's type if confirmed/modified, else top AI proposal (label marked "AI-recommended") |
| 6 | "Fraud Type" | same, from fraud type (PLACEHOLDER list) |
| 7 | "Blacklist Status" | latest intel_check.state via `gov.output_value_map` → Yes/No/Unknown |
| 8 | "Blacklist Source" | intel_hit sources, or "internal reports only" |
| 9 | "Domain Age" | now − registration_snapshot.created_on, with registrar; "Unknown" if missing |
| 10 | "Hosting/IP" | latest dns_snapshot A + ip_snapshot ASN/org/CDN |
| 11 | "Payment Mode" | distinct payment_finding.mode labels |
| 12 | "Payment Gateway" | gateway names / "Not Identified" |
| 13 | "Anonymous Transfer" | P01 flag_result: TRUE→Yes, FALSE→No, UNKNOWN→Unknown |
| 14 | "Suspicious Payment Indicator" | any payment flag TRUE → Yes; all FALSE → No; else Unknown |
| 15 | "Payment Red Flags" | count + list of triggered P-rules |
| 16 | "Website Red Flags" | count + list of triggered non-payment rules |
| 17 | "Red-Flag Percentage" | score_run.red_flag_pct |
| 18 | "Risk Level" | score_run.level |
| 19 | "AI Confidence" | classification_proposal.confidence |
| 20 | "Evidence Available" | evidence_bundle exists or screenshot exists → Yes, else No |
| 21 | "Human Verification" | latest review_state via `gov.output_value_map` → Pending/Confirmed/Rejected |
| 22 | "Reviewer Remarks" | latest non-empty remarks |
| 23 | "Action Recommended" | latest action_suggestion.action |
| 24 | "Date/Time" | evidence capture timestamp (capture.finished_at, shown in IST with UTC) |

Note: the PS gives values like "Yes/No" for fields 13 and 14. Where our flag is UNKNOWN we show **Unknown** (master prompt §4: never turn Unknown into No). This is a deliberate, documented deviation.

**gov.v_output_record_extended**: the owner's reconstructed 24 fields (PLACEHOLDER), adding status tags, coverage, campaign, full review state, IST and UTC times.

---

**Optional NCRP portal fields (built 14 Dec 2026, migration 0013, DECISIONS C29; names PLACEHOLDER - NOT THE OFFICIAL SCHEMA).**
`app.complaint_revision` gains `sub_sub_category`, `lost_money bool`, `lost_crypto bool`, `reported_by` (CHECK: Self / On behalf of someone known to me), `has_portal_children bool DEFAULT false`, and CHECK `narrative_lang_supported` (en, ta, tanglish, mixed, unknown; NOT VALID, so old rows are not re-checked). `app.batch_row.children jsonb` holds a complaint's child rows only until the worker has stored them (set to NULL on done and on error). Four insert-only child tables (thadam_app: SELECT, INSERT; readonly: SELECT), one row per portal table row, FK to the revision:
- `app.revision_payment`: mode (CHECK, 7 portal modes), bank, wallet, `account_hmac` + `account_last4`, `wallet_id_hmac`, `vpa_hmac` + `vpa_handle`, transaction_id, amount numeric + amount_raw, transaction_date_raw, reference_no, card_first_six, card_last_four, card_length. The account, wallet ID and UPI ID are the **victim's own** (owner, 14 Dec): never stored in clear. Card holder mobile / e-mail are not stored.
- `app.revision_crypto`: asset, quantity, value, network, victim wallet type, mode of transfer, exchanges, `sender_wallet_hmac` + last 4 (victim's own), receiver_wallet (suspect, clear), transaction_hash, transfer_amount_inr, date raw. Victim wallet name is not stored.
- `app.revision_platform`: platform NOT NULL (CHECK, 12 portal platforms), identifier, platform_date_raw. Evidence file name is not stored.
- `app.revision_suspect`: suspect_name, document_type (CHECK, 13 portal types), country_code, id_number.
Child sheets are optional: a CSV or one-sheet XLSX keeps its old row hash (children are hashed only when present). F06 reads platforms, suspects (cyber identifiers only; PAN, voter, driving licence, government and other ID documents are not read) and the crypto receiver into `app.sighting` with `source_field` `platform_<name>` / `suspect_doc_<type>` / `crypto_receiver` (rules `tier1-2026.12.14`). F07 gives those sightings, and those from the old Suspect_* columns, the field's role by code: `role` set, `llm_call_id` NULL.

## 5. Keys, constraints and indexes — each with the query it serves

| Index / constraint | Query it serves |
|---|---|
| `batch(file_sha256)` UNIQUE | "Was this file already uploaded?" (idempotent upload) |
| `batch_row(batch_id, row_no)` UNIQUE | Re-processing a row never duplicates it |
| `complaint(ncrp_ack_no)` UNIQUE | Find complaint by NCRP number |
| `complaint_revision(complaint_id, row_sha256)` UNIQUE | Same content twice → no new revision |
| `work_item(stage, subject_type, subject_id)` UNIQUE | Idempotent queueing |
| `work_item(lease_until) WHERE state='leased'` partial | Reaper: "which leases expired?" every minute |
| `indicator(type, value_norm)` UNIQUE | Exact match on extraction ("have we seen this UPI ID?") |
| `domain USING gin (label gin_trgm_ops)` | Look-alike candidates: `WHERE label % $1` (trigram similarity) without a full scan |
| `domain(skeleton)` | Homoglyph match: equal skeleton |
| `domain(label)` | TLD-variant match: same label, different suffix |
| `sighting(indicator_id, complaint_revision_id)` | "Which complaints mention this?" — counts for Previously Reported |
| `sighting(complaint_revision_id)` | Case view: indicators of a complaint |
| `indicator_status_fact(indicator_id) WHERE valid_to IS NULL` partial | Current status of an indicator |
| `capture(job_id)` UNIQUE; `capture_job(indicator_id)`; `capture_job(state, sent_at) WHERE state IN (queued, leased)` (built F09) | Latest capture of a website; the open-job queue |
| `artifact_blob(sha256)` PK | File lookup by hash |
| `dns_snapshot(domain_id, queried_at DESC)` | Latest DNS + monitoring diff |
| `registration_snapshot(domain_id, queried_at DESC)` | Latest registration |
| `ip_snapshot(ip, queried_at)` (F10) | Latest owner/AS of an address; 24 h reuse check |
| `enrich_job(state, lease_until) WHERE state IN ('queued','leased')` (F10) | Next lookups to run, expired leases |
| `intel_feed_entry(source_code, value_type, value_norm)` unique, `(registrable)` where not removed | Blacklist lookup in local mirrors |
| `intel_check(indicator_id, id DESC)` | Latest blacklist state |
| `payment_finding(identifier_id)` | "Which sites use this UPI ID?" (beneficiary dossier, repeated payment IDs) |
| `score_run (indicator_id, id DESC)` | Current (latest) score of a website, and its history (F11; replaces the planned `superseded_by` index, C26e) |
| `score_job(indicator_id) WHERE state='queued'` partial UNIQUE | At most one queued scoring per website |
| `score_job(state, lease_until) WHERE state IN ('queued','leased')` | The score tick finds work and expired leases |
| `rule_config(state) WHERE state='active'` partial UNIQUE | Exactly one active config |
| `review_decision(record_id, decided_at DESC)` | Current review state |
| `record(complaint_id, url_id)` UNIQUE | One consolidated record per complaint × website |
| `edge(src_id)`, `edge(dst_id)`, `edge(edge_type)` | Graph neighbourhood and "why linked" |
| `campaign_member(indicator_id)` | "Which campaign is this in?" |
| `monitor_target(next_due_at) WHERE active` partial | Scheduler: "what is due now?" |
| `alert(dedup_key) WHERE state='open'` partial UNIQUE | No duplicate open alerts |
| `audit.event(entity_type, entity_id)` | "Show history of this record" |
| `approval` trigger `enforce_maker_checker()` + `CHECK (maker_id <> checker_id)` | Maker-checker with maker derived from the subject, checker role and identity checked |
| `rule_config CHECK (activated_by <> authored_by)` | Config maker-checker |
| `notice` officer-field CHECKs + trigger | Mandatory authorisation fields; two human decisions before a notice |

The triage queue (screen 2) is ordered by `risk × campaign size × reported loss`. It is served by a view joining the latest score, campaign size and summed `fraud_amount`, using the partial indexes above. If `EXPLAIN ANALYZE` shows it is too slow on the synthetic load, it becomes a materialised view refreshed after each scoring batch. That decision will be measured, not assumed.

---

## 6. Normalisation and where JSONB is used

- Core entities are in **third normal form**: each fact is stored once (an indicator once, a complaint once, a file once). Repeated facts (status, score, review) are **history rows**, not overwritten columns.
- **Deliberate denormalisation**, each one a copy of an immutable value: `score_run.config_sha256` (fast proof of which config was used), `flag_result.weight` (the weight at scoring time), `notice.provisions` (the legal text at drafting time must not change if the mapping changes later).
- **JSONB is used only where the shape varies or comes from outside**, never for data we filter or join on daily:

| JSONB column | Why JSONB |
|---|---|
| `batch_row.cells` | NCRP layout is not under our control |
| `capture.elements`, `capture.tls` | Different on every page |
| `registration_snapshot.field_sources`, `disagreements` | Per-field provenance; read whole |
| `intel_check.sources` | List of sources with freshness; read whole |
| `payment_finding.qr_fields` | UPI parameter set |
| `flag_result.evidence` | Pointers of mixed kinds |
| `classification_proposal.*_top3`, `signals_used` | Small ranked lists |
| `edge.evidence` | Proof of a link |
| `gov.mapping_profile.columns` | Small dictionary |
| `audit.event.payload` | Event details |

## 7. Status precedence, three-valued flags and the score config hash

**Status precedence (R3).** `app.primary_status(indicator_id)` returns the active fact with the highest `cfg.status_precedence.rank`. Whitelisted/benign wins only when no active fact of rank ≥ 30 exists (so an allow-listed brand domain that later appears on a blacklist is not shown as benign). All other active statuses are returned as secondary tags. Ranks live in a table, so the Wing can change the order.

**Three-valued flags (R10).** For one website and one config:
- A = applicable rules (predicate holds). E = A minus rules whose result is UNKNOWN. T = rules in E whose result is TRUE.
- weighted score = Σweight(T) ÷ Σweight(E); red-flag % = 100 × weighted score.
- coverage % = 100 × Σweight(E) ÷ Σweight(A). Always shown next to the percentage.
- UNKNOWN never raises or lowers the percentage; it only lowers coverage.
- If E is empty, the percentage is **null (shown "Not enough data")**, never 0%.
- Levels (config, seed PLACEHOLDER): Low < 25, Medium 25–49.99, High 50–74.99, Critical ≥ 75, compared on the exact fraction (so 49.996% is Medium even though it shows as 50.00%). Hard rules (seed: D07 blacklisted → at least High, P08 illegal gateway → at least High) fire only on TRUE, can only raise the level, and are recorded in `hard_rule_code`.
- Arithmetic is exact (fractions); shown values are rounded half-up: score 5 places, percentages 2.
- A rule whose detector is not built yet (31 of 44 at F11) is applicable and UNKNOWN with the reason "detector not built yet (Fxx)" (C26b). So coverage is honest about what THADAM cannot check yet.

**Score config hash and reproducibility.** `cfg.rule_config.sha256` = SHA-256 of the canonical JSON text (sorted keys, no spaces, UTF-8; C26a), computed by the database. Every `score_run` stores:
- that hash;
- `inputs_sha256`, pointing to the **stored input snapshot file** (canonical JSON of every fact the scorer read: flag inputs, intel states, payment findings, registration dates…);
- `scorer_version`.

The F11 tests load the snapshot file and the config text, run the scorer, and must reproduce every number and every rule outcome exactly (`app.score.verify_run`). A hash alone could only prove which inputs were read, not recompute them (review point 5). Snapshots are small JSON files (a few KB each [ESTIMATED]), deduplicated by the blob store when inputs repeat.

## 8. Append-only audit log and evidence hash chain (enforced in the database)

1. `BEFORE INSERT` trigger on `audit.event`:
   - takes `pg_advisory_xact_lock(<audit key>)` so inserts are serialised;
   - reads the last `event_hash`;
   - sets `occurred_at = clock_timestamp()`;
   - computes `payload_sha256` and `event_hash` with `pgcrypto.digest(..., 'sha256')`.
   
   The application cannot supply its own hashes.
2. `BEFORE UPDATE OR DELETE` trigger and a statement trigger on TRUNCATE: raise an exception.
3. Privileges: the runtime role `thadam_app` has `INSERT, SELECT` on `audit.event` only. It is not the table owner, so it cannot disable the triggers.
4. `audit.verify_chain(from_seq DEFAULT 1, to_seq DEFAULT NULL)` recomputes every hash and returns `(valid, checked, first_broken_seq, problem)`. It names the first event that was edited, or that follows a missing one.
5. The same pattern (no UPDATE/DELETE, INSERT-only grants) applies to `review_decision`, `flag_confirmation`, `approval`, `campaign_event`, `indicator_status_fact` (only `valid_to` may be set, once), `artifact_blob`, `capture`, `capture_artifact`, `bundle_file`, `evidence_bundle`.
6. Evidence bundles: sealing a bundle writes an audit event whose payload contains the manifest SHA-256. The bundle verifier checks (a) every file hash against the manifest, (b) the manifest hash against the audit event, (c) the audit chain up to that event.
7. **Lock cost and batching** (review point 6). Every insert into the chain takes one global lock, so the chain is a possible bottleneck. **Measured in F01** (12 Dec 2026, dev laptop, Docker Desktop WSL2 with 8 CPUs and 15.4 GB given to Docker; `python -m tools.bench_audit` in the `tests` container; throwaway database; one transaction per event; 2,000 events per run; median of 3 runs):

   | Concurrent writers | Events per second (median) | The 3 runs |
   |---|---|---|
   | 1 | 1,286 | 1,273 · 1,324 · 1,286 |
   | 4 | 1,414 | 1,385 · 1,414 · 1,444 |
   | 8 | 1,431 | 1,456 · 1,431 · 1,422 |

   All MEASURED. More writers barely help, as expected: the lock lets one insert through at a time. The design target in DECISIONS C6 was 500 events/s or more (ESTIMATED target), so the target is met with a margin of about 2.5 times. After the runs, `verify_chain` checked all 18,200 events as valid in 0.13 s (MEASURED). Limits of this measurement: one machine, a short run (up to 18,200 rows), payload of a few bytes, nothing else running against the database. Whatever the result:
   - **Always one event each:** logins, human decisions, approvals, config changes, evidence sealing, notice drafts, officer views of narratives or files.
   - **One event per batch step:** bulk system work (rows ingested, indicators extracted, websites scored in a batch). The payload holds the count and the SHA-256 of the sorted list of affected ids; per-row detail lives in append-only tables.
   - **One event per job:** machine reads of files inside a job.
   
   The single chain-writer process (outbox table) is **not built**: the numbers do not show a need.
8. **Honest limit:** the table owner (`thadam_owner`), a PostgreSQL superuser, or someone with the database files can switch the triggers off. The chain makes such tampering **detectable**, not impossible, and only partly:
   - **Found by `verify_chain` alone:** an edited field or payload, or a deleted event in the middle (tested in F01).
   - **Not found by `verify_chain` alone:** deleting the newest events, or rewriting an event and recomputing every later hash (F01 has a test that shows this limit). Both are found only by comparing with a head hash kept **outside** the database: the backup manifest (§11), an evidence bundle's sealing event, or the optional RFC 3161 timestamp of the chain head (off by default, DECISIONS D12).
9. **Reusable guard:** `audit.forbid_change()` is the trigger function that refuses UPDATE, DELETE and TRUNCATE. The append-only tables listed in point 5 attach it when their own feature creates them; F01 attaches it only to `audit.event`.

## 9. File storage on disk (content-addressed)

- Root: the `blobs` Docker volume, mounted at `/data/blobs` (on the host it lives inside Docker's disk image on E:).
- Path: `sha256/<first 2 hex>/<next 2 hex>/<full 64 hex>`, e.g. `sha256/3f/a2/3fa2…`.
- Write steps, as built in F04 (`backend/app/blobstore.py`):
  1. stream to a temp file in `<root>/tmp` (same volume) while hashing; more than `blob_max_bytes` (256 MiB) is refused and the temp file removed;
  2. `fsync`; the type is worked out from the first bytes (our own small table, never from the source);
  3. if the final path exists, **re-hash the existing file**: equal → drop the temp file (deduplicated); different → refuse (`BlobCorrupt`) and leave the existing file untouched for investigation;
  4. otherwise set the temp file read-only (0444) and **hard-link** it into place (a link never replaces an existing file, so two writers of the same bytes cannot overwrite each other), remove the temp name, `fsync` the folder;
  5. insert `artifact_blob` in the caller's transaction (`ON CONFLICT DO NOTHING`).
  A crash between 4 and 5 leaves a file with no row; `python -m app.blobcheck` lists it, and storing the same bytes again adds the row.
- Read: every API read goes through `GET /api/v1/blobs/{sha256}` (Analyst, Reviewer, Auditor), is re-hashed before the first byte is sent (mismatch → 500 + audit event, nothing sent) and hashed again while sending (mismatch → connection cut + second audit event). Each attempt is logged in `audit.event` (`blob.read` with result `ok`, `not_found`, `missing`, `integrity_failed`, `integrity_failed_while_sending`) before any byte is sent.
- **Limit:** "read-only" is the file mode. A person or process with access to the Docker volume can still change a file; the store **detects** a change (on every read and in `blobcheck`), it cannot prevent one.
- Check: `python -m app.blobcheck` (5% sample re-hashed, `--full` for all) lists missing files, changed files, files that are not read-only, and files with no row; it writes one `blob.check` audit event.
- Rows never store paths of their own; they store the hash. Moving the store to another disk means copying one folder.

## 10. Idempotent daily ingest, retries, crash recovery

As built in F05 (`backend/app/intake.py`, DECISIONS C20):

1. **Upload (api, one transaction).** Hash the file. If `file_sha256` exists and the batch is past mapping, return it (`200`, `duplicate: true`); nothing else happens.
2. **Header.** The header signature (SHA-256 of the sorted, trimmed, lower-cased headers) picks a `gov.mapping_profile`. None → batch `mapping_required`, file discarded (`202`). The officer saves a mapping; the screen sends the **same file again**, which joins the same batch by its hash.
3. **Rows (api).** Every row is prepared in memory: `row_sha256`, complainant HMACs and mask, narrative redacted and encrypted, or quarantined with a reason. The file is refused as a whole (nothing stored, `batch.rejected` event) for: a bad file, too many rows, or non-SYNTHETIC data while the real-data gate is on. Otherwise all rows are written with `COPY` as `pending`/`quarantined`, one `work_item` (`ingest`, `batch`, id) is inserted `ON CONFLICT DO NOTHING`, and the transaction commits. Then a Celery task is sent. If Redis is down, the item stays `queued` and the reaper sends it later.
4. **Lease (worker).** `UPDATE work_item SET state='leased', lease_until=now()+300 s, attempts=attempts+1 WHERE … AND attempts < max_attempts AND (state='queued' OR (state='leased' AND lease_until < now()))`. Only one worker gets the row back; another gets `busy` (tested with two threads).
5. **Chunks (worker).** 500 pending rows at a time (`FOR UPDATE SKIP LOCKED`). For each row, in a savepoint: upsert `complaint` by `ncrp_ack_no`, insert `complaint_revision` `ON CONFLICT (complaint_id, row_sha256) DO NOTHING`, move `latest_revision_id` only when a new revision was made, then mark the row `done` and clear its staged narrative. The chunk, the row states and a lease extension commit together. So a crash loses or repeats **nothing**: rows already `done` are never read again.
6. **Finish.** Counters are counted from the rows. The batch becomes `completed` or `completed_with_errors`, the item becomes `done`, and a `batch.processed` event records `{ok, quarantined, errors}`.
7. **Reaper (beat, every 60 s).** An expired lease with attempts left goes back to `queued` and is sent again. With no attempts left (3), the item becomes `dead`, the batch becomes `failed`, and `last_error` reads "Stopped after 3 attempts: …". A `queued` item untouched for 120 s is also sent again.
8. Tasks use `task_acks_late=True` and `worker_prefetch_multiplier=1`. The task carries the database name, and a worker of another database ignores it (`wrong_database`), so a test's scratch database never gets work from the real worker.

MEASURED on the dev laptop, 12 Dec. A 20,000-row SYNTHETIC XLSX (3.98 MB): upload and preparation took 6.1 s. The worker was killed (`docker compose kill worker`) after 2,500 rows; with no worker running, the count stayed at 2,500. The worker was restarted. The reaper re-queued the batch once its 300 s lease ran out (waiting for the lease is most of the 312 s it took to finish), and the remaining rows took 13 s. Result: 20,000 complaints and 20,000 revisions, one per row, attempts 2, audit chain verified.

## 11. Database roles, access control, backup and restore

| DB role | Can | Used by |
|---|---|---|
| `thadam_owner` | Owns all objects; runs migrations | Alembic only (`migrate` one-shot container, which runs `alembic upgrade head` before api, worker and beat start; only it, `db` and `tests` get this password) |
| `thadam_app` | SELECT/INSERT/UPDATE on `app`, `cfg`, `gov` (except INSERT-only tables); INSERT/SELECT on `audit.event`; EXECUTE on functions | api, worker |
| `thadam_readonly` | SELECT on `gov` views and `audit`; EXECUTE on `audit.verify_chain`. A group role with **no login** (a login role is added to it when an inspection needs one) | Auditor exports, inspection |
| `postgres` superuser | Everything | Only for setup and restore; password not given to api, worker or beat. The `tests` container has it, to create and drop **throwaway** test databases; its create and drop helpers refuse the real `thadam` database (`tools/scratch_db.py`); against the real database the tests only read |

Application roles (Analyst, Reviewer, Admin, Auditor) are checked in the API **and** the critical rules are repeated in the database (maker ≠ checker, notice gate, append-only tables), so a bug in the API cannot skip them.

**Backup** (`scripts/backup.ps1`):
1. `pg_dump -Fc` of the database.
2. Copy of the blob folder.
3. Both encrypted with the backup key (Python `cryptography`, no new tool); the key is kept apart from the backup media.
4. A `backup-manifest.json` with the SHA-256 of both.
5. `audit.verify_chain()` result recorded inside the manifest.

**Restore** (`scripts/restore.ps1`):
1. Create an empty database.
2. `pg_restore`.
3. Copy blobs back.
4. Verify the manifest hashes.
5. Run `audit.verify_chain()`.
6. Re-hash a random 5% of blobs (all of them with `-Full`).

The restore is tested in Phase 3 on a clean machine.

## 12. Tools used to design and inspect the database

| Tool | Why |
|---|---|
| Mermaid (in these docs) | ER diagrams that live in the repo as text, reviewable in diffs |
| Alembic | The only way schema changes are made; every migration is reversible where possible and tested up/down in CI tests |
| `psql` (inside the db container) | Run `EXPLAIN (ANALYZE, BUFFERS)`, inspect tables, no extra install |
| `pg_stat_statements` (enabled in dev) | Find the slow queries on the synthetic load instead of guessing |
| `auto_explain` (dev only) | Logs plans of slow queries automatically |
| pytest + a throwaway test database | Constraint and trigger tests (e.g. maker = checker must fail) |

## 13. Personal data: what is kept and how it is protected

Stated honestly (DECISIONS C5). The design is safe for SYNTHETIC data now. **Before any real data**, the real-data gate in CLAUDE.md must be passed.

| Data | Kept? | Form | Who can see it | Risk that remains |
|---|---|---|---|---|
| Original uploaded file | **No** | Only SHA-256, size, name, headers | — | None in our store; NCRP keeps the original. It passes through api memory once (up to 50 MB) |
| Staged narrative in `batch_row` | Briefly | Redacted and encrypted, as below | Nobody (no API reads it) | Cleared when the worker copies it. **Stays for the unprocessed rows of a `failed` batch** (restarting a failed batch is not built yet) |
| Rows set aside (quarantine) | Reason only | No cell values | Analyst, Reviewer | None |
| Complainant name / mobile / email columns | As keyed hashes | HMAC-SHA256 + mask (`******4321`) | Mask visible to Analyst/Reviewer | Mask shows last 4 digits |
| Suspect fields | Yes, in clear | Text | Analyst, Reviewer, Auditor | These are the investigation targets; needed in clear |
| Narrative (`Crime_Additional_Information`) | Yes | Complainant's own identifiers replaced by tokens, then **encrypted** in the app | Analyst, Reviewer; each view audited | **May still contain other personal data** (relatives, the victim's own account, third parties). The tool cannot guarantee full anonymisation of free text |
| Sighting snippets, LLM prompts | Yes | Encrypted like the narrative | Same | Same as narrative |
| Indicator values found in narratives (F06) | Yes, in clear | Text in `app.indicator` | Analyst, Reviewer, Auditor | A narrative can name other people's phone numbers, e-mails or bank accounts (a relative, the victim's own second account). The rules cannot tell whose an identifier is; F07 labels the role. Until then such values sit next to the suspects' in clear. The complainant's own mobile and e-mail are replaced before extraction, so they are not extracted (checked on the 20,000-row SYNTHETIC file: 0 of 30 mobiles and 0 of 15,233 e-mails, MEASURED) |
| Captured web pages | Yes | Files in the blob store | Analyst, Reviewer, Auditor | Scam pages can show victims' data; treated as evidence |
| Backups | Yes | Encrypted dump + blob copy | Admin | Key management is manual |

Protections:
1. App-level encryption (Fernet) of narrative-derived text. The key is in `.env`, outside the database, so a stolen database dump alone does not reveal narratives.
2. Column access only through API endpoints that check the role, and every narrative view writes an audit event. `thadam_readonly` gets no privilege on encrypted columns.
3. Retention: `cfg` setting `narrative_retention_days`, **off by default**. When the Wing sets it, a daily job clears `narrative_enc`, `snippet_enc` and `prompt_enc` older than the limit for records with no open case, sets `narrative_cleared_at`, and writes one audit event per run. Indicators, scores and evidence stay.
4. Disk: Windows 11 Home has no BitLocker (only "Device encryption" on supported hardware). Whether the demo or production machine has disk encryption is **not verified**; it is part of the real-data gate.

## 14. EXPLAIN ANALYZE on heavy queries

Not yet produced: there is no database yet. It will be produced in Phase 2 (F01, F08, F15, F22) on a **labelled SYNTHETIC load** of about 20,000 complaints, 60,000 indicators and 200,000 edges [ESTIMATED sizes, matching the dossier's 5–20k rows/day]. Queries:
1. Look-alike candidate search (trigram + skeleton).
2. Triage queue page.
3. 24-field view for one batch.
4. Campaign neighbourhood (recursive CTE, depth 3).
5. Monitoring "due now" query.

Each plan will be pasted here with the real timing, labelled MEASURED.
