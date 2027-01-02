# THADAM — Low-RAM & Seamless Optimization Report

**Target:** Run THADAM reliably on **6–8 GB RAM** laptops (CPU-only, no NVIDIA GPU) with **zero feature loss**, **zero extra user clicks**, and **100% compliance** with all security boundaries and Problem Statement requirements (PS §B(a)–(p), §C, §D).

---

## 1. Current Status & Root Cause Analysis

### 1.1 Measured Host Baseline (via `scripts/check-machine.ps1`)
- **CPU / GPU:** Intel i5-13420H (8 cores, 12 threads), Intel UHD Graphics (**no NVIDIA GPU**). All LLM inference runs on **CPU in system RAM**.
- **RAM:** 15.7 GB total; without `.wslconfig`, WSL2 defaults to reserving up to **50% of host RAM (7.6 GB)** for Docker Desktop.
- **Current Container Topology (`docker-compose.yml`):** **10 always-on containers** (plus 2 optional `lab` containers) with **no `mem_limit`**, **2 separate Redis servers**, **5 separate Python/Celery containers**, **Playwright Chromium** (`shm_size: 512m`), **LibreOffice + Tesseract**, and **14 Celery Beat ticks** firing every 5–60 seconds even when idle.

### 1.2 Memory & CPU Breakdown Today

| Component | Current Configuration | Est. RAM | Idle CPU | Root Cause |
|---|---|---|---|---|
| **Host LLM (Ollama)** | `qwen3:4b` / `qwen2.5-coder:7b` on CPU | **3.5 – 5.5 GB** | High during inference | Weights reside in system RAM; kept loaded 5 min after every call. |
| **WSL2 Linux VM** | No `%USERPROFILE%\.wslconfig` | **1.5 – 2.5 GB VM overhead** (up to 7.6 GB cap) | Low–Mod | Linux VM reserves memory aggressively on Windows. |
| **`worker`** | `celery -Q celery --concurrency=2` | **350 – 550 MB** | Periodic spikes | Prefork spawns 1 parent + 2 child Python processes. |
| **`llm-worker`** | `celery -Q llm --concurrency=1` | **200 – 350 MB** | Idle | Separate container + 2 Python processes just for `llm` queue. |
| **`doc-worker`** | `thadam-docs`, `--concurrency=1` | **180 – 500 MB** | Idle | Separate container with LibreOffice + Tesseract + Noto fonts. |
| **`beat`** | `celery beat` | **120 – 180 MB** | **Wakes every 5–10s** | Separate Python container running 14 polling ticks continuously. |
| **`api`** | `uvicorn app.main:app` | **180 – 260 MB** | Low | FastAPI + static frontend. |
| **`capture`** | Playwright Chromium, `shm_size: 512m` | **200 MB idle / 600+ MB active** | High per visit | Chromium container kept warm 24/7 even in offline mode. |
| **`redis` + `capture-bus`** | 2 separate `redis:8.2.13` containers | **60 – 120 MB** | Low | Duplicate Redis instances instead of 1 ACL-isolated Redis. |
| **`db`** | `postgres:16.16` (default config) | **150 – 300 MB** | Periodic queries | Default memory buffers + constant polling from 14 beat ticks. |
| **`egress-proxy`** | Python stdlib SSRF guard | **25 – 40 MB** | Idle | Lightweight; already minimal. |

---

## 2. Design Principles for Optimization

1. **Seamless On-Demand Execution:** Heavy engines (LLM weights, Chromium browser, LibreOffice/Tesseract) must **automatically load/run when triggered** by user actions or pipeline events and **automatically release memory** when idle—never requiring the officer to manually toggle services.
2. **Preserve Every Security & Trust Boundary (`docs/ARCHITECTURE.md §4`):**
   - `THADAM_APP_KEY` remains strictly on `api` (and tests).
   - `worker` / `llm` tasks still receive **only** `THADAM_TEXT_KEY`.
   - `capture` remains isolated on `capture_bus` and `capture_proxy` with **no DB access, no secrets, no direct internet**, reaching outside only via `egress-proxy`.
   - `doc-worker` remains `read_only: true`, `cap_drop: [ALL]`, no internet, no `THADAM_TEXT_KEY`.
   - `audit.event` hash-chain, SHA-256 content-addressed blobs, and maker-checker DB triggers remain untouched.
3. **Preserve 100% of PS §B(a)–(p), §C, §D Features:** Every single pipeline stage (S0–S12) works identically.

---

## 3. Technical Implementation Plan

### Phase 1 — Cap WSL2 & Container Memory Limits (Config Only)
**Target files:** `%USERPROFILE%\.wslconfig`, `docker-compose.yml`, `scripts/start.ps1`

1. **Add `.wslconfig` template / setup in `scripts/init-env.ps1` (optional prompt or documented step):**
   ```ini
   [wsl2]
   memory=2500MB
   swap=2GB
   processors=4
   ```
   Prevents `VmmemWSL` from claiming 50% of host RAM on 8–16 GB laptops.
2. **Set `mem_limit` and `memswap_limit` per service in `docker-compose.yml`:**
   - `db`: `mem_limit: 256m`
   - `redis`: `mem_limit: 80m`
   - `api`: `mem_limit: 256m`
   - `worker`: `mem_limit: 384m`
   - `doc-worker`: `mem_limit: 384m`
   - `capture`: `mem_limit: 512m`, `shm_size: 256m`
   - `egress-proxy`: `mem_limit: 48m`

---

### Phase 2 — Consolidate `worker` + `llm-worker` + `beat` (Eliminate 2 Containers & 4 Python Processes)
**Target files:** `docker-compose.yml`, `backend/app/worker.py`

1. **Why this is safe:**
   - `worker` and `llm-worker` already use the **exact same Docker image** (`thadam-backend:0.1.0`) and the **exact same secret** (`THADAM_TEXT_KEY` only — neither has `THADAM_APP_KEY`).
   - `beat` uses the same image and holds no secrets.
2. **How to merge cleanly:**
   - Remove the standalone `llm-worker` and `beat` services from `docker-compose.yml`.
   - Run `worker` with embedded Beat and thread/solo concurrency:
     ```yaml
     command: ["celery", "-A", "app.worker", "worker", "-Q", "celery,llm", "-B",
               "--schedule=/tmp/celerybeat-schedule", "--pool=threads", "--concurrency=2",
               "--max-tasks-per-child=50", "--loglevel=INFO", "--hostname=worker@%h"]
     ```
   - **Concurrency guard:** Preserve the owner rule that only 1 LLM call runs at a time by wrapping LLM tasks (`label_batch`, `classify_tick`, `investigate_tick`, `reading_tick`) with an in-process `threading.Lock()` (or Redis distributed lock / existing PG advisory lock), so `celery` tasks never wait on `llm` tasks while sharing a single Python process.
   - **Savings:** **~350–500 MB RAM** and 2 fewer containers.

---

### Phase 3 — Merge `capture-bus` into `redis` (Keep Exact ACL Isolation)
**Target files:** `docker-compose.yml`, `backend/app/config.py`, `scripts/init-env.ps1`

1. **Why this is safe:**
   - Currently `redis` and `capture-bus` run two separate `redis:8.2.13-bookworm` containers.
   - Redis ACLs enforce key-level and command-level isolation inside a single Redis instance.
2. **How to merge cleanly:**
   - Connect `redis` to both `internal` and `capture_bus` networks (or keep `capture_bus` network attached to `redis` and `capture`, while `redis` ACLs isolate users):
     - `default` user: `off` (or Celery uses `celery` user restricted to `~*` excluding `~capture:*`, or Celery uses DB `0` and capture ACL user uses `~capture:jobs` + `%W~capture:results:*` with `SELECT` disabled).
     - `capture` ACL user: `~capture:jobs %W~capture:results:* -@all +blpop +rpush +ping` (exact same ACL as today).
     - `worker` ACL user: `~capture:* +@all -@admin -@dangerous`.
   - Set `CAPTURE_BUS_HOST=redis` in `docker-compose.yml` (`backend/app/config.py` already reads `capture_bus_host`).
   - Add `--maxmemory 64mb --maxmemory-policy noeviction` to `redis`.
   - **Savings:** 1 fewer container (**~30–50 MB RAM**).

---

### Phase 4 — Replace Constant Polling with Event-Driven Triggers (Cut Idle CPU & DB Load)
**Target files:** `backend/app/worker.py`, `backend/app/intake.py`, `backend/app/capture.py`, `backend/app/enrich.py`, `backend/app/scoring.py`, `backend/app/classifyflow.py`, `backend/app/report.py`

1. **Current problem:** `beat_schedule` in `backend/app/worker.py` fires 14 tasks every 5–60s (`capture-tick` 5s, `enrich-tick` 10s, `payment-tick` 10s, `content-tick` 10s, `score-tick` 10s, `report-tick` 10s, `notice-tick` 15s, `intel-tick` 30s, `classify-tick` 30s, `investigate-tick` 30s, `monitor-tick` 30s, `campaign-tick` 60s, `reading-tick` 60s), causing constant DB queries and Python/Redis wakeups even when idle.
2. **Event-driven replacement (already partially used by `notice.py:313`):**
   - `ingest_batch` finishes → dispatches `extract_batch.delay(...)`.
   - `extract_batch` finishes → dispatches `correlate_batch.delay(...)` and `label_batch.delay(...)`.
   - `correlate_batch` finishes → dispatches `capture_tick`, `enrich_tick`, `score_tick`.
   - `capture_tick` collects a completed capture → dispatches `payment_tick`, `content_tick`, `score_tick`, `classify_tick`.
   - `enrich_tick` finishes a domain → dispatches `score_tick`.
   - `report.py` / `notice.py` → dispatch `report_render` / `notice_tick` immediately on user click (already done for notices).
3. **Relax `beat_schedule` fallback intervals:**
   - Keep `heartbeat` (30s–60s), `reap-leases` (120s), `monitor-tick` (120s), `intel-tick` (300s), and slow fallback recovery ticks (`capture-tick`, `enrich-tick`, `score-tick`, `payment-tick`, `content-tick`, `notice-tick`, `report-tick`) to **60s–120s** (used only as safety-net recovery if a worker restarted mid-job).
   - **Savings:** Eliminates ~85% of idle CPU wakeups and idle PostgreSQL transactions.

---

### Phase 5 — Seamless On-Demand LLM (Auto-Load + Auto-Unload)
**Target files:** `.env.example`, `backend/app/config.py`, `backend/app/worker.py`, `scripts/check-machine.ps1`

1. **Model sizing for CPU-only 8 GB laptops:**
   - Default to a lightweight **1.5B–2B Q4_K_M** model (e.g., `qwen2.5:1.5b` or `qwen3:1.7b`, **~1.1–1.5 GB RAM**) instead of 4B/7B (3.5–5.5 GB).
2. **Auto-unload when idle (`OLLAMA_KEEP_ALIVE`):**
   - Configure Ollama with `OLLAMA_KEEP_ALIVE=45s` (or pass `"keep_alive": "45s"` in API payloads / Ollama env).
   - **Behavior:** When an officer uploads complaints or requests an AI classification, Ollama loads the model automatically (no user click), processes the queue, and **automatically frees the 1.2 GB RAM 45 seconds after finishing**.
3. **Batching efficiency (`llm_slice_revisions`):**
   - Process queued complaints in a tight loop while the model is already hot in RAM, so it doesn't load/unload repeatedly.

---

### Phase 6 — Seamless On-Demand `capture` (Chromium) & `doc-worker` (LibreOffice)
**Target files:** `capture/capture_svc/main.py` (or worker supervisor), `docker-compose.yml`

1. **`capture` (Playwright Chromium):**
   - Ensure Playwright launches a fresh browser instance **only when a job arrives on `capture:jobs`** and closes the Chromium process (`browser.close()`) immediately after the job completes (not keeping Chromium resident in RAM between idle periods).
   - Keep the Python listener lightweight (~30–40 MB idle); Chromium (~300–500 MB) exists in RAM **only during active URL visits** and is freed immediately afterward.
   - Reduce `shm_size` from `512m` to `256m`.
2. **`doc-worker` (LibreOffice + Tesseract):**
   - Keep as a separate read-only, no-internet container (`thadam-docs`) for security isolation, running with `--pool=solo --concurrency=1 --max-tasks-per-child=10` and `mem_limit: 384m`.
   - LibreOffice and Tesseract already run as short-lived subprocesses per task and exit immediately.
3. **PostgreSQL Low-RAM Tuning (`docker-compose.yml` `db` command):**
   - Pass `-c shared_buffers=128MB -c work_mem=4MB -c maintenance_work_mem=32MB -c max_connections=30` to `postgres` so DB RAM stays under ~150–200 MB.

---

## 4. Projected Resource Footprint (After All Phases)

| State | Current RAM (App + AI) | Optimized RAM (App + AI) | Target Laptop Fit (6–8 GB) |
|---|---|---|---|
| **Idle (UI open, browsing Triage/Cases/Audit)** | ~6.0 – 9.0 GB | **~1.3 – 1.8 GB** (Ollama unloaded, Chromium closed, 6 compact containers) | **Fits easily** (leaves 4.5–6+ GB for Windows + Browser) |
| **Active Ingestion + AI Labelling** | ~7.5 – 10.5 GB | **~2.6 – 3.3 GB** (1.5B model loaded for 45s, then auto-unloaded) | **Fits comfortably** |
| **Active Capture / PDF Notice Generation** | ~7.0 – 9.5 GB | **~2.0 – 2.7 GB** (Chromium/LibreOffice runs per job, then exits) | **Fits comfortably** |

---

## 5. Verification Checklist (Post-Implementation)

1. Run full test suite (`.\scripts\test.ps1`) including:
   - `capture_svc.isolation_check` (20 network/SSRF/ACL isolation checks)
   - `test_notice.py` (DOCX/PDF generation & maker-checker triggers)
   - `test_intake.py`, `test_scoring.py`, `test_review.py`
2. Verify `GET /api/v1/health` reports all required components `ok` (including `worker`, `scheduler`, `database`, `job_queue`, `file_storage`).
3. Measure `docker stats --no-stream` at idle, during NCRP batch ingest, during live/lab capture, and during notice PDF generation to confirm total container RAM stays under **2.0–2.5 GB** and total system RAM stays well within **6–8 GB**.
