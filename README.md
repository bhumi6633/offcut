# Offcut

Offcut helps fabricators plan where flat sheet-metal parts fit before a cut. Import part outlines from DXF, compare shelf and contour layouts on one rectangular sheet, or nest on a confirmed remnant. The native engine checks each placement independently of the search. Saved runs can be exported as DXF, SVG, JSON, or CSV planning files.

A nominal remainder estimates the material left by a layout. Only a physical confirmation consumes stock and registers a usable piece. The scanner, machine telemetry, and machine output shown in the design are previews or unavailable.

[Quickstart](#run-locally) · [Two-job browser walkthrough](docs/demo-walkthrough.md) · [Architecture](docs/architecture.md) · [Measured benchmarks](benchmarks/release-readiness/summary.md) · [Current limits](docs/release-readiness.md#benchmark-evidence-and-remaining-limits)

## Run locally

For an all-container setup, use the [isolated Compose demo](docs/container-demo.md). The commands below run the application on the host.

Install Python 3.12, uv, CMake 3.20 or newer, a C++20 compiler, and Docker Compose. From the repository root:

```sh
test -f .env || cp .env.example .env
set -a
. ./.env
set +a
docker compose up -d --wait postgres
uv --directory apps/api sync --locked
uv --directory apps/api run --locked alembic upgrade head
uv --directory apps/api run --locked python -m uvicorn offcut_api.web:app --host 127.0.0.1 --port 8000
```

The example credentials are local placeholders. For an existing PostgreSQL server, set `OFFCUT_DATABASE_URL` to a `postgresql+psycopg://` URL for an empty Offcut database and run the same migration and start commands. The stateless inspection, import, and nesting endpoints can run without PostgreSQL. Persistence endpoints and `GET /ready` require PostgreSQL.

If upgrading from a previously installed engine, refresh and rebuild it with:

```sh
uv --directory apps/api sync --locked --reinstall-package offcut-engine --refresh-package offcut-engine
```

In another terminal, submit the 100 × 60 mm sample:

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
curl -fsS -H 'Content-Type: application/json' \
  --data-binary @fixtures/rectangle.json \
  http://127.0.0.1:8000/api/geometry/inspect
```

Expect 6,000 mm², bounds from (0, 0) to (100, 60) mm, and 4 vertices. The local API serves OpenAPI docs at `http://127.0.0.1:8000/docs`. Open `http://127.0.0.1:8000/` for the static frontend. The same local server serves the API. To run the API alone, use `offcut_api.main:app` in the Uvicorn command.

Stop Uvicorn and the worker with Ctrl-C in their terminals. Run `docker compose stop` to stop the local containers while retaining database volumes. Use a UTF-8 PostgreSQL database.

## Verify the local demo

Follow the [two-job browser walkthrough](docs/demo-walkthrough.md) to try the workflow yourself. For automated API and worker verification, run the [isolated two-job demo](docs/release-readiness.md#run-the-isolated-two-job-demo) to import, solve, inspect, simulate a retained-piece confirmation, reuse the remnant, and parse four planning exports. The [release-readiness report](docs/release-readiness.md) lists the verified capabilities, benchmark measurements, and limits.

## Import a DXF part

From the homepage, open **About Offcut → Try It Now → Import DXF Part Files**. In the workspace, click **Import Profile (DXF)** or drop a file on that control. For a unitless file, choose millimetres or inches and select **Retry import**. Select a part in the queue to view its outline, then open **Part inspector** for measurements. Imported parts and selection persist in session storage for the current tab. Closing the tab normally clears that temporary state.

To use the API directly, send one multipart `file` field. Try the 100 × 60 mm rectangle and the unitless fixture. The unitless fixture returns `missing_units` until you resend the same file with `units=mm` or `units=in`.

```sh
curl -fsS -F 'file=@fixtures/dxf/rectangle.dxf' http://127.0.0.1:8000/api/parts/import-dxf
curl -sS -F 'file=@fixtures/dxf/unitless.dxf' http://127.0.0.1:8000/api/parts/import-dxf
curl -fsS -F 'file=@fixtures/dxf/unitless.dxf' -F 'units=mm' http://127.0.0.1:8000/api/parts/import-dxf
```

Use an ASCII DXF with exactly one closed modelspace `LWPOLYLINE`, straight segments, standard XY extrusion, zero elevation and thickness, and zero bulges and widths. Additional modelspace entities, including annotations and additional outlines, cause the import to fail. Binary DXF and other geometry types are unsupported. Offcut accepts declared millimetres and inches and applies exactly 25.4 mm per inch. For a missing or unitless declaration, supply `units` explicitly. The selection cannot override declared units.

The API returns the normalized outline in CAD coordinates (Y up), native area and bounds, width, height, vertex count, source origin and applied translation, unit metadata, and warnings. It accepts up to 5 MiB per file and 1,024 vertices including any repeated closing vertex. Import is temporary. Durable storage and production-grade parser isolation are future work. The importer handles one outline per file.

See the [DXF API contract](docs/dxf-import.md) for all limits and error codes.

## Try a baseline layout

1. Import `fixtures/dxf/rectangle.dxf` in the nesting workspace and change its quantity to 4.
2. Enter a sheet width of 210 mm, height of 130 mm, edge margin of 5 mm and part spacing of 0 mm. Leave 90° rotation unchecked.
3. Select **Generate baseline layout**. Expect four placed instances, 24,000 mm² of placed polygon area and about 87.91% utilization.
4. Select a polygon and open **Inspect placement** to see its ID, position and rotation. Changing a quantity, outline or sheet setting marks the displayed layout as a previous result until you generate again.

The baseline uses bounding-box shelves, including for concave outlines. It does not generate cutting paths or calculate scrap or reusable remnants. A partial or empty result means this baseline placed fewer instances than requested. Settings, selection and the last layout are temporary session storage for the current browser tab.

See the [nesting algorithm, validator, limits and API contract](docs/nesting.md).

## Compare shelf and contour layouts

1. Import `fixtures/dxf/interlocking_a.dxf` and `fixtures/dxf/interlocking_b.dxf`. Leave each quantity at 1 and rotation disabled.
2. Set the workspace sheet to 100 × 100 mm, with zero edge margin and spacing. Open **Compare nesting strategies**, then select **Run comparison**.
3. Shelf places one part at 64% utilization. Contour places both at 100%, with the second at (40, 40) mm. Select either validated candidate and choose **Apply to workspace**. Select a polygon and open **Inspect placement** for its position and rotation.

The bounded contour search can stop early or miss placements. The recommendation ranks validated layouts by placed area, placed count, then occupied height. The shelf wins an exact tie. If both strategies place the same parts on the same sheet, their utilization is equal.

Run the synthetic fixture suite directly against the compiled Release engine. [Benchmark methodology and commands](benchmarks/README.md)

```sh
uv --directory apps/api sync --locked
apps/api/.venv/bin/python fixtures/run_nesting_comparison.py --suite all --warmups 2 --repetitions 7 --output benchmarks/generated/local
```

## Save a planning job

1. Open **Stock library → Register sheet** and enter a unique stock code, material grade, thickness, rectangular dimensions, and optional location and notes.
2. In the nesting workspace, import parts, set quantities and constraints, and name the draft under **Saved jobs**. Enter matching material and thickness, find compatible sheets, and select one or keep manual dimensions.
3. Save the job, then choose **Solve saved job**. Use **Compare shelf and contour** to save both validated strategies and the recommendation. Pick a recorded strategy to display and inspect it in the existing workspace.
4. Reload the browser or restart the API. Open the job from the saved list, then open a recorded run. Draft edits and stock revisions make old runs historical. Opening one shows recorded geometry and metrics while retaining the current draft.

Saving a plan does not reserve, consume, or cut stock. The Compose volume survives ordinary restarts. Volume deletion removes its contents, and backups are separate. Authorization is required before multi-user deployment. [Persistence, revision and snapshot contract](docs/persistence.md)

## Review and confirm retained material

Apply the latest migration with `uv --directory apps/api run --locked alembic upgrade head`. Register a 200 × 100 mm rectangular sheet, import `fixtures/dxf/rectangle.dxf`, and save and solve a one-part job against that sheet with zero margin and spacing. Open **Inspect placement → Preview nominal remainder → Review retained pieces**. The nominal area is 14,000 mm². Accept a hole-free region or import and align a measured DXF subset. For example, `fixtures/dxf/interlocking_b.dxf` at (100, 0) mm occupies 3,600 mm² of that nominal material.

Only select **Confirm cut and register retained pieces** when the actual cut and usable physical pieces match the attestation. Each child needs a unique stock code. Zero retained pieces is also supported. After confirmation, the Stock library shows the consumed parent and available child records with source-run lineage. Do not use nominal geometry as a physical measurement. There is no correction or reversal workflow in this milestone.

The PostgreSQL and Chrome test commands below include proposal, validation and confirmation. [Geometry, transaction and idempotency contract](docs/remnants.md)

## Nest on a confirmed remnant

Apply the latest Alembic migration. In **Stock library**, find an available confirmed remnant and select **Load to nest bed**. The workspace shows its polygon and actual area. Import parts, save a materially compatible job, and select **Solve saved job**. The comparison page marks the shelf baseline unavailable for polygon stock and shows the validated contour result when one is available.

Reopen the saved run to see its recorded outline and placements. Use **Inspect placement → Preview nominal remainder** and the existing confirmation workflow to register another generation. **View stock generation history** shows the parent chain and each child's origin in its parent. [Stock-local coordinates, search limits and API](docs/irregular-stock.md)

## Run background solves

Start the API and apply migrations as above. In a separate terminal with the same `OFFCUT_DATABASE_URL`, start a worker:

```sh
uv --directory apps/api run --locked python -m offcut_api.worker --concurrency 1
```

For a containerized worker, configure `OFFCUT_CONTAINER_DATABASE_URL` and follow the [shared image build, migration, and startup steps](docs/container-demo.md).

Save a job, then open **Solve in background** from the workspace or use **Solver settings**. Choose a saved job revision and submit. **Convergence & workers** shows actual operation state, elapsed time, available work counters, cancellation, and a read-only link to validated results. Navigating away leaves work running. An interrupted submission must be retried with its original key. [Operation states, deadlines and recovery](docs/background-solves.md)

## Compare stock for a saved job

Use **Compare stock** in the workspace to evaluate up to five compatible available sheets or remnants. Inspect the ranked saved layouts, choose a result for the draft, and save explicitly. The comparison is advisory and leaves inventory unchanged. [Eligibility, ranking, and revision checks](docs/background-solves.md#compare-stock-for-a-saved-job)

## Download a saved layout

Open a saved run, select its recorded strategy if it contains a comparison, and choose **Layout exports**. Available formats are DXF geometry, SVG preview, JSON audit, and CSV placement manifest. Historical layouts retain their original stock and placement geometry. [Export contract, commands, and sample artifacts](docs/layout-exports.md)

## Build and test

Build a standalone engine wheel, run the C++ tests, and exercise the API against the installed native extension:

```sh
uv build --wheel packages/engine --out-dir dist
cmake -S packages/engine -B build/engine -DOFFCUT_BUILD_PYTHON=OFF -DOFFCUT_BUILD_TESTS=ON
cmake --build build/engine
ctest --test-dir build/engine --output-on-failure
uv --directory apps/api run --locked python ../../fixtures/generate_dxf.py
uv --directory apps/api run --locked python -m pytest
```

See [the polygon contract](docs/geometry.md) and [the repository architecture](docs/architecture.md).

With Offcut running locally, use Node.js 20 or newer and Chrome to run the frontend regression checks:

```sh
npm ci --prefix tests/web
npm --prefix tests/web test
```


### PostgreSQL integration checks

Use a separate test database. The test suite applies migrations to the test target, never resets it, and skips PostgreSQL cases when `OFFCUT_TEST_DATABASE_URL` is unset. With the Compose service running and `.env` exported as above:

```sh
docker compose exec -T postgres createdb -U "$POSTGRES_USER" offcut_test_local
export OFFCUT_TEST_DATABASE_URL="${OFFCUT_DATABASE_URL%/*}/offcut_test_local"
uv --directory apps/api run --locked python -m pytest
```

Use a new database name beginning with `offcut_test_` for an empty-database run. For the browser persistence suite, start a second API pointed at that isolated database:

```sh
OFFCUT_DATABASE_URL="$OFFCUT_TEST_DATABASE_URL" uv --directory apps/api run --locked python -m uvicorn offcut_api.web:app --host 127.0.0.1 --port 8001
```

In another terminal:

```sh
OFFCUT_URL=http://127.0.0.1:8001 npm --prefix tests/web run test:persistence
OFFCUT_URL=http://127.0.0.1:8001 npm --prefix tests/web run test:exports
```


With the API on the isolated test database and the separate worker stopped, the background browser suite starts a controlled worker for its own operation:

```sh
OFFCUT_URL=http://127.0.0.1:8001 OFFCUT_TEST_DATABASE_URL="$OFFCUT_TEST_DATABASE_URL" npm --prefix tests/web run test:background
```
