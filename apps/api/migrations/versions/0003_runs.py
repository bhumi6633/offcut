"""Immutable validated solve snapshots."""

from alembic import op

revision = "0003_runs"
down_revision = "0002_jobs"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE saved_runs (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES jobs(id),
            job_revision integer NOT NULL CHECK (job_revision > 0),
            stock_id uuid REFERENCES stock(id),
            stock_revision integer CHECK (stock_revision > 0),
            fingerprint char(64) NOT NULL CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
            mode varchar(12) NOT NULL CHECK (mode IN ('baseline', 'comparison')),
            snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot) = 'object'),
            result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
            stale_at_creation boolean NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CHECK ((stock_id IS NULL) = (stock_revision IS NULL)),
            UNIQUE (job_id, id)
        )
    """)
    op.execute("CREATE INDEX saved_runs_by_job ON saved_runs (job_id, created_at DESC, id DESC)")
    op.execute("""
        ALTER TABLE jobs ADD COLUMN current_run_id uuid,
        ADD CONSTRAINT current_run_belongs_to_job FOREIGN KEY (id, current_run_id)
            REFERENCES saved_runs(job_id, id)
    """)
    op.execute("""
        CREATE FUNCTION reject_run_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Saved solve runs are immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER saved_run_immutable BEFORE UPDATE OR DELETE ON saved_runs
        FOR EACH ROW EXECUTE FUNCTION reject_run_mutation()
    """)


def downgrade():
    op.drop_constraint("current_run_belongs_to_job", "jobs", type_="foreignkey")
    op.drop_column("jobs", "current_run_id")
    op.drop_table("saved_runs")
    op.execute("DROP FUNCTION reject_run_mutation()")
