# Reproduce the short showcase

The short edit pairs the real two-job walkthrough with a separate synthetic mixed-profile layout. It uses browser recordings with burned-in captions and has no audio. The original three-minute cut and recordings remain independent.

## Record the mixed-profile fixture

Start an isolated Offcut instance with its own empty database and worker using the [container runbook](../container-demo.md). From the repository root, install the existing browser test dependencies with `npm ci --prefix tests/web` and use a local Google Chrome installation.

```sh
OFFCUT_URL=http://127.0.0.1:8016 \
OFFCUT_SHOWCASE_OUTPUT=/absolute/path/to/mixed-capture \
node docs/showcase/capture.cjs
```

The script imports the owned fixtures under [fixtures/dxf](../../fixtures/dxf), saves the job, submits a background solve, and verifies that the saved layout passed native validation before filming the display modes. The request uses 300 × 170 mm stock, S235 at 2 mm thickness, 3 mm spacing and edge margin, and 0°/90° rotations.

| DXF | Quantity |
| --- | ---: |
| `rectangle.dxf` | 3 |
| `interlocking_a.dxf` | 2 |
| `concave.dxf` | 4 |

In the recorded run, the recommended shelf layout placed 7 of 9 instances across all three profiles at 62.75% utilization. Candidate selection can change with solver limits. The saved run, measured metrics, and clip marks are written to `mixed-run.json`. The script also writes a WebM and two stills.

## Edit and verify

Use the original four V4 recordings. For a fresh capture, follow the [browser walkthrough](../demo-walkthrough.md) and update the in-points in `edit.py` to match the new recordings.

```sh
OFFCUT_CAPTION_FONT=/absolute/path/to/Helvetica.ttc \
python3 docs/showcase/edit.py /path/to/V4/raw /path/to/mixed-capture /path/to/output
ffmpeg -v error -xerror -i /path/to/output/Offcut-showcase.mp4 -f null -
```

FFmpeg must have `libx264`, `drawtext`, and WebP output support. The editor emits a 1920 × 1080 MP4, a 960 × 540 thumbnail, and the caption track as SRT. Review both scenario transitions, the simulated confirmation label, and the second-job submission before publishing.

## Record the wider UI tour

Use a **fresh** named Compose project and volume from the [container runbook](../container-demo.md). Use unused loopback ports for its API and PostgreSQL. Keep the original demo project and all user records intact. Start the isolated API, database, and worker first.

```sh
npm ci --prefix tests/web
(cd tests/web && npx playwright install ffmpeg)
mkdir -p /absolute/path/to/ui-capture
apps/api/.venv/bin/python docs/showcase/seed-ui.py 8018 /absolute/path/to/ui-capture/seed.json
node docs/showcase/capture-ui.cjs http://127.0.0.1:8018 /absolute/path/to/ui-capture
python3 docs/showcase/edit-ui.py /absolute/path/to/ui-capture /absolute/path/to/ui-output
ffmpeg -v error -xerror -i /absolute/path/to/ui-output/Offcut-ui-showcase.mp4 -f null -
```

The seed script rejects an API with existing jobs or stock. It imports owned synthetic DXFs, registers five sheets in two thickness and material groups, saves three jobs, and runs the real worker. It also runs the existing two-job fixture to create and reuse a polygon remnant through simulated confirmation. The seeder independently validates the saved placements and parses all four exports. The seed manifest records the actual algorithms and metrics.

The browser records the existing UI and writes its source WebMs, stills, the scene list, and an inventory of the eleven routes visited. Set `OFFCUT_RESUME=1` to reuse previously completed shots from the same capture. The browser selects and evaluates three compatible S235 sheets. It also downloads the SVG from the saved result and opens the actual file. The editor adds a separate caption band and exports a silent 1080p MP4, a thumbnail, a feature list, and SRT captions.

The homepage illustration, sample report chart, and toolpath overlay already ship with the UI. They remain labeled as illustrative in the edit. The reports chart uses fixed example values regardless of which jobs or inventory are saved. The live operations view shows background status rather than a measured convergence curve. G-code and scanner output are outside the tour.
