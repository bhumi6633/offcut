# Offcut

Offcut is a sheet-metal nesting project. Offcut imports DXF part outlines and generates deterministic, independently validated baseline layouts on one rectangular sheet.

## Run locally

Install Python 3.12, uv, CMake 3.20 or newer, and a C++20 compiler. From the repository root, install the locked API dependencies and build and install the native extension into the API environment:

```sh
uv --directory apps/api sync --locked
uv --directory apps/api run --locked python -m uvicorn offcut_api.web:app --host 127.0.0.1 --port 8000
```

If upgrading from a previously installed engine, refresh and rebuild it with:

```sh
uv --directory apps/api sync --locked --reinstall-package offcut-engine --refresh-package offcut-engine
```

In another terminal, submit the 100 × 60 mm sample:

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS -H 'Content-Type: application/json' \
  --data-binary @fixtures/rectangle.json \
  http://127.0.0.1:8000/api/geometry/inspect
```

Expect 6,000 mm², bounds from (0, 0) to (100, 60) mm, and 4 vertices. The local API serves OpenAPI docs at `http://127.0.0.1:8000/docs`. Open `http://127.0.0.1:8000/` for the static frontend. The same local server serves the API. To run the API alone, use `offcut_api.main:app` in the Uvicorn command.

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

With the API running, measure all checked-in comparisons as JSON:

```sh
python3 fixtures/run_nesting_comparison.py --base-url http://127.0.0.1:8000
```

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
