# Architecture

Status: Phase 1 design, waiting for approval. Nothing here is built yet.

## 1. In one paragraph

The Cyber Patrol Workbench is **one Python application** (a "modular monolith": one codebase, one database, one audit log), plus **one separate, locked-down capture service** that visits websites. Officers use it in a browser at `http://127.0.0.1:8080` on their own computer. Everything (code, database, files, AI model) stays on that computer. The internet is used only for the checks that need it (visiting a suspect site, DNS, RDAP/WHOIS, feed downloads), and each of those can be switched off. The demo runs fully offline against a local "scam lab" of SYNTHETIC websites.

## 2. Components

```mermaid
flowchart LR
  subgraph Host["Officer's Windows PC"]
    Browser["Browser<br/>React UI (EN / Tamil)"]
    LLM["Local LLM runtime<br/>Ollama (dev) / llama-server (demo)<br/>OpenAI-compatible API"]
    subgraph Docker["Docker Desktop (WSL2)"]
      API["api<br/>FastAPI + serves UI"]
      W["worker<br/>Celery: ingest, extract,<br/>enrich, score, documents"]
      B["beat<br/>Celery schedules"]
      DB[("db<br/>PostgreSQL 16")]
      R[("redis<br/>job broker")]
      CB[("capture-bus<br/>separate Redis")]
      CAP["capture<br/>Playwright Chromium<br/>(no internet route)"]
      EP["egress-proxy<br/>SSRF guard<br/>(own container)"]
      OUT[/"capture-outbox<br/>volume"/]
      BLOB[/"blobs volume<br/>content-addressed files"/]
      subgraph Lab["scam lab (profile: lab)"]
        LW["lab-web<br/>10 SYNTHETIC sites"]
        LI["lab-infra<br/>DNS, RDAP, WHOIS, CA"]
      end
    end
  end
  Internet(("Internet<br/>(switchable)"))

  Browser -- "127.0.0.1 only" --> API
  API --> DB
  API --> R
  W --> DB
  W --> R
  B --> R
  W --> BLOB
  API --> BLOB
  W -- "job" --> CB
  CB -- "job" --> CAP
  CAP -- "artifacts + result" --> OUT
  OUT --> W
  W -- "prompts (redacted)" --> LLM
  CAP -- "all traffic" --> EP
  EP -- "checked destinations only" --> Internet
  W -- "DNS / RDAP / WHOIS / feeds" --> Internet
  EP -. "lab mode" .-> LW
  EP -. "lab mode (DNS)" .-> LI
  W -. "lab mode" .-> LI
```

| Service | What it does | Image (pinned in P0) | Has internet | Has DB access | Holds secrets |
|---|---|---|---|---|---|
| `api` | REST API, login, permission checks, serves the built UI (one file per screen, loaded on first use; `/assets/*` sent gzip-compressed from copies made at build time when the browser asks, never the page or API answers; C60) | python:3.12-slim + app | No | Yes (app role) | `THADAM_APP_KEY` (encrypts TOTP secrets, F02; PII HMAC keys, F05) and `THADAM_TEXT_KEY` (F06). Refuses to start if `THADAM_TEXT_KEY` is not the key derived from `THADAM_APP_KEY` |
| `worker` | Celery tasks: ingest, extraction, LLM calls, enrichment, scoring, classification, graph, documents (LibreOffice), OCR (Tesseract) | python:3.12-slim + LibreOffice + Tesseract | Yes (DNS/RDAP/WHOIS/feeds), switchable | Yes (app role) | `THADAM_TEXT_KEY` only (F06): decrypts and encrypts narrative text, cannot make PII HMACs or read TOTP secrets. Feed keys later |
| `doc-worker` | Built in F14. Celery worker for the `docs` queue only: writes the notice DOCX and converts it to PDF with LibreOffice. Since F17 it also reads the saved pages for payments (QR codes, picture text), since F19 for what they say and ask for. Since F30 it writes complaint reports; it gets only the one-time key of that report. Since F30b a database lock lets it make one report at a time (`REPORT_PROCESSES` in `.env`, at most 2). Read-only disk, no extra rights | `thadam-docs` (runtime + LibreOffice + Noto fonts) | No | Yes (app role) | No |
| `llm-worker` | F07: Celery worker for the `llm` queue only, **one task at a time**, so slow model answers never hold up ingest or extraction. Labels a slice of 10 complaints per task run, then re-queues so files take turns | same image as worker | Only to the host model runtime (`host.docker.internal:11434`) | Yes (app role) | `THADAM_TEXT_KEY` only |
| `beat` | Celery beat: monitoring schedule, lease reaper, feed refresh | same as worker | No | No | No |
| `migrate` | One-shot (F01): `alembic upgrade head` as the owner role, then exits; api, worker and beat start only after it succeeds | same image as api | No | Yes (owner role) | Owner DB password |
| `db` | PostgreSQL 16 | postgres:16.x-bookworm | No | — | DB passwords |
| `redis` | Celery broker/results | redis 7.x | No | No | password |
| `capture-bus` | Built in F09. Job/result channel to the capture service. ACL: user `capture` may only take from `capture:jobs` and add to `capture:results:*`; user `worker` the reverse; the default user is off | same redis image | No | No | `CAPTURE_BUS_PASSWORD` (capture) and `CAPTURE_BUS_WORKER_PASSWORD` (worker) |
| `capture` | Built in F09. Visits one URL per job in a fresh Chromium context (persona from `cfg.persona`), stops every non-GET/HEAD/OPTIONS request, records redirect hops, writes screenshot, DOM, visible text and HAR to the shared outbox (`capture_outbox` volume, group `app`), checks the certificate with Python `ssl` through the proxy, and returns what it saw; **the worker decides the outcome** (C24). Chromium's own sandbox is on (Docker default seccomp + two rules, `capture/seccomp/`). Non-root (uid 10002), read-only filesystem, all capabilities dropped | `thadam-capture`: mcr.microsoft.com/playwright/python:v1.66.0-noble (3.62 GB MEASURED) + playwright 1.66.0, redis 8.2.0 | **No route.** Reaches the outside only through `egress-proxy` | **No** | **None** except its capture-bus password |
| `egress-proxy` | Built in F09. The SSRF guard (our own standard-library code, `capture/egress_proxy/proxy.py`): needs a job tag; plain HTTP only GET/HEAD/OPTIONS with no body; ports 80/443/8080/8443; resolves the name once and refuses if **any** answer is loopback, private, link-local, metadata, multicast, reserved or otherwise not global (also IPv4 hidden in IPv6 forms and numeric host forms such as `2130706433`); refuses local names; connects to the address it checked (no rebinding); 50 MB, 30 s idle and 120 s total caps; keeps a per-job connection log the capture reads once (port 3130). Modes: `offline` refuses all, `lab` uses only the lab DNS and allows only 10.231.203.0/24, `online` uses the system resolver and public addresses only | `thadam-egress-proxy`: python:3.12.16-slim-bookworm, no packages | Yes; the **only** service on `proxy_egress` (and on `lab` in lab mode) | No | None |
| `lab-web`, `lab-infra` | Built in F03. `lab-web`: 10 SYNTHETIC scam sites + 9 serving failure fixtures on HTTP 80 and HTTPS 443 (one lab-CA certificate per host, chosen by SNI). `lab-infra`: lab DNS (53 UDP/TCP, answers only lab `.test` names, refuses everything else, never forwards), RDAP over HTTP (80), WHOIS (43), lab CA (private key on its own volume). Only with `--profile lab`; read-only filesystem, all capabilities dropped, non-root, no ports | `thadam-lab` image: python:3.12.16-slim-bookworm + our `lab/labkit` (Python standard-library servers, `dnslib`, `cryptography`, `openpyxl`) — DECISIONS D23 | No | No | No |
| LLM runtime | Runs the language model on the host (needed for GPU access on Windows) | native install | No | No | No |

Docker networks:
- `internal` (marked `internal: true`, no internet): api, worker, beat, migrate, db, redis (and `tests` when run).
- `ui` (normal bridge): api only. Added in F00 because Docker cannot publish a port from a container that is only on `internal: true` networks. **Limit (MEASURED 12 Dec 2026):** this gives the api an outbound route; a test connection from the api container to 1.1.1.1:53 succeeded. The api code makes no outbound calls, but the network does not stop it. Closing this (a host firewall rule, or a small reverse-proxy container as the only one on `ui`) is a Phase 3 hardening item, recorded in docs/DECISIONS.md B8.
- `egress`: worker only (host language model runtime from F00; DNS/RDAP/WHOIS/feeds from later features). Outbound use is gated by the switch in code, not by the network.
- `lookup_proxy` (internal, F10): worker, egress-proxy. The worker sends RDAP, IP RDAP and WHOIS through the proxy here. **Limit:** the worker is still on `egress` (online DNS goes straight to the resolver), so using the proxy for RDAP/WHOIS is enforced by our code (`app/enrich.py`), not by the network (DECISIONS C25 d).
- `capture_bus` (internal): worker, capture-bus, capture (and `tests` when run).
- `capture_proxy` (internal): capture, egress-proxy. This is the capture container's **only** other network, so it has no route out except the proxy.
- `proxy_egress`: egress-proxy only.
- `lab` (internal, fixed subnet `10.231.203.0/24`): lab-infra `10.231.203.53`, lab-web `10.231.203.80`, and `tests` (F03 live lab tests). The egress-proxy joins in F09 and the worker in F10 (for the lab DNS at `10.231.203.53`; lab RDAP and WHOIS still go through the proxy). The capture container never joins it; lab sites are reached through the proxy like any other site. Lab names resolve only through the lab DNS; the normal resolver does not know them (a test checks this).

F09 tests this: from inside `capture`, a direct connection to an outside IP and a DNS lookup of an outside name must both fail, while the same URL through the proxy works. **Built 13 Dec:** `scripts/test.ps1` runs `python3 -m capture_svc.isolation_check` inside the capture container: 20 checks (direct connections to 1.1.1.1, 8.8.8.8 and the lab fail; DNS of outside, lab and app names fails; a lab page through the proxy works; 127.0.0.1, 169.254.169.254 and 2130706433 are refused by the proxy; the capture-bus ACL refuses everything but taking jobs and returning results; no other secret in the environment).
- Only `api` publishes a port, and only on `127.0.0.1:8080`.

## 3. Data flow (one daily file, start to finish)

The steps follow dossier §8.1 (S0–S12).

| Step | What happens | Where | Tables touched |
|---|---|---|---|
| S0 Intake | Officer uploads XLSX/CSV. File SHA-256 checked (same file = same batch). Header matched to a saved mapping profile, or the officer maps it once. Each row hashed (keyed). Complainant columns replaced by HMAC + mask; narrative redacted for the complainant's own details and encrypted. Bad rows quarantined with a reason. The uploaded file is then discarded. | api → worker | `app.batch`, `app.batch_row`, `app.complaint`, `app.complaint_revision`, `gov.mapping_profile`, `app.work_item` |
| S1 Triage | Language guess; deterministic extraction from narrative and suspect fields. | worker | `app.indicator`, `app.sighting` |
| S2 LLM pass | Redacted narrative + candidates sent to the local model inside random delimiters; model returns roles and missed indicators as JSON checked against a schema. Invalid → retry once → human. | worker → LLM | `app.sighting`, `app.llm_call` |
| S3 Correlate | Normalise, de-duplicate, look-alike match, status facts, primary status by precedence. | worker | `app.indicator`, `app.domain`, `app.indicator_status_fact`, `app.lookalike_match` |
| S4 Safety gate | Allow-listed URLs skipped from capture (recorded as such); others queued with rate limits. | worker | `app.capture_job` |
| S5 Capture | Sidecar visits through the separate egress-proxy; read-only; failure types recorded; files hashed on write; result to outbox. | capture + egress-proxy | (none: no DB access) |
| S5b Collect | Worker re-hashes outbox files, moves them into the blob store, writes capture rows. | worker | `app.capture`, `app.capture_hop`, `app.artifact_blob`, `app.capture_artifact`, `app.blocked_request` |
| S6 Enrich | DNS, RDAP/WHOIS merge, IP/ASN, CDN (built F10; TLS comes from the S5 capture, no `tls_snapshot`); blacklist mirrors; payment extraction (UPI, QR, IFSC, gateway, crypto, OCR). | worker (+ egress-proxy) | `app.enrich_job`, `app.dns_snapshot`, `app.registration_snapshot`, `app.ip_snapshot`, `app.intel_check`, `app.payment_finding` |
| S7 Score | Rule engine (built F11): each of the 44 rules TRUE/FALSE/UNKNOWN (31 without a detector yet = UNKNOWN); payment %, red-flag %, coverage, level, hard rule, config hash; input snapshot file stored; re-scored after a lookup, a capture, an analyst request or a new config. Pure scorer `app/scoring.py`, no model. | worker (beat `thadam.score_tick` 10 s) | `app.score_job`, `app.score_run`, `app.flag_result`, `cfg.rule_config`, `cfg.rule` |
| S8 Classify | Rules + LLM + similarity → top-3 Website Type and Fraud Type with confidence, or abstain. | worker → LLM | `app.classification_proposal` |
| S9 Assemble | Graph edges, campaign assignment, Action Recommended suggestion; 24-field record is a view. | worker | `app.edge`, `app.campaign`, `app.campaign_member`, `gov.v_output_record` |
| S10 Review | Built F12 (no queue screen yet, F15): records created by correlation; an Analyst or Reviewer takes the PS (l) actions; a different Reviewer approves (database trigger works out the maker); flags confirmed or rejected; evidence files. | api (records: worker) | `app.record`, `app.review_decision`, `app.flag_confirmation`, `app.approval` |
| S11 Outputs | Notice DOCX/PDF, evidence bundle, s.63 draft, CSV/XLSX. | worker | `app.notice`, `app.evidence_bundle`, `app.bundle_file` |
| S11a Complaint report | On request (F30): stored data of one complaint version, every evidence file hashed again, fingerprint, encrypted with a key of its own; then DOCX → PDF. No model, no internet. | worker (`thadam.report_tick`) → doc-worker | `app.report` |
| S11b Reports for a whole list | On request (F30b): the list's filters are turned into complaints once, one `app.report` and one `app.work_item` row each, then S11a for every one; a single report goes first. The ZIP is built while it is downloaded and is not stored. | api, then as S11a | `app.report_batch`, `app.report`, `app.work_item` |
| S12 Monitor | Scheduled re-checks, diffs, alerts back to S10. | beat → worker | `app.monitor_target`, `app.monitor_run`, `app.change_event`, `app.alert` |

Every state change above also writes an `audit.event` row.

## 4. Trust boundaries

| Boundary | What crosses it | Rule at the boundary |
|---|---|---|
| Browser → api | Officer actions | Session cookie (HttpOnly, SameSite=Strict); role check on the server for every endpoint; input validated by Pydantic; uploads size-limited and type-checked |
| Uploaded file → app | Spreadsheet cells | Treated as untrusted: formula cells refused or neutralised; size and row limits. Complainant columns hashed at intake; narrative redacted for the complainant's own details and encrypted. **The original file is not kept** (DATABASE_DESIGN §13) |
| Complaint text and web pages → LLM | Untrusted text | Complainant identifiers removed; hidden elements and zero-width characters stripped; wrapped in random-UUID delimiters; output schema-validated; model never computes the score or the final label |
| worker → capture | URL + persona only | One-way job; capture gets no DB credentials, no secrets |
| capture → egress-proxy → internet | HTTP(S) requests | Capture has no other route out. The proxy (separate container) resolves, refuses private/loopback/link-local/metadata ranges, connects to the checked IP, caps size and time. Mutating methods are aborted and downloads blocked inside the browser. **Limit:** HTTPS is an encrypted tunnel through the proxy, so the proxy cannot see the method. A compromised browser could send a POST to an allowed public host, but cannot reach private addresses or skip the proxy (DECISIONS C10) |
| capture → worker | Files + JSON result | Worker re-hashes every file; JSON validated; file types checked; never executed |
| worker → internet | DNS/RDAP/WHOIS queries, feed downloads | Per-source switch; timeouts; results stored with source and time; failure → Unknown |
| Admin config → scoring | Rules, weights, templates | Versioned; hash-stamped; activation needs a second person |

## 5. API list (REST, prefix `/api/v1`)

Role key: A = Analyst, R = Reviewer, D = Admin, U = Auditor. **Audited:** every login attempt, every change, every refused permission check, and every read of officer data or files. Not audited: `GET /health` and `GET /auth/me` (they reveal nothing beyond what the caller already has). Every request that changes something must send the header `X-Requested-With: thadam` (DECISIONS D20).

| Area | Method and path | Roles | Purpose |
|---|---|---|---|
| Auth | `POST /auth/login`, `POST /auth/totp`, `POST /auth/logout`, `GET /auth/me` | all | Login with password then TOTP (built in F02). 401 not logged in / wrong / expired, 423 locked, 403 wrong role |
| Users | `GET/POST /users`, `PATCH /users/{id}` (name, role, active, unlock), `POST /users/{id}/reset-totp` | D | Manage local accounts (built in F02; no DELETE: accounts are disabled) |
| Health | `GET /health` (screen moved from `/` to `/health` in frontend Stage 7, C59; the API address is unchanged) | all | Service, queue, model, feed freshness; `network_mode` as it counts now, `network_setting` = the starting mode from `.env` |
| Network | `POST /network-mode` `{"mode": "lab", "offline" or "online"}` | A, R, D | The Lab / Offline / Online switch (C54, C64). 503 `network_mode_not_applied` when the egress-proxy could not be told |
| Ingest | `POST /batches` (raw body `application/octet-stream`, name percent-encoded in `X-File-Name`), `GET /batches` (also returns the upload `limits` and whether real data is allowed; each batch has `pending_count` while open and `layout_known` while waiting for a file to be sent again), `GET /batches/{id}`, `GET /batches/{id}/rows?state=`, `POST /batches/{id}/mapping` (F05) | A, R | Upload and track daily files. 201 new, 200 same file again, 202 needs column mapping, 413 over 50 MB, 422 refused file (reason code; logged as `batch.rejected`). The file is not stored. `retry-quarantined` is **not built**: the file is not kept, so rows set aside come back corrected in a later NCRP file |
| Mapping | `GET /ncrp-fields` (F05); saving a mapping is `POST /batches/{id}/mapping` above | A, R | Field list, labelled PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Listing, editing or deleting saved profiles is **not built** |
| Narrative | `GET /revisions/{id}/narrative` (F05) | A, R | Redacted complaint text, decrypted for the reader. Logged (`narrative.view`) before it is sent; `Cache-Control: no-store`; always with the "may still contain other people's personal data" warning |
| Triage | `GET /records` (`step` = to_decide, to_approve, done, all, and since frontend Stage 6 (C58) also returned, further; `level`, `batch_id`, `find`, `sort`, `offset`, `limit`), `GET /records/{id}` | A, R, U | Built F15; its queue screen was removed 23 Dec (C67), the API serves Reports, the Dashboard and the full check. Work queue (with the count of each step; Stage 6 adds the counts `returned` and `further`, both parts of to_decide) and case view. The list export takes the same `step` values |
| Indicators | `GET /revisions/{id}/indicators` (F06) | A, R, U | What the tier-1 rules found in one complaint revision: type, normalised value, display form, source field, character span, extractor, role (`unknown`, or a model proposal) and `role_source` (`model` / `none`, F07), plus `extracted`, `rules_version` and `role_pass` (whether the model has read the revision: `labelled`, `needs_human` or `no_text`, which model, when; F07). No snippet text (complaint text is read only through the audited narrative endpoint). 404 unknown revision |
| Indicators | `GET /indicators/{id}/correlation` (F08) | A, R, U | One primary status (by `cfg.status_precedence`) plus secondary tags, the active facts behind them (status, source, plain reason, since), how many complaints and batches mentioned it, domain parts (registrable name, label, ending, readable form, skeleton) or URL parts, and every look-alike with its domain, the method that fired, the score, the brand (if any) and the direction (`resembles` / `resembled_by`). `Cache-Control: no-store`. 404 unknown indicator |
| Indicators | `GET /indicators/{id}`, `GET /indicators?q=` | A, R, U | Indicator detail, search. **Not built yet** (F15) |
| Capture | `POST /websites/{id}/captures`, `GET /websites/{id}/captures`, `GET /captures/{id}` (F09) | A, R (request); A, R, U (read) | `{id}` is the indicator id of a URL or bare domain (422 for other types, 404 unknown). A request is one per website per persona per hour: 201 new, 200 the same hour again. Read: outcome (success, the 10 PS (d) failure types, or blocked by safety guard / not attempted (offline) / skipped (allow-listed) / other error), confidence (Geo-blocked and Domain expired always **suspected**), plain detail, HTTP status, final URL, redirect hops with the IP each hop connected to, certificate check, page elements (forms, password fields, links, scripts), files (screenshot, DOM, visible text, HAR; each by SHA-256, read through `/blobs`), and every request the safety guard stopped. `Cache-Control: no-store`. Admin has no access (C19) |
| Domain intel | `GET /domains/{id}/intel`, `POST /domains/{id}/intel` (F10) | A, R (ask); A, R, U (read) | `{id}` is a domain, or a URL (answered for its host's domain); 422 for other types, 404 unknown. Read: the 18 PS (e) fields in PS order, each `available` / `none` / `unknown` with value, source, time, reason and any RDAP/WHOIS disagreement, plus the last DNS/RDAP/WHOIS/IP lookups and jobs. Ask: one fresh lookup per domain per hour (201 new, 200 same hour). `Cache-Control: no-store`. Admin has no access |
| Files | `GET /api/v1/blobs/{sha256}` (F04) | A, R, U | Logged, re-hashed read of a stored file. Sent as a download with `Content-Security-Policy: sandbox`; only PNG/JPEG/GIF/WebP shown inline; HTML sent as `application/octet-stream` |
| Blacklists | `GET /domains/{id}/blacklist` (A, R, U), `GET /intel-sources` (all), `POST /intel-sources/{code}/enabled`, `POST /intel-sources/{code}/list` (D; the body is the CSV file) | see left | Built F16. The five PS (f) states and 8 items, worked out from local copies; loading and switching are audited |
| Payment risk | `GET /websites/{id}/payment`, `GET /websites/{id}/payment.csv` | A, R, U | Built F18. The 11 PS (h) parameters, worked out on read; the export is audited |
| Risk profile | `GET /websites/{id}/risk-profile` | A, R, U | Built F19. The 37 PS (i) parameters in four families, worked out on read from the latest score |
| AI suggestion | `GET /records/{id}/suggestion`, `POST` (ask again) | A, R, U (read); A, R (ask) | Built F20. Website type and fraud type, top three, reasons and the 12 PS signals. Never final |
| Consolidated record | `GET /records/{id}/output`, `GET /output-records.csv`, `GET /output-records.xlsx` | A, R, U | Built F21. The 24 PS section C fields; every export is audited |
| Scoring | `GET /websites/{id}/score`, `POST /websites/{id}/score` (F11) | A, R (ask); A, R, U (read) | `{id}` is a URL or domain indicator; 422 other types, 404 unknown. Read: red flags, applicable criteria, weighted score, red-flag % (or "Not enough data"), coverage, level, payment risk %, hard rule, config version + hash, scorer version, input file hash, and all 44 rule outcomes in config order with EN/TA reasons and evidence; `queued` says a newer score is coming. Ask: one per website per hour (201 new, 200 existing). `Cache-Control: no-store`. Admin has no access |
| Rule configs | `GET /rule-configs`, `GET /rule-configs/{id}`, `POST /rule-configs`, `POST /rule-configs/{id}/activate` (F11) | all (read), D (draft), R (activate, ≠ author) | Draft: body `{config, note}`; 422 with every problem listed, 409 identical rules already saved. Activate: 403 for the author (also a database CHECK), 409 not a draft, 404 unknown; retires the old config and queues re-scores. **Not built:** `what-if` and `backtest` (F27) |
| Review | `GET /website-types`, `GET /fraud-types` (all; fraud types PLACEHOLDER), `GET /records/{id}`, `GET /websites/{id}/records` (A, R, U), `POST /records/{id}/decisions`, `POST /flags/{id}/confirmation`, `POST /evidence-files` (A, R), `POST /records/{id}/approval` (R, not a decider since the last approval) (F12) | see left | Decisions: the 8 PS (l) record actions with website type, remarks (≤ 2000) and evidence file hashes; 409 `no_ai_classification` for accept / reject / modify until F20; 404 unknown record. Approval: `approved` or `returned` (remark needed); 403 for a decider (database trigger too), 409 `nothing_to_approve`. Flags: confirmed / rejected on a TRUE or FALSE outcome, 422 for Unknown; never changes the score; shown as `human` on each flag of `GET /websites/{id}/score`. Evidence: PNG, JPEG or PDF, 20 MiB, 415 / 413. Admin has no access |
| Complaint intelligence (frontend Stage 4, C56) | `GET /revisions/{id}/details`, `GET /revisions/{id}/identifiers` (A, R, U); `GET /revisions/{id}/suspect-details`, `GET/POST /revisions/{id}/reading`, `POST /revisions/{id}/identifier-marks`, `POST /revisions/{id}/identifiers`, `GET /batches/{id}/complaints`, `GET /batches/{id}/progress` (A, R) | see left | Suspect details and the AI reading are audited before they leave; marks and added identifiers are insert-only and audited; an added identifier re-queues the file's correlation; the reading is advice only. `Cache-Control: no-store` on all reads |
| Website workspace (frontend Stage 5, C57) | `GET /websites`, `GET /websites/{id}`, `GET /websites/{id}/links`, `GET /indicators`, `GET /indicators/{id}/sightings` (A, R, U) | see left | Read only; a website = one registrable domain with all its addresses; values are returned as text; no complaint text or snippet; `Cache-Control: no-store` |
| Evidence list (frontend Stage 6, C58) | `GET /evidence-bundles` (`find`, `offset`, `limit` ≤ 200) (A, R, U) | see left | Read only; every sealed bundle newest first, with its record, acknowledgement number, website (text), who sealed it and the draft notice it was sealed for; `Cache-Control: no-store`. Downloads and checks stay on the existing per-bundle routes, which audit them |
| Today counts (frontend Stage 7, C59, B4) | `GET /dashboard` (all four roles) | see left | Read only, `Cache-Control: no-store`. Analyst/Reviewer/Auditor: review counts computed by the same query as `GET /records` (to decide by shown level, to approve, returned, further, done, all), open alerts by level, active watched sites and the next due check, notices with written files and no approval decision, the last 5 files, failed visits of the last 24 h by outcome, the AI queue. Admin: files by state, last file state and time, visits, AI queue; no case data and no file names (C19) |
| Global search (frontend Stage 7, C59, B8) | `GET /search?q=` (2-200 characters; A, R, U) | see left | Read only, `no-store`. Text matched as written (`%` and `_` escaped, ILIKE); groups complaints (acknowledgement number), websites (url/domain indicators), other identifiers, draft notices (reference number), campaigns (by a member website); each `{total, hits ≤ 5}` |
| Reference lists (frontend Stage 7, C59, B9) | `GET /config/reference` (R, U, Admin) | see left | Read only, `no-store`. Website types, fraud categories/types (PLACEHOLDER), payment modes, link types (strong first), status order, visit outcomes (enum order), change types with levels (PLACEHOLDER), brands, allow list. No write route |
| Campaigns | `GET /campaigns`, `GET /campaigns/{id}`, `GET /campaigns/{id}/graph`, `POST /campaigns/{id}/split`, `POST /campaigns/merge` | A, R | Campaign list and graph |
| Notices | `GET /notices/prepare?record_ids=`, `POST /notices`, `GET /notices`, `GET /notices/{id}`, `POST /notices/{id}/approval`, `GET /notices/{id}/docx`, `GET /notices/{id}/pdf` | A, R (write); R (approve); A, R, U (read) | Built F14. Draft notices; refused with a reason until review and approval are done |
| Complaint reports (F30, C68) | `POST /revisions/{id}/reports`, `GET /revisions/{id}/reports`, `GET /reports`, `GET /reports/{id}`, `POST /reports/{id}/cancel`, `GET /reports/{id}/pdf` | A, R, U (only the person who asked cancels; an Auditor cannot open a report made by an Analyst or Reviewer) | Answers at once, the workers do the rest; one running report per person and complaint, a double click gives the same one; complaint text only for A, R; `no-store`; a download is on record before the file is sent |
| Reports for a whole list (F30b, C69) | `POST /report-batches`, `GET /report-batches`, `GET /report-batches/{id}`, `POST /report-batches/{id}/cancel`, `GET /report-batches/{id}/zip`; `GET /complaints` also gives each row's newest own report and the person's newest batch | A, R, U (same rules as for one report) | The body holds the filters and the number shown; a changed number is refused (409), more than 100 too (413); complaint text off unless asked for; every PDF in the ZIP is checked and its download is on record before it is sent; `no-store` |
| Excel files (C71) | `GET /complaint-files` (A, R, U) | One entry per file with the counts of the table it opens (same query); search by name; `show=left` and `month=YYYY-MM` (C74); no complaint text; `no-store` |
| Filters of the list (C73) | `GET /complaints` and `POST /report-batches` take `risk`, `money`, `about`, `date_from`, `date_to`, `sort`; `GET /complaint-types?batch_id=` (A, R, U) | Fixed value lists, anything else is 422; days are Indian days; `no-store` |
| Evidence | `POST /records/{id}/evidence-bundles`, `POST /evidence-files` (A, R), `GET /records/{id}/evidence-bundles`, `GET /evidence-bundles/{id}`, `GET /evidence-bundles/{id}/download`, `POST /evidence-bundles/{id}/verify`, `POST /evidence-bundles/verify-file` (a ZIP from anywhere; checked and thrown away) | A, R, U | Built F13. Sealed ZIP with the 12 PS (n) items; making, downloading and checking are audited |
| Monitoring | `GET /monitor/targets`, `PATCH /monitor/targets/{id}`, `GET /alerts`, `POST /alerts/{id}/acknowledge` | A, R | Watch list and alerts |
| Export | `GET /exports/records.csv`, `GET /exports/records.xlsx`, `GET /exports/alerts.xlsx` | A, R, U | 24-field record and alerts |
| Config | `GET/POST /config/website-types`, `/config/fraud-types`, `/config/gateways`, `/config/allow-list`, `/config/notice-templates`, `/config/legal-mapping`, `/config/action-rules` | D (draft), R (activate) | Data-driven configuration |
| Audit | `GET /audit`, `POST /audit/verify` | U, D | Read and verify the audit chain |

## 6. What leaves the machine ("completely local", master prompt §8)

Global switch `offline | lab | online`, chosen in the app (C64; `NETWORK_MODE` in `.env` is only the starting mode). Outside `lab` the SYNTHETIC lab data is hidden from the screens. In `offline` and `lab`, nothing below goes to the internet.

| Function | What is sent | To whom | When offline | Switch | Default |
|---|---|---|---|---|---|
| Website capture | HTTP GET for the suspect URL, browser headers of the chosen persona, from the machine's public IP | The suspect site and the sites it loads | Not attempted; recorded as `not_attempted_offline` (not one of the PS failure types, and never "success") | `CAPTURE_ONLINE` (and the switch on Online) | off. Built in F09: the worker never sends a job past this gate; the egress-proxy is the only way out and refuses non-public addresses even when online. The egress IP is **not recorded yet** (Unknown) |
| DNS lookups (F10) | The host name (A, AAAA, NS, MX, TXT, SOA) | The system resolver online; the lab DNS in lab mode | Unknown (`offline`); never "Not Found" | `DNS_ONLINE` (and the switch on Online) | off. Built F10 |
| RDAP (F10) | The registrable domain name; each resolved public IP; its AS number | Online: the registry or RIR named in the IANA bootstrap file. **Not built:** the bootstrap files are not installed (owner approval), so online RDAP is recorded as `not_built` (Unknown). Lab: `rdap.lab.test` through the egress-proxy | Unknown | `RDAP_ONLINE` | off |
| WHOIS (F10) | The registrable domain name | Online: the registry WHOIS server (port 43). **Not built** (same reason). Lab: `whois.lab.test:43` through an egress-proxy tunnel (port 43 only for `whois-` tags) | Unknown | `WHOIS_ONLINE` | off |
| TLS handshake | A TLS ClientHello with the domain name (SNI) | The suspect server | Unknown | part of capture (F10 reads the capture's certificate check; no second connection) | off |
| Certificate Transparency | The domain name | crt.sh | Unknown | `CT_ONLINE` | off |
| Feed refresh | A download request (nothing about our targets) | **No internet feed is built** (F16). Lab mode: `feed.lab.test` through the egress-proxy. Planned, terms first: OpenPhish / abuse.ch | Last copy used; Unknown once it is out of date | per source (Admin) | off |
| MaxMind database update | Licence key in a download request | MaxMind | Existing file used; age shown | manual script | off |
| Trusted timestamp (RFC 3161) | Only the SHA-256 of the audit chain head | Configured timestamp authority | Queued, sent when online | `TSA_ONLINE` | off |
| Model download | Model name | Model registry (one time, during setup) | Pre-downloaded in offline bundle | setup only | — |
| Indicator extraction (F06) | Nothing. Rules and `phonenumbers` run in the worker; the IANA TLD list is a file in the repo (`backend/app/data/iana_tlds.txt`, version 2026121200, downloaded once on 12 Dec with the owner's permission) and is never refreshed online | — | Works | — | — |
| LLM inference (F07) | Nothing leaves the machine. The `llm-worker` container sends the redacted complaint text and the found indicators to the runtime on the host at `host.docker.internal:11434`. Ollama binds 127.0.0.1 by default; `OLLAMA_NO_CLOUD=1` turns off its cloud models and web search. Whether Ollama itself sends usage data is **not stated in its docs and not verified** | — | The work waits (`runtime_unavailable`); nothing is stored; rule results stay usable | stop the runtime or `llm-worker` | on when the runtime runs |
| Telemetry | Nothing. Docker, Ollama, Vite and Python telemetry disabled where an option exists | — | — | — | off |

During development only the scam lab is visited. No live suspect site is visited without the owner's explicit approval.

## 7. OSINT and system tools

Licences checked on PyPI / npm / GitHub on 11 Dec 2026. Feed terms come from the provider's own terms page where found. "Runs on" means where it runs in this design. All of them also run in Docker on Windows through WSL2.

| Tool | Used for | Library or program | Licence / terms for police use | API key | Works offline | Native Windows / WSL2 / Docker |
|---|---|---|---|---|---|---|
| ~~iocsearcher 3.1.3~~ | **Replaced in F06** by our own rules (`backend/app/extract.py`), DECISIONS C21: 29 packages / 155 MB and three dependencies with no licence in their metadata | — | — | — | — | — |
| phonenumbers 9.0.45 | Phone numbers in complaint text (Indian and foreign, Unicode digits), E.164 form (F06) | Library | Apache-2.0 | No | Yes | Docker (api, worker) |
| IANA TLD list 2026121200 | Which endings are real top-level domains, so `invoice.pdf` or `Mr.Kumar` are not read as web addresses (F06) | Data file in the repo | Public data from IANA | No | Yes (file) | — |
| tldextract 5.4.0 | Registrable domain via Public Suffix List (bundled snapshot; online refresh disabled) | Library | BSD-3-Clause | No | Yes (bundled list) | Docker |
| RapidFuzz 3.14.x | Edit distance, Jaro-Winkler for look-alikes | Library | MIT | No | Yes | Docker |
| PostgreSQL pg_trgm | Fast candidate search for look-alikes | DB extension | PostgreSQL licence | No | Yes | Docker (db) |
| Unicode confusables.txt | Homoglyph skeleton | Data file | Unicode licence (permissive) | No | Yes | Docker |
| dnstwist 20250130 | Permutations of actioned domains for the watch list; fuzzy-hash idea | Library | Apache-2.0 | No | Permutation yes; resolving needs DNS | Docker |
| dnspython 2.9.2 | DNS A/AAAA/NS/MX/TXT/CNAME/SOA (F10). Pinned with hash; no dependencies | Library | ISC | No | Lab resolver only | Docker (worker) |
| ~~whoisit / asyncwhois / ipwhois~~ | **Replaced in F10** by our own RDAP (RFC 9083 JSON) and WHOIS (`Key: Value`) readers in `app/enrich.py`, DECISIONS C25 (a) | — | — | — | — | — |
| MaxMind GeoLite (geoip2 5.4.0 reader) | Offline IP → ASN / org / country | Library + database file | Reader Apache-2.0; database under GeoLite EULA (updated 12 Feb 2026) with CC BY-SA 4.0 attribution; free account needed. Government use not addressed in what we found → ask MaxMind or treat as optional | Licence key for download | Yes (file) | Docker |
| Python `ssl` | TLS certificate details | Standard library | PSF | No | Lab CA only | Docker (capture) |
| Playwright 1.66 + Chromium | Controlled website visits, screenshots, DOM, HAR | Library + browser program | Apache-2.0 (Playwright); Chromium BSD-style | No | Lab only | Docker (capture). Built F09: Microsoft image v1.66.0-noble (Chromium 160.0.8195.19, MEASURED) + pip `playwright==1.66.0`, `greenlet==3.5.6`, `redis==8.2.0`; seccomp profile from github.com/moby/profiles (Apache-2.0) |
| zxing-cpp 3.2.x | QR decoding (UPI QR) | Library | Apache-2.0 | No | Yes | Docker |
| Tesseract + pytesseract 0.3.13 | OCR of payment details in images (eng, tam, hin) | Program + wrapper | Apache-2.0 | No | Yes | Docker (worker) |
| imagehash 4.3.x + Pillow | Screenshot perceptual hash | Library | BSD-2 / MIT-CMU | No | Yes | Docker |
| py-tlsh 5.0.0 | HTML fuzzy hash | Library | Apache-2.0 or BSD | No | Yes | Docker |
| (own code, `app/wacz.py`) | WARC 1.1 / WACZ evidence archive, standard library only (F13, C31; warcio + wacz not used) | - | - | No | Yes | Docker |
| python-docx 1.2.0 + lxml 6.2.1 | DOCX notice (F14) and complaint report (F30). docxtpl not used (C32, C68) | Libraries | MIT / BSD-3-Clause | No | Yes | Docker |
| LibreOffice 7.4.7 (Debian `libreoffice-writer-nogui`), `fonts-noto-core` | DOCX → PDF (F14, F30). 131 MB download, 402 MB on disk (MEASURED) | Program, fonts | MPL-2.0; OFL | No | Yes | Docker (`doc-worker` only) |
| Tesseract (Debian `tesseract-ocr`, `-eng`, `-tam`) | Text in page pictures (F17). 10.0 MB download, 30.7 MB on disk (MEASURED) | Program, language data | Apache-2.0 | No | Yes | Docker (`doc-worker` only) |
| zxing-cpp 3.2.2, Pillow 13.0.0 | QR codes in page pictures (F17). 1.1 MB and 7.1 MB | Python packages | Apache-2.0; MIT-CMU | No | Yes | Docker |
| pypdf 7.4.0 | Reads PDF text in tests | Library | BSD-3-Clause | No | Yes | Docker (test image only) |
| poppler-utils (Debian; `pdftoppm`, `pdffonts`) | Pages as pictures and font check in the F30 tests (C68) | Program | GPL-2.0-or-later | No | Yes | Docker (**test image only**, never in the app) |
| NetworkX 3.7 | Campaign clustering | Library | BSD-3-Clause | No | Yes | Docker |
| LangGraph 1.3.x | Investigator agent (F28) | Library | MIT | No | Yes | Docker |
| Ollama | Dev LLM runtime. Installed by the owner (F07); models in `E:\Ollama\models` via `OLLAMA_MODELS` | Program | MIT | No | Yes | **Native Windows** |
| Qwen3 4B (`qwen3:4b`, Q4_K_M, 2.5 GB) | F07 role labelling, model 1 of 2 compared | Model weights | Apache-2.0 (Ollama library page) | No | Yes | Native (Ollama) |
| Qwen3.5 4B (`qwen3.5:4b`, 3.3-4.0 GB) | F07 role labelling, model 2 of 2 compared | Model weights | Apache-2.0 (Hugging Face model card; the Ollama page states none) | No | Yes | Native (Ollama) |
| ~~Gemma 4 E2B~~ | Not used (F07): licence text is Apache-2.0, but Google lists separate terms-of-use and prohibited-use pages without saying whether they apply; owner decision 12 Dec | — | doubt | — | — | — |
| llama.cpp `llama-server` | Demo LLM runtime with CUDA (RTX 3050) | Program | MIT | No | Yes | **Native Windows** |
| OpenPhish Community feed | Phishing URL list | Feed | Free community feed; we found no licence text for it; academic programme requires attribution → **confirm before use** | No | Mirror only | Docker |
| abuse.ch URLhaus / ThreatFox | Malware/phishing URLs, IOCs | Feed/API | Free with account Auth-Key under fair-use, non-commercial terms; commercial use may need a Spamhaus subscription → **police use to be confirmed** | Yes (free Auth-Key) | Mirror only | Docker |
| PhishTank | Phishing URLs | Feed | New registrations reported closed since 2020 → **not built** | — | — | — |
| crt.sh | Sibling domains via Certificate Transparency | Web service | Public service; sends the domain name out | No | No | Docker |
| Wappalyzer fingerprints | Technology detection | Data | GPL-3.0 → **not used** (D8) | — | — | — |

## 8. Is Windows enough?

**Yes.** Windows 11 with Docker Desktop (WSL2 backend) is enough for everything in this design. Every Linux-only piece runs inside a Linux container:
- Celery does not officially support native Windows, so it runs in a container.
- Playwright's Chromium sandbox, LibreOffice and Tesseract run in containers.
- PostgreSQL and Redis run in containers.

The one thing kept **outside** Docker is the LLM runtime. Docker on WSL2 cannot use the Intel Arc integrated GPU, and running natively is the simplest way to use the RTX 3050. A separate Linux install is not needed for anything we found.

### Minimum and recommended machine [ESTIMATED until measured in Phase 3]

| | Minimum | Recommended (demo) |
|---|---|---|
| OS | Windows 11 with WSL2 + Docker Desktop | same |
| RAM | 16 GB (4B-class model on CPU) | 32 GB |
| GPU | none (CPU model, slower) | NVIDIA RTX 3050 or better; VRAM decides model size (4 GB → ~3–4B model, 8 GB → ~7–8B model, both 4-bit) |
| Free disk | 40 GB on the drive holding Docker's disk image | 80 GB |
| Network | none for the demo | internet only for live captures and lookups |

Measured so far on the owner's development laptop: Intel Core Ultra 7 258V, 31.6 GB RAM, Intel Arc 140V (no NVIDIA), C: 25 GB free, E: 143 GB free. [MEASURED, 11 Dec 2026]
