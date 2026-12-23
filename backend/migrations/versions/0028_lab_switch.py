"""Lab / Offline / Online switch in the app, and lab data hidden outside Lab mode (DECISIONS C64, owner 22 Dec 2026).

- app.network_switch also accepts 'lab'.
- app.batch.is_lab marks a file as lab data. Only app.mark_lab_batches() sets it (see app/labdata.py); an upload is never
  marked by itself.
- app.lab_revision and app.lab_indicator list what comes ONLY from lab files. Triggers take a complaint or an identifier off
  the lists as soon as an ordinary file contains it too, so ordinary data is never hidden because the lab had it first.
- Row-level security hides those rows from a connection that has set thadam.hide_lab = 'on'. The api sets it for every
  request outside Lab mode; workers normally do not. A connection that has not set it sees everything, as before.

This is a display rule, not an access control: whoever may press the switch can show the data. Nothing is deleted.

Revision ID: 0028
Revises: 0027
"""

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

SHOWN = "(SELECT current_setting('thadam.hide_lab', true)) IS DISTINCT FROM 'on'"
NOT_LAB_INDICATOR = "{} NOT IN (SELECT indicator_id FROM app.lab_indicator)"
RULES = {
    "batch": "NOT is_lab",
    "complaint": "id NOT IN (SELECT complaint_id FROM app.lab_revision)",
    "record": "complaint_id NOT IN (SELECT complaint_id FROM app.lab_revision)",
    "sighting": "complaint_revision_id NOT IN (SELECT revision_id FROM app.lab_revision)",
    "indicator": NOT_LAB_INDICATOR.format("id"),
    "lookalike_match": NOT_LAB_INDICATOR.format("indicator_id") + " AND (matched_indicator_id IS NULL OR "
                       + NOT_LAB_INDICATOR.format("matched_indicator_id") + ")",
    "edge": NOT_LAB_INDICATOR.format("src_id") + " AND " + NOT_LAB_INDICATOR.format("dst_id"),
    "monitor_target": NOT_LAB_INDICATOR.format("domain_id"),
    "change_event": "EXISTS (SELECT 1 FROM app.monitor_target t WHERE t.id = target_id)",
    "alert": "EXISTS (SELECT 1 FROM app.change_event e WHERE e.id = change_event_id)",
    "campaign_member": NOT_LAB_INDICATOR.format("indicator_id"),
    "campaign": "NOT app.campaign_is_lab(id)",
    "reemergence_lead": NOT_LAB_INDICATOR.format("website_id"),
    "evidence_bundle": "EXISTS (SELECT 1 FROM app.record r WHERE r.id = record_id)",
    "notice": "NOT app.notice_is_lab(id)",
}

UPGRADE = """
ALTER TABLE app.network_switch DROP CONSTRAINT network_switch_mode_check;
ALTER TABLE app.network_switch ADD CONSTRAINT network_switch_mode_check CHECK (mode IN ('online', 'offline', 'lab'));
COMMENT ON TABLE app.network_switch IS
  'Lab / Offline / Online switch, newest row counts. No row: NETWORK_MODE from .env is the starting mode.';

ALTER TABLE app.batch ADD COLUMN is_lab boolean NOT NULL DEFAULT false;
COMMENT ON COLUMN app.batch.is_lab IS 'Lab practice file: shown only in Lab mode. Set only by app.mark_lab_batches().';

CREATE TABLE app.lab_revision (
    revision_id  bigint PRIMARY KEY REFERENCES app.complaint_revision (id),
    complaint_id bigint NOT NULL REFERENCES app.complaint (id)
);
CREATE INDEX lab_revision_complaint ON app.lab_revision (complaint_id);
COMMENT ON TABLE app.lab_revision IS 'Complaints found only in lab files. Derived; rebuilt by app.mark_lab_batches().';
CREATE TABLE app.lab_indicator (indicator_id bigint PRIMARY KEY REFERENCES app.indicator (id));
COMMENT ON TABLE app.lab_indicator IS 'Identifiers seen only in lab complaints. Derived; rebuilt by app.mark_lab_batches().';
GRANT SELECT ON app.lab_revision, app.lab_indicator TO thadam_app, thadam_readonly;

CREATE FUNCTION app.mark_lab_batches(ids bigint[], lab boolean) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog AS $$
DECLARE n integer;
BEGIN
    IF lab AND EXISTS (SELECT 1 FROM app.batch b WHERE b.id = ANY (ids) AND NOT b.is_synthetic
                       AND b.file_name !~ '^SYNTHETIC') THEN
        RAISE EXCEPTION 'only a file with SYNTHETIC data can be marked as lab data';
    END IF;
    UPDATE app.batch SET is_lab = lab WHERE id = ANY (ids) AND is_lab <> lab;
    GET DIAGNOSTICS n = ROW_COUNT;
    DELETE FROM app.lab_indicator;
    DELETE FROM app.lab_revision;
    INSERT INTO app.lab_revision (revision_id, complaint_id)
    SELECT cr.id, cr.complaint_id FROM app.complaint_revision cr WHERE cr.complaint_id IN (
        SELECT c.complaint_id FROM app.batch_row br JOIN app.batch b ON b.id = br.batch_id
          JOIN app.complaint_revision c ON c.id = br.complaint_revision_id
         GROUP BY c.complaint_id HAVING bool_and(b.is_lab));
    INSERT INTO app.lab_indicator (indicator_id)
    SELECT s.indicator_id FROM app.sighting s LEFT JOIN app.lab_revision l ON l.revision_id = s.complaint_revision_id
     GROUP BY s.indicator_id HAVING bool_and(l.revision_id IS NOT NULL);
    RETURN n;
END $$;
REVOKE ALL ON FUNCTION app.mark_lab_batches(bigint[], boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.mark_lab_batches(bigint[], boolean) TO thadam_app;

-- An ordinary file contains this complaint: the complaint and what was found in it are ordinary data from now on.
CREATE FUNCTION app.batch_row_unlab() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE cid bigint;
BEGIN
    SELECT l.complaint_id INTO cid FROM app.lab_revision l WHERE l.revision_id = NEW.complaint_revision_id;
    IF cid IS NULL THEN  -- a new revision of a complaint the lab had
        SELECT l.complaint_id INTO cid FROM app.complaint_revision cr JOIN app.lab_revision l
            ON l.complaint_id = cr.complaint_id WHERE cr.id = NEW.complaint_revision_id LIMIT 1;
    END IF;
    IF cid IS NULL OR (SELECT is_lab FROM app.batch WHERE id = NEW.batch_id) THEN RETURN NULL; END IF;
    DELETE FROM app.lab_indicator i USING app.sighting s, app.complaint_revision cr
     WHERE i.indicator_id = s.indicator_id AND s.complaint_revision_id = cr.id AND cr.complaint_id = cid;
    DELETE FROM app.lab_revision WHERE complaint_id = cid;
    RETURN NULL;
END $$;
CREATE TRIGGER batch_row_unlab_insert AFTER INSERT ON app.batch_row FOR EACH ROW
    WHEN (NEW.complaint_revision_id IS NOT NULL) EXECUTE FUNCTION app.batch_row_unlab();
CREATE TRIGGER batch_row_unlab_update AFTER UPDATE OF complaint_revision_id ON app.batch_row FOR EACH ROW
    WHEN (NEW.complaint_revision_id IS NOT NULL AND NEW.complaint_revision_id IS DISTINCT FROM OLD.complaint_revision_id)
    EXECUTE FUNCTION app.batch_row_unlab();

-- A new sighting: in an ordinary complaint the identifier is ordinary; the first one in a lab complaint is lab data.
CREATE FUNCTION app.sighting_lab() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.lab_revision WHERE revision_id = NEW.complaint_revision_id) THEN
        DELETE FROM app.lab_indicator WHERE indicator_id = NEW.indicator_id;
    ELSIF NOT EXISTS (SELECT 1 FROM app.sighting WHERE indicator_id = NEW.indicator_id AND id <> NEW.id) THEN
        INSERT INTO app.lab_indicator VALUES (NEW.indicator_id) ON CONFLICT DO NOTHING;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER sighting_lab AFTER INSERT ON app.sighting FOR EACH ROW EXECUTE FUNCTION app.sighting_lab();

-- Lab data when it has members (or records) and all of them are lab data.
CREATE FUNCTION app.campaign_is_lab(cid bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog AS $$
    SELECT coalesce(bool_and(l.indicator_id IS NOT NULL), false) FROM app.campaign_member m
      LEFT JOIN app.lab_indicator l USING (indicator_id) WHERE m.campaign_id = cid
$$;
CREATE FUNCTION app.notice_is_lab(nid bigint) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog AS $$
    SELECT coalesce(bool_and(EXISTS (SELECT 1 FROM app.lab_revision l WHERE l.complaint_id = r.complaint_id)), false)
      FROM app.notice_item n JOIN app.record r ON r.id = n.record_id WHERE n.notice_id = nid
$$;
""" + "".join(f"""
ALTER TABLE app.{t} ENABLE ROW LEVEL SECURITY;
CREATE POLICY {t}_all ON app.{t} USING (true) WITH CHECK (true);
CREATE POLICY {t}_lab ON app.{t} AS RESTRICTIVE FOR SELECT USING ({SHOWN} OR ({rule}));
""" for t, rule in RULES.items())

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.network_switch WHERE mode = 'lab') OR EXISTS (SELECT 1 FROM app.batch WHERE is_lab) THEN
        RAISE EXCEPTION 'refusing to downgrade: Lab mode was used or files are marked as lab data';
    END IF;
END $$;
""" + "".join(f"""
DROP POLICY {t}_lab ON app.{t};
DROP POLICY {t}_all ON app.{t};
ALTER TABLE app.{t} DISABLE ROW LEVEL SECURITY;
""" for t in reversed(RULES)) + """
DROP FUNCTION app.notice_is_lab(bigint);
DROP FUNCTION app.campaign_is_lab(bigint);
DROP TRIGGER sighting_lab ON app.sighting;
DROP FUNCTION app.sighting_lab();
DROP TRIGGER batch_row_unlab_update ON app.batch_row;
DROP TRIGGER batch_row_unlab_insert ON app.batch_row;
DROP FUNCTION app.batch_row_unlab();
DROP FUNCTION app.mark_lab_batches(bigint[], boolean);
DROP TABLE app.lab_indicator;
DROP TABLE app.lab_revision;
ALTER TABLE app.batch DROP COLUMN is_lab;
ALTER TABLE app.network_switch DROP CONSTRAINT network_switch_mode_check;
ALTER TABLE app.network_switch ADD CONSTRAINT network_switch_mode_check CHECK (mode IN ('online', 'offline'));
COMMENT ON TABLE app.network_switch IS 'Online / Offline switch, newest row counts. It only pauses what NETWORK_MODE=online allows.';
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
