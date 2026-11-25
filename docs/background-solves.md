# Background solve operations

Background solving is a planning action. It never changes stock status. The existing synchronous saved and stateless solve endpoints remain available for bounded work.

## State machine

| From | To | Condition |
| --- | --- | --- |
| queued | running | A worker claims eligible work and assigns a fresh lease token |
| queued | cancelled | The API receives cancellation before a claim |
| queued | timed_out | The first-start deadline, or the continuing execution deadline on a retry, expires |
| running | queued | The current attempt crashes or loses its lease with time and attempts left |
| running | succeeded | Independently checked output and its operation status commit with a single saved run |
| running | cancelled | A cancellation request precedes success finalization |
| running | timed_out | The execution deadline expires before a complete result can commit |
| running | failed | Invalid geometry/output, result-size limit, or retry exhaustion |

Terminal states are immutable through the API. Cancelling a running operation first sets `cancel_requested`. Cancel and success take the same operation row lock. A recorded cancellation wins over a later finalization. A cancellation after success returns the existing succeeded state. Navigation away from a page does not affect the worker.

## Queue, worker, and recovery

Submission writes a fixed snapshot of the saved job, exact stock region and revision, fingerprint, settings and budget in a short PostgreSQL transaction. The unique UUID idempotency key identifies one submission. The same key and semantic request (job ID, revision and mode) returns the original operation even if that job or stock has since changed. A different request with the same key conflicts. The snapshot is limited to 1 MiB.

Workers claim in eligibility order using `FOR UPDATE SKIP LOCKED`. PostgreSQL time sets and checks every three-second lease. The supervisor heartbeats every 350 ms while a child runs, using a matching active token. Expired owners cannot write progress or commit results. An expired attempt is retried after a 250 ms, 500 ms, or capped 1 s backoff while its execution window and attempt count allow. The default is one concurrent child per worker, configurable from one through four. [PostgreSQL locking clauses](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

The queue deadline is 15 minutes before first claim. The eight-second execution window begins at first claim and is shared across up to three attempts. The solver's existing geometry, candidate and internal search budgets also apply. An independently validated partial layout from an internal search stop can succeed. Expiry of the execution window yields `timed_out` when no valid output has committed.

The supervisor uses a fresh Python interpreter with closed file descriptors and a restricted environment. Only bounded JSON passes through a private per-attempt directory. The subprocess never opens a DB session. Result transport and saved snapshots are capped at 8 MiB. A cancellation marker is polled by the child, which sets a native atomic flag. Native loops check it at bounded checkpoints. The supervisor waits 250 ms for cooperative exit, then terminates the process and escalates to kill after another 250 ms if needed. It also reaps its child and removes temporary files. A child watchdog exits if its supervisor disappears. Independent geometry primitives already in progress may take until the next checkpoint.

The worker publishes measured candidate evaluations and completed strategy passes at most once per heartbeat. Native atomic counters allow polling without Python callbacks during GIL release. Progress is tentative. The supervisor reconstructs layouts against the submitted snapshot, checks the expected strategies, and recomputes metrics before opening the final transaction. Stock or draft changes make the result historical. The saved run, optional current attachment, and operation status commit together. Uniqueness and the matching operation/run foreign key allow at most one successful saved run per operation. A crash can cause duplicate computation after recovery. There is no exactly-once execution guarantee.

## HTTP and local use

- `POST /api/jobs/{job_id}/solve-operations` accepts `revision`, `mode` and `idempotency_key`. It returns HTTP 202 and a `Location` header with the operation status URL.
- `GET /api/solve-operations/{id}` reads status, timestamps, attempts, available progress, failure code/message and the resulting run ID. Lease tokens remain private.
- `GET /api/solve-operations/{id}/diagnostics` returns bounded placement evidence when `has_diagnostics` is true. Otherwise it returns 404. The operation remains failed with no saved run or export. Older failures and failures without reconstructable results may contain only the generic failure message. [Diagnostic contract](nesting.md#placement-validation-diagnostics)
- `GET /api/jobs/{job_id}/solve-operations` returns recent operations with bounded `limit` and `offset`.
- `POST /api/solve-operations/{id}/cancel` requests cancellation. The immutable result uses the existing saved-run endpoint.

Run Alembic migrations, then start the separate worker with `uv --directory apps/api run --locked python -m offcut_api.worker --concurrency 1` in a terminal with the same database URL as the API. For a containerized worker, follow the [Compose build and startup steps](container-demo.md). The host and Compose service network use distinct PostgreSQL URLs. A running worker is needed to sweep expired operations.


In **Convergence & workers**, select the job and click **Inspect placement issues** on a failed operation when the action is available. Use the **Placement issue** selector with the keyboard or mouse. The text names the affected instances and relevant dimensions. The canvas uses stock-local, Y-up geometry and marks affected reconstructed outlines with a dashed stroke. A search that stops early can still save a valid partial or empty result. It does not show as a placement failure.
