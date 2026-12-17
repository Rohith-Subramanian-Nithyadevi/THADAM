"""F23 (DECISIONS C41): periodic monitoring of watched websites, the 11 PS (p) change types, alerts.

- cfg.change_type: the 11 PS (p) change types in PS order, with an alert level. The levels are PLACEHOLDER (the PS gives
  none); the Wing should set them.
- app.monitor_target: one watched website (a domain). Watching it adds the PS (c) status "Under Monitoring".
- app.monitor_run: one check of a watched website: the visit and the lookup it asked for, and the state it read.
- app.change_event: one change between two runs (insert-only); app.alert: the alert it raised, and who acknowledged it.
- The F16 guard on status facts now also lets a "monitoring" fact be ended, once.
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

TYPES = (
    ("ip_change", "IP change", "IP முகவரி மாற்றம்", "medium"),
    ("dns_change", "DNS change", "DNS மாற்றம்", "low"),
    ("hosting_change", "Hosting change", "வலை வழங்குநர் மாற்றம்", "medium"),
    ("registrar_change", "Registrar change", "பதிவாளர் மாற்றம்", "medium"),
    ("ssl_certificate_change", "SSL certificate change", "SSL சான்றிதழ் மாற்றம்", "medium"),
    ("website_content_change", "Website content change", "இணையதள உள்ளடக்க மாற்றம்", "low"),
    ("payment_gateway_change", "Payment gateway change", "பணம் செலுத்தும் நுழைவாயில் மாற்றம்", "high"),
    ("payment_identifier_change", "Payment identifier change", "பணம் பெறும் அடையாள மாற்றம்", "high"),
    ("new_related_domain", "New related domain", "புதிய தொடர்புடைய டொமைன்", "medium"),
    ("blacklist_status_change", "Blacklist status change", "தடைப்பட்டியல் நிலை மாற்றம்", "high"),
    ("availability_status_change", "Availability status change", "இணையதளக் கிடைப்பு நிலை மாற்றம்", "medium"),
)

UPGRADE = """
CREATE TABLE cfg.change_type (
    code           text PRIMARY KEY,
    sort           smallint NOT NULL UNIQUE,
    name_en        text NOT NULL,
    name_ta        text NOT NULL,
    severity       text NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    is_placeholder boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE cfg.change_type IS 'PS (p) change types, verbatim. severity: PLACEHOLDER - NOT THE OFFICIAL SCHEMA.';
INSERT INTO cfg.change_type (code, sort, name_en, name_ta, severity) VALUES
""" + ",\n".join(f"    ('{c}', {i}, '{en}', '{ta}', '{s}')" for i, (c, en, ta, s) in enumerate(TYPES, 1)) + """;

CREATE TABLE app.monitor_target (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    domain_id   bigint NOT NULL UNIQUE REFERENCES app.domain (indicator_id),
    tier        text NOT NULL CHECK (tier IN ('hourly', 'daily', 'weekly')),
    next_due_at timestamptz NOT NULL,
    active      boolean NOT NULL DEFAULT true,
    created_by  uuid NOT NULL REFERENCES app.app_user (id),
    created_at  timestamptz NOT NULL DEFAULT now(),
    changed_by  uuid REFERENCES app.app_user (id),
    changed_at  timestamptz
);
CREATE INDEX monitor_target_due ON app.monitor_target (next_due_at) WHERE active;

CREATE TABLE app.monitor_run (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_id      bigint NOT NULL REFERENCES app.monitor_target (id),
    reason         text NOT NULL CHECK (reason IN ('first', 'scheduled', 'analyst_request')),
    requested_by   uuid REFERENCES app.app_user (id),
    started_at     timestamptz NOT NULL DEFAULT now(),
    capture_job_id bigint REFERENCES app.capture_job (id),
    enrich_job_id  bigint REFERENCES app.enrich_job (id),
    status         text NOT NULL DEFAULT 'collecting' CHECK (status IN ('collecting', 'done', 'incomplete')),
    finished_at    timestamptz,
    state          jsonb,
    CHECK ((status = 'collecting') = (finished_at IS NULL))
);
CREATE UNIQUE INDEX monitor_run_one_open ON app.monitor_run (target_id) WHERE status = 'collecting';
CREATE INDEX monitor_run_target ON app.monitor_run (target_id, id DESC);
COMMENT ON COLUMN app.monitor_run.state IS 'What the run read for each change type; a type missing from it was Unknown.';

CREATE TABLE app.change_event (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    target_id   bigint NOT NULL REFERENCES app.monitor_target (id),
    run_id      bigint NOT NULL REFERENCES app.monitor_run (id),
    prev_run_id bigint NOT NULL REFERENCES app.monitor_run (id),
    change_type text NOT NULL REFERENCES cfg.change_type (code),
    before      jsonb NOT NULL,
    after       jsonb NOT NULL,
    detected_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, change_type)
);

CREATE TABLE app.alert (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    change_event_id bigint NOT NULL UNIQUE REFERENCES app.change_event (id),
    severity        text NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
    state           text NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'acknowledged')),
    acknowledged_by uuid REFERENCES app.app_user (id),
    acknowledged_at timestamptz,
    note            text CHECK (length(note) BETWEEN 1 AND 1000),
    CHECK ((state = 'acknowledged') = (acknowledged_by IS NOT NULL AND acknowledged_at IS NOT NULL))
);
CREATE INDEX alert_open ON app.alert (id DESC) WHERE state = 'open';

-- An alert is acknowledged once; nothing else about it ever changes.
CREATE FUNCTION app.alert_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.state = 'open' AND NEW.state = 'acknowledged'
       AND (NEW.id, NEW.change_event_id, NEW.severity) = (OLD.id, OLD.change_event_id, OLD.severity) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'alerts cannot be changed (only acknowledged, once)';
END $$;
CREATE TRIGGER alert_guard BEFORE UPDATE OR DELETE ON app.alert FOR EACH ROW EXECUTE FUNCTION app.alert_guard();

CREATE OR REPLACE FUNCTION app.status_fact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.valid_to IS NULL AND NEW.valid_to IS NOT NULL
       AND (OLD.source LIKE 'intel:%' OR OLD.source = 'monitoring')
       AND (NEW.id, NEW.indicator_id, NEW.status, NEW.source, NEW.reason, NEW.valid_from)
           = (OLD.id, OLD.indicator_id, OLD.status, OLD.source, OLD.reason, OLD.valid_from)
       AND NEW.created_by IS NOT DISTINCT FROM OLD.created_by THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'status facts cannot be changed (only a list entry or a monitoring claim can be ended, once)';
END $$;

""" + "".join(f"""
CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON app.{t}
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
""" for t in ("change_event",)) + """
CREATE TRIGGER alert_no_truncate BEFORE TRUNCATE ON app.alert FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT ON cfg.change_type TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON app.monitor_target, app.monitor_run, app.change_event, app.alert TO thadam_app;
GRANT UPDATE (tier, next_due_at, active, changed_by, changed_at) ON app.monitor_target TO thadam_app;
GRANT UPDATE (status, finished_at, state) ON app.monitor_run TO thadam_app;
GRANT UPDATE (state, acknowledged_by, acknowledged_at, note) ON app.alert TO thadam_app;
GRANT SELECT ON app.monitor_target, app.monitor_run, app.change_event, app.alert TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.monitor_target) THEN
        RAISE EXCEPTION 'refusing to downgrade: monitoring has been used';
    END IF;
END $$;
DROP TABLE app.alert;
DROP FUNCTION app.alert_guard();
DROP TABLE app.change_event;
DROP TABLE app.monitor_run;
DROP TABLE app.monitor_target;
DROP TABLE cfg.change_type;
CREATE OR REPLACE FUNCTION app.status_fact_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.valid_to IS NULL AND NEW.valid_to IS NOT NULL AND OLD.source LIKE 'intel:%'
       AND (NEW.id, NEW.indicator_id, NEW.status, NEW.source, NEW.reason, NEW.valid_from)
           = (OLD.id, OLD.indicator_id, OLD.status, OLD.source, OLD.reason, OLD.valid_from)
       AND NEW.created_by IS NOT DISTINCT FROM OLD.created_by THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'status facts cannot be changed (only a list entry can be ended, once)';
END $$;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
