# Offcut

**Plan sheet-metal layouts. Put the leftovers back to work.**

I started Offcut after watching a laser-cutting workflow at a metal fabrication shop. It made me interested in two decisions that come before and after a cut. How should the parts fit onto the sheet? And how can a usable leftover find its way into the next job?

Offcut connects those decisions. Nesting means arranging part outlines on stock so they fit within its edges and respect spacing. In Offcut, you can compare those arrangements, save the plan, and record the outline of a retained piece once it has been physically confirmed.

## See it in action

[Watch the 87-second UI showcase](#product-showcase) · [Watch the full three-minute workflow](#full-three-minute-workflow) · [Run locally](#run-locally)

### Product showcase

See the exploded 3D view, real solver layouts, stock ranking, and illustrative report and toolpath previews.

https://github.com/user-attachments/assets/4b3004ce-a00c-4cfb-b22f-a9c6a406a81f

 [See the timestamped feature list.](docs/showcase/ui-features.md)

![A validated contour layout for the synthetic Mounting plate set, with eight instances on the sheet](docs/images/ui-contour-layout.webp)

*The “Mounting plate set” uses three imported profiles. Contour search placed all eight requested instances at 65.55% utilization in the recorded run.*

<details>
<summary>Explore the visual gallery</summary>

![Homepage’s cyan and amber sheet layers separated in the exploded view](docs/images/ui-exploded-preview.webp)

*Illustrative preview of the homepage’s exploded view.*

![Monthly chart with cyan reclaimed-stock bars and an orange example value line](docs/images/ui-report-preview.webp)

*Illustrative reports screen with fixed sample values.*

![Sample toolpath drawing with labeled geometry and rapid-travel traces](docs/images/ui-toolpath-preview.webp)

*Illustrative toolpath drawing. Its rapid-travel layer can be toggled.*

</details>

## From a DXF to a saved layout

### Import and configure parts

Import closed DXF outlines and inspect their shape and dimensions on the canvas. Set each part’s quantity and allowed rotations, then save the job with its spacing and stock-edge margin.

![DXF import preview showing the inspected profile and its dimensions](docs/images/imported-profile.webp)

### Compare layouts and inspect placements

Submit a job to the background worker and reopen its result when it finishes. On rectangular stock, compare the shelf baseline with contour search on the same inputs. Select a placed instance to see its position and rotation, or use the angled view to inspect the same layout from a different perspective.

![Comparison of shelf baseline and contour layouts with their placed counts and utilization](docs/images/baseline-and-contour.webp)

### Choose stock for the job

Compare up to five available, compatible sheets or remnants, then explicitly select the stock for the job. The recommendation ranks the candidates evaluated for that job. Comparison and selection leave stock available in inventory.

![Stock library cards with sheet and irregular remnant thumbnails, dimensions, and material grades](docs/images/ui-stock-library.webp)

[See the showcase stock ranking.](docs/images/ui-stock-ranking.webp) The largest candidate ranked first because it was the only one to place all nine requested parts.

### Retain a piece for later

Review the nominal remainder before deciding what to keep. Confirmation records the retained outline as stock, consumes the parent record, and links the new piece to its source sheet and saved layout. [See the resulting stock lineage.](docs/images/ui-stock-lineage.webp)

![Remainder review highlighting the nominal leftover region separately from the placed parts](docs/images/ui-nominal-remainder.webp)

### Reopen and export

Saved results retain their original inputs when jobs or stock change. Reopen a run to inspect the layout or export DXF geometry, an SVG preview, a JSON audit, and a CSV placement manifest. The preview and exports use the saved placement coordinates.

![Saved layout placing one new part on the retained piece from the first job](docs/images/ui-remnant-reuse.webp)

## One sheet, two jobs

| Decision | Recorded result |
| --- | --- |
| Shelf versus contour on the same 100 × 140 mm sheet | Shelf placed **1 of 2** at **45.71%** utilization. Contour placed **2 of 2** at **71.43%**. |
| Compare 100 × 140 mm and 100 × 150 mm stock | Both placed **2 of 2**. The smaller sheet ranked first at **71.43%** versus **66.67%**. |
| Reuse the retained piece | Job 1 left a nominal **4,000 mm²** region. Job 2 placed **one part** on the recorded retained outline. |

The example uses synthetic DXFs, zero spacing and edge margin, and simulated physical confirmation. Utilization is the placed part area divided by the stock area. [Reproduce the two-job workflow in your browser.](docs/demo-walkthrough.md)

### Full three-minute workflow

<details>
<summary>Play the full walkthrough</summary>

https://github.com/user-attachments/assets/57f03a4e-fbae-48ae-b232-681d353dac77

[Download the full walkthrough](https://github.com/bhumi6633/offcut/releases/download/offcut-demo-v4/Offcut-demo-v4.mp4)

</details>

## Engineering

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

**Validate placements independently.** The native validator reconstructs each placement from the source polygon and its transform. It checks containment, overlap, spacing, and instance accounting independently of search. A budget-limited partial layout can pass validation and report its unplaced instances. Rejected layouts stay out of successful runs and exports. [Nesting and validation contracts](docs/nesting.md)

**Save each run with its inputs.** A run records the submitted job, stock geometry, and solver settings. Reopening a historical run or exporting its placements uses the recorded snapshot even if the working job has changed. [Layout export contract](docs/layout-exports.md)

**Keep background operations and stock history durable.** The worker claims a persisted operation with a lease, allowing eligible work to be retried after a worker interruption. Remnant confirmation records parent consumption and child stock in one database transaction. [Architecture](docs/architecture.md) · [Remnant lifecycle](docs/remnants.md)

<details>
<summary>How shelf and contour search compare on the synthetic benchmark</summary>

![Benchmark figure. Contour places more parts on interlocking, ties on four fixtures, and places fewer on geometry limit, mixed sizes, and large budget.](docs/images/benchmark-placed-counts.svg)

Raw contour improved the interlocking fixture. Shelf placed more on three fixtures where contour hit its geometry, evaluation, or construction limit. This figure counts placed instances before any baseline fallback, and the counts shown held across all five measured runs. These measurements use a historical Release build, with contour limited to 2,000 evaluations, 24,000 constructions, and 300 ms. [Source benchmark and revision](benchmarks/release-readiness/summary.md)

</details>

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

[Architecture](docs/architecture.md) · [Benchmarks](benchmarks/README.md) · [CI workflow](.github/workflows/verify.yml) · [Verification evidence](docs/release-readiness.md) · [Showcase recording and fixture instructions](docs/showcase/README.md)
