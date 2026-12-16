"""F22: links between websites and the campaigns they form.

- cfg.edge_type: what two websites can share. Only a 'strong' type can put two websites into one campaign.
- app.edge: one link between two websites (registrable domains), with the proof for each end. A link that is no
  longer found is marked not active; it is never deleted.
- app.campaign / app.campaign_member: the grouping, rebuilt from the active strong links and the analyst decisions.
  A website that leaves a campaign keeps its row, with removed_at set; nothing is deleted.
- app.campaign_override: an analyst's "these two belong together / must be kept apart". Insert-only; the newest
  decision for a pair counts.
- app.campaign_event: insert-only history of every change.
"""

from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

UPGRADE = """
CREATE TABLE cfg.edge_type (
    code           text PRIMARY KEY CHECK (code ~ '^[a-z_]{3,40}$'),
    strength       text NOT NULL CHECK (strength IN ('strong', 'weak')),
    description_en text NOT NULL,
    description_ta text NOT NULL
);
INSERT INTO cfg.edge_type (code, strength, description_en, description_ta) VALUES
    ('payment_id', 'strong', 'Same payment ID', 'ஒரே பணம் செலுத்தும் அடையாளம்'),
    ('contact', 'strong', 'Same phone, WhatsApp or Telegram contact', 'ஒரே தொலைபேசி, WhatsApp அல்லது Telegram தொடர்பு'),
    ('same_template', 'strong', 'Same page structure', 'ஒரே பக்க அமைப்பு'),
    ('analytics_id', 'strong', 'Same visitor-counting ID', 'ஒரே பார்வையாளர் கணக்கீட்டு அடையாளம்'),
    ('cert_serial', 'strong', 'Same security certificate', 'ஒரே பாதுகாப்புச் சான்றிதழ்'),
    ('redirects_to', 'strong', 'One sends visitors to the other', 'ஒன்று பார்வையாளர்களை மற்றொன்றுக்கு அனுப்புகிறது'),
    ('named_together', 'weak', 'Named with the same ID, role not confirmed', 'ஒரே அடையாளத்துடன் குறிப்பிடப்பட்டது, பங்கு உறுதியாகவில்லை'),
    ('same_ip', 'weak', 'Same server address', 'ஒரே சேவையக முகவரி'),
    ('same_asn', 'weak', 'Same network operator', 'ஒரே வலையமைப்பு நிறுவனம்'),
    ('same_nameserver', 'weak', 'Same name server', 'ஒரே பெயர் சேவையகம்'),
    ('same_registrar', 'weak', 'Same registrar', 'ஒரே பதிவாளர்'),
    ('registration_burst', 'weak', 'Registered within two days of each other', 'இரண்டு நாட்களுக்குள் பதிவு செய்யப்பட்டவை');

CREATE TABLE app.edge (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    src_id        bigint NOT NULL REFERENCES app.domain (indicator_id),
    dst_id        bigint NOT NULL REFERENCES app.domain (indicator_id),
    edge_type     text NOT NULL REFERENCES cfg.edge_type (code),
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at  timestamptz NOT NULL DEFAULT now(),
    active        boolean NOT NULL DEFAULT true,
    evidence      jsonb NOT NULL,
    CHECK (src_id < dst_id),
    UNIQUE (src_id, dst_id, edge_type)
);
CREATE INDEX edge_dst ON app.edge (dst_id);

CREATE TABLE app.campaign (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    status     text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'actioned', 'closed')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.campaign_member (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_id  bigint NOT NULL REFERENCES app.campaign (id),
    indicator_id bigint NOT NULL REFERENCES app.domain (indicator_id),
    added_at     timestamptz NOT NULL DEFAULT now(),
    removed_at   timestamptz
);
CREATE UNIQUE INDEX campaign_member_current ON app.campaign_member (indicator_id) WHERE removed_at IS NULL;

CREATE TABLE app.campaign_override (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    a_id       bigint NOT NULL REFERENCES app.domain (indicator_id),
    b_id       bigint NOT NULL REFERENCES app.domain (indicator_id),
    kind       text NOT NULL CHECK (kind IN ('together', 'apart')),
    actor_id   uuid NOT NULL REFERENCES app.app_user (id),
    reason     text NOT NULL CHECK (length(reason) BETWEEN 3 AND 1000),
    at         timestamptz NOT NULL DEFAULT now(),
    CHECK (a_id < b_id)
);

CREATE TABLE app.campaign_event (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_id bigint NOT NULL REFERENCES app.campaign (id),
    kind        text NOT NULL CHECK (kind IN ('created', 'member_added', 'member_removed', 'merged_into',
                                              'split', 'merge', 'status')),
    actor_id    uuid REFERENCES app.app_user (id),
    detail      jsonb NOT NULL DEFAULT '{}',
    at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX campaign_event_campaign ON app.campaign_event (campaign_id, id);
""" + "".join(f"""
CREATE TRIGGER {t}_no_update_delete BEFORE UPDATE OR DELETE ON app.{t}
    FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON app.{t}
    FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
""" for t in ("campaign_override", "campaign_event")) + """
GRANT SELECT ON cfg.edge_type TO thadam_app, thadam_readonly;
GRANT SELECT, INSERT ON app.campaign_override, app.campaign_event TO thadam_app;
GRANT SELECT, INSERT, UPDATE ON app.edge, app.campaign TO thadam_app;
GRANT SELECT, INSERT ON app.campaign_member TO thadam_app;
GRANT UPDATE (removed_at) ON app.campaign_member TO thadam_app;
GRANT SELECT ON app.edge, app.campaign, app.campaign_member, app.campaign_override, app.campaign_event TO thadam_readonly;
"""

DOWNGRADE = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM app.campaign_override) OR EXISTS (SELECT 1 FROM app.campaign_event) THEN
        RAISE EXCEPTION 'refusing to downgrade: campaigns or analyst decisions exist';
    END IF;
END $$;
DROP TABLE app.campaign_event;
DROP TABLE app.campaign_override;
DROP TABLE app.campaign_member;
DROP TABLE app.campaign;
DROP TABLE app.edge;
DROP TABLE cfg.edge_type;
"""


def upgrade() -> None:
    op.get_bind().connection.driver_connection.execute(UPGRADE)


def downgrade() -> None:
    op.get_bind().connection.driver_connection.execute(DOWNGRADE)
