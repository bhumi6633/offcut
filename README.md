# Offcut

How parts are arranged on sheet metal affects how much material a job uses. What happens after the cut matters, too. A usable leftover needs an identifiable shape, material, thickness, and location so it can be found and planned around on a later job.

I observed a laser-cutting workflow at a metal fabrication shop and became interested in how software could help plan part layouts and track reusable leftovers. I built Offcut to bring those two decisions into the same workflow.

Offcut imports supported DXF profiles, evaluates nesting layouts, compares compatible stock, preserves saved results, and tracks confirmed remnants for reuse.

[![Two interlocking parts placed on a sheet in the Offcut canvas, with recorded stock and utilization above the layout](docs/images/solved-layout.webp)](https://github.com/bhumi6633/offcut/releases/download/offcut-demo-v4/Offcut-demo-v4.mp4)

*An independently validated contour layout on synthetic 100 × 140 mm stock.*

**[Watch the 3-minute demo](https://github.com/bhumi6633/offcut/releases/download/offcut-demo-v4/Offcut-demo-v4.mp4)** (MP4). V4 follows two synthetic jobs from DXF import through a simulated physical confirmation and reuse of the retained piece.

[Reproduce the two-job browser walkthrough](docs/demo-walkthrough.md)

[Run locally](#run-locally) · [Architecture](docs/architecture.md) · [Benchmarks](benchmarks/README.md) · [Verification evidence](docs/release-readiness.md)

## From part outline to reusable stock

1. **Import and configure.** Open an ASCII DXF in the workspace, inspect its outline and dimensions, and set quantities, allowed 0° or 90° rotations, part spacing, and stock-edge margin. Choose manual sheet dimensions or compatible inventory, then save a job revision.
2. **Solve and inspect.** Submit the saved job to the background worker and follow its status. On rectangular stock, compare a shelf baseline with the bounded contour search. Inspect the selected instance, position, and rotation on the validated result. The canvas supports zoom, Fit Bed, and an angled display of the same planning geometry. Rejected results with available diagnostics can be inspected separately.
3. **Compare stock.** Evaluate up to five available candidates with compatible material and thickness. Review their layouts and placed counts, then explicitly apply a candidate to the draft and save. Evaluating or selecting stock leaves inventory unchanged.
4. **Confirm and reuse.** Preview the nominal remainder, which is a geometric estimate. Physical confirmation records what was actually retained, consumes the parent, and creates usable stock with a link to its source run. A later job can load that piece and solve against its recorded outline.
5. **Reopen and export.** Open a saved or historical run with its original inputs and geometry. Download DXF layout geometry, an SVG preview, a JSON audit, or a CSV placement manifest.

![Shelf baseline and contour result cards with placement counts and utilization for the same sheet](docs/images/baseline-and-contour.webp)

*The two strategies share the same inputs. The shelf uses bounding boxes. The contour search evaluates the actual outlines.*

## What the two-job example shows

The synthetic interlocking profiles use one instance each, no rotation, and zero spacing and stock-edge margin. On the 100 × 140 mm sheet, the shelf places **1 of 2** parts at **45.71%** utilization. Contour places **2 of 2** at **71.43%**.

![Compatible sheets ranked side by side, both with two placed parts and utilization of 71.43% and 66.67%](docs/images/stock-ranking.webp)

*The 100 × 140 mm sheet ranks first among the evaluated candidates. It fits both parts in less stock area than the 100 × 150 mm sheet.*

### From nominal remainder to the second job

The selected sheet leaves a nominal **4,000 mm²** region. After an explicitly simulated physical confirmation, the demo records the parent as consumed and the retained piece as available. The second job uses the recorded 4,000 mm² piece and places one part on it. These values describe the synthetic example. [Inputs, steps, and expected outcomes](docs/demo-walkthrough.md)

![Sheet with orange placed parts and a cyan nominal remainder that requires physical confirmation](docs/images/nominal-remainder.webp)

*The nominal region is a proposal. Registration is a separate confirmation of a usable physical piece.*

![Stock generation history showing the consumed parent and the available retained piece with a source run link](docs/images/stock-lineage.webp)

*Lineage connects the retained piece to its parent and recorded layout.*

![Validated second-job layout on the recorded rectangular remnant, with one part placed](docs/images/remnant-reuse.webp)

*The second job solves against the confirmed remnant’s recorded outline and area.*

## How it is built

```mermaid
flowchart LR
    UI["Static HTML, CSS, JavaScript"] --> API["FastAPI"]
    API <--> DB[("PostgreSQL")]
    DB <-->|Durable queue and results| Worker["Background worker"]
    Worker --> Search["C++20 shelf and contour search"]
    Worker --> Validator["Independent native validator"]
    API --> Validator
```

The browser and FastAPI share an origin. The API imports geometry, manages stock and job revisions, and serves exports. The C++20 engine is built with CMake and exposed to Python through pybind11. PostgreSQL stores job revisions, stock lineage, solve operations, and immutable run snapshots.

A worker claims an operation through a lease and runs the native search in a subprocess. After a worker restart, eligible work can be retried once its lease expires. Search tries to place parts within its budget. The validator independently reconstructs placements from the recorded inputs and checks containment, overlap, spacing, and accounting before a result can be saved. Exports use the saved snapshot, including for historical runs. [Architecture](docs/architecture.md) · [Background recovery](docs/background-solves.md) · [Snapshots and revisions](docs/persistence.md)

### Benchmarks and verification

The [synthetic benchmark report](benchmarks/release-readiness/summary.md) records fixed budgets, warm-ups, repeated trials, separate solve and validation timings, and stop reasons on a specified native Release build. Contour improved the interlocking fixture, tied on several fixtures, and placed less on some budget-limited cases. The [rectangle-overlap profiling report](benchmarks/rectangle-overlap/README.md) records paired revisions and layout equivalence under fixed work. These measurements cover synthetic workloads on the recorded machines.

The [GitHub Actions workflow](.github/workflows/verify.yml) covers native Release tests, ASan/UBSan, PostgreSQL/API integration, Chrome workflows, and a bounded Compose demo. The [recorded hosted run](https://github.com/bhumi6633/offcut/actions/runs/45758271249) passed on revision `7a611b8`. [Readiness evidence](docs/release-readiness.md) records the tested revisions, browser coverage, and persistence checks across restarts.

## Run locally

### Docker Compose

Install Docker with Compose v2. From the repository root, keep an existing `.env` or copy the example for a new local database. The example settings bind to loopback.

```sh
test -f .env || cp .env.example .env
docker compose build api
docker compose up -d --wait postgres
docker compose run --rm migrate
docker compose up -d --no-build --wait api worker
```

Open `http://127.0.0.1:8000/` with the example configuration, or use your configured `OFFCUT_API_PORT`. Check `/ready` for API and database readiness. Run `docker compose stop` to stop the services and retain the database volume. [Isolated Compose demo and troubleshooting](docs/container-demo.md)

### Host development

Install Python 3.12, uv, CMake 3.20+, and a C++20 compiler. With the example `.env`, start PostgreSQL through Compose or point `OFFCUT_DATABASE_URL` to your own local PostgreSQL database. From the repository root:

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

### Run background solves

In a second terminal, export the same `.env` from the repository root and start the worker. The Compose route already starts it.

```sh
set -a
. ./.env
set +a
uv --directory apps/api run --locked python -m offcut_api.worker --concurrency 1
```

Stop the host API and worker with Ctrl-C in their terminals. Stop the Compose database with `docker compose stop` to keep its saved data.

## Current scope

- DXF import accepts one closed, straight-segment modelspace `LWPOLYLINE` in ASCII DXF. Declared millimetres and inches are supported. Unitless drawings require a choice. Curves, holes, extra entities, and binary DXF are outside the import contract. [DXF contract](docs/dxf-import.md)
- The contour search is bounded. Partial results can be valid, and search can miss a feasible placement. Polygon nesting supports confirmed stock with a supported simple outline. [Nesting](docs/nesting.md) · [Irregular stock](docs/irregular-stock.md)
- The app is for local planning. Layout exports and angled views describe geometry. Toolpath generation, kerf compensation, scanner ingestion, and machine control are outside the working workflow. [Export contract](docs/layout-exports.md) · [Remnant confirmation](docs/remnants.md)
