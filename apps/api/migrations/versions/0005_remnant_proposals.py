"""Persist versioned nominal remainder proposals."""

from alembic import op

revision = "0005_remnant_proposals"
down_revision = "0004_remnant_stock"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE remnant_proposals (
            id uuid PRIMARY KEY,
            run_id uuid NOT NULL REFERENCES saved_runs(id),
            parent_stock_id uuid NOT NULL REFERENCES stock(id),
            parent_revision integer NOT NULL CHECK (parent_revision > 0),
            input_fingerprint char(64) NOT NULL CHECK (input_fingerprint ~ '^[a-f0-9]{64}$'),
            algorithm varchar(32) NOT NULL CHECK (algorithm IN ('shelf_baseline_v1','contour_candidate_v1')),
            calculation_version integer NOT NULL CHECK (calculation_version > 0),
            nominal jsonb NOT NULL CHECK (jsonb_typeof(nominal)='object'),
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (run_id, algorithm, calculation_version)
        )
    """)


def downgrade():
    op.drop_table("remnant_proposals")
