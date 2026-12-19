"""Genuine sites are never look-alikes (DECISIONS C52). amazon.in was flagged as a copy of amazon.com, because it was
reported after it and the brand list did not know Amazon.

- cfg.brand: the first real brand, Amazon. Its sites are only those Amazon itself names: the country stores in its
  affiliate documentation (affiliate-program.amazon.com, locale reference, read 2026-12-19) and the sister sites that
  the saved amazon.in page links to. Not on the allow-list: Amazon pages are still visited and scored, because a
  fraud can be run by a seller on a genuine shop.
- app.lookalike_current: the stored matches without those of a genuine site. app.lookalike_match is insert-only, so a
  match stored before its brand was known stays there and is left out here."""

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

UPGRADE = """
INSERT INTO cfg.brand (name, keywords, legit_domains, sector, is_synthetic) VALUES ('Amazon', '{amazon}',
    '{amazon.in,amazon.com,amazon.com.au,amazon.com.be,amazon.com.br,amazon.ca,amazon.eg,amazon.fr,amazon.de,amazon.ie,amazon.it,amazon.co.jp,amazon.com.mx,amazon.nl,amazon.pl,amazon.sg,amazon.sa,amazon.es,amazon.se,amazon.com.tr,amazon.ae,amazon.co.uk,amazonpay.in,aboutamazon.in,aboutamazon.com,amazon.jobs,amazon.science,media-amazon.com,ssl-images-amazon.com}',
    'shopping', false);

CREATE VIEW app.lookalike_current AS
SELECT m.* FROM app.lookalike_match m JOIN app.domain d ON d.indicator_id = m.indicator_id
WHERE NOT EXISTS (SELECT 1 FROM cfg.brand b WHERE b.active AND d.registrable = ANY(b.legit_domains));
COMMENT ON VIEW app.lookalike_current IS
  'Look-alike matches that still count: a genuine site of an active brand is never a look-alike. Read this, not the table.';
GRANT SELECT ON app.lookalike_current TO thadam_app;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.lookalike_match m JOIN cfg.brand b ON b.id = m.brand_id WHERE b.name = 'Amazon') THEN
        RAISE EXCEPTION 'refusing to downgrade: look-alikes of Amazon exist'; END IF;
END $$;
DROP VIEW app.lookalike_current;
DELETE FROM cfg.brand WHERE name = 'Amazon' AND NOT is_synthetic;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
