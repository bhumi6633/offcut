"""Versioned jobs and job-local parts."""

from alembic import op

revision = "0002_jobs"
down_revision = "0001_stock"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE jobs (
            id uuid PRIMARY KEY,
            name varchar(120) NOT NULL CHECK (name <> ''),
            material_id uuid NOT NULL REFERENCES materials(id),
            stock_id uuid REFERENCES stock(id),
            selected_stock_revision integer CHECK (selected_stock_revision > 0),
            width_mm double precision NOT NULL CHECK (width_mm > 0 AND width_mm <= 1000000),
            height_mm double precision NOT NULL CHECK (height_mm > 0 AND height_mm <= 1000000),
            edge_margin_mm double precision NOT NULL CHECK (edge_margin_mm >= 0 AND edge_margin_mm <= 1000000),
            part_spacing_mm double precision NOT NULL CHECK (part_spacing_mm >= 0 AND part_spacing_mm <= 1000000),
            revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((stock_id IS NULL) = (selected_stock_revision IS NULL))
        )
    """)
    op.execute("CREATE INDEX jobs_by_recent ON jobs (created_at DESC, id DESC)")
    op.execute("""
        CREATE TABLE job_parts (
            job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
            part_id varchar(64) NOT NULL CHECK (part_id <> ''),
            filename varchar(255) NOT NULL,
            quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 256),
            allow_rotation boolean NOT NULL,
            outline_mm jsonb NOT NULL CHECK (jsonb_typeof(outline_mm) = 'array'),
            import_metadata jsonb NOT NULL CHECK (jsonb_typeof(import_metadata) = 'object'),
            PRIMARY KEY (job_id, part_id)
        )
    """)


def downgrade():
    op.drop_table("job_parts")
    op.drop_table("jobs")
