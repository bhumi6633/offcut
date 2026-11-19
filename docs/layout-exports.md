# Saved layout exports

Open a saved run in the workspace or placement inspector, select its recorded strategy when the run contains a comparison, and use **Layout exports**. The comparison and machine preview pages can also download the saved workspace selection. Unsaved solves need to be saved before the controls become available.

The route is `GET /api/jobs/{job_id}/runs/{run_id}/export/{format}`. The four lowercase formats are `dxf`, `svg`, `json`, and `csv`. Pass `algorithm=shelf_baseline_v1`, `algorithm=contour_candidate_v1`, or `algorithm=contour_stock_v2` to select a recorded strategy. Omitting the parameter selects the run's single strategy or its recorded recommendation.

```sh
curl --fail-with-body --get --remote-name --remote-header-name \
  --data-urlencode 'algorithm=contour_candidate_v1' \
  "http://127.0.0.1:8000/api/jobs/${JOB_ID}/runs/${RUN_ID}/export/dxf"
```

The API verifies the saved input fingerprint, validates the originally recorded geometry with the native validator, and recomputes geometry metrics. Files are generated in memory with an 8 MiB response limit. A missing run returns 404, unsupported formats or snapshot versions and failed validation return 422, and oversize output returns 413. Error responses are JSON. Downloads never change jobs, runs, or inventory.

Immutable geometry comes from the saved run. The filename gains a `-historical` suffix when server-side state indicates the job or stock has changed. The `X-Offcut-Historical` and `X-Offcut-Current-Stock` headers describe the status at download. The workspace also flags unsaved local draft edits. That browser state has no effect on API artifacts.

| Format | Contents |
| --- | --- |
| DXF | R2013 millimetres with closed `LWPOLYLINE` entities on `OFFCUT_STOCK` and `OFFCUT_PARTS`. Context text is on `OFFCUT_ANNOTATION`. Use the stock and annotation layers only as references. The single-part DXF importer accepts a narrower geometry contract than this multi-outline layout. |
| SVG | Actual stock and placed outlines in a fitted viewBox. The inner transform flips CAD Y-up into screen coordinates. Bounds and area labels are rounded for display. Printed dimensions depend on print scaling. |
| JSON | Audit schema 1 with the source snapshot version, versioned algorithm ID, input fingerprint, recorded settings, normalized source parts, stock-local placement transforms, actual outlines, unplaced IDs and reason codes, recomputed metrics, and validator metadata. |
| CSV | UTF-8 with CRLF and standard CSV quoting. Every placed instance has its run, stock, part, and instance IDs, rotation, position, and area. An empty stock ID denotes manually entered stock. Spreadsheet formula prefixes in text fields receive a leading apostrophe. JSON retains exact identifiers and all unplaced records. |

Coordinates use millimetres in the saved stock-local XY frame with positive Y up. DXF modelspace, JSON, CSV, and SVG geometry retain engine float precision without presentation rounding. Polygon stock uses the confirmed outline and its true area. Recorded solve and validation timings are in `timings.recorded_solve_ms` and `timings.recorded_validation_ms`. The independent download check is timed in `timings.export_validation_ms`. JSON `context` contains historical status and current stock availability, independently of the recorded stock revision. Current status, validation time, and DXF library metadata can vary between downloads of the same geometry.

These files contain planning geometry. Machine programming, offsets, lead-ins, and machine transmission are outside this export workflow. DXF format implementation follows the official documentation. [Drawing and units](https://ezdxf.readthedocs.io/en/stable/drawing/drawing.html) · [LWPolyline](https://ezdxf.readthedocs.io/en/stable/tutorials/lwpolyline.html)

## Sample exports

All four files came through the saved-run API using the synthetic 100 × 100 mm interlocking fixture. The selected contour result places both concave parts at 100% utilization.

- [DXF geometry](../fixtures/exports/interlocking.dxf)
- [SVG preview](../fixtures/exports/interlocking.svg)
- [JSON audit](../fixtures/exports/interlocking.json)
- [CSV manifest](../fixtures/exports/interlocking.csv)

To regenerate against a local migrated development database, run the following command while the API is listening. The command creates a synthetic stock item, job, and saved comparison.

```sh
python3 fixtures/generate_layout_exports.py --base-url http://127.0.0.1:8000 --output fixtures/exports
OFFCUT_URL=http://127.0.0.1:8000 npm --prefix tests/web run test:exports
```
