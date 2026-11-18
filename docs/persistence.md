# Planning persistence

PostgreSQL stores one single-workspace inventory and its planning jobs. Each stock record represents one physical piece, either a registered rectangular sheet or a confirmed polygon remnant. The same available item can be selected in multiple jobs. Saving and solving do not reserve, consume, or cut the sheet. Reservation, execution scheduling, and authorization are future work. Run this service locally until authorization is implemented.

Material IDs are stable for a trimmed uppercase grade and exact thickness. Thickness uses PostgreSQL `numeric(9,3)` in millimetres, accepts up to three decimal places with no fuzzy matching, and serializes as a decimal string. Stock and jobs have revision numbers. Updates and archive operations require the revision that the client last read. Conflicts return HTTP 409. Archive retains the stock foreign key for history.

## HTTP operations

- `GET /health` checks the API and native extension. `GET /ready` additionally requires reachable PostgreSQL and the current Alembic migration.
- `POST /api/stock` registers one sheet. `GET /api/stock` filters by `grade`, `thickness_mm`, `location` (case-insensitive substring), and `status`. `GET` and `PUT /api/stock/{id}` read and replace stock fields. `POST /api/stock/{id}/archive` takes a revision.
- `POST /api/jobs`, `GET /api/jobs`, and `GET` and `PUT /api/jobs/{id}` manage the current draft and its job-local parts. A draft carries `name`, `grade`, `thickness_mm`, `sheet`, `edge_margin_mm`, `part_spacing_mm`, optional `stock_id` and a `parts` array. Each part includes the nesting part fields plus `filename` and optional bounded `import_metadata`. The server validates and normalizes outlines before saving. PUT takes a revision and replaces the draft and its part rows atomically.
- `POST /api/jobs/{id}/runs` takes the saved job `revision` and `mode` (`baseline` or `comparison`). The selected stock dimensions override draft sheet dimensions. `GET /api/jobs/{id}/runs` lists history. `GET /api/jobs/{id}/runs/{run_id}` returns the recorded snapshot and result without rerunning.
- List queries accept `limit` (1–100) and `offset` (0–100,000). Stock orders by code then UUID. Jobs and runs order newest first and break timestamp ties by UUID.

Job saves and synchronous solves share the existing nesting bounds. The JSON job body is capped at 512 KiB, with 64 part types, 256 instances, and the existing polygon and aggregate vertex limits. A saved snapshot and result together are limited to 8 MiB. Missing records return 404. Archived and incompatible stock, stale revisions, and duplicate stock codes return 409. Database unavailability returns 503. An internally invalid layout is never saved.

## Immutable snapshot schemas 1 and 2

Schema 2 adds the [actual stock geometry and coordinate frame](irregular-stock.md) to the snapshot and fingerprint. Schema 1 rectangular records remain readable. The snapshot stores the job identity and revision, exact effective nesting request, selected stock identity and revision, material identity and fixed-point thickness, filenames and import metadata, algorithm identifiers, precision and tolerances, and work budgets. The separate immutable result stores placements with transforms and outlines, misses, metrics, timings, and validation status. The database rejects updates and deletes of saved run rows.

For canonical geometry, the server removes one repeated closing vertex, translates the native bounds minimum to zero, rotates the vertex list to its lexicographically first coordinate, and chooses the lexicographically smaller winding. No geometric rotation or precision snapping is applied at this step. Coordinates use validated binary64 values. Canonical JSON emits their shortest round-trippable Python JSON representations, normalizing negative zero. Fixed-point thickness is a three-place decimal string. Sort part records by ID and sort all object keys. Serialize without whitespace, use ASCII escapes, and hash with SHA-256. The fingerprint includes schema version, effective nesting input, material, stock identity and revision, and settings. It excludes filenames, import annotations, job name, draft revision, timestamps, and measured results. Equivalent geometry and settings therefore yield the same fingerprint across draft revisions within this schema. This format does not promise cross-version solver replay.

A short transaction locks the job, then the selected stock, to read one consistent draft. Native work runs after that transaction commits. The insert transaction rechecks both revisions under the same lock order. If an edit intervened, the run is retained as historical without attaching it as current. Later draft edits conservatively mark earlier revisions stale, including metadata-only edits. Stock revision changes, including archive, also invalidate the current result. The stored snapshot and result remain readable.

## Durability

The Compose named volume persists across ordinary restarts. It is local to the Docker host and is removed by volume deletion. Take PostgreSQL backups separately. Original DXF uploads remain temporary. The database holds normalized outlines and display/import metadata. Browser session storage can hold a working draft, while saved drafts and runs are read back from PostgreSQL.
