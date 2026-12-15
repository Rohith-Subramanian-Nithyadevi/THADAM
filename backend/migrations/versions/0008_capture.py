"""Website capture (F09, ARCHITECTURE steps S4-S5b, DECISIONS C9, C10, C16, C24).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-13

Plain words (docs/DATABASE_DESIGN.md §4.4):
- app.capture_outcome: success, the 10 PS (d) failure types, and 4 honest system outcomes (blocked by the safety
  guard, skipped because allow-listed, not attempted because offline, other error). Never "success" by default.
- cfg.persona: how the browser presents itself (device profile, India locale and time zone). Two seeded.
- cfg.capture_pattern: page patterns that name a failure type. PLACEHOLDER: the platform patterns (private profile,
  suspended account) are seeded only for the SYNTHETIC lab's social-profile pages; real platforms are not verified
  (DECISIONS C16).
- app.capture_job: one requested visit of one website indicator. It is the work queue too (queued -> leased while out
  at the capture service -> done). Change from the design: it points at the indicator (URL or domain) and keeps the
  exact address visited (target_url), because a bare domain has no app.url row; `token` is the random job name the
  capture service and the proxy log use.
- app.capture, app.capture_hop, app.capture_artifact, app.blocked_request: the result of one visit, its redirect steps
  with the address each was served from, its files, and every request that was stopped (browser read-only policy or
  proxy refusal). Insert-only: the app cannot change or remove them, and a trigger stops the owner too.
- Geo-blocking can only ever be "suspected" (CHECK), because we visit from one place only.
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TYPE app.capture_outcome AS ENUM (
    'success',
    'page_unavailable', 'login_required', 'private_profile', 'account_suspended', 'access_denied',
    'captcha_bot_protection', 'geo_blocked', 'timeout', 'domain_expired', 'dns_resolution_failure',
    'blocked_by_safety_guard', 'skipped_allow_listed', 'not_attempted_offline', 'error_other');
COMMENT ON TYPE app.capture_outcome IS
  'Success, the 10 PS (d) failure types in PS order, then 4 system outcomes. geo_blocked is always suspected.';

CREATE TYPE app.artifact_kind AS ENUM (
    'screenshot', 'dom_html', 'visible_text', 'har', 'warc', 'wacz', 'qr_image', 'favicon', 'image_crop',
    'raw_rdap', 'raw_whois', 'score_input', 'docx', 'pdf', 'manifest');

CREATE TABLE cfg.persona (
    id        smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name      text NOT NULL UNIQUE CHECK (name ~ '^[a-z][a-z0-9_]{1,31}$'),
    device    text NOT NULL CHECK (length(device) BETWEEN 1 AND 60),
    locale    text NOT NULL CHECK (locale ~ '^[a-z]{2}-[A-Z]{2}$'),
    timezone  text NOT NULL CHECK (length(timezone) BETWEEN 3 AND 60),
    is_default boolean NOT NULL DEFAULT false,
    active    boolean NOT NULL DEFAULT true
);
CREATE UNIQUE INDEX persona_one_default ON cfg.persona (is_default) WHERE is_default;
COMMENT ON TABLE cfg.persona IS 'How the capture browser presents itself. device = a Playwright device profile name.';
INSERT INTO cfg.persona (name, device, locale, timezone, is_default) VALUES
    ('desktop_in', 'Desktop Chrome', 'en-IN', 'Asia/Kolkata', true),
    ('android_in', 'Pixel 7', 'en-IN', 'Asia/Kolkata', false);

CREATE TABLE cfg.capture_pattern (
    id            smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    outcome       app.capture_outcome NOT NULL,
    field         text NOT NULL CHECK (field IN ('title', 'text')),
    pattern       text NOT NULL CHECK (length(pattern) BETWEEN 3 AND 300),
    host_suffixes text[],
    is_placeholder boolean NOT NULL DEFAULT true,
    active        boolean NOT NULL DEFAULT true,
    note          text,
    UNIQUE (outcome, field, pattern)
);
COMMENT ON TABLE cfg.capture_pattern IS
  'PLACEHOLDER - NOT THE OFFICIAL SCHEMA. Case-insensitive patterns naming a failure type; host_suffixes limits a '
  'pattern to listed sites (platform patterns). Real platforms are not verified (DECISIONS C16).';
INSERT INTO cfg.capture_pattern (outcome, field, pattern, host_suffixes, note) VALUES
    ('captcha_bot_protection', 'title', '^\s*just a moment', NULL, 'challenge page title'),
    ('captcha_bot_protection', 'text', 'verify (that )?you are (a )?human', NULL, NULL),
    ('captcha_bot_protection', 'text', 'i am not a robot', NULL, NULL),
    ('captcha_bot_protection', 'text', 'checking (if the site connection is secure|your browser)', NULL, NULL),
    ('captcha_bot_protection', 'text', '\bcaptcha\b', NULL, NULL),
    ('geo_blocked', 'text', '(not|isn''t) available in your (region|country|location)', NULL, 'always suspected'),
    ('domain_expired', 'text', 'domain (name )?has expired', NULL, 'suspected until RDAP confirms (F10)'),
    ('domain_expired', 'text', 'this domain is parked|parked (free )?(by|courtesy of)', NULL, 'suspected'),
    ('private_profile', 'text', '(this|the) (account|profile) is private', '{social-private.test}',
     'SYNTHETIC lab platform only'),
    ('account_suspended', 'text', '(this )?account (has been|is) suspended', '{social-suspended.test}',
     'SYNTHETIC lab platform only');

CREATE TABLE app.capture_job (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_id    bigint NOT NULL REFERENCES app.indicator (id),
    target_url      text NOT NULL CHECK (length(target_url) BETWEEN 8 AND 4000),
    persona_id      smallint NOT NULL REFERENCES cfg.persona (id),
    reason          text NOT NULL CHECK (reason IN ('first_seen', 'monitoring', 'analyst_request')),
    requested_by    uuid REFERENCES app.app_user (id),
    idempotency_key text NOT NULL UNIQUE,
    token           text NOT NULL UNIQUE CHECK (token ~ '^[A-Za-z0-9_-]{16,64}$'),
    state           app.work_state NOT NULL DEFAULT 'queued',
    attempts        smallint NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now(),
    sent_at         timestamptz,
    completed_at    timestamptz,
    last_error      text CHECK (length(last_error) <= 300)
);
COMMENT ON TABLE app.capture_job IS 'One requested website visit; also the queue (leased = out at the capture service).';
CREATE INDEX capture_job_open ON app.capture_job (state, sent_at) WHERE state IN ('queued', 'leased');
CREATE INDEX capture_job_indicator ON app.capture_job (indicator_id);

CREATE TABLE app.capture (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id              bigint NOT NULL UNIQUE REFERENCES app.capture_job (id),
    input_url           text NOT NULL,
    final_url           text,
    outcome             app.capture_outcome NOT NULL,
    outcome_confidence  text NOT NULL CHECK (outcome_confidence IN ('confirmed', 'suspected')),
    outcome_detail      text CHECK (length(outcome_detail) <= 1000),
    http_status         smallint,
    scheme              text,
    started_at          timestamptz NOT NULL,
    finished_at         timestamptz NOT NULL,
    page_title          text CHECK (length(page_title) <= 500),
    egress_ip           inet,
    screenshot_sha256   bytea REFERENCES app.artifact_blob (sha256),
    elements            jsonb,
    third_party_domains text[],
    tls                 jsonb,
    tool_versions       jsonb NOT NULL,
    persona_id          smallint NOT NULL REFERENCES cfg.persona (id),
    collected_at        timestamptz NOT NULL DEFAULT now(),
    CHECK (outcome <> 'geo_blocked' OR outcome_confidence = 'suspected')
);
COMMENT ON TABLE app.capture IS 'The result of one visit: success or one PS (d) failure type. Insert-only.';
COMMENT ON COLUMN app.capture.screenshot_sha256 IS
  'PS (d) SHA-256 of the screenshot: computed by the capture service, re-computed by the worker before storing.';

CREATE TABLE app.capture_hop (
    capture_id bigint NOT NULL REFERENCES app.capture (id),
    hop_no     smallint NOT NULL CHECK (hop_no >= 0),
    url        text NOT NULL,
    status     smallint,
    location   text,
    ip         inet,
    PRIMARY KEY (capture_id, hop_no)
);
COMMENT ON TABLE app.capture_hop IS 'Redirect steps of one visit, with the address each was served from (proxy log).';

CREATE TABLE app.capture_artifact (
    capture_id bigint NOT NULL REFERENCES app.capture (id),
    kind       app.artifact_kind NOT NULL,
    sha256     bytea NOT NULL REFERENCES app.artifact_blob (sha256),
    PRIMARY KEY (capture_id, kind, sha256)
);

CREATE TABLE app.blocked_request (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    capture_id bigint NOT NULL REFERENCES app.capture (id),
    method     text NOT NULL CHECK (length(method) BETWEEN 1 AND 16),
    url        text NOT NULL CHECK (length(url) <= 4000),
    reason     text NOT NULL CHECK (length(reason) <= 300),
    at         timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.blocked_request IS
  'A request the browser read-only policy or the egress-proxy stopped. A blocked POST is itself a signal.';
CREATE INDEX blocked_request_capture ON app.blocked_request (capture_id);

CREATE TRIGGER capture_no_update_delete BEFORE UPDATE OR DELETE ON app.capture
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER capture_no_truncate BEFORE TRUNCATE ON app.capture
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER capture_hop_no_update_delete BEFORE UPDATE OR DELETE ON app.capture_hop
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER capture_artifact_no_update_delete BEFORE UPDATE OR DELETE ON app.capture_artifact
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER blocked_request_no_update_delete BEFORE UPDATE OR DELETE ON app.blocked_request
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();

GRANT SELECT ON cfg.persona, cfg.capture_pattern TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT, UPDATE ON app.capture_job TO thadam_app;
GRANT SELECT, INSERT ON app.capture, app.capture_hop, app.capture_artifact, app.blocked_request TO thadam_app;
GRANT SELECT ON app.capture_job, app.capture, app.capture_hop, app.capture_artifact, app.blocked_request
    TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.capture) OR EXISTS (SELECT 1 FROM app.capture_job) THEN
        RAISE EXCEPTION 'refusing to downgrade: captures exist';
    END IF;
END $$;
DROP TABLE app.blocked_request;
DROP TABLE app.capture_artifact;
DROP TABLE app.capture_hop;
DROP TABLE app.capture;
DROP TABLE app.capture_job;
DROP TABLE cfg.capture_pattern;
DROP TABLE cfg.persona;
DROP TYPE app.artifact_kind;
DROP TYPE app.capture_outcome;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
