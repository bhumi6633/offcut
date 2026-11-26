import hashlib
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from .database import PersistenceError, require_row, transaction
from .jobs import read_job_row
from .nesting import BoundedNestingRoute, ValidationFailure
from .runs import Mode, RunRequest, canonical_json, capture_inputs
from .stock import Offset, PageSize

router = APIRouter(prefix="/api", tags=["background solves"], route_class=BoundedNestingRoute)
MAX_ATTEMPTS = 3
QUEUE_SECONDS = 900
EXECUTION_MS = 8000
MAX_INPUT_BYTES = 1024 * 1024
Status = Literal["queued", "running", "succeeded", "failed", "cancelled", "timed_out"]

failure_messages = {
    "queue_deadline": "The solve did not start before the queue deadline.",
    "execution_deadline": "The worker could not finish within the execution deadline.",
    "worker_interrupted": "The worker stopped before finishing and the retry limit was reached.",
    "worker_crashed": "The solver process exited unexpectedly and the retry limit was reached.",
    "invalid_input": "The recorded inputs could not be solved under the configured geometry contract.",
    "invalid_result": "The solver output did not pass independent validation.",
    "result_limit": "The worker output exceeded the saved result size limit.",
}


class Submission(RunRequest):
    idempotency_key: UUID


class Progress(BaseModel):
    phase: Literal["solving", "checking_output"] | None = None
    candidate_evaluations: int | None = None
    completed_strategy_passes: int | None = None


class Operation(BaseModel):
    id: UUID
    job_id: UUID
    job_revision: int
    stock_id: UUID | None
    stock_revision: int | None
    mode: Mode
    input_fingerprint: str
    status: Status
    status_url: str
    attempt_count: int
    max_attempts: int
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    queue_deadline: datetime
    execution_deadline: datetime | None
    progress: Progress
    failure_code: str | None
    failure_message: str | None
    has_diagnostics: bool
    result_run_id: UUID | None
    result_stale: bool | None


public_select = """
    SELECT o.id, o.job_id, o.job_revision, o.stock_id, o.stock_revision, o.mode, o.input_fingerprint,
       o.status, o.attempt_count, o.max_attempts, o.cancel_requested, o.created_at,
       o.started_at, o.finished_at, o.queue_deadline, o.execution_deadline, o.progress,
       o.failure_code, o.result_run_id, o.failure_diagnostics IS NOT NULL AS has_diagnostics,
       CASE WHEN o.result_run_id IS NOT NULL THEN
           (r.stale_at_creation OR o.job_revision<>jobs.revision OR
            (o.stock_id IS NOT NULL AND (stock.revision<>o.stock_revision OR stock.status<>'available')))
       END AS result_stale
    FROM solve_operations o JOIN jobs ON jobs.id=o.job_id
    LEFT JOIN saved_runs r ON r.id=o.result_run_id
    LEFT JOIN stock ON stock.id=o.stock_id
"""


def public_operation(row):
    return Operation(
        **row, status_url=f"/api/solve-operations/{row['id']}",
        failure_message=failure_messages.get(row["failure_code"]),
    )


def get_public(connection, operation_id):
    row = connection.execute(text(public_select + " WHERE o.id=:id"), {"id": operation_id}).mappings().one_or_none()
    return public_operation(require_row(row, "Solve operation"))


def enqueue_solve(connection, snapshot, fingerprint, mode, key, digest, *, comparison_id=None):
    payload = canonical_json(snapshot)
    if len(payload) > MAX_INPUT_BYTES:
        raise PersistenceError(413, "snapshot_too_large", "The submitted solve inputs exceed the queue limit.")
    stock = snapshot["stock"]
    operation_id = uuid4()
    connection.execute(text("""
        INSERT INTO solve_operations (id, job_id, job_revision, stock_id, stock_revision, mode,
            snapshot, input_fingerprint, idempotency_key, request_fingerprint, max_attempts,
            execution_budget_ms, queue_deadline, stock_comparison_id)
        VALUES (:id, :job, :revision, :stock, :stock_revision, :mode, CAST(:snapshot AS jsonb),
            :fingerprint, :key, :digest, :attempts, :execution,
            clock_timestamp() + (:queue * interval '1 second'), :comparison)
    """), {
        "id": operation_id, "job": UUID(snapshot["job"]["id"]), "revision": snapshot["job"]["revision"],
        "stock": UUID(stock["id"]) if stock else None, "stock_revision": stock["revision"] if stock else None,
        "mode": mode, "snapshot": payload, "fingerprint": fingerprint, "key": key,
        "digest": digest, "attempts": MAX_ATTEMPTS, "execution": EXECUTION_MS, "queue": QUEUE_SECONDS, "comparison": comparison_id,
    })
    return operation_id


@router.post("/jobs/{job_id}/solve-operations", status_code=202, response_model=Operation)
def submit(job_id: UUID, data: Submission, response: Response):
    semantic = {"job_id": str(job_id), "revision": data.revision, "mode": data.mode}
    digest = hashlib.sha256(canonical_json(semantic).encode("ascii")).hexdigest()
    with transaction() as connection:
        # Serialize same-key submissions, including clients retrying after an
        # uncertain response. The unique key is the durable backstop.
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                           {"key": str(data.idempotency_key)})
        existing = connection.execute(text("""
            SELECT id, request_fingerprint FROM solve_operations WHERE idempotency_key=:key
        """), {"key": data.idempotency_key}).mappings().one_or_none()
        if existing is not None:
            if existing["request_fingerprint"] != digest:
                raise PersistenceError(409, "idempotency_conflict", "This solve key was used for different inputs.")
            operation_id = existing["id"]
        else:
            _, _, snapshot, fingerprint = capture_inputs(connection, job_id, data)
            operation_id = enqueue_solve(connection, snapshot, fingerprint, data.mode, data.idempotency_key, digest)
        result = get_public(connection, operation_id)
    response.headers["Location"] = result.status_url
    return result


@router.get("/solve-operations/{operation_id}/diagnostics", response_model=ValidationFailure)
def placement_diagnostics(operation_id: UUID):
    with transaction() as connection:
        row = connection.execute(text("""
            SELECT failure_diagnostics FROM solve_operations WHERE id=:id AND failure_diagnostics IS NOT NULL
        """), {"id": operation_id}).mappings().one_or_none()
        return require_row(row, "Placement diagnostics")["failure_diagnostics"]


@router.get("/solve-operations/{operation_id}", response_model=Operation)
def status(operation_id: UUID):
    with transaction() as connection:
        return get_public(connection, operation_id)


@router.get("/jobs/{job_id}/solve-operations", response_model=list[Operation])
def list_operations(job_id: UUID, limit: PageSize = 25, offset: Offset = 0):
    with transaction() as connection:
        read_job_row(connection, job_id)
        rows = connection.execute(text(public_select + """
            WHERE o.job_id=:job ORDER BY o.created_at DESC, o.id DESC LIMIT :limit OFFSET :offset
        """), {"job": job_id, "limit": limit, "offset": offset}).mappings().all()
        return [public_operation(row) for row in rows]


def cancel_pending(connection, operation_id, *, job_id=None):
    scope = "id=:id" if job_id is None else "stock_comparison_id=:id AND job_id=:job"
    connection.execute(text("""
        UPDATE solve_operations SET cancel_requested=true,
            status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
            finished_at=CASE WHEN status='queued' THEN clock_timestamp() ELSE finished_at END
        WHERE status IN ('queued','running') AND """ + scope), {"id": operation_id, "job": job_id})


@router.post("/solve-operations/{operation_id}/cancel", response_model=Operation)
def cancel(operation_id: UUID):
    with transaction() as connection:
        require_row(connection.execute(text("""
            SELECT status FROM solve_operations WHERE id=:id FOR UPDATE
        """), {"id": operation_id}).mappings().one_or_none(), "Solve operation")
        cancel_pending(connection, operation_id)
        return get_public(connection, operation_id)
