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
| `api` | REST API, login, permission checks, serves the built UI | python:3.12-slim + app | No | Yes (app role) | `THADAM_APP_KEY` (encrypts TOTP secrets, F02; PII HMAC keys, F05) and `THADAM_TEXT_KEY` (F06). Refuses to start if `THADAM_TEXT_KEY` is not the key derived from `THADAM_APP_KEY` |
| `worker` | Celery tasks: ingest, extraction, LLM calls, enrichment, scoring, classification, graph, documents (LibreOffice), OCR (Tesseract) | python:3.12-slim + LibreOffice + Tesseract | Yes (DNS/RDAP/WHOIS/feeds), switchable | Yes (app role) | `THADAM_TEXT_KEY` only (F06): decrypts and encrypts narrative text, cannot make PII HMACs or read TOTP secrets. Feed keys later |
| `llm-worker` | F07: Celery worker for the `llm` queue only, **one task at a time**, so slow model answers never hold up ingest or extraction. Labels a slice of 10 complaints per task run, then re-queues so files take turns | same image as worker | Only to the host model runtime (`host.docker.internal:11434`) | Yes (app role) | `THADAM_TEXT_KEY` only |
| `beat` | Celery beat: monitoring schedule, lease reaper, feed refresh | same as worker | No | No | No |
| `migrate` | One-shot (F01): `alembic upgrade head` as the owner role, then exits; api, worker and beat start only after it succeeds | same image as api | No | Yes (owner role) | Owner DB password |
| `db` | PostgreSQL 16 | postgres:16.x-bookworm | No | — | DB passwords |
| `redis` | Celery broker/results | redis 7.x | No | No | password |
| `capture-bus` | One-way job/result channel to the capture service | redis 7.x | No | No | password (capture-only) |
| `capture` | Visits URLs in a fresh Chromium context; blocks mutating methods; writes artifacts to the outbox | Microsoft Playwright Python image | **No route.** Reaches the outside only through `egress-proxy` | **No** | **None** except capture-bus password |
| `egress-proxy` | The SSRF guard: resolves names itself, refuses private / loopback / link-local / metadata ranges, connects to the IP it checked, size and time caps, logs every connection | python:3.12-slim + small proxy (our code) | Yes; the **only** service on the capture's outside network | No | None |
| `lab-web`, `lab-infra` | Built in F03. `lab-web`: 10 SYNTHETIC scam sites + 9 serving failure fixtures on HTTP 80 and HTTPS 443 (one lab-CA certificate per host, chosen by SNI). `lab-infra`: lab DNS (53 UDP/TCP, answers only lab `.test` names, refuses everything else, never forwards), RDAP over HTTP (80), WHOIS (43), lab CA (private key on its own volume). Only with `--profile lab`; read-only filesystem, all capabilities dropped, non-root, no ports | `thadam-lab` image: python:3.12.16-slim-bookworm + our `lab/labkit` (Python standard-library servers, `dnslib`, `cryptography`, `openpyxl`) — DECISIONS D23 | No | No | No |
| LLM runtime | Runs the language model on the host (needed for GPU access on Windows) | native install | No | No | No |

Docker networks:
- `internal` (marked `internal: true`, no internet): api, worker, beat, migrate, db, redis (and `tests` when run).
- `ui` (normal bridge): api only. Added in F00 because Docker cannot publish a port from a container that is only on `internal: true` networks. **Limit (MEASURED 12 Dec 2026):** this gives the api an outbound route; a test connection from the api container to 1.1.1.1:53 succeeded. The api code makes no outbound calls, but the network does not stop it. Closing this (a host firewall rule, or a small reverse-proxy container as the only one on `ui`) is a Phase 3 hardening item, recorded in docs/DECISIONS.md B8.
- `egress`: worker only (host language model runtime from F00; DNS/RDAP/WHOIS/feeds from later features). Outbound use is gated by `NETWORK_MODE` in code, not by the network.
- `capture_bus` (internal): worker, capture-bus, capture.
- `capture_proxy` (internal): capture, egress-proxy. This is the capture container's **only** other network, so it has no route out except the proxy.
- `proxy_egress`: egress-proxy only.
- `lab` (internal, fixed subnet `10.231.203.0/24`): lab-infra `10.231.203.53`, lab-web `10.231.203.80`, and `tests` (F03 live lab tests). The egress-proxy joins in F09 and the worker in F10 (lab mode only). The capture container never joins it; lab sites are reached through the proxy like any other site. Lab names resolve only through the lab DNS; the normal resolver does not know them (a test checks this).

F09 tests this: from inside `capture`, a direct connection to an outside IP and a DNS lookup of an outside name must both fail, while the same URL through the proxy works.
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
| S6 Enrich | DNS, RDAP/WHOIS merge, IP/ASN, TLS, CDN; blacklist mirrors; payment extraction (UPI, QR, IFSC, gateway, crypto, OCR). | worker | `app.dns_snapshot`, `app.registration_snapshot`, `app.ip_snapshot`, `app.tls_snapshot`, `app.intel_check`, `app.payment_finding` |
| S7 Score | Rule engine: each rule TRUE/FALSE/UNKNOWN; payment %, red-flag %, coverage, level, config hash. | worker | `app.score_run`, `app.flag_result` |
| S8 Classify | Rules + LLM + similarity → top-3 Website Type and Fraud Type with confidence, or abstain. | worker → LLM | `app.classification_proposal` |
| S9 Assemble | Graph edges, campaign assignment, Action Recommended suggestion; 24-field record is a view. | worker | `app.edge`, `app.campaign`, `app.campaign_member`, `gov.v_output_record` |
| S10 Review | Priority queue; reviewer decides; checker approves. | api | `app.review_decision`, `app.flag_confirmation`, `app.approval` |
| S11 Outputs | Notice DOCX/PDF, evidence bundle, s.63 draft, CSV/XLSX. | worker | `app.notice`, `app.evidence_bundle`, `app.bundle_file` |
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
| Health | `GET /health` | all | Service, queue, model, feed freshness |
| Ingest | `POST /batches` (raw body `application/octet-stream`, name percent-encoded in `X-File-Name`), `GET /batches` (also returns the upload `limits` and whether real data is allowed; each batch has `pending_count` while open and `layout_known` while waiting for a file to be sent again), `GET /batches/{id}`, `GET /batches/{id}/rows?state=`, `POST /batches/{id}/mapping` (F05) | A, R | Upload and track daily files. 201 new, 200 same file again, 202 needs column mapping, 413 over 50 MB, 422 refused file (reason code; logged as `batch.rejected`). The file is not stored. `retry-quarantined` is **not built**: the file is not kept, so rows set aside come back corrected in a later NCRP file |
| Mapping | `GET /ncrp-fields` (F05); saving a mapping is `POST /batches/{id}/mapping` above | A, R | Field list, labelled PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Listing, editing or deleting saved profiles is **not built** |
| Narrative | `GET /revisions/{id}/narrative` (F05) | A, R | Redacted complaint text, decrypted for the reader. Logged (`narrative.view`) before it is sent; `Cache-Control: no-store`; always with the "may still contain other people's personal data" warning |
| Triage | `GET /records` (queue, filters, sort), `GET /records/{id}` | A, R, U | Work queue and case view |
| Indicators | `GET /revisions/{id}/indicators` (F06) | A, R, U | What the tier-1 rules found in one complaint revision: type, normalised value, display form, source field, character span, extractor, role (`unknown`, or a model proposal) and `role_source` (`model` / `none`, F07), plus `extracted`, `rules_version` and `role_pass` (whether the model has read the revision: `labelled`, `needs_human` or `no_text`, which model, when; F07). No snippet text (complaint text is read only through the audited narrative endpoint). 404 unknown revision |
| Indicators | `GET /indicators/{id}`, `GET /indicators?q=` | A, R, U | Indicator detail, search. **Not built yet** (F08 / F15) |
| Capture | `POST /websites/{id}/captures`, `GET /captures/{id}` | A, R | Request re-capture, view result |
| Files | `GET /api/v1/blobs/{sha256}` (F04) | A, R, U | Logged, re-hashed read of a stored file. Sent as a download with `Content-Security-Policy: sandbox`; only PNG/JPEG/GIF/WebP shown inline; HTML sent as `application/octet-stream` |
| Intel | `GET /websites/{id}/intel`, `GET /sources`, `PATCH /sources/{id}`, `POST /sources/{id}/refresh` | A (read), D (write) | Blacklist and intel sources |
| Scoring | `GET /websites/{id}/score`, `GET /rule-configs`, `POST /rule-configs`, `POST /rule-configs/{id}/what-if`, `POST /rule-configs/{id}/backtest`, `POST /rule-configs/{id}/activate` | A (read), D (draft), R (activate, ≠ author) | Configurable scoring |
| Review | `POST /records/{id}/decisions`, `POST /flags/{id}/confirmation`, `POST /records/{id}/approval` | R | Human verification, maker-checker |
| Campaigns | `GET /campaigns`, `GET /campaigns/{id}`, `GET /campaigns/{id}/graph`, `POST /campaigns/{id}/split`, `POST /campaigns/merge` | A, R | Campaign list and graph |
| Notices | `POST /notices`, `GET /notices/{id}`, `POST /notices/{id}/approval`, `GET /notices/{id}/docx`, `GET /notices/{id}/pdf` | R | Draft notices |
| Evidence | `POST /bundles`, `GET /bundles/{id}`, `POST /bundles/{id}/verify`, `GET /bundles/{id}/s63-draft` | A, R, U | Evidence bundles |
| Monitoring | `GET /monitor/targets`, `PATCH /monitor/targets/{id}`, `GET /alerts`, `POST /alerts/{id}/acknowledge` | A, R | Watch list and alerts |
| Export | `GET /exports/records.csv`, `GET /exports/records.xlsx`, `GET /exports/alerts.xlsx` | A, R, U | 24-field record and alerts |
| Config | `GET/POST /config/website-types`, `/config/fraud-types`, `/config/gateways`, `/config/allow-list`, `/config/notice-templates`, `/config/legal-mapping`, `/config/action-rules` | D (draft), R (activate) | Data-driven configuration |
| Audit | `GET /audit`, `POST /audit/verify` | U, D | Read and verify the audit chain |

## 6. What leaves the machine ("completely local", master prompt §8)

Global switch `NETWORK_MODE = offline | lab | online`. In `offline` and `lab`, nothing below goes to the internet.

| Function | What is sent | To whom | When offline | Switch | Default |
|---|---|---|---|---|---|
| Website capture | HTTP GET for the suspect URL, browser headers of the chosen persona, from the machine's public IP | The suspect site and the sites it loads | Not attempted; recorded as `not_attempted_offline` (not one of the PS failure types, and never "success") | `CAPTURE_ONLINE` | off |
| DNS lookups | The domain name | The configured resolver | Unknown | `DNS_ONLINE` | off |
| RDAP | The domain name / IP | The registry or RIR named in the IANA bootstrap file (cached locally) | Unknown | `RDAP_ONLINE` | off |
| WHOIS | The domain name | The registry WHOIS server (port 43) | Unknown | `WHOIS_ONLINE` | off |
| TLS handshake | A TLS ClientHello with the domain name (SNI) | The suspect server | Unknown | part of capture | off |
| Certificate Transparency | The domain name | crt.sh | Unknown | `CT_ONLINE` | off |
| Feed refresh | A download request (nothing about our targets) | OpenPhish / abuse.ch (with key) | Last mirror used; marked stale → Unknown after its TTL | per source | off until terms confirmed |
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
| dnspython 2.9.x | DNS A/AAAA/NS/MX/TXT/CNAME/SOA | Library | ISC | No | Lab resolver only | Docker |
| whoisit 4.1.0 | RDAP via IANA bootstrap | Library | BSD-3-Clause (GitHub) | No | Lab RDAP only | Docker |
| asyncwhois 1.1.x | WHOIS fallback | Library | MIT | No | Lab WHOIS only | Docker |
| ipwhois 1.3.0 | IP RDAP (network owner, abuse contact) | Library | BSD | No | No | Docker |
| MaxMind GeoLite (geoip2 5.4.0 reader) | Offline IP → ASN / org / country | Library + database file | Reader Apache-2.0; database under GeoLite EULA (updated 12 Feb 2026) with CC BY-SA 4.0 attribution; free account needed. Government use not addressed in what we found → ask MaxMind or treat as optional | Licence key for download | Yes (file) | Docker |
| Python `ssl` | TLS certificate details | Standard library | PSF | No | Lab CA only | Docker (capture) |
| Playwright 1.66 + Chromium | Controlled website visits, screenshots, DOM, HAR | Library + browser program | Apache-2.0 (Playwright); Chromium BSD-style | No | Lab only | Docker (capture) |
| zxing-cpp 3.2.x | QR decoding (UPI QR) | Library | Apache-2.0 | No | Yes | Docker |
| Tesseract + pytesseract 0.3.13 | OCR of payment details in images (eng, tam, hin) | Program + wrapper | Apache-2.0 | No | Yes | Docker (worker) |
| imagehash 4.3.x + Pillow | Screenshot perceptual hash | Library | BSD-2 / MIT-CMU | No | Yes | Docker |
| py-tlsh 5.0.0 | HTML fuzzy hash | Library | Apache-2.0 or BSD | No | Yes | Docker |
| warcio 1.8.2 + wacz 0.6.0 | WARC/WACZ evidence archives | Libraries | Apache-2.0 | No | Yes | Docker |
| docxtpl 0.20.x + python-docx | DOCX notice | Libraries | LGPL-2.1 (unmodified use) / MIT | No | Yes | Docker |
| LibreOffice (headless) | DOCX → PDF | Program | MPL-2.0 | No | Yes | Docker (worker) |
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
