# Local demo readiness

Offcut is ready for a loopback-only, synthetic local demo. The verified workflow imports one DXF outline per part, plans one sheet or remnant, saves its validated geometry, records a simulated confirmation, reuses the remnant, and exports planning files. Offcut assumes one trusted local workspace. It has no authentication, tenant isolation, or public deployment configuration. Keep the PostgreSQL port and API on loopback.

## Capability inventory

| Capability | Status | Evidence |
| --- | --- | --- |
| C++ geometry inspection and Python bindings | Verified working | [Geometry and bindings](../packages/engine/src) · Fresh Release extension build and [Python geometry tests](../apps/api/tests/test_geometry.py) · C++ Release and ASan/UBSan |
| DXF import and units | Verified working | [Importer](../apps/api/offcut_api/dxf_import.py) · [Multipart tests](../apps/api/tests/test_dxf_upload.py) cover malformed files, unit retry, and upload spool cleanup · Chrome unit retry |
| Rectangular shelf baseline | Verified working | [Native shelf solver](../packages/engine/src/nesting.cpp) · [Nesting tests](../apps/api/tests/test_nesting.py) · Job 1 in the live demo |
| Contour-aware placement | Verified working | [Native contour search](../packages/engine/src/contour_search.cpp) · [Comparison tests](../apps/api/tests/test_comparison.py) · Measured interlock and work-limited partial layouts |
| Independent validation | Verified working | [Native validator](../packages/engine/src/layout_validation.cpp) · [Worker validation](../apps/api/offcut_api/worker_validation.py) · Demo rechecks both layouts through the compiled extension |
| Saved jobs and immutable runs | Verified working | [Job](../apps/api/offcut_api/jobs.py) and [run](../apps/api/offcut_api/runs.py) routes · [Run tests](../apps/api/tests/test_runs.py) · API restart and exact second-run reload |
| Rectangular stock inventory | Verified working | [Inventory API](../apps/api/offcut_api/stock.py) · [Inventory tests](../apps/api/tests/test_stock.py) · Live stock registration and Chrome edit/archive |
| Nominal remainder proposals | Verified working | [Proposal API](../apps/api/offcut_api/remnants.py) · [Remainder tests](../apps/api/tests/test_remnants.py) cover holes, containment, read-only behaviour, and area |
| Confirmed remnants and atomic consumption | Verified working | [Completion transaction](../apps/api/offcut_api/completions.py) · Live demo observes consumption and exact same-key replay · [Rollback and concurrency tests](../apps/api/tests/test_remnants.py) |
| Irregular nesting and multi-generation lineage | Verified working | [Stock containment](../packages/engine/src/contour_geometry.cpp) · Demo uses actual polygon area · [Three-generation API tests](../apps/api/tests/test_irregular_stock.py) and [Chrome lineage](../tests/web/irregular-stock.cjs) |
| Background execution, cancellation, leases and recovery | Verified working | [Worker](../apps/api/offcut_api/worker.py) and [lease queue](../apps/api/offcut_api/solve_queue.py) · [Operation](../apps/api/tests/test_operations.py) and [worker](../apps/api/tests/test_worker.py) tests · Live worker in demo |
| DXF, SVG, JSON and CSV | Verified working | [Export route](../apps/api/offcut_api/exports.py) · [Export tests](../apps/api/tests/test_layout_export.py) · Four parsed downloads for each live layout and four actual Chrome downloads |
| Reproducible benchmarks | Verified working | [Native CLI](../fixtures/run_nesting_comparison.py) · [Determinism smoke test](../apps/api/tests/test_benchmarks.py) · [Release run](../benchmarks/release-readiness/summary.md) |
| Approved UI integration | Verified working for core planning flows | [Approved reference](../reference/offcut-frontend) matched the pre-milestone commit · [Browser checks](../tests/web) exercised all ten workspace pages and the homepage. Layout measurements were checked at 1440 px and 390 px, with keyboard DXF upload at 390 px. |
| Scanner integration, live machine telemetry, NC/TAP/DNC, PDF setup, factory savings | Deliberately unsupported | The approved interface includes labelled examples and previews. Planning exports contain geometry and audit data for downstream review. |

## Architecture and input constraints

FastAPI serves the static HTML/CSS/JavaScript workspace and the API. There is no frontend build step. PostgreSQL holds drafts, stock revisions, immutable run snapshots, idempotent completions, and leased background operations. The worker supervises a subprocess that invokes the C++20 engine through pybind11. Independent native checks verify geometry before saving worker results and generating planning exports. [Architecture](architecture.md) · [Background operations](background-solves.md) · [Export contract](layout-exports.md)

Import accepts up to 5 MiB of ASCII DXF with one closed, straight-edge modelspace LWPOLYLINE in standard XY. It accepts declared millimetres or inches and requires an explicit choice when drawing units are absent. There are at most 1,024 vertices, including a repeated closing vertex. Coordinates must be finite and within ±1,000,000 mm. Nesting accepts one stock region, up to 64 part types and 256 instances, and rotations of 0° or an optional 90°. Contour search has tighter work and geometry limits, including 24 instances, and can return valid partial or empty layouts. Confirmed remnant stock requires a simple hole-free outline. Nominal proposals can contain holes, including where an imported retained piece can fit within a hole-bearing remainder. [DXF constraints](dxf-import.md) · [Nesting and precision](nesting.md) · [Remnant constraints](remnants.md)

## Run the isolated two-job demo

From the repository root, use a dedicated Compose project and port. The example uses [the local prerequisites](../README.md#run-locally).

```sh
uv --directory apps/api sync --locked
(
  set -e
  export POSTGRES_USER=offcut POSTGRES_PASSWORD=offcut_demo_local
  export POSTGRES_DB=offcut_demo_local OFFCUT_POSTGRES_PORT=55449
  export OFFCUT_DATABASE_URL=postgresql+psycopg://offcut:offcut_demo_local@127.0.0.1:55449/offcut_demo_local
  docker compose --project-name offcut-demo up -d --wait postgres
  trap 'docker compose --project-name offcut-demo stop postgres' EXIT
  apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port 8010
)
```

For an existing loopback PostgreSQL server, first create a separate UTF-8 database named `offcut_demo_*` and set `OFFCUT_DATABASE_URL` to it. Run the same Python command. The script migrates that database, starts a real worker and API, verifies readiness, and stops its own processes in a finally block. Each invocation creates unique records marked **SYNTHETIC DEMO**. Submission and simulated confirmation use replay keys. The script leaves database records and volumes intact.

1. Import `concave.dxf` and solve on a 100 × 100 mm sheet. Inspect the validated 600 mm² placement and the 9,400 mm² nominal remainder.
2. Review the retained component and record **simulated physical confirmation**. The demo checks that the parent is consumed, the child is available, and an identical confirmation returns the same child.
3. Import `remnant_arm.dxf` into a second job and nest on the child. The demo measured 4,000 mm² placed on 9,400 mm² of stock, or about 42.55% utilization.
4. Restart the API, reopen the second run, check lineage, and parse DXF, SVG, JSON, and CSV. To inspect the generated jobs interactively, start the [local API and frontend](../README.md#run-locally) with the same demo database URL and open a **SYNTHETIC DEMO** job.

## Observed verification

| Outcome | Check |
| --- | --- |
| Passing | Fresh temporary checkout and `uv --directory apps/api sync --locked --no-cache` compiled the engine and installed the locked API dependencies. `npm ci --prefix tests/web` installed the browser tooling. |
| Passing | PostgreSQL 14.18 with UTF-8, all eight Alembic migrations, 139 API tests, two full demo invocations, and a real connection failure returning structured HTTP 503. |
| Passing | CMake Release and combined AddressSanitizer/UndefinedBehaviorSanitizer Debug builds each passed the 26 native test cases. The new fixed cases check stock and part winding, translated source coordinates, and rejection as spacing increases for fixed placements. Existing native cases check precision, transforms, concave notches, intersections, and remainder area. Save/load and export geometry are also checked in the demo. |
| Passing | Chrome ran `test`, `test:persistence`, `test:background`, and `test:exports`. These cover loading, empty, stale and failed states, draft retention on revision conflict, completion retry after a lost response, and keyboard upload. |
| Passing | Failure tests verify queued and running cancellation, child and temporary directory cleanup, expired lease recovery, stale-attempt fencing, job edits or consumption after a worker claims a job, malformed DXF, incompatible stock, partial and empty layouts, and rejection of corrupt exports. |
| Initial failure, resolved locally | PostgreSQL initialized with the C locale alone used SQL_ASCII. Psycopg reported server version bytes and SQLAlchemy rejected them. Dedicated UTF-8 databases resolved the setup failure. The first sandboxed Catch2 download failed DNS resolution. The native Release build fetched the pinned archive successfully with network access. The sanitizer build used an existing copy of the same pinned Catch2 version. |
| Not run | Docker and Compose are unavailable here. The Compose path and the GitHub-hosted workflow were added or documented but were not observed running. The equivalent application checks ran locally against PostgreSQL 14.18. PostgreSQL 16.9 and the worker container remain unverified in this environment. |

Native configuration and sanitizer commands follow. Use an existing extracted Catch2 v3.8.1 source path with `-DFETCHCONTENT_SOURCE_DIR_CATCH2=...` when offline.

```sh
cmake -S packages/engine -B build/engine -DCMAKE_BUILD_TYPE=Release -DOFFCUT_BUILD_PYTHON=OFF -DOFFCUT_BUILD_TESTS=ON
cmake --build build/engine
ctest --test-dir build/engine --output-on-failure
cmake -S packages/engine -B build/sanitized -DCMAKE_BUILD_TYPE=Debug \
  -DOFFCUT_BUILD_PYTHON=OFF -DOFFCUT_BUILD_TESTS=ON \
  -DCMAKE_CXX_FLAGS='-fsanitize=address,undefined -fno-omit-frame-pointer' \
  -DCMAKE_EXE_LINKER_FLAGS='-fsanitize=address,undefined'
cmake --build build/sanitized
UBSAN_OPTIONS=halt_on_error=1 ctest --test-dir build/sanitized --output-on-failure
```

With a dedicated test database and a loopback API on port 8011, run the [API and Chrome test commands](../README.md#build-and-test). Start and stop local services using the [local service instructions](../README.md#run-locally).

## Benchmark evidence and remaining limits

The clean Release re-run at `f5d923b` measured five repetitions after two warm-ups on Clang 18.1.8 and arm64 macOS. Of 100 rows, 90 passed validation and 10 were shelf entries inapplicable to polygon stock. There were no invalid results or deadline stops. Contour gained 36 percentage points on interlocking, tied on four rectangular fixtures, trailed shelf by 1.34 points on mixed sizes and 1.17 on the larger fixture, and reached its geometry limit on the 25-instance fixture. Geometry hashes, stop reasons and utilization matched the prior benchmark. The report lists fallback recommendations separately. [Summary](../benchmarks/release-readiness/summary.md) · [JSON](../benchmarks/release-readiness/results.json) · [CSV](../benchmarks/release-readiness/trials.csv)

```sh
apps/api/.venv/bin/python fixtures/run_nesting_comparison.py --suite all \
  --warmups 2 --repetitions 5 --deadline-ms 300 --output benchmarks/generated/release-readiness
```

The slowest observed median native solve was 3.705 ms for slanted stock and stopped at the 2,000-evaluation cap. Independent plus internal validation was far smaller at a 0.026 ms median. Profile candidate generation and evaluation on that fixture and the construction-limited larger job before changing the work limits. The sample is synthetic and too small for tail-latency claims. Plans remain single-stock and bounded, production-grade parser isolation is unavailable, and confirmed inventory has no correction or reversal workflow.

## Milestone 11 verification

| Execution environment | Outcome |
| --- | --- |
| Local native | **Passing.** All 139 API tests passed on isolated PostgreSQL 14.18. The native Release and ASan/UBSan suites passed. Both demo modes passed. The external demo produced real background results after a worker restart, and re-reading its record after an API restart and a full API, worker and PostgreSQL shutdown/start returned the same saved run, inventory status, lineage and parsed exports. The worker suite exercised cancellation and expired leases. Chrome results above are from milestone 10. |
| Containerized | **Not run.** `docker compose version` failed because the Docker CLI was missing. The shared application image, PostgreSQL 16.9, external demo, worker and API restart, full stack restart, and browser connection to the container were not exercised locally. YAML parsing verified the configuration structure. [Exact Compose commands](container-demo.md) |
| Hosted CI | **Unverified at `08ff64fa31a5678d9a9497114b0dfb5018fc0c1f`.** GitHub CLI had no authenticated session, and the unauthenticated Actions API request for this SHA returned HTTP 404. No hosted run or tested SHA could be obtained. The [workflow](../.github/workflows/verify.yml) adds sanitizer and persistent Compose smoke checks. |

Native verification used a dedicated UTF-8 `offcut_demo_*` database, a separate `offcut_test_*` database, the existing locked environment, and the following commands. The API and worker ran in separate host processes for the two external-mode commands.

```sh
uv --directory apps/api run --locked alembic upgrade head
uv --directory apps/api run --locked python -m pytest
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port 8010
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port 8011 --record "$demo_dir/result.json"
apps/api/.venv/bin/python tests/e2e/two_job_demo.py --port 8011 --verify "$demo_dir/result.json"
```

The local demo recommendation and the manufacturing and geometry limits above still apply. The milestone 10 benchmark artifacts remain the measured evidence for solver behavior.

## Milestone 16 integrated acceptance

**Ready for a guided local demo with named limits.** The current workflow passed in Chrome on the host and against the isolated Compose stack. Hosted CI for the updated revision remains unverified. Offcut remains a local planning tool. Physical confirmation is a separate inventory action, and its exports are planning artifacts.

| Milestone | Status and evidence |
| --- | --- |
| 12 · First-time demo | **Implemented and verified.** `e01f610` added the [walkthrough](demo-walkthrough.md), repository-owned synthetic DXFs and the [browser driver](../tests/web/demo-walkthrough.cjs). The original walkthrough and the integrated mode both passed with a real worker. |
| 13 · Native bottleneck | **Implemented and verified for the recorded revisions.** `965ca9c` retained the search-only rectangle overlap shortcut. The [raw archive](../benchmarks/rectangle-overlap/raw-results.json.gz) and [report](../benchmarks/rectangle-overlap/README.md) record clean baseline `e01f610` and optimized `965ca9c`, matching fixtures and limits, and validation for all 3,776 applicable paired-suite and follow-up rows. All 960 fixed-work trial pairs matched except timing. The 2 ms wall-clock comparison is separate and includes a lower-result outlier. No benchmark rerun was needed. |
| 14 · Placement diagnostics | **Implemented and verified.** `dd6c191`, `61a7298`, and `c97e69d` deliver bounded native evidence through the [worker validation path](../apps/api/offcut_api/worker_validation.py) to the [diagnostics panel](../apps/web/placement-diagnostics.js). The API and Chrome tests verified rejection without a saved result, persisted canonical IDs, keyboard selection, and correct highlighting after reload. |
| 15 · Saved-job stock comparison | **Implemented and verified.** `138bbef` and `553bebe` group existing queued solves and add explicit selection in the workspace. The [API tests](../apps/api/tests/test_stock_comparisons.py) cover ranking, edited jobs and changed or consumed stock, cancellation, idempotent retries, candidate failure, and preserved inventory. Chrome also verified inspection, draft selection, and explicit save. |

### Integrated scenario

Chrome registered 100 × 140 mm and 100 × 150 mm synthetic sheets. It imported both interlocking DXFs, saved the first job, submitted the comparison, reloaded, and opened the recommended layout. Both candidates placed 2 of 2 parts. The smaller sheet ranked first at 71.43% utilization versus 66.67%. Selecting and saving it preceded a normal background solve and review of the 4,000 mm² nominal remainder.

The browser completed an explicitly simulated physical confirmation. The parent became consumed and the child remained available with the correct lineage. Reopening and exporting the original comparison showed the historical result and the consumed status, with its original job revision, stock geometry, placements, and fingerprint intact.

In a fresh browser context, the second job loaded the retained piece and imported the 100 × 40 mm sample part. The comparison recommended the remnant at 100% utilization over the 100 × 150 mm sheet at 26.67%. The browser selected and saved it, submitted a background solve, reloaded solve operations, and reopened the result. It downloaded DXF, SVG, JSON, and CSV. Parsers cross-checked stock and part coordinates in DXF and SVG and manifest IDs and area in CSV against the JSON audit.

### Evidence by environment

| Check | Outcome |
| --- | --- |
| Native and API | **Passed.** CTest passed, and all 144 tests passed against isolated PostgreSQL 14.18. Native solver code was unchanged. |
| Browser | **Passed after a fix.** A long synthetic saved-job name made the Solver settings picker 1,688 px wide at a 390 px viewport. `2cea33c` bounds the existing control and adds a long-name regression. The integrated and original walkthroughs, stock comparison, background, diagnostics, persistence, export and core Chrome checks passed. |
| Worker and persistence | **Passed.** The existing bounded API demo passed, including API restart, saved-run reload, lineage, and exports. Existing integration tests covered lease and cancellation behavior, idempotency, stale choices, and invalid-output rejection. |
| Container execution | **Passed.** A clean arm64 image build of `2cea33ce60676cd87047ce18508d885f58f8db1f` used Docker Engine 29.9.3, Compose v5.7.0 and PostgreSQL 16.9. The explicit migration, readiness check, bounded API demo, full stack restart and recheck, and integrated Chrome scenario passed. Application image `sha256:c562a384f54131105ad1456858e616d646048e6e25a5c78a332c6c1814e3f468`. The isolated stack stopped cleanly and retained volume `offcut-m16-1795668406_offcut_postgres`. [Compose commands](container-demo.md) |
| Hosted CI | **Unverified for the fixed revision.** The previous hosted run at `6937826` passed native, API, sanitizer, and Compose checks, then failed the Solver settings overflow assertion. The local reproduction and fix close that defect in local checks. [Previous hosted run](https://github.com/bhumi6633/offcut/actions/runs/44460377434) |
| Performance | **Reviewed existing evidence.** No new timing claims. The recorded comparison used one machine and synthetic workloads. |

Run the integrated browser scenario against an isolated API and real worker from the repository root. Omit `OFFCUT_DEMO_COMPARE_STOCK` to run the original walkthrough.

```sh
OFFCUT_URL=http://127.0.0.1:8000 OFFCUT_DEMO_COMPARE_STOCK=1 node tests/web/demo-walkthrough.cjs
```

## Frontend interaction audit

Audited the homepage and ten workspace pages in Chrome at 1440 px and 390 px. The first pass inventoried visible links, buttons, input fields, selects, text areas, and controls in the rendered page. The regression opens the dialogs, activates navigation and changed controls, checks visible outcomes, and monitors console errors and failed resources.

| Page or shared controls | Observed behavior and disposition |
| --- | --- |
| Homepage | Camera presets and tour controls belong to the synthetic presentation. The About and Get Started dialogs could receive keyboard focus while closed because opacity and pointer-event styles only affected appearance and clicks. Closed and covered dialogs are now inert. Enter, Escape, nested navigation, and focus restoration are covered. |
| All workspace pages | The visible desktop **System Status** button had no action. It now checks the existing readiness route and reports loading, API/database readiness, or failure. The left-rail mock tools are disabled and labelled preview only. Primary and section links navigate, including the CNC link at 390 px. The existing responsive design hides the rail and status button at narrow widths. |
| Nesting workspace | DXF picker and drop, unit retry, imported part selection, layout generation, drafts, stock selection, and comparison work. Saving and comparison require an eligible job or stock as indicated in the respective panels. The sample controls for mirroring, rotating, locking, clearing, and common-line alignment are labelled preview only. |
| Part inspector and yield | Imported geometry, saved-placement inspection, and nominal remainder review work with the relevant import or saved result. Prototype edits and the sample inventory toggle are disabled and labelled preview only. Actual inventory changes use explicit remnant confirmation. |
| Layout comparison | Layout previews, strategy selection and apply work with configured inputs. A stale comparison cannot overwrite changed inputs. |
| Solver settings and convergence | Saved-job selection, submit, refresh, retry, cancellation, result navigation, and validation-evidence selection were exercised in the existing suites. A solve needs a saved job. Placement diagnostics need a failed operation with retained evidence. |
| Stock library, registration, and reports | Stock filtering, registration, edit, archive, job selection, and retained-stock lineage work. Confirmation requires a saved eligible result and physical confirmation. The scanner form, recalibration, and mesh controls are clearly marked unavailable. Savings and reports displays sample data. |
| Cut simulation | Play/pause, speed, and Rapids work on the synthetic animation. Projection changes, fit, step transport, and the other layer toggles are labelled preview only. |
| Post-processor and G-code | The **Find** field previously left all 18 sample rows visible because it had no filter. It now filters case-insensitively, reports no matches, and restores all rows when cleared. Configuration opened a CSS overlay that ignored Escape, and **Apply and Re-generate** closed it without changing the sample. The inspector now opens as a keyboard-dismissable dialog with read-only controls and explains that configuration, post export, and code generation are unavailable. NC/TAP, DNC, and setup PDF remain unavailable. DXF, SVG, JSON, and CSV are supported from a validated saved layout. |

The browser interaction tests passed on source `4e5a3ab7695f53680fd36b325231c39289dd9ad2`. The local browser suites passed for core/import, nesting, comparison, persistence, background operations, validation diagnostics, layout exports, and saved-job stock comparison. The real worker-backed synthetic two-job walkthrough passed with comparison, reload, remnant reuse, and parsing of all four exports. Test records used separate databases. The browser reports a missing favicon, and failure-path tests deliberately exercise failed requests.

The local Compose image built, the documented migration command completed, and the API, PostgreSQL 16.9, and worker started using the existing project volume. The app remains available at `http://127.0.0.1:8010/`. Hosted CI was not run for the interaction changes. Earlier hosted and performance evidence applies to its recorded revisions.
