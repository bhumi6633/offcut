"""Atomic, immutable confirmation of physical stock use."""

from alembic import op

revision = "0006_completions"
down_revision = "0005_remnant_proposals"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE stock_completions (
            id uuid PRIMARY KEY,
            proposal_id uuid NOT NULL REFERENCES remnant_proposals(id),
            run_id uuid NOT NULL REFERENCES saved_runs(id),
            parent_stock_id uuid NOT NULL UNIQUE REFERENCES stock(id),
            parent_revision integer NOT NULL CHECK (parent_revision > 0),
            idempotency_key uuid NOT NULL UNIQUE,
            request_fingerprint char(64) NOT NULL CHECK (request_fingerprint ~ '^[a-f0-9]{64}$'),
            retained jsonb NOT NULL CHECK (jsonb_typeof(retained)='array'),
            retained_area_mm2 double precision NOT NULL CHECK (retained_area_mm2 >= 0 AND retained_area_mm2 <= 1000000000000),
            verification_method varchar(32) NOT NULL CHECK (verification_method='user_confirmed'),
            attestation jsonb NOT NULL CHECK (jsonb_typeof(attestation)='object'),
            notes varchar(1000),
            confirmed_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        ALTER TABLE stock
        ADD CONSTRAINT stock_originating_completion FOREIGN KEY (completion_id) REFERENCES stock_completions(id),
        ADD CONSTRAINT stock_polygon_payload CHECK (
            geometry_kind <> 'polygon' OR
            (polygon_area_mm2 > 0 AND geometry->>'schema_version'='1' AND jsonb_typeof(geometry->'outer')='array') IS TRUE
        )
    """)
    op.execute("""
        CREATE FUNCTION reject_completion_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Stock completions are immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER stock_completion_immutable BEFORE UPDATE OR DELETE ON stock_completions
        FOR EACH ROW EXECUTE FUNCTION reject_completion_mutation()
    """)


def downgrade():
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM stock_completions)
            THEN RAISE EXCEPTION 'Downgrade would discard physical completion records'; END IF;
        END $$
    """)
    op.drop_constraint("stock_originating_completion", "stock", type_="foreignkey")
    op.drop_constraint("stock_polygon_payload", "stock", type_="check")
    op.drop_table("stock_completions")
    op.execute("DROP FUNCTION reject_completion_mutation()")
