"""Group existing solve operations for advisory stock comparisons."""

from alembic import op

revision = "0010_stock_comparisons"
down_revision = "0009_placement_diagnostics"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE stock_comparisons (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES jobs(id),
            job_revision integer NOT NULL,
            idempotency_key uuid NOT NULL UNIQUE,
            request_fingerprint char(64) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE (id, job_id, job_revision)
        )
    """)
    op.execute("""
        ALTER TABLE solve_operations ADD COLUMN stock_comparison_id uuid,
        ADD CONSTRAINT operation_stock_comparison FOREIGN KEY (stock_comparison_id, job_id, job_revision)
            REFERENCES stock_comparisons(id, job_id, job_revision),
        ADD CONSTRAINT comparison_candidate_unique UNIQUE (stock_comparison_id, stock_id),
        ADD CHECK (stock_comparison_id IS NULL OR stock_id IS NOT NULL)
    """)
    op.execute("CREATE INDEX stock_comparisons_by_job ON stock_comparisons(job_id, created_at DESC)")
    op.execute("""
        CREATE FUNCTION protect_stock_comparison_membership() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.stock_comparison_id IS DISTINCT FROM OLD.stock_comparison_id THEN
                RAISE EXCEPTION 'Stock comparison membership is immutable';
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER stock_comparison_membership_immutable BEFORE UPDATE OF stock_comparison_id ON solve_operations
        FOR EACH ROW EXECUTE FUNCTION protect_stock_comparison_membership()
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM stock_comparisons)
            THEN RAISE EXCEPTION 'Downgrade would discard stock comparison history'; END IF;
        END $$
    """)
    op.execute("DROP TRIGGER stock_comparison_membership_immutable ON solve_operations")
    op.execute("DROP FUNCTION protect_stock_comparison_membership()")
    op.drop_column("solve_operations", "stock_comparison_id")
    op.drop_table("stock_comparisons")
