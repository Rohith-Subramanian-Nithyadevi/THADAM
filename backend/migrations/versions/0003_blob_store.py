"""Content-addressed file store: one row per stored file (F04).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12

Plain words (docs/DATABASE_DESIGN.md §4.4, §9):
- app.artifact_blob: one row per file in the blob folder. The file's SHA-256 is its key and its name on
  disk (`sha256/ab/cd/<64 hex>`); a check makes sure the stored path always matches the hash.
- Rows are write-once: the app may add and read them only, and a trigger stops UPDATE, DELETE and
  TRUNCATE for every role, including the owner (the same guard as the audit log).
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE app.artifact_blob (
    sha256               bytea PRIMARY KEY CHECK (octet_length(sha256) = 32),
    size_bytes           bigint NOT NULL CHECK (size_bytes >= 0),
    mime                 text NOT NULL CHECK (mime ~ '^[a-z]+/[a-z0-9.+-]{1,100}$'),
    storage_path         text NOT NULL UNIQUE,
    created_by_component text NOT NULL CHECK (created_by_component ~ '^[a-z][a-z_]{1,31}$'),
    created_at           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT path_matches_hash CHECK (
        storage_path = 'sha256/' || substr(encode(sha256, 'hex'), 1, 2) || '/'
                       || substr(encode(sha256, 'hex'), 3, 2) || '/' || encode(sha256, 'hex'))
);
COMMENT ON TABLE app.artifact_blob IS
  'One stored file, named by its SHA-256. Write-once: rows are never changed or removed.';
COMMENT ON COLUMN app.artifact_blob.mime IS 'Worked out from the bytes when stored, never taken from the source.';
CREATE TRIGGER artifact_blob_no_update_delete BEFORE UPDATE OR DELETE ON app.artifact_blob
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER artifact_blob_no_truncate BEFORE TRUNCATE ON app.artifact_blob
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
GRANT SELECT, INSERT ON app.artifact_blob TO thadam_app;
GRANT SELECT ON app.artifact_blob TO thadam_readonly;
"""

DOWNGRADE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.artifact_blob) THEN
        RAISE EXCEPTION 'refusing to downgrade: app.artifact_blob has rows for stored evidence files';
    END IF;
END $$;
DROP TABLE app.artifact_blob;
"""


def _run(sql: str) -> None:
    with op.get_bind().connection.cursor() as cur:
        cur.execute(sql)


def upgrade() -> None:
    _run(UPGRADE)


def downgrade() -> None:
    _run(DOWNGRADE)
