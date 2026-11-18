"""Polygon stock geometry and source lineage."""

from alembic import op

revision = "0004_remnant_stock"
down_revision = "0003_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE stock DROP CONSTRAINT stock_status_check,
        ADD CONSTRAINT stock_status_check CHECK (status IN ('available', 'archived', 'consumed')),
        ADD COLUMN geometry_kind varchar(12) NOT NULL DEFAULT 'rectangle',
        ADD COLUMN geometry jsonb,
        ADD COLUMN polygon_area_mm2 double precision,
        ADD COLUMN parent_stock_id uuid REFERENCES stock(id),
        ADD COLUMN originating_run_id uuid REFERENCES saved_runs(id),
        ADD COLUMN completion_id uuid,
        ADD CONSTRAINT stock_geometry_check CHECK (
            (geometry_kind='rectangle' AND geometry IS NULL AND polygon_area_mm2 IS NULL
                AND parent_stock_id IS NULL AND originating_run_id IS NULL AND completion_id IS NULL)
            OR
            (geometry_kind='polygon' AND geometry IS NOT NULL AND jsonb_typeof(geometry)='object'
                AND geometry->>'schema_version'='1' AND jsonb_typeof(geometry->'outer')='array'
                AND polygon_area_mm2 > 0 AND polygon_area_mm2 <= 1000000000000
                AND parent_stock_id IS NOT NULL AND parent_stock_id <> id
                AND originating_run_id IS NOT NULL AND completion_id IS NOT NULL)
        )
    """)
    op.execute("CREATE INDEX stock_by_parent ON stock (parent_stock_id, code)")


def downgrade():
    # The previous schema has no representation for physical completions.
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM stock WHERE geometry_kind <> 'rectangle' OR status='consumed')
            THEN RAISE EXCEPTION 'Downgrade would discard confirmed stock history'; END IF;
        END $$
    """)
    op.execute("""
        ALTER TABLE stock DROP CONSTRAINT stock_geometry_check,
        DROP CONSTRAINT stock_status_check,
        DROP COLUMN geometry_kind, DROP COLUMN geometry, DROP COLUMN polygon_area_mm2,
        DROP COLUMN parent_stock_id, DROP COLUMN originating_run_id, DROP COLUMN completion_id,
        ADD CONSTRAINT stock_status_check CHECK (status IN ('available', 'archived'))
    """)
