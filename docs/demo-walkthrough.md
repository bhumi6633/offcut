# Two-job browser walkthrough

On a synthetic sheet, compare a shelf layout with a contour layout that fits both parts. Then simulate retaining the nominal remainder and use that piece for a second job. All stock records and confirmations in this walkthrough represent sample data.

## Start Offcut

Use the [local quickstart](../README.md#run-locally) and start the [background worker](architecture.md#run-background-solves) with the same database URL as the API. Confirm `curl -fsS http://127.0.0.1:8000/ready` succeeds, then open the local homepage. For a container setup, use the [Compose runbook](container-demo.md) through the API and worker startup commands. Use a dedicated demo database before simulating a cut.

## Sample inputs

All files are repository-owned synthetic DXFs with millimetre units. Use a unique prefix such as `SYNTHETIC-01` for each repetition. Use that prefix as the stock location so you can filter to just this run.

| Input | Setting |
| --- | --- |
| Parent sheet | 100 × 140 mm, S235, 2.000 mm thickness, code `SYNTHETIC-01-SHEET` |
| Job 1, `SYNTHETIC-01 Interlock` | One [interlocking_a.dxf](../fixtures/dxf/interlocking_a.dxf), 100 × 100 mm bounds and 6,400 mm² area. One [interlocking_b.dxf](../fixtures/dxf/interlocking_b.dxf), 60 × 60 mm bounds and 3,600 mm² area. |
| Job 2, `SYNTHETIC-01 Reuse` | One [remnant_arm.dxf](../fixtures/dxf/remnant_arm.dxf), 100 × 40 mm bounds and 4,000 mm² area. Use the retained stock from Job 1. |
| Both jobs | 0 mm edge margin, 0 mm part spacing, 0° only. Leave the 90° rotation checkbox cleared for each part. |

Zero clearance makes the sample compact. Use the actual production clearances for any physical planning.

## Register and solve Job 1

1. Open **Stock library → Register sheet**. Enter the parent stock code, grade, thickness, width, height, and location. Click **Save sheet** and wait for the saved message. Filtering the stock library by a new location before registering shows an empty result.
2. On the homepage, choose **About Offcut → Try It Now → Import DXF Part Files**. In the workspace, use **Import Profile (DXF)** for `interlocking_a.dxf`. The status shows upload and inspection progress. Open **Part inspector** to check the bounds and polygon area, then choose **Back to workspace**. Import `interlocking_b.dxf`. To see the error state, try [malformed.dxf](../fixtures/dxf/malformed.dxf) first and wait for the rejection before importing the supported parts.
3. In **Baseline nesting**, check the quantities and constraints above. In **Saved jobs**, enter the first job name, S235, and 2.000 mm. Click **Find compatible sheets**, choose your exact stock code under **Compatible sheet**, and click **Save job**.
4. Click **Solve in background**. In **Solver settings**, choose the saved job and its revision, set **Strategy** to **Compare or solve on remnant**, and click **Submit background solve**. Follow **View solve operations** to **Convergence & workers**. You can refresh the page while the worker runs. When the operation shows **Validated result saved**, click **View result**.
5. The recommended contour candidate placed both parts using 10,000 mm² of the 14,000 mm² sheet, about 71.43% utilization in the verified demo. To inspect the recorded comparison, return to the workspace, choose the first **Saved job**, and click **Open job**. Select the **Saved run** and click **Open saved run**. Under **Recorded strategy**, select **Shelf baseline** to see one of two parts placed, about 45.71% utilization, then select **Contour candidate** to restore the two-part layout. Select **Inspect placement**.

[Captured part inspection](demo-images/part-inspection.png)

## Review and simulate retaining stock

1. In the placement inspector, click **Preview nominal remainder**. The verified contour result showed one connected 4,000 mm² region. This preview leaves the parent sheet available.
2. Click **Review retained pieces**, then **Retain region-1**. Set **Retained stock code** to `SYNTHETIC-01-REMNANT` and **Retained location** to your demo prefix. Click **Validate retained pieces** and check the proposed area.
3. In **Confirmation notes**, enter `SIMULATED PHYSICAL CONFIRMATION — synthetic browser demo. No cut took place.` Only for this isolated synthetic demo, check the four physical confirmation boxes. Click **Confirm cut and register retained pieces**. This updates the database, consuming the parent and recording the retained piece as available. For real jobs the boxes attest to an actual cut and a verified, usable piece.
4. Click **View generation history for SYNTHETIC-01-REMNANT** and check the consumed parent, available child, and source run.

[Captured nominal remainder](demo-images/nominal-remainder.png) · [Captured stock lineage](demo-images/stock-lineage.png)

## Reuse the retained piece and export Job 2

1. Use a fresh browser tab opened directly to the local origin, or a new browser window, so the second job starts with an empty upload queue. Open **Stock library**, filter by your synthetic location, and click **Load to nest bed** on the retained piece. Check **Selected remnant outline** and the actual stock area. The compatible material and thickness are populated from the retained stock.
2. Import `remnant_arm.dxf`. Check the quantity and constraints from the table, enter the second job name, and click **Save job**. Submit **Compare or solve on remnant** using **Solve in background**. Open the validated result from **Convergence & workers**. The recorded result used **Contour on remnant** and placed one part on the 4,000 mm² region. The rectangular shelf baseline is inapplicable to registered polygon stock, even when the outline is a rectangle.
3. Refresh the saved result page to verify it reopens. Under **Layout exports**, keep the displayed saved run selected. Use **Format → Download** for DXF geometry, SVG preview, JSON audit record, and CSV placement manifest. The files are planning artifacts. NC, TAP, DNC, scanner, and machine telemetry controls are previews or unavailable. [Export format details](layout-exports.md)

To repeat, choose a new synthetic prefix and start from a fresh tab. A confirmed parent stays consumed, and a completed physical confirmation has no reversal workflow. Leave previous demo records in the isolated database.

## Repeat the browser verification

With the real API and a separate worker running against a dedicated demo database, run from the repository root. This Chrome script uses browser controls for every planning action. The optional environment variable saves screenshots of the synthetic scenario.

```sh
npm ci --prefix tests/web
OFFCUT_URL=http://127.0.0.1:8000 node tests/web/demo-walkthrough.cjs
```

Container verification previously passed at `6937826`. The hosted workflow for that revision passed the native, PostgreSQL, sanitizer, and Compose checks and failed the narrow-screen Chrome assertion on Solver settings. This walkthrough passed separately in desktop Chrome on macOS with isolated PostgreSQL 14.18 and real API and worker processes. [Container evidence](release-readiness.md#container-verification-after-docker-desktop-installation) · [Hosted run](https://github.com/bhumi6633/offcut/actions/runs/44460377434)
