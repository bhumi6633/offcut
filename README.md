# Offcut

**Plan sheet-metal layouts. Put the leftovers back to work.**

Cutting the parts is only part of the problem. The next question is what to do with the metal left behind.

After watching a laser-cutting workflow at a fabrication shop, I became interested in both decisions: how parts fit onto a sheet, and how a usable offcut could become stock for the next job.

I built Offcut to connect those decisions. It imports supported DXF profiles, compares how they fit on compatible stock, and preserves the plan. After a physical confirmation, the retained piece has a recorded outline and a source layout, so it can be planned around again.

## Demo

[![Offcut’s canvas showing two interlocking parts placed on a sheet](docs/images/solved-layout.webp)](https://github.com/bhumi6633/offcut/issues/2)

**[Watch the 3-minute demo](https://github.com/bhumi6633/offcut/issues/2)** · [Download video](https://github.com/bhumi6633/offcut/releases/download/offcut-demo-v4/Offcut-demo-v4.mp4)

Two synthetic jobs show how a saved layout becomes a retained piece through simulated confirmation, and how that same piece becomes stock for the next job.

<details>
<summary>Play on this page</summary>

https://github.com/user-attachments/assets/57f03a4e-fbae-48ae-b232-681d353dac77

</details>

## What you can do

| Capability | What it helps you decide |
| --- | --- |
| Import supported DXF outlines and set quantities, allowed rotations, spacing, and edge margin | Check the geometry and constraints before committing to a job. |
| Compare shelf and contour layouts on rectangular stock | See whether fitting the actual outlines places more parts than the bounding-box baseline. |
| Solve in the background and inspect the results | Leave the workspace while the worker runs. Inspect a placed instance or review available diagnostics for a rejected layout. |
| Evaluate compatible sheets and remnants | Compare up to five available candidates and explicitly save the stock you choose. |
| Confirm retained pieces and follow their lineage | Record usable stock and trace it back to the parent sheet and saved layout. |
| Reopen saved results and export DXF, SVG, JSON, or CSV | Review a recorded layout or hand off geometry, a preview, an audit, or a placement manifest. |

## One sheet, two jobs

The first job has two interlocking parts. On a 100 × 140 mm sheet, the shelf baseline places one. Contour search fits both. The next decision is which sheet to use. Both compatible candidates fit both parts, so the 100 × 140 mm sheet ranks first among the evaluated candidates because it uses less stock area. Comparing or selecting a candidate leaves inventory available.

![Stock comparison cards with both parts placed at 71.43% and 66.67% utilization](docs/images/stock-ranking.webp)

| Decision | Recorded result |
| --- | --- |
| Shelf versus contour on 100 × 140 mm | Shelf places 1 of 2 at 45.71%. Contour places 2 of 2 at 71.43%. |
| Compare 100 × 140 mm and 100 × 150 mm | Both place 2 of 2, at 71.43% and 66.67% respectively. |
| Plan the next job | The first layout leaves a nominal 4,000 mm² region. The second job places one part on the recorded piece. |

*These are synthetic interlocking fixtures with zero spacing and zero edge margin. Physical confirmation is simulated.*

Utilization divides the area of the placed profiles by the stock area. That makes two numbers useful when comparing sheets: how many parts fit, and how much stock those parts occupy. The second job uses the retained outline as its stock boundary.

The nominal remainder is a geometric estimate. The confirmation step records which piece was actually retained, marks the parent as consumed, and gives the retained piece its own stock record. The second job loads this record and solves against its outline and area.

![Validated second-job layout with one part placed on the recorded 4,000 square millimetre remnant](docs/images/remnant-reuse.webp)

<details>
<summary>More screenshots</summary>

- [Baseline and contour layouts](docs/images/baseline-and-contour.webp)
- [Nominal remainder before confirmation](docs/images/nominal-remainder.webp)
- [Consumed parent and available retained piece in stock lineage](docs/images/stock-lineage.webp)

</details>

## Under the hood

| Layer | Responsibility |
| --- | --- |
| Static HTML, CSS, and JavaScript | Imports, canvas interaction, job configuration, and result inspection. |
| FastAPI | DXF parsing, job and stock operations, and export endpoints. |
| C++20 engine via pybind11 | Polygon geometry, shelf and contour search, and independent placement validation. |
| PostgreSQL and a background worker | Durable operations, immutable run snapshots, and stock inventory and lineage. |

```mermaid
flowchart LR
    Browser["Browser workspace"] --> API["FastAPI"]
    API <--> DB[("PostgreSQL")]
    DB <-->|Claims and results| Worker["Background worker"]
    Worker --> Search["Native layout search"]
    Worker --> Check["Independent validator"]
    API --> Check
```

**Independent validation.** Search can stop when it reaches a budget. A separate native validator reconstructs placements against the recorded inputs and checks containment, overlap, spacing, and accounting. A partial layout can still be geometrically valid. A rejected layout stays out of saved results and exports.

**Immutable saved results.** Each run records the submitted job, stock, and solve settings. Later edits leave that snapshot intact, so reopening or exporting a historical run uses the geometry that was actually evaluated.

**Durable jobs and stock lineage.** The worker claims queued work through a lease. If it stops, eligible work can be retried when the lease expires. Retained-material confirmation records parent consumption and child stock in one transaction, letting a later job trace its stock to the verified plan.

## Run locally

Install Docker with Compose v2. From the repository root, use an existing `.env` or copy the example for a new local database.

```sh
test -f .env || cp .env.example .env
docker compose build api
docker compose up -d --wait postgres
docker compose run --rm migrate
docker compose up -d --no-build --wait api worker
```

Open `http://127.0.0.1:8000/` with the example settings, or use your configured `OFFCUT_API_PORT`. Run `docker compose stop` to stop the services and keep the database volume.

[Host development](docs/architecture.md#run-the-app-on-the-host) · [Container runbook and troubleshooting](docs/container-demo.md)

## Scope and further reading

DXF import supports one closed, straight-segment modelspace polyline in ASCII DXF, in millimetres or inches. Contour search is bounded and can miss feasible placements. Offcut’s layouts and exports are for planning. Angled views change the display only. See the [DXF](docs/dxf-import.md), [nesting](docs/nesting.md), [irregular stock](docs/irregular-stock.md), and [export](docs/layout-exports.md) contracts for supported geometry and limits.

[Architecture](docs/architecture.md) · [Benchmarks](benchmarks/README.md) · [CI workflow](.github/workflows/verify.yml) · [Verification evidence](docs/release-readiness.md) · [Reproduce the two-job walkthrough](docs/demo-walkthrough.md)
