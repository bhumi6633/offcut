"""Durable solve operations and at most one attached run per operation."""

from alembic import op

revision = "0008_solve_operations"
down_revision = "0007_irregular_stock"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE solve_operations (
            id uuid PRIMARY KEY,
            job_id uuid NOT NULL REFERENCES jobs(id),
            job_revision integer NOT NULL CHECK (job_revision > 0),
            stock_id uuid REFERENCES stock(id),
            stock_revision integer CHECK (stock_revision > 0),
            mode varchar(12) NOT NULL CHECK (mode IN ('baseline', 'comparison')),
            snapshot jsonb NOT NULL CHECK (jsonb_typeof(snapshot)='object'),
            input_fingerprint char(64) NOT NULL,
            idempotency_key uuid NOT NULL UNIQUE,
            request_fingerprint char(64) NOT NULL,
            status varchar(12) NOT NULL DEFAULT 'queued'
                CHECK (status IN ('queued','running','succeeded','failed','cancelled','timed_out')),
            attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
            max_attempts integer NOT NULL CHECK (max_attempts BETWEEN 1 AND 5),
            execution_budget_ms integer NOT NULL CHECK (execution_budget_ms BETWEEN 100 AND 60000),
            queue_deadline timestamptz NOT NULL,
            execution_deadline timestamptz,
            available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            lease_owner uuid,
            lease_token uuid,
            lease_expires_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            started_at timestamptz,
            finished_at timestamptz,
            cancel_requested boolean NOT NULL DEFAULT false,
            progress jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(progress)='object' AND pg_column_size(progress)<=2048),
            failure_code varchar(64),
            result_run_id uuid UNIQUE,
            CHECK ((stock_id IS NULL) = (stock_revision IS NULL)),
            CHECK ((status='running') = (lease_token IS NOT NULL AND lease_expires_at IS NOT NULL AND lease_owner IS NOT NULL)),
            CHECK ((status='succeeded') = (result_run_id IS NOT NULL)),
            CHECK ((status NOT IN ('queued','running')) = (finished_at IS NOT NULL)),
            CHECK (attempt_count <= max_attempts)
        )
    """)
    op.execute("CREATE INDEX solve_operation_queue ON solve_operations (available_at, created_at, id) WHERE status='queued'")
    op.execute("CREATE INDEX solve_operation_lease ON solve_operations (lease_expires_at) WHERE status='running'")
    op.execute("CREATE INDEX solve_operation_by_job ON solve_operations (job_id, created_at DESC, id DESC)")
    op.execute("""
        ALTER TABLE saved_runs ADD COLUMN solve_operation_id uuid UNIQUE REFERENCES solve_operations(id),
            ADD CONSTRAINT saved_run_operation_pair UNIQUE (solve_operation_id, id)
    """)
    op.execute("""
        ALTER TABLE solve_operations ADD CONSTRAINT solve_operation_result_pair
            FOREIGN KEY (id, result_run_id) REFERENCES saved_runs(solve_operation_id, id)
    """)
    op.execute("""
        CREATE FUNCTION protect_solve_inputs() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF ROW(OLD.id,OLD.job_id,OLD.job_revision,OLD.stock_id,OLD.stock_revision,OLD.mode,OLD.snapshot,
                   OLD.input_fingerprint,OLD.idempotency_key,OLD.request_fingerprint,OLD.max_attempts,
                   OLD.execution_budget_ms,OLD.queue_deadline,OLD.created_at)
                IS DISTINCT FROM
                ROW(NEW.id,NEW.job_id,NEW.job_revision,NEW.stock_id,NEW.stock_revision,NEW.mode,NEW.snapshot,
                   NEW.input_fingerprint,NEW.idempotency_key,NEW.request_fingerprint,NEW.max_attempts,
                   NEW.execution_budget_ms,NEW.queue_deadline,NEW.created_at)
                OR (OLD.execution_deadline IS NOT NULL AND OLD.execution_deadline IS DISTINCT FROM NEW.execution_deadline) THEN
                RAISE EXCEPTION 'Solve operation inputs and budgets are immutable';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER solve_inputs_immutable BEFORE UPDATE ON solve_operations
        FOR EACH ROW EXECUTE FUNCTION protect_solve_inputs()
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM solve_operations)
            THEN RAISE EXCEPTION 'Downgrade would discard solve operation history'; END IF;
        END $$
    """)
    op.drop_constraint("solve_operation_result_pair", "solve_operations", type_="foreignkey")
    op.drop_constraint("saved_run_operation_pair", "saved_runs", type_="unique")
    op.drop_column("saved_runs", "solve_operation_id")
    op.drop_table("solve_operations")
    op.execute("DROP FUNCTION protect_solve_inputs()")
