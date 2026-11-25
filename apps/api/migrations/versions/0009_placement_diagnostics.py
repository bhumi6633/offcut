"""Persist bounded diagnostics on failed operations only."""

from alembic import op

revision = "0009_placement_diagnostics"
down_revision = "0008_solve_operations"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE solve_operations ADD COLUMN failure_diagnostics jsonb
        CHECK (failure_diagnostics IS NULL OR (
            status = 'failed' AND failure_code IS NOT DISTINCT FROM 'invalid_result'
            AND jsonb_typeof(failure_diagnostics) = 'object'
            AND octet_length(failure_diagnostics::text) <= 524288
        ))
    """)


def downgrade():
    op.drop_column("solve_operations", "failure_diagnostics")
