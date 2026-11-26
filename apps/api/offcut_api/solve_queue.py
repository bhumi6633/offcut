import json
from uuid import uuid4

from sqlalchemy import text

from .database import transaction
from .runs import persist_run

DEFAULT_LEASE_SECONDS = 3.0

fence = "id=:id AND status='running' AND lease_token=:token AND lease_expires_at>clock_timestamp()"


class LostLease(Exception):
    pass


def recover(operation_id=None):
    """Only sweep expired leases and queued deadlines. Never touch live claims."""
    with transaction() as connection:
        rows = connection.execute(text("""
            SELECT *, execution_deadline <= clock_timestamp() AS execution_expired,
                      queue_deadline <= clock_timestamp() AS queue_expired
            FROM solve_operations
            WHERE (CAST(:focus AS uuid) IS NULL OR id=:focus)
              AND ((status='running' AND lease_expires_at<=clock_timestamp())
                OR (status='queued' AND COALESCE(execution_deadline,queue_deadline)<=clock_timestamp()))
            ORDER BY created_at,id LIMIT 32 FOR UPDATE SKIP LOCKED
        """), {"focus": operation_id}).mappings().all()
        for row in rows:
            state, code = interruption(row)
            transition(connection, row["id"], state, code, row["attempt_count"])
        return len(rows)


def interruption(row):
    if row["cancel_requested"]:
        return "cancelled", None
    if row["execution_expired"]:
        return "timed_out", "execution_deadline"
    if row["execution_deadline"] is None and row["queue_expired"]:
        return "timed_out", "queue_deadline"
    if row["attempt_count"] >= row["max_attempts"]:
        return "failed", "worker_interrupted"
    return "queued", None


def transition(connection, operation_id, state, code, attempts, *, token=None, diagnostics=None):
    serialized = json.dumps(diagnostics) if diagnostics is not None else None
    if serialized is not None and len(serialized) > 400_000:
        serialized = None
    updated = connection.execute(text("""
        UPDATE solve_operations SET status=CAST(:state AS text), failure_code=:code, result_run_id=NULL,
            failure_diagnostics=CAST(:diagnostics AS jsonb),
            lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL,
            finished_at=CASE WHEN CAST(:state AS text)='queued' THEN NULL ELSE clock_timestamp() END,
            available_at=CASE WHEN CAST(:state AS text)='queued'
                THEN clock_timestamp() + (:backoff * interval '1 millisecond') ELSE available_at END,
            progress=CASE WHEN CAST(:state AS text)='queued' THEN '{}'::jsonb ELSE progress END
        WHERE """ + (fence if token is not None else "id=:id")), {
        "id": operation_id, "state": state, "code": code, "token": token,
        "diagnostics": serialized,
        "backoff": min(1000, 250 * 2 ** max(0, attempts - 1)),
    })
    if updated.rowcount != 1:
        raise LostLease()


def claim(owner, lease_seconds=DEFAULT_LEASE_SECONDS, operation_id=None):
    with transaction() as connection:
        row = connection.execute(text("""
            WITH eligible AS (
                SELECT id FROM solve_operations AS candidate WHERE status='queued' AND NOT cancel_requested
                    AND attempt_count < max_attempts
                    AND available_at<=clock_timestamp()
                    AND COALESCE(execution_deadline,queue_deadline)>clock_timestamp()
                    AND (CAST(:focus AS uuid) IS NULL OR id=:focus)
                    AND (candidate.stock_comparison_id IS NULL OR NOT EXISTS (
                        SELECT 1 FROM solve_operations AS prior
                        WHERE prior.stock_comparison_id=candidate.stock_comparison_id
                          AND prior.stock_id<candidate.stock_id AND prior.status IN ('queued','running')
                    ))
                ORDER BY available_at, created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE solve_operations o SET status='running', attempt_count=attempt_count+1,
                started_at=COALESCE(started_at,clock_timestamp()), lease_owner=:owner, lease_token=:token,
                lease_expires_at=clock_timestamp() + (:lease * interval '1 second'),
                execution_deadline=COALESCE(execution_deadline,
                    clock_timestamp() + (execution_budget_ms * interval '1 millisecond')),
                progress='{"phase":"solving"}'::jsonb
            FROM eligible WHERE o.id=eligible.id
            RETURNING o.*, (extract(epoch FROM (o.execution_deadline-clock_timestamp()))*1000)::integer AS remaining_ms
        """), {"owner": owner, "token": uuid4(), "lease": lease_seconds, "focus": operation_id}).mappings().one_or_none()
        return dict(row) if row is not None else None


def heartbeat(lease, progress, lease_seconds=DEFAULT_LEASE_SECONDS):
    with transaction() as connection:
        row = connection.execute(text("""
            UPDATE solve_operations SET lease_expires_at=clock_timestamp()+(:lease * interval '1 second'),
                progress=COALESCE(CAST(:progress AS jsonb), progress)
            WHERE """ + fence + """
            RETURNING cancel_requested, execution_deadline<=clock_timestamp() AS execution_expired
        """), {
            "id": lease["id"], "token": lease["lease_token"], "lease": lease_seconds,
            "progress": json.dumps(progress) if progress is not None else None,
        }).mappings().one_or_none()
        return dict(row) if row is not None else None


def finish(lease, *, payload=None, failure=None, retry=False, diagnostics=None):
    try:
        with transaction() as connection:
            row = connection.execute(text("""
                SELECT *, execution_deadline<=clock_timestamp() AS execution_expired,
                    false AS queue_expired FROM solve_operations WHERE """ + fence + " FOR UPDATE"
            ), {"id": lease["id"], "token": lease["lease_token"]}).mappings().one_or_none()
            if row is None:
                return False
            if row["cancel_requested"]:
                transition(connection, row["id"], "cancelled", None, row["attempt_count"], token=row["lease_token"])
            elif row["execution_expired"] or failure == "execution_deadline":
                transition(connection, row["id"], "timed_out", "execution_deadline", row["attempt_count"], token=row["lease_token"])
            elif payload is not None:
                saved = persist_run(connection, row["snapshot"], row["input_fingerprint"], row["mode"],
                                    payload, operation_id=row["id"], attach=row["stock_comparison_id"] is None)
                # It is possible for stock/job row contention to outlast the
                # lease. Roll back the run and current attachment in that case.
                updated = connection.execute(text("""
                    UPDATE solve_operations SET status='succeeded', result_run_id=:run,
                        finished_at=clock_timestamp(), lease_owner=NULL, lease_token=NULL, lease_expires_at=NULL
                    WHERE """ + fence + " AND execution_deadline>clock_timestamp()"
                ), {"id": row["id"], "token": row["lease_token"], "run": saved["id"]})
                if updated.rowcount != 1:
                    raise LostLease()
            else:
                again = retry and row["attempt_count"] < row["max_attempts"]
                transition(connection, row["id"], "queued" if again else "failed",
                           None if again else failure, row["attempt_count"], token=row["lease_token"],
                           diagnostics=diagnostics if not again and failure == "invalid_result" else None)
        return True
    except LostLease:
        return False
