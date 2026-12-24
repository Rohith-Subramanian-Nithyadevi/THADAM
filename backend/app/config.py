"""All settings come from environment variables (filled from the .env file by docker compose).

Secrets are SecretStr so they never appear in logs or error messages.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 20


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", frozen=False)

    # offline: nothing goes to the internet; lab: only the local scam lab; online: switchable lookups allowed.
    # The starting mode only: once the switch in the app is used, the switch decides (C64).
    network_mode: Literal["offline", "lab", "online"] = "offline"
    network_mode_file: str = ""  # where the api writes the mode for the egress-proxy; empty = not written

    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_db: str = "thadam"
    thadam_app_db_user: str = "thadam_app"
    thadam_app_db_password: SecretStr = Field(min_length=MIN_SECRET_LENGTH)

    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: SecretStr = Field(min_length=MIN_SECRET_LENGTH)

    # Key that encrypts each account's TOTP secret (F02). Given only to the api (and tests);
    # worker and beat start without it. Auth code refuses to run if it is missing.
    thadam_app_key: Annotated[SecretStr, Field(min_length=MIN_SECRET_LENGTH)] | None = None
    # Key that encrypts and decrypts complaint text only (F06, owner decision 12 Dec). Given to the api and the
    # worker; it cannot make complainant fingerprints, sign sessions or read TOTP secrets. scripts/init-env.ps1
    # derives it from THADAM_APP_KEY, so text stored before F06 stays readable; the api checks the pair.
    thadam_text_key: SecretStr | None = None

    # Login and sessions (F02). Times in minutes unless named otherwise.
    session_idle_minutes: int = 30
    session_absolute_hours: int = 12
    login_pending_minutes: int = 5      # time allowed between a correct password and the TOTP code
    max_failed_logins: int = 5          # wrong passwords and wrong TOTP codes both count
    lockout_minutes: int = 15

    # Local language model runtime on the host (Ollama in development, llama-server for the demo).
    llm_base_url: str = "http://host.docker.internal:11434/v1"
    # F07 role labelling. Owner decision 12 Dec: every complaint goes to the model on its own queue, one at a
    # time. Qwen3 4B is the first of the two models compared (DECISIONS C22); the comparison picks the default.
    llm_model: str = "qwen3:4b"
    llm_timeout_seconds: float = 180.0   # one answer on this laptop's CPU [ESTIMATED 10-30 s; MEASURED in F07 report]
    llm_disable_thinking: bool = True    # Qwen3 "thinking" adds minutes and is not needed for labelling
    llm_max_tokens: int = 1024
    llm_slice_revisions: int = 10        # complaints per task run, so files take turns
    llm_lease_seconds: int = 1800        # renewed after every complaint

    blob_root: str = "/data/blobs"
    # Largest single stored file (F04). 256 MiB: room for a page archive (WACZ) with many resources
    # [ESTIMATED]; screenshots are a few MB. Bigger files are refused, not cut.
    blob_max_bytes: int = 256 * 1024 * 1024

    # Daily NCRP intake (F05). Owner decision 12 Dec: 50 MB and 200,000 rows per file.
    upload_max_bytes: int = 50 * 1024 * 1024
    upload_max_rows: int = 200_000
    upload_max_unpacked_bytes: int = 300 * 1024 * 1024  # an XLSX is a ZIP: refuse zip bombs [ESTIMATED limit]
    max_cell_chars: int = 20_000                        # one cell longer than this -> row quarantined
    # Real-data gate (CLAUDE.md): while false, only files whose acknowledgement numbers all start
    # "SYNTHETIC-" are accepted. Set true only after disk encryption, retention and role review are done.
    real_data_allowed: bool = False
    ingest_chunk_rows: int = 500
    extract_chunk_rows: int = 500  # F06: complaints per extraction transaction
    # F08 correlation. Look-alike thresholds are starting values (owner, 13 Dec), measured on a SYNTHETIC set.
    correlate_chunk: int = 500         # indicators per correlation transaction
    lookalike_max_edit: int = 2        # edits allowed on a name longer than lookalike_short_label
    lookalike_min_jw: float = 0.90     # Jaro-Winkler needed to count as a signal
    lookalike_short_label: int = 5     # names this short: one edit at most, and two signals needed
    # F09 website capture (DECISIONS C10, C24). Live (non-lab) visits stay off until the owner switches them on.
    capture_online: bool = False
    capture_outbox: str = "/outbox"               # files from the capture service, re-hashed before storing
    capture_bus_host: str = "capture-bus"
    capture_bus_port: int = 6379
    capture_bus_worker_password: SecretStr | None = None
    capture_max_in_flight: int = 2                # visits out at the capture service at once [ESTIMATED]
    capture_host_gap_seconds: int = 10            # at least this long between two visits to one site [ESTIMATED]
    capture_result_seconds: int = 120             # no result after this -> sent again, then "error_other"
    capture_max_attempts: int = 2
    # F10 domain intelligence (PS (e), DECISIONS C25). Each internet source has its own switch, all off by default.
    dns_online: bool = False
    rdap_online: bool = False          # also IP RDAP
    whois_online: bool = False
    lab_dns: str = "10.231.203.53"     # lab mode: the lab DNS (the worker is on the internal lab network)
    lab_rdap_base: str = "http://rdap.lab.test"
    lab_whois_host: str = "whois.lab.test"
    lookup_proxy_host: str = "egress-proxy"   # RDAP, WHOIS and IP RDAP go through the egress-proxy (SSRF guard)
    lookup_proxy_port: int = 3128
    lookup_timeout: float = 5.0        # seconds per lookup [ESTIMATED]
    enrich_batch_size: int = 10        # domains per tick
    enrich_max_attempts: int = 2
    enrich_reuse_ip_hours: int = 24    # an address looked up this recently is not looked up again
    # F11 scoring (DECISIONS C26). Rules, weights and thresholds live in cfg.rule_config, not here.
    score_batch_size: int = 20         # websites per tick
    # F12: officer evidence uploads (PNG, JPEG, PDF only)
    evidence_max_bytes: int = 20 * 1024 * 1024
    score_max_attempts: int = 2
    # F30b: how many complaint reports are laid out at the same time (one LibreOffice each). docker-compose.yml gives
    # the same number to doc-worker as --concurrency. Never more than 2: this is a laptop.
    report_processes: int = Field(default=1, ge=1, le=2)
    lease_seconds: int = 300
    requeue_after_seconds: int = 120
    # Built UI (frontend/dist copied in by the Dockerfile).
    static_dir: str = "/srv/static"
    heartbeat_prefix: str = "thadam:heartbeat:"

    # Health thresholds, in seconds.
    heartbeat_interval: int = 30
    heartbeat_stale_after: int = 90
    llm_report_stale_after: int = 120
    check_timeout: float = 2.0

    def redis_url(self) -> str:
        pw = self.redis_password.get_secret_value()
        return f"redis://:{pw}@{self.redis_host}:{self.redis_port}/0"

    def postgres_conninfo(self) -> dict:
        return {
            "host": self.postgres_host,
            "port": self.postgres_port,
            "dbname": self.postgres_db,
            "user": self.thadam_app_db_user,
            "password": self.thadam_app_db_password.get_secret_value(),
            "connect_timeout": max(1, int(self.check_timeout)),
            "application_name": "thadam-health",
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
