"""F19 (DECISIONS C37): website content analysis, and shipped rule set v3.

- app.content_scan: one passive content analysis of one website visit (saved files only). Insert-only. No row or failed =
  the content rules stay Unknown. `sketch` = hashes of the page's word pieces, to recognise copied pages (GIN index).
- Rule set v3 switches on C01 to C08, C10, C11, X01, I06, D04 and I05. Weights, levels and hard rules do not change.
"""

from pathlib import Path

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

BODY = Path(__file__).resolve().parents[2] / "app" / "data" / "rule_config_v3.json"
NOTE = "PLACEHOLDER: shipped with THADAM (F19). Website content rules are now checked."


def _run(sql: str, args=None) -> None:
    op.get_bind().connection.driver_connection.execute(sql, args)


UPGRADE = """
CREATE TABLE app.content_scan (
    capture_id       bigint PRIMARY KEY REFERENCES app.capture (id),
    analysed_at      timestamptz NOT NULL DEFAULT now(),
    status           text NOT NULL CHECK (status IN ('ok', 'too_little_text', 'language_not_supported', 'failed')),
    analyser_version text NOT NULL,
    facts            jsonb NOT NULL DEFAULT '{}',
    sketch           bigint[] NOT NULL DEFAULT '{}' CHECK (cardinality(sketch) <= 128),
    CHECK (status <> 'failed' OR (facts = '{}' AND sketch = '{}'))
);
COMMENT ON TABLE app.content_scan IS
  'One passive content analysis of one website visit. No row or failed = content facts Unknown. Insert-only.';
CREATE INDEX content_scan_sketch ON app.content_scan USING gin (sketch);
CREATE TRIGGER content_scan_no_update_delete BEFORE UPDATE OR DELETE ON app.content_scan
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER content_scan_no_truncate BEFORE TRUNCATE ON app.content_scan
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT, INSERT ON app.content_scan TO thadam_app;
GRANT SELECT ON app.content_scan TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.content_scan) OR EXISTS (SELECT 1 FROM app.score_run)
       OR (SELECT count(*) FROM cfg.rule_config) > 3 THEN
        RAISE EXCEPTION 'refusing to downgrade: content scans, scores or other rule sets exist';
    END IF;
END $$;
ALTER TABLE cfg.rule_config DISABLE TRIGGER rule_config_guard;
ALTER TABLE cfg.rule DISABLE TRIGGER rule_no_update_delete;
DELETE FROM cfg.rule WHERE config_id IN (SELECT id FROM cfg.rule_config WHERE version = 3);
DELETE FROM cfg.rule_config WHERE version = 3;
UPDATE cfg.rule_config SET state = 'active' WHERE version = 2;
ALTER TABLE cfg.rule ENABLE TRIGGER rule_no_update_delete;
ALTER TABLE cfg.rule_config ENABLE TRIGGER rule_config_guard;
DROP TABLE app.content_scan;
"""


def upgrade() -> None:
    _run(UPGRADE)
    _run("SELECT cfg.ship_rule_config(%s, %s)", (BODY.read_text(encoding="utf-8"), NOTE))


def downgrade() -> None:
    _run(DOWNGRADE)
